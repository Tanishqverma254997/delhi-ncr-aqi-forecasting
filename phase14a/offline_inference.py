"""Local Linux only. Recompute the trial in scratch, never issue a forecast."""

import json
import resource
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from unittest.mock import patch

from phase4.design import HOURLY
from phase6a.contracts import schedule_for
from phase10.artifacts import Predictor
from phase10.operations import timestamp
from phase13a import trial

from .audit import SOURCE, TARGET, original, require


def main():
    start = monotonic()
    cg = Path("/sys/fs/cgroup")
    quota, period = (cg / "cpu.max").read_text().split()
    require(int(quota) * 2 == int(period), "Expected half a CPU")
    require(int((cg / "memory.max").read_text()) == 2**30, "Expected 1 GiB")
    require(int((cg / "memory.swap.max").read_text()) == 0, "Disable swap")
    expected = original()
    models, sha = trial.schemas()
    trial.check(SOURCE, TARGET, sha)
    with patch.object(trial, "Collector", side_effect=AssertionError("No collection")):
        data, key = trial.prepare(SOURCE, TARGET, models, sha)
    calls = []
    predict = Predictor.predict

    def counted(model, frame):
        calls.append((model.spec.model_key, len(frame)))
        return predict(model, frame)

    with TemporaryDirectory() as tmp, patch.object(Predictor, "predict", counted):
        before = datetime.now(UTC)
        report = data.batch(Path(tmp), trial.DELAY, models, sha)
        result = report["result"]
        require(before <= timestamp(result["generated_at"]) <= datetime.now(UTC), "Replay clock")
        elapsed = monotonic() - start
        require(report["status"] == "completed", "No completed inference")
        require(calls == [("hourly_point", 600), ("daily_point", 1)], "Missing prediction calls")
        require(round(result["daily_aqi"], 2) == expected["aqi"]["value"], "City mismatch")
        hours = schedule_for(HOURLY, TARGET).starts
        points = {
            (sid, hour.isoformat()): value
            for sid, row in expected["pm25"]["stations"].items()
            for hour, value in zip(hours, row, strict=True)
        }
        for row in result["hourly_pm25_ug_m3"]:
            require(
                points.pop((row["station"], row["start_ist"])) == round(row["value"], 2),
                "Hourly mismatch",
            )
        require(not points and len(key["stations"]) == 25, "Coverage mismatch")
        require(
            data.batch(Path(tmp), trial.DELAY, models, sha) == report and len(calls) == 2,
            "Expected committed resume without prediction",
        )
    print(
        json.dumps(
            dict(
                status="offline_match",
                calls=calls,
                seconds=round(elapsed, 2),
                peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                peak_cgroup_bytes=int((cg / "memory.peak").read_text()),
            )
        )
    )


if __name__ == "__main__":
    main()
