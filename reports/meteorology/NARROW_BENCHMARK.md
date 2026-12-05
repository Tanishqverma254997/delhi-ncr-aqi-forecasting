# Phase 2C.4 narrow extraction benchmark

The 15 October 2024 06 UTC run passed the cached-reference comparison. All four controls used the pilot regional box, a quarter-degree grid and native three-hour leads +3 through +39. The same run brackets both target windows. The following results describe one issue date.

| Group | Request | Levels and fields | Submit to first observed complete | Download |
|---|---:|---|---:|---:|
| Surface | 1018472 | Pressure, boundary-layer height, accumulated precipitation | 112.69 s | 2.51 s |
| Near-surface | 1018473 | 2 m temperature, relative humidity, dew point and specific humidity | 154.34 s | 2.69 s |
| Wind | 1018474 | 10 m eastward and northward wind | 157.93 s | 2.51 s |
| Pressure levels | 1018475 | Temperature and geopotential height at 925 and 850 hPa | 161.21 s | 2.54 s |

First submission to last downloaded byte took 171.34 seconds. Downloads occupied 10.25 seconds in total. Requests overlapped. Polls saw each request queued and subsequently complete. The API returned day-level ready dates and the polls missed the transition into processing, so the exact split between waiting and computation is unknown.

The four tarballs total 665,600 bytes, down 93.85% from 10,823,680 bytes for the all-level extraction. All 105,625 values across the requested layers, 13 leads and 625 grid points matched the all-level reference exactly on common valid cells. The validity masks, units, grid coordinates, initialization, valid times and precipitation bounds also matched. All six pairs of overlapping three- and six-hour rain totals had nonnegative differences throughout the benchmark grid. This matters because adding those overlapping totals directly would count some rain twice.

Lossless NPZ compression of the values and masks took 323,973 bytes and passed a round-trip comparison. Multiplication by 1,770 gives 1.178 GB transfer and 0.573 GB packed arrays, or 1.752 GB if both forms are kept. These are single-date projections in decimal GB. Station and city outputs, manifests, temporary files, batch packaging and differences in weather complexity can change actual storage. The measured single-date download is 81.0% smaller than the original 3,506,472-byte individual-subset reference.

Run `python -B reports/meteorology/validate_narrow.py` from the repository root with the benchmark archives present. [Validation code](validate_narrow.py) · [Census decisions](CENSUS_DATES.csv) · [Acquisition checkpoint](PROGRESS.md)
