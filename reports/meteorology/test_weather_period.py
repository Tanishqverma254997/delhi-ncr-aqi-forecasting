from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import publish_weather
import run_historical
from weather_period import cohort, DEFAULT_START, DEFAULT_END

class WeatherPeriodTests(TestCase):
    def test_holdout_publication_only_reads_staged_weather(self):
        import hashlib
        import json

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            issue = "2024-12-31"
            target = date(2025, 1, 1)
            source = root / "cache" / "operational-staging" / issue
            source.mkdir(parents=True)
            files = {}
            for name in ("hourly.parquet", "native.npz"):
                (source / name).write_bytes(name.encode())
                files[name] = hashlib.sha256(name.encode()).hexdigest()
            evidence = cohort(target, target)[date.fromisoformat(issue)]
            receipt = dict(issue_date=issue, archive=evidence["full_pm_06"], files=files, rows=1920)
            (source / "receipt.json").write_text(json.dumps(receipt))
            with (patch.object(publish_weather, "ROOT", root), patch.object(publish_weather, "CACHE", root/"cache"),
                  patch.object(publish_weather, "report", side_effect=AssertionError("Pollution access"))):
                publish_weather.publish(target, target)
                publish_weather.publish(target, target, weather_only=True)
                dest = root / "operational_weather_v1_target_20250101_20250101"
                coverage = json.loads((dest / "coverage.json").read_bytes())
                self.assertEqual(set(coverage), {"scope", "station_window_rows", "targets"})
                self.assertEqual(coverage["targets"][str(target)]["issue"], issue)
                (dest / issue / "hourly.parquet").write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "immutable"):
                    publish_weather.publish(target, target)

    def test_recent_cohort_uses_ist_target_day(self):
        selected=cohort(DEFAULT_START,DEFAULT_END)
        self.assertEqual(len(selected),1096)
        self.assertIn(date(2022,12,31),selected)
        self.assertIn(date(2024,2,29),selected)
        self.assertEqual(max(selected),date(2025,12,30))
        self.assertNotIn(date(2025,12,31),selected)

    def test_plan_reuses_staged_and_outstanding_requests(self):
        days={date(2025,1,d):{} for d in range(1,6)}
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"historical-runner.lock").touch()
            (root/"historical-runner.log").touch()
            (root/"historical-2025-01-01-2025-01-02").mkdir()
            with patch.object(run_historical,"CACHE",root),patch.object(run_historical,"staged",side_effect=lambda d:d.day==4):
                batches=run_historical.batches(days)
        self.assertEqual([([d.day for d in selected],first.day,last.day) for first,last,selected in batches],
                         [([5],5,5),([3],3,3),([1,2],1,2)])

    def test_release_refuses_missing_selected_day(self):
        with patch.object(publish_weather,"report",return_value={"targets":{}}) as report:
            with self.assertRaisesRegex(ValueError,"1 missing"):
                publish_weather.publish(date(2024,10,16),date(2024,10,16))
        report.assert_called_once_with({"2024-10-15"},write=False)

    def test_release_uses_period_specific_immutable_path(self):
        import json
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            cache=root/"cache"
            source=cache/"operational-staging"/"2024-10-15"
            source.mkdir(parents=True)
            for name in ("native.npz","hourly.parquet","receipt.json"):
                (source/name).write_bytes(name.encode())
            coverage={"targets":{"2024-10-16":{"issue":"2024-10-15"}}}
            with patch.object(publish_weather,"ROOT",root),patch.object(publish_weather,"CACHE",cache),patch.object(publish_weather,"report",return_value=coverage):
                start=date(2024,10,16)
                publish_weather.publish(start,start)
                publish_weather.publish(start,start)
                manifest=root/"operational_weather_v1_target_20241016_20241016"/"manifest.json"
                self.assertEqual(json.loads(manifest.read_text())["target_years"],{"2024":1})
                (source/"native.npz").write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError,"immutable"):
                    publish_weather.publish(start,start)

    def test_full_audit_on_real_cached_day_and_corrupt_payload(self):
        import audit_weather_release
        from staged_coverage import STAGING
        issue="2024-10-15"
        if not (STAGING/issue/"receipt.json").exists():
            self.skipTest("requires cached operational weather")
        target=date(2024,10,16)
        with TemporaryDirectory() as tmp:
            with patch.object(publish_weather,"ROOT",Path(tmp)):
                result=publish_weather.publish(target,target,audit=audit_weather_release.audit)
            self.assertEqual(result["issue_dates"],1)
            self.assertEqual(result["rows"],1920)
            root=Path(tmp)/result["version"]
            with (root/issue/"hourly.parquet").open("ab") as f:
                f.write(b"corrupt")
            with self.assertRaisesRegex(ValueError,"checksum differs"):
                audit_weather_release.audit(root,target,target)
