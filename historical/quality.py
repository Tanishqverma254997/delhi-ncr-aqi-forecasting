"""Count raw quality flags without treating a rare pollution spike as an error."""

from collections import Counter
import numpy as np
import pandas as pd
from evidence import M
from audit_cache import commit_json
from release import BASE, SPECIES


def run():
    folder = BASE / "observations_v2"
    counts = Counter()
    by = {k: Counter() for k in SPECIES}
    for f in sorted((folder / "quarters").glob("*.parquet")):
        q = pd.read_parquet(
            f,
            columns=[
                "timestamp_valid",
                "duplicate_key",
                "source_timestamp",
                "start_ist",
                "available_at_utc",
                *SPECIES,
            ],
        )
        counts.update(
            source_rows=len(q),
            invalid_timestamps=int((~q.timestamp_valid).sum()),
            duplicate_key_rows=int(q.duplicate_key.sum()),
            missing_availability=int(q.available_at_utc.isna().sum()),
        )
        for k in SPECIES:
            by[k].update(
                raw_missing=int(q[k].isna().sum()),
                raw_negative=int((q[k] < 0).sum()),
                raw_nonfinite=int((q[k].notna() & ~np.isfinite(q[k])).sum()),
            )
        h = pd.read_parquet(folder / "hourly" / f.name)
        counts.update(hourly_rows=len(h), empty_hours=int(h.no_quarters.sum()))
        for k in SPECIES:
            by[k].update(
                review_hours=int(h[k + "_review"].sum()),
                conflict_hours=int(h[k + "_conflict"].sum()),
            )
    commit_json(
        M / "quality.json",
        dict(overall=dict(counts), species={k: dict(v) for k, v in by.items()}),
    )
    print(dict(counts))


if __name__ == "__main__":
    run()
