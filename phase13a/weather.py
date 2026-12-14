"""Decode the 06 UTC operational GRIB2 subsets onto the original Phase 3B windows."""

from datetime import timedelta

import eccodes as ec
import numpy as np
import pandas as pd

from phase3b.features import partition
from reports.meteorology.window_math import interp

from .collect import COORDS, LEADS, gfs_url, read

# WMO discipline 0, category, parameter, level type and level.
# NCEP local table 1 assigns 0/3/196 to HPBL in metres. ecCodes calls it unknown.
FIELDS = {
    (0, 0, "heightAboveGround", 2): ("TMP_L103_2", "K"),
    (1, 1, "heightAboveGround", 2): ("R_H_L103_2", "%"),
    (2, 2, "heightAboveGround", 10): ("U_GRD_L103_10", "m s**-1"),
    (2, 3, "heightAboveGround", 10): ("V_GRD_L103_10", "m s**-1"),
    (3, 196, "surface", 0): ("HPBL_L1", "m"),
    (3, 0, "surface", 0): ("PRES_L1", "Pa"),
    (1, 8, "surface", 0): ("rain", "kg m**-2"),
    (0, 0, "isobaricInhPa", 850): ("TMP_L100_850", "K"),
    (0, 0, "isobaricInhPa", 925): ("TMP_L100_925", "K"),
    (3, 5, "isobaricInhPa", 850): ("HGT_L100_850", "gpm"),
    (3, 5, "isobaricInhPa", 925): ("HGT_L100_925", "gpm"),
}
LAT = np.arange(28, 30.25, 0.25)
LON = np.arange(76, 78.25, 0.25)
POINTS = {"Delhi_reference": (28.65, 77.30), **COORDS}


def field(g, issue, lead):
    def get(key):
        return ec.codes_get(g, key)

    expected = {
        "edition": 2,
        "discipline": 0,
        "centre": "kwbc",
        "dataDate": int(issue.strftime("%Y%m%d")),
        "dataTime": 600,
        "stepUnits": 1,
        "endStep": lead,
        "gridType": "regular_ll",
        "Ni": 9,
        "Nj": 9,
        "typeOfGeneratingProcess": 2,
    }
    if any(get(k) != v for k, v in expected.items()):
        raise ValueError(f"Incorrect GFS cycle, forecast lead or grid at f{lead:03d}")
    key = tuple(get(k) for k in ("parameterCategory", "parameterNumber", "typeOfLevel", "level"))
    if key not in FIELDS:
        return None
    name, units = FIELDS[key]
    if name == "HPBL_L1":
        if get("localTablesVersion") != 1 or get("units") not in ("unknown", "m"):
            raise ValueError("Unrecognized NCEP HPBL")
    elif get("units") != units:
        raise ValueError(f"Unexpected units for {name}")
    if name == "rain":
        # NOMADS also supplies since-initialization totals. Never difference those.
        if get("stepType") != "accum":
            raise ValueError("Expected accumulated precipitation")
        if get("startStep") != ((lead - 1) // 6) * 6:
            return None
    elif get("stepType") != "instant" or get("startStep") != lead:
        raise ValueError("Expected instantaneous state")
    lat, lon = (ec.codes_get_array(g, k).reshape(9, 9) for k in ("latitudes", "longitudes"))
    grid = ec.codes_get_values(g).reshape(9, 9)
    if (
        get("numberOfMissing")
        or not np.isfinite(grid).all()
        or not (lat == lat[:, :1]).all()
        or not (lon == lon[:1]).all()
        or not np.array_equal(np.sort(lat[:, 0]), LAT)
        or not np.array_equal(np.sort(lon[0]), LON)
    ):
        raise ValueError("Missing or shifted GFS cells")
    return name, grid[np.ix_(np.argsort(lat[:, 0]), np.argsort(lon[0]))]


def decode(data, issue, lead):
    grids = {}
    while data:
        size = int.from_bytes(data[8:16], "big")
        if (
            not data.startswith(b"GRIB")
            or not 20 <= size <= len(data)
            or data[size - 4 : size] != b"7777"
        ):
            raise ValueError("Invalid GRIB framing")
        g = ec.codes_new_from_message(data[:size])
        try:
            item = field(g, issue, lead)
        finally:
            ec.codes_release(g)
        data = data[size:]
        if item is None:
            continue
        name, grid = item
        if name in grids and (name != "rain" or not np.array_equal(grids[name], grid)):
            raise ValueError(f"Ambiguous {name} grid")
        grids[name] = grid
    if set(grids) != {name for name, _ in FIELDS.values()}:
        raise ValueError(f"Incomplete f{lead:03d} GFS fields")
    return grids


def increments(totals):
    amounts = totals.copy()
    amounts[1::2] -= totals[::2][:-1]
    if not np.isfinite(amounts).all() or amounts.min() < -0.001:
        raise ValueError("Invalid GFS rain increment")
    return np.maximum(amounts[1:], 0)


def windows(samples, issue):
    # Same half-hour UTC boundaries and piecewise linear integration as stage_weather.produce.
    leads = np.array(LEADS)
    starts = np.r_[np.arange(4.5, 28.5), np.arange(12.5, 36.5)]
    weights = []
    for t in starts:
        edges = np.unique([t, *leads[(leads > t) & (leads < t + 1)], t + 1])
        weights.append([np.trapezoid(np.interp(edges, leads, row), edges) for row in np.eye(len(leads))])
    vals = {k: (np.array(weights) @ x).ravel() for k, x in samples.items() if k != "rain"}
    overlap = np.minimum(starts[:, None] + 1, leads[1:]) - np.maximum(starts[:, None], leads[1:] - 3)
    vals["precip_mm"] = (np.maximum(0, overlap) / 3 @ increments(samples["rain"])).ravel()
    raw = pd.DataFrame(vals)
    init = issue.replace(hour=6, minute=0)
    raw["start_utc"] = np.repeat([init + timedelta(hours=float(t)) for t in starts], len(POINTS))
    raw["point"] = np.tile(list(POINTS), len(starts))
    raw["window"] = np.repeat(
        ["bulletin_elapsed"] * 6 + ["bulletin_future"] * 18 + ["pm"] * 24, len(POINTS)
    )
    return partition(raw, pd.Timestamp(issue), set(COORDS))


def weather(folder, issue):
    receipts = []
    grids = []
    for lead in LEADS:
        data, received = read(folder / f"f{lead:03d}.grib2", issue, gfs_url(issue, lead))
        if received < issue.replace(hour=6, minute=0):
            raise ValueError("Receipt predates GFS initialization")
        receipts.append(received)
        grids.append(decode(data, issue, lead))
    increments(np.stack([g["rain"] for g in grids]))  # Check cells before interpolation.
    samples = {
        k: np.array([[interp(g[k], LAT, LON, y, x) for y, x in POINTS.values()] for g in grids])
        for k in grids[0]
    }
    daily, hourly = windows(samples, issue)
    return daily, hourly, max(receipts)
