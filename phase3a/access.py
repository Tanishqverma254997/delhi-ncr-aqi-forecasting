"""Keep model development separate from full-release label access."""

import pandas as pd
import pyarrow.parquet as pq

from phase2.common import ZONE

DEVELOPMENT_YEARS = (2023, 2024)


def require_full_release_access(allow_holdout_labels=False):
    if allow_holdout_labels is not True:
        raise PermissionError(
            "Development mode blocks full-release label access. "
            "An authorized full-release check requires --allow-holdout-labels."
        )


def add_holdout_access_flag(parser):
    parser.add_argument(
        "--allow-holdout-labels", action="store_true",
        help="Explicitly permit this authorized release operation to read 2025 labels.",
    )


def require_development_targets(timestamps):
    times = pd.DatetimeIndex(timestamps)
    if times.tz is None or not times.tz_convert(ZONE).year.isin(DEVELOPMENT_YEARS).all():
        raise ValueError("Development mode accepts only 2023 and 2024 targets in IST")


def read_development_table(path, date_key):
    if date_key not in {"window_end_ist", "interval_start_ist"}:
        raise ValueError("Development reads must use a physical target clock")
    first = pd.Timestamp(str(DEVELOPMENT_YEARS[0]), tz=ZONE)
    limit = pd.Timestamp(str(DEVELOPMENT_YEARS[-1] + 1), tz=ZONE)
    table = pq.read_table(path, filters=[(date_key, ">=", first), (date_key, "<", limit)])
    # Check the returned keys before converting the target and feature columns.
    require_development_targets(table[date_key].to_pandas())
    return table.to_pandas()
