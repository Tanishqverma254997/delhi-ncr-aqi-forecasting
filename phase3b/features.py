"""Features from the single audited 06 UTC GFS trajectory for each issue."""

import numpy as np
import pandas as pd

from phase3a.sources import HOUR, ZONE
from phase4.design import DAILY, HOURLY

FAMILIES = {
    "temperature_moisture": ("temperature_c", "rh_pct"),
    "wind": ("u10_ms", "v10_ms", "speed10_ms"),
    "mixing": ("pbl_m", "gradient_k_km", "ventilation_m2s"),
    "rain": ("rain_mm",),
}
FIELDS = tuple(field for family in FAMILIES.values() for field in family)
SEGMENTS = ("elapsed", "future")


def columns(name, fields=FIELDS):
    return ([f"wx_{segment}_{field}" for segment in SEGMENTS for field in fields]
            if name == DAILY else [f"wx_{field}" for field in fields])


def values(raw):
    speed = np.hypot(raw.U_GRD_L103_10, raw.V_GRD_L103_10)
    thickness = raw.HGT_L100_850 - raw.HGT_L100_925
    thickness = thickness.where((thickness > 0) & (raw.PRES_L1 >= 92500))
    pbl = raw.HPBL_L1.where(raw.HPBL_L1 >= 0)
    if raw.precip_mm.lt(0).any():
        raise ValueError("Negative released rainfall")
    return pd.DataFrame(dict(
        temperature_c=raw.TMP_L103_2 - 273.15, rh_pct=raw.R_H_L103_2,
        u10_ms=raw.U_GRD_L103_10, v10_ms=raw.V_GRD_L103_10, speed10_ms=speed,
        pbl_m=pbl, gradient_k_km=1000 * (raw.TMP_L100_850 - raw.TMP_L100_925) / thickness,
        ventilation_m2s=pbl * speed, rain_mm=raw.precip_mm,
    ), index=raw.index).astype("float32")


def partition(raw, issue, station_ids):
    if issue != issue.tz_convert(ZONE).normalize() + 22 * HOUR:
        raise ValueError("Expected 22:00 IST issuance")
    daily = {"issue_time_utc": issue}
    for segment, offset, count in (("elapsed", -6, 6), ("future", 0, 18)):
        chunk = raw.loc[raw.point.eq("Delhi_reference") & raw.window.eq("bulletin_" + segment)]
        expected = pd.date_range(issue + offset * HOUR, periods=count, freq="h")
        if not pd.DatetimeIndex(chunk.start_utc).as_unit("ns").sort_values().equals(expected):
            raise ValueError(f"Incomplete or mistimed bulletin {segment} window")
        x = values(chunk)
        summary = x.mean(skipna=False)
        summary["rain_mm"] = x.rain_mm.sum(skipna=False)
        daily.update({f"wx_{segment}_{k}": v for k, v in summary.items()})
    pm = raw.loc[raw.window.eq("pm") & raw.point.ne("Delhi_reference")]
    starts = pd.date_range(issue + 2 * HOUR, periods=24, freq="h")
    if (len(pm) != len(station_ids) * 24 or pm.duplicated(["point", "start_utc"]).any()
            or set(pm.point) != station_ids or not pm.start_utc.isin(starts).all()):
        raise ValueError("Incomplete or mistimed station forecast grid")
    hourly = values(pm).add_prefix("wx_")
    hourly["issue_time_utc"] = issue
    hourly["station_id"] = pm.point
    hourly["interval_start_ist"] = pm.start_utc.dt.tz_convert(ZONE)
    return daily, hourly


def integrate(frame, weather, name):
    keys = ["issue_time_utc"]
    if name == HOURLY:
        keys += ["station_id", "interval_start_ist"]
    joined = frame.merge(weather, on=keys, how="left", validate="one_to_one", indicator=True)
    missing = joined.pop("_merge").eq("left_only")
    if name == DAILY:
        if missing.any() or not ((joined.window_start_ist == joined.issue_time_utc - 6 * HOUR)
                                  & (joined.window_end_ist == joined.issue_time_utc + 18 * HOUR)).all():
            raise ValueError("Missing or misaligned bulletin weather")
    else:
        no_coordinates = joined[["latitude", "longitude"]].isna().any(axis=1)
        if not missing.equals(no_coordinates):
            raise ValueError("Station weather membership disagrees with coordinate coverage")
    joined["weather_point_missing"] = missing
    return joined
