"""Shared definitions for the isolated Delhi observation release."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
POLICY_PATH = Path(__file__).with_name("policy.json")
POLICY = json.loads(POLICY_PATH.read_text())
EVIDENCE = ROOT / "data/experimental/phase2_evidence_v1"
RELEASE = ROOT / "data/experimental" / POLICY["version"]
ZONE = POLICY["time_zone"]
COLUMNS = {
    "PM2.5 (µg/m³)": "pm25",
    "PM10 (µg/m³)": "pm10",
    "NO2 (µg/m³)": "no2",
    "SO2 (µg/m³)": "so2",
    "NH3 (µg/m³)": "nh3",
    "CO (mg/m³)": "co",
    "Ozone (µg/m³)": "ozone",
}
SPECIES = list(COLUMNS.values())


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save_json(path, value):
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
        newline="\r\n",  # Preserve v1 manifest bytes on every operating system.
    )


def source(year):
    return ROOT / "data" / f"cpcb-air-quality-{year}.parquet"


def raw_year(year, small=False):
    file = pq.ParquetFile(source(year))
    fields = [
        "State",
        "City",
        "Station ID",
        "Station Name",
        "Timestamp",
        *(list(COLUMNS)[:1] if small else COLUMNS),
    ]
    if str(file.schema_arrow.field("Timestamp").type.tz) != "UTC":
        raise ValueError("Unexpected source timestamp schema")
    offset = 0
    blocks = []
    for i in range(file.num_row_groups):
        group = file.metadata.row_group(i)
        stats = group.column(file.schema_arrow.get_field_index("State")).statistics
        if not stats or not stats.has_min_max or stats.min <= "Delhi" <= stats.max:
            block = file.read_row_group(i, columns=fields).to_pandas()
            block["source_row"] = np.arange(offset, offset + len(block))
            blocks.append(block.loc[block.State == "Delhi"])
        offset += group.num_rows
    return pd.concat(blocks, ignore_index=True).rename(
        columns={
            **COLUMNS,
            "Station ID": "station_id",
            "Station Name": "station",
            "Timestamp": "source_timestamp",
        }
    )


def local_start(stamps, mapping):
    minutes = POLICY["offset_candidates_minutes_to_IST_start"][mapping]
    wall = pd.DatetimeIndex(stamps).tz_localize(None)
    return (wall + pd.Timedelta(minutes=minutes)).tz_localize(ZONE)
