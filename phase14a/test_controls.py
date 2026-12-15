"""No Azure account, key, external requests, or historical labels required."""

import json
import os
import sqlite3
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from phase13a import trial
from phase13a.collect import export_window
from phase13a.test_trial import GRID, ISSUE, KEY, TARGET, fixture

from . import audit, check, evaluate, job, monitor, snapshot


def example():
    key = {**KEY, "delay": 3, "verified_utc": (ISSUE - timedelta(minutes=15)).isoformat()}
    with patch.object(trial, "now", return_value=ISSUE):
        raw = snapshot.encode(trial.compact(fixture(), key))
    return raw, key


class Controls(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(snapshot, "schemas", return_value=({}, "test")))
        self.raw, self.key = example()
        self.doc = snapshot.project(self.raw, self.key, TARGET)

    def test_freshness_and_projection(self):
        valid = snapshot.displayable
        self.assertFalse(valid(self.doc, ISSUE - timedelta(seconds=1)))
        for when in (ISSUE, GRID.starts[0], GRID.starts[-1]):
            self.assertTrue(valid(self.doc, when))
        self.assertFalse(valid(self.doc, GRID.ends[-1]))
        self.assertEqual(json.loads(self.raw)["expires"], GRID.starts[0].isoformat())
        self.assertEqual(self.doc["pm25"]["stations"]["site_301"], list(range(24)))
        self.assertNotIn("warning", snapshot.encode(self.doc).decode())

    def test_invalid_input_rejected(self):
        for field in ({"target": "2026-12-17"}, {"delay_hours": 6}, {"model_sha256": "bad"}):
            with self.assertRaises(ValueError):
                snapshot.project(snapshot.encode(json.loads(self.raw) | field), self.key, TARGET)
        with self.assertRaises(ValueError):
            snapshot.project(self.raw, self.key | {"stations": []}, TARGET)
        with patch.object(audit, "SOURCE", self.root):
            (self.root / "forecast.v1.json").write_bytes(self.raw)
            (self.root / "verified.json").write_bytes(snapshot.encode(self.key))
            with self.assertRaisesRegex(ValueError, "forecast.v1"):
                audit.original()

    def test_missing_job_changed_or_expired_snapshot(self):
        path = self.root / "inputs"
        path.mkdir()
        status = lambda t: check.status(TARGET, self.root, t)
        self.assertEqual(status(ISSUE - timedelta(hours=1)), "pending")
        with self.assertRaisesRegex(ValueError, "checkpoint"):
            status(ISSUE)
        (path / "verified.json").write_bytes(snapshot.encode(self.key))
        self.assertEqual(status(ISSUE), "verified")
        with self.assertRaisesRegex(ValueError, "Missing private"):
            status(ISSUE + timedelta(minutes=5))
        (path / "forecast.v1.json").write_bytes(self.raw)
        out = self.root / "forecast.v2.json"
        out.write_bytes(snapshot.encode(self.doc))
        self.assertEqual(status(GRID.starts[0]), "ready 1 stations")
        with self.assertRaises(ValueError):
            status(GRID.ends[-1])
        out.write_bytes(b"{}")
        with self.assertRaises(ValueError):
            status(GRID.starts[1])

    def test_scoring_measured_pairs_only(self):
        start = GRID.starts[0]
        self.assertEqual(evaluate.score(self.doc, None, {})["pm25"], {"n": 0})
        result = evaluate.score(self.doc, 120, {"site_301": {start: 1, GRID.starts[2]: 0}})
        self.assertAlmostEqual(result["aqi"]["error"], 3.46)
        self.assertEqual(result["pm25"]["n"], 2)
        self.assertEqual(result["pm25"]["mae"], 1.5)
        self.assertEqual(result["pm25"]["bias"], 0.5)
        self.assertEqual(result["expected"], 24)
        self.assertEqual(result["pm25"]["rmse"], 2.5**0.5)
        with self.assertRaises(ValueError):
            evaluate.score(self.doc, None, {"site_103": {start: 1}})

    @patch.object(evaluate, "fetch", side_effect=AssertionError("network"))
    def test_observation_cutoffs(self, fetch):
        body = export_window("site_301", GRID.starts[0], GRID.ends[-1])
        self.assertEqual(body["fromDate"], "2026-12-16 00:00:00")
        self.assertEqual(body["toDate"], "2026-12-17 00:00:00")
        future = datetime.now(UTC) + timedelta(days=1)
        self.assertIsNone(evaluate.evidence(self.root, "a", "u", None, future, bytes, True))
        self.assertIsNone(
            evaluate.evidence(self.root, "a", "u", None, future - timedelta(days=2), bytes, False)
        )
        fetch.assert_not_called()

    def test_outcome_receipts_are_separate_and_tamper_evident(self):
        end = datetime.now(UTC) - timedelta(hours=2)
        with patch.object(evaluate, "fetch", return_value=(b"unit", datetime.now(UTC))) as fetch:
            for _ in range(2):
                self.assertEqual(
                    evaluate.evidence(self.root, "a", "u", None, end, bytes, True), b"unit"
                )
            self.assertEqual(fetch.call_count, 1)
            (self.root / "a").write_bytes(b"wrong")
            with self.assertRaises(ValueError):
                evaluate.evidence(self.root, "a", "u", None, end, bytes, True)

    @patch.dict(os.environ, {"ENABLE_COLLECTION": "disabled"})
    @patch("sys.argv", ["job"])
    def test_default_off(self):
        with self.assertRaisesRegex(SystemExit, "disabled"):
            job.main()

    def test_checkpoint_roundtrip_and_path_traversal(self):
        store = Mock()
        memory = {}

        def upload(name, payload, *, overwrite):
            self.assertFalse(overwrite)
            self.assertNotIn(name, memory)
            memory[name] = payload

        store.upload_blob.side_effect = upload
        data = {"directory.pdf": b"file", "directory.pdf.json": b"receipt", "verified.json": b"marker"}
        for name, content in data.items():
            (self.root / name).write_bytes(content)
        (self.root / ".env").write_bytes(b"exclude")
        cloud = job.Checkpoints(store, TARGET)
        cloud.sync(self.root)
        cloud.sync(self.root)
        self.assertEqual(len(memory), 2)
        self.assertTrue(list(memory)[-1].endswith("verified.json"))
        store.list_blobs.return_value = [SimpleNamespace(name=k) for k in memory]
        store.download_blob.side_effect = lambda k: Mock(readall=lambda: memory[k])
        dest = self.root / "new"
        restored = job.Checkpoints(store, TARGET)
        restored.restore(dest)
        self.assertEqual({p.name: p.read_bytes() for p in dest.iterdir()}, data)
        restored.sync(dest)
        store.list_blobs.return_value = [SimpleNamespace(name=cloud.prefix + "../bad")]
        with self.assertRaises(ValueError):
            restored.restore(dest)
        with self.assertRaises(ValueError):
            snapshot.once(dest / "directory.pdf", b"different")

    def test_clocks_and_legacy(self):
        self.assertNotIn("generated_at", self.doc)
        generated = ISSUE + timedelta(seconds=12)
        report = fixture()
        report["result"]["generated_at"] = generated.isoformat()
        with patch.object(trial, "now", return_value=ISSUE), self.assertRaises(ValueError):
            trial.compact(report, self.key)
        with patch.object(trial, "now", return_value=generated):
            raw = snapshot.encode(trial.compact(report, self.key))
        doc = snapshot.project(raw, self.key, TARGET)
        self.assertEqual(doc["scheduled_issue_at"], self.doc["issue"])
        self.assertEqual(datetime.fromisoformat(doc["generated_at"]), generated)
        self.assertIsNone(doc["published_at"])
        self.assertFalse(snapshot.displayable(doc, ISSUE))
        self.assertTrue(snapshot.displayable(doc, generated))
        private = snapshot.encode(doc)
        published = generated + timedelta(seconds=7)
        receipt = check.publication_receipt(private, private, published.isoformat(), published)
        self.assertEqual(receipt["published_at"], published.isoformat())
        for content, when in ((b"changed", published), (private, ISSUE), (private, GRID.starts[1])):
            with self.assertRaises(ValueError):
                check.publication_receipt(private, content, when.isoformat(), published)
        for bad in (
            "no-clock",
            ISSUE.replace(tzinfo=None).isoformat(),
            (ISSUE - timedelta(seconds=1)).isoformat(),
            GRID.starts[0].isoformat(),
        ):
            with self.assertRaises(ValueError):
                snapshot.project(
                    snapshot.encode(json.loads(raw) | {"generated_at": bad}), self.key, TARGET
                )

    def test_monitor_no_start_failure_missing_and_corrupt(self):
        def alerts(t, runs=(), lock=None):
            return monitor.assess(TARGET, t, runs, self.root, lock)["alerts"]

        start = ISSUE - trial.START_BEFORE
        old = dict(startTime=(start - timedelta(days=1)).isoformat(), status="Succeeded")
        self.assertEqual(alerts(start), [])
        self.assertEqual(alerts(start + timedelta(minutes=5), [old]), ["missing_execution"])
        done = dict(startTime=start.isoformat(), status="Succeeded")
        self.assertIn("execution_failed_or_unknown", alerts(start, [done | {"status": "Failed"}]))
        self.assertIn("inspect_lock", alerts(ISSUE, [done], start))
        self.assertEqual(alerts(ISSUE - timedelta(minutes=10), [done]), ["missing_verification"])
        when = ISSUE + timedelta(minutes=5)
        self.assertEqual(
            alerts(when, [done]), ["missing_verification", "missing_original", "missing_forecast"]
        )
        (self.root / "inputs").mkdir()
        (self.root / monitor.FILES[0]).write_bytes(snapshot.encode(self.key))
        raw = snapshot.encode(json.loads(self.raw) | {"generated_at": ISSUE.isoformat()})
        (self.root / monitor.FILES[1]).write_bytes(raw)
        out = self.root / monitor.FILES[2]
        self.assertEqual(alerts(when, [done]), ["missing_forecast"])
        out.write_bytes(b"{}")
        self.assertIn("invalid_or_expired_output", alerts(when, [done]))
        out.write_bytes(snapshot.encode(snapshot.project(raw, self.key, TARGET)))
        self.assertEqual(alerts(when, [done]), [])
        self.assertEqual(alerts(when), ["missing_execution"])

    def test_failure_redaction(self):
        for exc in (ValueError("https://private.invalid?api-key=TEST"), TimeoutError("TEST")):
            event = job.diagnostic(TARGET, "ogd", exc)
            self.assertNotIn("TEST", json.dumps(event))
            self.assertEqual(event["stage"], "ogd")
        self.assertEqual(job.diagnostic(TARGET, "weather", ValueError("HTTP 429"))["http"], 429)

    def test_read_only_inspection_limits_diagnostics(self):
        store = Mock()
        name = f"{TARGET}/failures/" + "a" * 32 + ".json"
        store.list_blobs.return_value = [
            SimpleNamespace(name=name, last_modified=ISSUE),
            SimpleNamespace(name=f"{TARGET}/inputs/ogd.json.json"),
        ]
        store.download_blob.return_value.readall.return_value = snapshot.encode(
            {"stage": "ogd", "http": 429, "message": "PRIVATE", "error": "PRIVATE"}
        )
        result = monitor.inspect(store, TARGET, [])
        self.assertEqual(result["last_failure_stage"], "ogd")
        self.assertEqual(result["last_http_status"], 429)
        self.assertNotIn("PRIVATE", json.dumps(result))
        store.download_blob.assert_called_once_with(name, length=2048)
        store.upload_blob.assert_not_called()

    @patch("phase13a.collect.download", side_effect=[b"%PDF", ValueError("HTTP 429")])
    def test_partial_group_commits_completed_pair(self, download):
        store = Mock()
        sync = job.Checkpoints(store, TARGET).sync
        collector = trial.Collector(self.root, ISSUE, checkpoint=sync)
        collector.save("directory.pdf", "https://first.invalid", b"%PDF")
        with self.assertRaisesRegex(ValueError, "429"):
            collector.save("2026-12-14.pdf", "https://second.invalid", b"%PDF")
        store.upload_blob.assert_called_once()
        self.assertTrue(store.upload_blob.call_args.args[0].endswith("/directory.pdf.json"))

    @patch.object(job, "release_lock")
    @patch.object(job, "resume", side_effect=RuntimeError("interrupted"))
    def test_lock_conflict_and_conditional_cleanup(self, resume, release):
        store = Mock()
        lock = store.get_blob_client.return_value
        lock.upload_blob.side_effect = FileExistsError()
        with self.assertRaises(FileExistsError):
            job.execute(store, TARGET, Mock(), Mock())
        self.assertFalse(lock.upload_blob.call_args.kwargs["overwrite"])
        release.assert_not_called()
        resume.assert_not_called()
        lock.upload_blob.side_effect = None
        lock.upload_blob.return_value = {"etag": "owner"}
        with self.assertRaises(RuntimeError):
            job.execute(store, TARGET, Mock(), Mock())
        release.assert_called_once_with(lock, "owner")

    @patch.object(trial, "now", return_value=ISSUE)
    def test_cloud_interruption_after_batch(self, clock):
        store, secret = Mock(), Mock()
        dest = store.get_blob_client.return_value
        dest.exists.return_value = False
        memory = {}
        prefix = f"{TARGET}/inputs/"
        store.list_blobs.side_effect = lambda **kw: [SimpleNamespace(name=k) for k in memory]
        store.download_blob.side_effect = lambda k: Mock(readall=lambda: memory[k])

        def save(k, payload, *, overwrite):
            self.assertFalse(overwrite)
            self.assertNotIn(k, memory)
            memory[k] = payload

        store.upload_blob.side_effect = save
        with self.assertRaisesRegex(ValueError, "timely"):
            job.resume(store, TARGET, Mock(), secret, self.root)
        memory[prefix + "verified.json"] = snapshot.encode(self.key)
        key = "a" * 64
        name = "batch-" + key + ".db"
        report = fixture()
        report["result"].update(inputs_sha256=key, generated_at=ISSUE.isoformat())
        db = self.root / name
        conn = sqlite3.connect(db)
        conn.execute("CREATE TABLE issues(id TEXT, state TEXT, report TEXT)")
        identity = json.dumps([self.key["issue"], 3, self.key["stations"]])
        conn.execute("INSERT INTO issues VALUES (?, 'completed', ?)", (identity, json.dumps(report)))
        conn.commit()
        conn.close()
        memory[prefix + name] = db.read_bytes()
        data = Mock()

        def batch(folder, *args):
            self.assertEqual((folder / name).read_bytes(), db.read_bytes())
            return report

        data.batch.side_effect = batch
        with (
            patch.object(trial, "check"),
            patch.object(trial, "prepare", return_value=(data, self.key)),
        ):
            job.resume(store, TARGET, Mock(), secret, self.root / "a")
            self.assertIn(prefix + "forecast.v1.json", memory)
            payload = dest.upload_blob.call_args.args[0]
            dest.exists.return_value = True
            dest.download_blob.return_value.readall.return_value = payload
            job.resume(store, TARGET, Mock(), secret, self.root / "b")
            dest.upload_blob.assert_called_once_with(payload, overwrite=False)
            dest.download_blob.return_value.readall.return_value = b"conflict"
            with self.assertRaisesRegex(ValueError, "differs"):
                job.resume(store, TARGET, Mock(), secret, self.root / "c")
        secret.assert_not_called()
        del memory[prefix + name]
        with self.assertRaisesRegex(ValueError, "Orphan"):
            job.resume(store, TARGET, Mock(), secret, self.root / "d")
