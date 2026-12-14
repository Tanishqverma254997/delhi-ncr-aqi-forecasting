# Phase 13A · Live input feasibility

**No live forecast was issued.** For the 15 December 2026 target the issue was 14 December at 22:00 IST (16:30 UTC). The 56 input transfers finished between 22:33:49 and 22:36:28 IST. The private batch rejected the late receipts. A separate offline compatibility test ran all eight fitted models on the measured inputs and discarded the results. This establishes input compatibility for one date. Timely collection, issuance and public delivery remain unproven.

[Audit with station IDs, missing lags, checksums, byte counts and measured UTC receipts](audit-2026-12-15.json) · [Frozen definitions](../phase3a/FEATURE_DICTIONARY.md) · [Weather definitions](../phase3b/FEATURE_DICTIONARY.md) · [Model release](../phase10/REPORT.md)

## What the requests established

### Delhi observations

The [CPCB reporting service](https://airquality.cpcb.gov.in/cpcb-common-report/api/excel/export) returned a public 15-minute workbook for every one of the 39 fitted station IDs. Each contained 688 quarter-hour slots covering 7 December 15:00 through 14 December 19:00 IST, end exclusive. The union spans 172 hours. Each delay needs 169 slots because the exact weekly lag precedes the 168-hour rolling window. This single request per site can initialize the history without a week of polling.

The workbooks print both interval bounds and the averaging period. They omit the timezone offset and unit suffixes. We applied the [Phase 2 verified IST convention](../phase2/REPORT.md) to the explicit local times. The latest intervals were already available before 19:00 UTC, ruling out interpreting their digits as UTC. [Delhi's portal](https://aqi.delhi.gov.in/about) also describes its reporting clock as IST. The [CPCB transmission protocol, sections 2–3](https://airquality.cpcb.gov.in/ccr_docs/Protocol_CAAQM.pdf) specifies quarter averages and the units. CO is mg/m³. PM2.5, PM10, NO₂, SO₂, NH₃ and ozone are µg/m³. These units are protocol evidence, without a per-file guarantee. No scale factors were fitted.

[CPCB parsing](cpcb.py) checks the requested station and agency, state, city, dates, distinct 15-minute intervals and pollutant labels. NH₃ and SO₂ came back in reverse request order. Phase 2 requires at least three good quarters per pollutant. A separate CPCB one-hour export for Anand Vihar from 13 December 00:00 to 14 December 19:00 agreed across 301 hourly comparisons (43 hours × 7 pollutants) within 0.0051 native units. This checks alignment and rounding at one site. Calibration and real-time revision rates remain unknown.

Of 6,708 possible station-hours, 6,464 had usable PM2.5. Coverage varied by pollutant, down to 5,137 hours for NH₃. Phase 3A retains nulls at missing exact lags, requires 18/24 or 126/168 hours for PM2.5 means, and uses medians from at least five stations per city pollutant.

| Measured coverage | 3 h delay | 6 h delay |
|---|---:|---:|
| Cutoff interval IST | 18–19 | 15–16 |
| PM2.5 at cutoff, of 39 | 37 | 36 |
| Exact PM2.5 lag 24 h | 39 | 39 |
| Exact PM2.5 lag 168 h | 35 | 35 |
| Valid PM2.5 rolling mean 24 h | 38 | 38 |
| Valid PM2.5 rolling mean 168 h | 39 | 39 |
| Complete hourly point inputs across 24 leads | 26 | 28 |
| Complete and independently matched | **25** | **27** |
| City cutoff contributors among matched sites | 29 | 29 |
| Missing daily predictors out of 48 | 0 | 0 |
| Stations eligible for issuance after receipt checks | **0** | **0** |

### Identity and OGD

The [CPCB station directory](https://app.cpcbccr.com/ccr_docs/caaqms_list_All_India.pdf) matched the [pinned directory](../phase3a/stations.json) by SHA-256, including 39 Delhi IDs, operator names and coordinates. The request supplies the workbook name, so the echoed heading alone cannot prove identity. The current [data.gov.in resource](https://data.gov.in/resource/real-time-air-quality-index-various-locations) returned 413 records for 59 Delhi stations, seven pollutants each, all marked 14 December 22:00. One authenticated request covered the inventory. Its min/max/average fields lack a verified concentration unit and interval. An hourly refresh does not establish an hourly mean. This adapter uses only metadata.

After trimming whitespace, 32 names including agency matched and 31 also matched latitude and longitude within 0.0001° per axis. The seven frozen IMD IDs 103–109 have inconsistent agency labels or locations in OGD. Pusa DPCC (1563) has a coordinate conflict. A further Delhi government station-list request timed out. Hold these eight for review. No nearest-site substitutions, new OGD-only stations or coordinate borrowing. The development vocabulary differs from the [38-site 2025 replay inventory](../phase10/REPLAY.md).

The experiment uses the 31 corroborated sites for city features and requires complete predictors for all 24 leads before including an hourly station. These are conservative MVP choices. The fitted models can tolerate some missing inputs. Changing the contributing network may shift accuracy, especially relative to the official city network. The two delays have separate models. No per-station mixing occurs.

### Official AQI and calendar

The historical bulletin URL returned HTML with HTTP 200. The current national files for [13 December](https://cpcb.gov.in/backend/storage/daily_aqi_bulletin/AQI_Bulletin_20261213.pdf) and [8 December](https://cpcb.gov.in/backend/storage/daily_aqi_bulletin/AQI_Bulletin_20261208.pdf) passed the [historical parser](../historical/bulletins.py). Both had one Delhi row on page 5. It checks the printed date, previous 24 hours ending at 16:00, category, range and revision markers. Phase 3A applies the additional 24-hour availability policy for target minus two and seven days. Raw PDFs and extracted values stay local.

Phase 2D ends in 2025. [Live calendar code](features.py) covers issues and targets both in December 2026 using the [GNCTD general holidays](https://egazette.gov.in/WriteReadData/2025/268239.pdf#page=3) and [13 December amendment](https://egazette.gov.in/WriteReadData/2026/278723.pdf#page=2). The latter makes 14 December a holiday known at the issue, contributing eight holiday hours and removing the evening commute flag. Diwali was 8 November. Check new orders and extend the ledger before the year boundary. Unknown dates fail closed.

### NOAA weather

[NOMADS GFS 0.25°](https://nomads.ncep.noaa.gov/gribfilter.php?ds=gfs_0p25) supplied all 13 three-hour knots from f003 through f039 of the 14 December 06 UTC cycle. The [f039 index](https://nomads.ncep.noaa.gov/pub/data/nccf/com/gfs/prod/gfs.20261214/06/atmos/gfs.t06z.pgrb2.0p25.f039.idx) reported last modification at 09:42:23 UTC. That metadata is evidence about NOAA's copy only. Local receipt times come from the completed transfers.

[Decoder](weather.py) checks 11 fields per lead on a 9 × 9 regional grid. These are temperature and RH at 2 m, U/V at 10 m, surface pressure, boundary-layer height, precipitation, and temperature and geopotential height at 850 and 925 hPa. ecCodes called HPBL unknown. [NCEP's parameter table](https://www.nco.ncep.noaa.gov/pmb/docs/grib2/grib2_doc/grib2_table4-2-0-3.shtml) identifies local parameter 0/3/196 in metres. Two precipitation series appear. Only the six-hour reset windows enter the calculation. Identical duplicate totals at the initial leads are accepted, conflicting duplicates fail. The sampled cycle was dry. Nonzero accumulation arithmetic has a separate unit test.

The adapter uses the original bilinear interpolation, Phase 2C window integration rules and Phase 3B derivations. All nine weather predictors were present for 936 station-hours, with all 18 daily weather features. Schema checks cover daily point and warning models (48 each), hourly point (39) and hourly warning (36), both delays. The offline model test used one daily row and 600 or 648 complete, matched station-hours per delay. No fitting, label access or warning-policy changes occurred.

## Running the experiment

Use CPython 3.13.3, system curl, and the repository root. The private batch and measured model test need the original checked artifacts in `data/serving/phase10/phase10a-v1`. The audit needs only their tracked manifest. The installed environment here is `.venv-13a`.

```powershell
uv venv .venv-13a --python 3.13.3
$python = ".venv-13a/Scripts/python.exe"
uv pip install --python $python -r phase13a/requirements.txt
& $python -m unittest phase13a.test_live.Controls -v
```

Example for the **next** trial on 15 December IST, targeting 16 December. Run collection on the issue date before 22:00 IST. One serial worker suffices. Start weather and bulletins around 20:30, inventory and stations around 21:35, allowing time for failures. These are proposed times for measurement. No scheduler was enabled.

```powershell
$target = "2026-12-16"
& $python -m phase13a.collect --target $target --source weather
& $python -m phase13a.collect --target $target --source bulletins
& $python -m phase13a.collect --target $target --source ogd
& $python -m phase13a.collect --target $target --source stations
& $python -m phase13a.batch --target $target
```

The final command reports coverage only. After 22:00 run `& $python -m phase13a.batch --target $target --batch 3` for a private point batch. Delay 6 selects the independent sensitivity scenario. The [batch](batch.py) checks all actual receipts, including the bulletins and final weather transfer, before using the original Phase 10 normalization, coverage and transactional SQLite checkpoints. The complete checked hourly histories feed Phase 3A. The Phase 10 pollution checkpoint records hours with measured PM2.5. The model and projected inputs bind the checkpoint to the daily and hourly features. No live API route or public write exists.

[Collection](collect.py) uses Phase 10 bounded retries for transport failures, HTTP 408 and 5xx. A 429 stops collection. Raw evidence and receipts stay in ignored `data/phase13a/<target>/`. Use a single writer per source and target. A rerun validates and reuses finished files including their original receipt times. Missing, malformed or revised inputs require investigation. Never edit a receipt or backdate a replacement. For a local measured audit, set `$env:PHASE13A_SNAPSHOT="2026-12-15"` and run `& $python -m unittest phase13a.test_live -v` where the original private collection is available. A fresh checkout can run the offline controls without those files.

## Access, cost and launch gates

* **CPCB** required no login for the tested downloads. No numeric automated export quota or uptime commitment was established. Two-second spacing is a local precaution. The [website policy](https://cpcb.gov.in/website-policy) permits downloading and printing and specifies approval for other uses. Confirm recurring machine access, derived public forecasts, attribution and redistribution scope with CPCB before deployment. Do not republish workbooks, bulletins or raw station feeds.
* **OGD** used the existing `CPCB_API_KEY` in the ignored environment. A hosted job would need that data.gov.in key as a secret for the independent inventory gate. It is optional for a directory-only audit. No additional owner credential was needed. No verified account-specific quota was found. Use one request per issue, reject truncated results and respect throttling. The [GODL](https://data.gov.in/Godl) requires provider, source and licence attribution for covered data. Its scope does not establish permission for the separate CPCB exports.
* **NOAA** needed no key. The [GRIB filter guidance](https://nomads.ncep.noaa.gov/info.php?page=gribfilter) calls for ten seconds between fetches, including retries. [NWS terms](https://www.weather.gov/disclaimer/) generally permit reuse with restrictions on ownership, endorsement and presenting modifications as official. Credit NOAA and identify outputs as independent experimental forecasts.
* **Storage** measured 1,397,699 bytes of workbooks, 642,588 of bulletins, 68,084 of GRIB, 40,901 of directory, 110,302 of OGD records and 44,437 of receipts. Total 2,304,011 bytes per issue, about 69 MB for 30 days or 0.84 GB/year if unchanged. This excludes SQLite, logs, troubleshooting controls and filesystem overhead. The frozen bundle is 1.66 MB. The local Python environment including test tools used about 527 MB.
* **Next proof** requires fresh, pre-cutoff receipts, a successful 22:00 private run and restart verification. Measure repeated availability, resolve disputed sites, review permissions and maintain the calendar. Then a scheduled CPU batch can atomically replace a small public JSON snapshot on static hosting. Show the issue, target, units, coverage and expiry. Suppress stale or failed dates and keep the experimental warnings out of public guidance. No always-on model server is needed for that design.
