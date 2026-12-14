# Phase 3A completion report | 5 December 2026 IST

Published two 2023–2025 Parquet datasets under `data/experimental/phase3a_v1/` and a six-hour station-delay replay under `data/experimental/phase3a_v1_delay6h/`. Both replays issue at **22:00 IST**. The released tables contain pollution and Phase 2D calendar inputs. Phase 3A used separate paths from the Phase 2C.4 acquisition. Model training and tuning remain for the evaluation phase. [Feature dictionary](FEATURE_DICTIONARY.md)

## Results

| IST target year | Daily AQI rows | National labels | Accepted station-years | Hourly PM2.5 rows | PM2.5 labels |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2023 | 365 | 365 | 39 | 341,640 | 304,293 |
| 2024 | 366 | 366 | 34 | 298,656 | 281,788 |
| 2025 | 365 | 364 | 38 | 332,880 | 302,864 |
| **Total** | **1,096** | **1,095 (99.91%)** | **111** | **973,176** | **888,945 (91.34%)** |

The daily target is the CPCB national Delhi bulletin AQI for the 16:00–16:00 IST window. The 1 January 2025 row retains its national null. The hourly target is the exact released PM2.5 mean for each of the next day's 24 hours at an accepted station. All **84,231** missing station-hour targets are retained. The nine quarantined station-years in 2023–2025 contribute zero rows. The cohort contains 40 stations, with CPCB snapshot coordinates for 39. IIT Delhi's 8,760 scheduled rows carry null coordinates.

| Feature or diagnostic | AQI missing, 3 h | Hourly missing, 3 h | Hourly missing, 6 h |
| --- | ---: | ---: | ---: |
| Latest eligible PM2.5 slot | 1 (0.09%) | 80,208 (8.24%) | 87,816 (9.02%) |
| PM2.5 24-hour mean, min, max and standard deviation | 1 each (0.09%) | 90,240 each (9.27%) | 88,152 each (9.06%) |
| PM2.5 exact 24-hour lag | 2 (0.18%) | 81,192 (8.34%) | 88,776 (9.12%) |
| PM2.5 exact seven-day lag | 8 (0.73%) | 87,120 (8.95%) | 94,728 (9.73%) |
| PM2.5 six-hour trend | 2 (0.18%) | 123,072 (12.65%) | 120,840 (12.42%) |
| Paired PM2.5/PM10 ratio | 1 (0.09%) | 92,184 (9.47%) | 99,000 (10.17%) |
| PM2.5 measurement age | 1 (0.09%) | 25,680 (2.64%) | 25,704 (2.64%) |
| SO₂ 24-hour mean | 4 (0.36%) | 267,720 (27.51%) | 266,136 (27.35%) |
| NH₃ 24-hour mean | 2 (0.18%) | 267,216 (27.46%) | 266,160 (27.35%) |

Hourly percentages count output rows, so a missing issue-time feature is counted for all 24 leads. The default PM2.5 age is 3 hours at the median and 4 hours at the 95th percentile among eligible hourly rows with a known age under the replay. The corresponding six-hour values are 6 and 7 hours. Moving the window changes which outages it intersects, so some rolling features have fewer nulls under the longer delay. Both scenarios have identical targets. The manifests give per-column null counts, row and label counts by year and station-year, and output and input hashes. [Default manifest](../data/experimental/phase3a_v1/manifest.json) · [Six-hour manifest](../data/experimental/phase3a_v1_delay6h/manifest.json)

## Timing and engineering decisions

- **An observation has an interval and an availability time.** A monitor's 18:00–19:00 mean takes until at least 19:00 to exist. The replay adds three hours after the interval ends, so that reading becomes eligible at 22:00. The 19:00–20:00 mean misses that issue. The exact comparison is assumed availability ≤ issue. At six hours of delay, the most recent eligible hour ends at 16:00. The policy is a conservative buffer against late reporting. Original receipts and archive revisions are unknown, so neither scenario establishes what an operator actually saw at 22:00. Availability fields in the sources stay null, and the loader rejects a changed release with measured receipts until a policy for that vintage is defined.
- **A forecast snapshot is taken once.** At 22:00, the same pollution evidence supports midnight and 23:00 forecasts. Calendar predictors and lead time can vary across the 24 targets because they are scheduled facts. For daily AQI, the default station history can include the first three completed hours inside the bulletin window, from 16:00 through 19:00. The six-hour replay uses station evidence ending by the window's start. The archived national bulletin uses a separate 24-hour delay from its scheduled 16:00 reference time. Today's bulletin misses the 22:00 gate under that assumption, so the freshest candidate is yesterday's bulletin, two calendar dates before the target.
- **A lag measures clock time across an accepted run.** A 24-hour lag asks for the exact clock slot one day earlier. It stays null if that slot is missing. Each station's calculations reset after an unverified year. Adjacent accepted years can share history. The city series uses available verified stations at each hour. The first 2023 issue has zero eligible station history because December 2022 is quarantined, while independently verified CPCB bulletin history can contribute AQI lags. Coverage counts let a future model see how many readings support an average.
- **The network median is a predictor of a separate official label.** Each hourly median requires five reporting stations, a fixed floor chosen to limit the effect of a single instrument. The daily paired-particle ratio combines stations only after calculating ratios from matched PM2.5 and PM10. We use the Phase 2B quality decisions and retain released readings flagged for review, since a large spike may be genuine. The changing station mix and unknown coordinate effective dates limit spatial interpretation. The sparse SO₂ and NH₃ columns retain potentially relevant pollution context for later ablation.
- **Missing labels and learned preprocessing are handled at different steps.** The release preserves missing outcomes for honest coverage accounting. Feature preparation uses fixed rules with no estimated imputation values, scalers or encoders. In Phase 3B, split chronologically by issue and fit any learned preprocessing only within the training fold. Keep whole 24-lead groups together and admit training outcomes only after the relevant target windows have ended and the assumed label delay has elapsed.

An interview example is to walk through a station outage on an issue date. Both the cutoff PM2.5 and its exact lag can be null, while the last 24 hours can still yield a mean if 18 observations survived. The age shows when PM2.5 was last measured and the count shows how much of the window was observed. A missing target the following day still occupies its scheduled lead, giving an honest denominator when reporting coverage.

## Prerequisite and verification record

- Read the project README, changelog, Phase 1 timing design, Phase 2B final report and Phase 2D progress before editing. The working tree already contained ongoing Phase 2C.4 and Phase 2D changes. The Phase 3A builder reads historical and calendar artifacts and writes under its own directory names. The CPCB coordinate snapshot was copied unchanged into the Phase 3A source directory. [Forecast design](../reports/meteorology/CENSUS_FINAL.md#two-products-one-issuance) · [Phase 2B](../historical/PHASE_2B_FINAL.md) · [Phase 2D](../phase2d/PROGRESS.md)
- Both existing virtual environments lacked PyArrow. The local Python 3.13.3 installation already held the pinned PyArrow 25.0.1, pandas 2.3.0 and NumPy 2.3.0. A separate Phase 3A environment reused that stack and installed the historical PDF test dependency. The pre-build checks passed 6 observation, 10 historical and PDF, 6 calendar and 7 existing forecast-horizon and benchmark tests.
- The local historical release manifests matched the repository manifests byte for byte. All **510** observation artifacts and the national bulletin Parquet matched their release hashes before and after. The Phase 2D manifest and both calendar CSVs reproduced byte for byte in temporary staging. Phase 3A validates the **111** consumed hourly partition hashes, station-year acceptance, clocks, pollutant completeness and Phase 2D CSV and holiday-ledger hashes on each build.
- All **12 Phase 3A tests** passed. They check cutoff equality, future and late-reading perturbation, blackout boundaries, exact lag and rolling values, holiday and leap-day alignment through the Phase 2D inputs, frozen leads, immutable publication, and every target against its source. Both latency scenarios reproduced their manifests and both Parquet hashes on a second run.

## Resource consumption

On the local Windows Python 3.13.3 build, input artifacts listed in the release manifest occupied about 54.23 MiB. Publication reads selected Parquet columns, rolls over exact hourly grids, samples issue snapshots, and writes compressed Parquet in temporary staging before publishing by rename. Resource measurements are for each first build and exclude the earlier Phase 2 release reconstruction.

| Scenario | Wall time | CPU time | Peak process memory | Daily Parquet | Hourly Parquet | Manifest |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 3 h default | 15.707 s | 15.281 s | 1,273 MiB | 153,054 bytes | 5,753,624 bytes | 35,718 bytes |
| 6 h replay | 14.864 s | 14.375 s | 1,269 MiB | 153,255 bytes | 5,763,612 bytes | 35,723 bytes |

## Reproduce locally

Run from the repository root in PowerShell with Python 3.13.3. The required local inputs are the hash-matched `data/experimental/observations_v2/` and `data/experimental/bulletin_aqi_v1/` releases, and `phase2d/data/calendar/`. If the calendar tables are absent, run `python -B -m phase2d.calendar_features` first. The project data directories stay Git-ignored.

```powershell
python -m venv data/experimental/phase3a_env
$phase3Py = ".\data\experimental\phase3a_env\Scripts\python.exe"
& $phase3Py -m pip install -r phase3a/requirements.txt
& $phase3Py -B -m unittest phase3a.test_phase3a -v
```

The default test command runs the synthetic feature checks. For an authorized full-release operation, the following commands explicitly enable 2025 label access. Running either build again reports `reproduced` if the existing manifest and Parquets match. [Holdout access audit](../phase5/HOLDOUT_AUDIT.md)

```powershell
& $phase3Py -B -m phase3a.build --allow-holdout-labels
& $phase3Py -B -m phase3a.build --delay-hours 6 --allow-holdout-labels
& $phase3Py -B -m phase3a.test_phase3a --allow-holdout-labels PublishedTests -v
```

To repeat the prerequisite checks, install the additional packages in the Phase 3A environment and use the existing prototype environment for its benchmark tests.

```powershell
& $phase3Py -m pip install requests==2.32.5 scipy==1.18.0 pypdfium2==5.13.0
& $phase3Py -B -m unittest discover -s tests -p test_phase2_observations.py -v
& $phase3Py -B -m unittest discover -s historical -p "test_*.py" -v
& $phase3Py -B -m unittest phase2d.test_features -v
.\venv\Scripts\python.exe -B -m unittest discover -s tests -p test_forecast_horizon.py -v
.\venv\Scripts\python.exe -B -m unittest discover -s tests -p test_benchmark.py -v
```

The two `manifest.json` files carry model input column lists and the respective target names. Keep the window and availability timestamps for auditing and use the explicit feature list when constructing a model matrix.
