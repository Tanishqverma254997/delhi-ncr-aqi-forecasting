# Phase 2D progress | 5 December 2026 IST

**Calendar implementation complete for 2023–2025. The fire pilot is complete and remains retrospective.** Phase 2C.4 workers, files and checkpoints were left untouched. No models were trained. Full CAMS, satellite AOD, traffic, industrial emissions and dust-warning acquisition waits for a clear need from baseline evaluation. [Earlier feasibility findings](FEASIBILITY.md) · [Earlier sample evidence](samples/EVIDENCE.md)

## Calendar build and validation

Run from the repository root:

```powershell
python -B -m phase2d.calendar_features
python -B -m unittest phase2d.test_features -v
```

Outputs are reproducible under `phase2d/data/calendar/`. A manifest records the holiday-ledger and output SHA-256 hashes. Tables contain predictors and join keys only.

Six Phase 2D tests passed, including full date coverage, byte-for-byte rebuild, holiday vintage, both Diwali windows and the saved fire sample hashes. Seven existing benchmark and forecast-horizon tests passed in the repository's `venv`. The existing Phase 2 observations test module could not import because `pyarrow` was unavailable in the checked environments.

| File | Rows | Join |
|---|---:|---|
| `daily_aqi.csv` | 1,096 | Join `bulletin_date_ist` to the local date of the national bulletin, or join on the exact `window_end_ist`. Use `issue_time_utc` for the common issue key. |
| `hourly_pm25.csv` | 26,304 | Join `interval_start_ist` to the released observation `start_ist` after normalizing both as timezone-aware instants. Join many stations to one calendar row. Preserve missing pollution targets. |

The forecast is issued at 22:00 IST (16:30 UTC) the previous local day. For AQI the report window is [16:00 D, 16:00 D+1). Day-of-week, month and season describe the bulletin date. Hour-based exposures count both sides of midnight. The fixed issue and bulletin times need no variable hour-of-day predictor. For PM2.5, hour 0–23 describes the start of each D+1 local interval. Monday is 0. Winter is December–February, pre-monsoon March–May, monsoon June–September and post-monsoon October–November.

Saturday and Sunday are explicit hourly and bulletin-date flags. Rush-hour proxies are 08:00–11:00 and 17:00–21:00, half-open, on weekdays with no eligible holiday notice. The windows are engineering defaults based on local clock time. They do not measure traffic. Diwali is anchored to the verified Delhi dates 12 November 2023, 31 October 2024 and 20 October 2025. Signed days from the target year's Diwali are negative before the festival. The evening flag starts at 18:00. A Diwali-date bulletin includes 16 Diwali hours but zero evening hours. The next bulletin includes eight Diwali hours, six of them evening.

The [holiday ledger](delhi_holidays.csv) lists 61 distinct dates from Delhi government schedules and selected verified supplemental notices. The holiday flag means a listed holiday known by issue time. The ledger covers the annual general holidays and the supplemental notices cited in it. Bank-only closings, optional leave, paid leave limited to a subset of voters, additional local closures and adjacent NCR jurisdictions are outside its scope. If the source has only a publication date, the value becomes eligible at the next IST midnight. The 25 November 2025 holiday announcement therefore stays out of the preceding evening's forecast under this conservative rule. The first AQI window starts on 31 December 2022. Its holiday and Diwali exposure totals are null because that part of the window sits outside the ledger. All hourly target dates are in scope.

## Bounded FIRMS pilot

Queried one fixed UTC day, 1 November, from each selected India archive. The byte-range sampler capped each HTTP body at 256 KiB and each archive at 32 requests. It verified the same object version throughout, checked for chronological ordering in each extracted span and retained only complete CSV rows for the chosen day. The four samples transferred **1,187,140 bytes** in 100 HTTP requests, about **141 seconds** total. The pilot used free access and saved only the four selected days. [Raw sample manifest and hashes](samples/fire_pilot/manifest.json) · [NASA archive and licensing context](https://firms.modaps.eosdis.nasa.gov/download/)

| UTC sample | Archive | Requests | Body bytes | Seconds | Full object bytes | India rows |
|---|---|---:|---:|---:|---:|---:|
| 2023-11-01 | MODIS | 22 | 278,668 | 31.97 | 6,174,807 | 1,022 |
| 2024-11-01 | S-NPP VIIRS | 28 | 374,741 | 38.65 | 43,219,694 | 1,691 |
| 2025-11-01 | MODIS | 22 | 246,734 | 31.65 | 7,465,011 | 636 |
| 2025-11-01 | S-NPP VIIRS | 28 | 286,997 | 38.69 | 50,570,367 | 535 |

The regional demonstration uses three fixed boxes approximating the Punjab, Haryana/NCR and western Rajasthan corridors. These are geometric proxies and the national files omit detections outside India. Within the sampled UTC date, it keeps detections through 13:30 UTC (19:00 IST), illustrating a three-hour latency buffer. That slice covers part of the day and does not give a rolling 24-hour exposure. Counts are detected pixels. Summed FRP in MW is a sampled intensity statistic and depends on sensor sensitivity and how often the region was observed.

| Sample | Punjab count / FRP MW | Haryana/NCR count / FRP MW | Western Rajasthan count / FRP MW |
|---|---:|---:|---:|
| 2023 MODIS | 629 / 7,111.90 | 146 / 1,785.20 | 8 / 75.90 |
| 2024 VIIRS | 613 / 4,322.44 | 127 / 870.79 | 13 / 61.76 |
| 2025 MODIS | 373 / 4,457.40 | 93 / 1,039.40 | 11 / 129.30 |
| 2025 VIIRS | 149 / 845.34 | 52 / 294.50 | 22 / 86.77 |

For the wind-weighted example, each detection contributes in proportion to how well a synthetic northwesterly wind points from the pixel to Delhi. A crosswind or opposite wind contributes little or nothing. In the 2024 VIIRS Punjab box the weighted sum was 591.63 detections and 4,151.58 MW. This exercises the calculation. It does not establish that smoke reached Delhi. An experiment should use issue-eligible forecast winds, actual region boundaries, multiple lag windows and separate sensors. It should account for clouds, missing passes, repeated detections and persistent industrial heat sources before treating zero detections as absence of fire.

The sampled archive rows were version `61.03` (MODIS) and `2` (VIIRS). Their acquisition times are overpass times. NASA reports that its standard archive replaces near-real-time records months later. The contemporaneous releases and original publication times for these four days were unverified. A latency buffer cannot recover the original NRT values. Keep these files and calculations out of the baseline feature tables. [NASA archive policy](https://firms.modaps.eosdis.nasa.gov/content/active_fire/) · [NASA example of NRT version fields](https://firms.modaps.eosdis.nasa.gov/content/academy/data_api/firms_api_use.html)
