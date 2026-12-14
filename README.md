# Delhi-NCR Air Quality Forecasting

This project uses a **22:00 Indian Standard Time (IST)** cutoff to predict Delhi's next **16:00 Air Quality Index (AQI) bulletin** and **24 hourly PM₂.₅ concentrations per station**. A citywide number can hide a short local spike. The hourly forecasts help residents and planners see when and where fine-particle pollution may peak.

| Engineering result | Verified evidence |
|---|---|
| [Data quality](#data-engineering) | Correcting a time-zone error raised agreement with CPCB from 8 to **2,533 of 2,535** paired hours. |
| [2025 historical replay](#2025-results) | Across 38 stations, hourly mean absolute error was **31.71 µg/m³**. Citywide error averaged **20.83 AQI points**. Both assume a three-hour reporting delay. |
| [Model delivery](phase10/REPLAY.md) | Eight saved models reproduced **192 published metric rows** within 10⁻⁸. The verification also checked **88 API batches**. |

**Phase 13 · 15 December 2026.** The first private batch withheld its forecast because inputs arrived late. Public live delivery and Azure deployment remain pending. Daily warnings achieved only 41.67% precision in the primary replay. **These experimental predictions do not constitute official public-health guidance.** [Trial evidence](#phase-13-private-trial)

[Quick start](#quick-start) · [Architecture](#architecture) · [Data engineering](#data-engineering) · [Model selection](#model-selection) · [Serving and tests](#serving-and-tests) · [Azure roadmap](#proposed-azure-deployment)

![Historical replay for Anand Vihar on 1 January 2025 showing Delhi AQI, hourly PM₂.₅, four flagged hours and a station map](phase10/screenshots/phase10-replay-3h.png)

*Anand Vihar, 1 January 2025.* The city estimate was 328.9 AQI. The station's point forecast peaked at 223.6 µg/m³. A separate warning model flagged four hours, marked with red diamonds. With six hours of reporting delay it flagged two. [Compare the six-hour replay](phase10/screenshots/phase10-replay-6h.png)

## Quick start

Use Git and Docker with Compose v2 or later and Linux containers. The verified platform is Linux x86-64. The first build downloads the pinned image and dependencies. The **synthetic demo** runs from a fresh clone without API keys, private datasets or model files.

```sh
git clone --branch experiment/live-forecasting https://github.com/Tanishqverma254997/delhi-ncr-aqi-forecasting.git
cd delhi-ncr-aqi-forecasting
docker compose up --build --wait --wait-timeout 120
```

Open the [dashboard](http://127.0.0.1:8501), change the PM₂.₅ slider and select a station. Explore the [FastAPI request schemas](http://127.0.0.1:8000/docs) or check [readiness](http://127.0.0.1:8000/health/ready). **Model comparison** displays historical evaluation records independently of the demo inputs.

| Mode | Inputs and behavior |
|---|---|
| [Synthetic demo](phase10/screenshots/phase10-synthetic.png) | A [handwritten fixture](phase6a/synthetic_fixture.json) exercises the API and UI. Its outputs have no measured accuracy. |
| [Historical replay](#historical-replay) | Frozen models and archived inputs reconstruct 2025 forecasts for 38 Delhi stations. Requires additional files. |
| [Private trial](#phase-13-private-trial) | A local, single-issue batch uses measured receipts. It produces point estimates only. The [dashboard's Live mode](phase10/screenshots/phase10-live-unavailable.png) clears predictions and live API requests return HTTP 503. |

With Python 3.13, run the optional HTTP smoke test from the repository root, then stop the stack.

```sh
python -B phase6c/smoke.py
docker compose down
```

If the default ports are unavailable, set `AQI_API_PORT` and `AQI_DASHBOARD_PORT` before startup. For example, with 18000 and 18501, use those ports in the links and pass `--api http://127.0.0.1:18000 --dashboard http://127.0.0.1:18501` to the smoke test.

## Architecture

### Historical training and replay

```mermaid
flowchart TD
    A["CPCB station archives"] --> B["Verify clocks and aggregate quarter-hours"]
    C["CPCB national bulletin PDFs"] --> D["Check Delhi row, date and window"]
    B --> E["Parquet releases with nullable targets"]
    D --> E
    F["NOAA GFS archive · 06 UTC"] --> G["Validate grids and integrate forecast hours"]
    E --> H["Build issue-time features"]
    G --> H
    I["Calendar and station metadata"] --> H
    H --> J["2023–24 development · four time-ordered folds"]
    J --> K["Freeze choices and fit eight models"]
    K --> L["Verify release and preprocessing"]
    H --> M["2025 replay inputs only"]
    L --> N["FastAPI historical replay"]
    M --> N
    N --> O["Streamlit and Plotly"]
    L --> P["Offline evaluation"]
    M --> P
    E -->|2025 outcomes| P
    P --> Q["Published metrics"]
    Q --> O
```

The two forecast windows share an issue time. The Central Pollution Control Board (CPCB) bulletin covers **16:00 today to 16:00 tomorrow**, so six hours have elapsed by issue time. The station product covers **midnight to midnight tomorrow**. Its 24 intervals start 2–25 hours after issue. Each uses the same pollution snapshot and its own forecast weather. [Forecast clocks](phase3b/FEATURE_DICTIONARY.md)

### Phase 13 private trial

```mermaid
flowchart TD
    A["CPCB workbooks and bulletin PDFs"] --> D["Validate files, identities and receipt times"]
    B["CPCB directory and data.gov.in inventory"] --> D
    C["NOAA NOMADS · 13 GFS leads"] --> D
    D --> E{"All required checks passed before 22:00 IST?"}
    E -->|No| F["Withhold issue"]
    E -->|Yes| G["verified.json · receipt digest and station IDs"]
    G --> H["22:00 IST · stage inputs in SQLite"]
    I["Verified 3 h point models"] --> J["Run inference and commit results"]
    H --> J
    J --> K{"Complete, valid and before midnight?"}
    K -->|No| F
    K -->|Yes| L["Atomic local write · forecast.v1.json"]
```

**Measured feasibility.** For the 15 December target, all 56 transfers finished after the 14 December cutoff. Of 39 fitted station IDs, 31 matched on name, operator and coordinates. At three hours, 25 had complete inputs for all leads and matched independently. **Zero qualified after timing checks.** All eight models ran in an offline compatibility check and the outputs were discarded. [Audit](phase13a/audit-2026-12-15.json) · [Source checks](phase13a/README.md)

**Next issue.** A one-time local run was scheduled for 15 December to forecast 16 December. Both bulletin lags, the directory and the inventory passed early checks. Timely issuance and prospective accuracy remain unverified. The repository installs no recurring timer. [Trial record and operator instructions](phase13a/TRIAL.md)

<details>
<summary>How the runner handles retries, restarts and expiry</summary>

1. **Collect from 21:15 IST.** Reuse verified receipts and request remaining inputs serially. Transport failures, HTTP 408 and 5xx get bounded retries with backoff. HTTP 429 stops collection. The runner allows one delayed retry of an exhausted source if time permits.
2. **Verify before 22:00.** Require timely transfers, complete daily predictors and at least one matched station with 24 complete leads. Bind the checkpoint to the issue, release, stations and receipt hashes. A missed checkpoint prevents issuance.
3. **Recover safely.** A per-target SQLite write lock excludes concurrent runners. Separate transactions commit staged inputs and completed forecasts. A retry checks the inputs again, preserves original receipts and reuses completed work. A conflicting snapshot is rejected.
4. **Expire at target midnight.** The runner checks the release, issue window, finite values, AQI bounds and ordered station hours before atomically renaming a temporary file. The local `delhi-forecast/1` JSON records issue, target, expiry, model digest, AQI and station arrays. A future client must recheck freshness on display.

[Collector](phase13a/collect.py) · [Issue runner](phase13a/trial.py) · [Batch fingerprint](phase13a/batch.py) · [SQLite transactions](phase10/operations.py)

</details>

## Data engineering

The [historical downloader](historical/obtain_history.py) retrieves annual station files from the Vonter archive and national bulletin PDFs from CPCB. The private trial instead requests recent CPCB station exports and NOAA weather forecasts, recording each completed transfer's timestamp and SHA-256 digest.

| Data layer | Verified scope | Processing and quality controls |
|---|---|---|
| [Historical observations](historical/PHASE_2B_FINAL.md) | 2016–2025 archive audit · 170 accepted station-years, 192 quarantined | Check annual Parquet hashes and station clocks against CPCB exports. Aggregate 5,869,985 accepted quarter-hour records into 1,246,107 usable PM₂.₅ station-hours. Coverage has multi-year gaps. |
| [Official labels](historical/manifests/bulletin_aqi_v1.json) | 3,637 verified national Delhi AQI values over 3,653 dates | Validate PDF dates, reporting windows, categories and revisions. Preserve 16 missing labels and keep regional bulletins separate. |
| [Model tables](phase3a/PROGRESS.md) | 2023–2025 · 1,096 daily and 973,176 hourly rows per delay | Daily key `bulletin_date_ist` → `target_national_aqi`. Hourly key `station_id` + `interval_start_ist` → `target_pm25`. Keep UTC issue times and nullable outcomes. |
| [Forecast weather](phase3b/REPORT.md) | 731 development dates and 365 replay dates | Sample NOAA's 06 UTC GFS 0.25° grid at station and city coordinates. Convert three-hour knots to hourly values, accounting for rainfall resets. Join nine hourly variables or 18 daily summaries. |
| [Operational inputs](phase13a/README.md) | First audit · 39 XLSX workbooks, 6,464 usable PM₂.₅ hours out of 6,708, 13 GRIB2 leads | Check workbook intervals and pollutant headers. Use OGD JSON for station identity only. Decode GFS fields with ecCodes and check grid, run, lead and units. |

**Clock correction.** Verified quarter-hour timestamps carried a UTC tag but represented IST interval starts. A 5½-hour shift mixed readings from adjacent Delhi hours. The pipeline rebuilt hourly means from the original quarters and checked them against CPCB within 0.11 µg/m³. [Clock audit](phase2/REPORT.md)

**Missing and damaged data.** Each pollutant needs three valid quarters per hour. Exact missing lags stay null. PM₂.₅ averages require 18 of 24 or 126 of 168 hours, and city medians require five stations per pollutant. During weather recovery, three damaged leads were replaced from an alternate archive using the same cycle and lead. The failed bytes, hashes and replacement receipts were retained. [Feature dictionary](phase3a/FEATURE_DICTIONARY.md) · [Recovery log](reports/meteorology/PROGRESS.md)

## Model selection

Historical sensor receipt times are unknown. The primary replay allows intervals ending by **19:00 IST** and the six-hour sensitivity uses **16:00**. Bulletin lags assume 24 hours of delay. The inputs include exact daily and weekly lags, rolling statistics, pollution trends, calendar effects and forecast weather.

Four expanding quarterly folds predicted 2024 from earlier data. Each split excluded overlapping issue groups and labels still awaiting release before filtering missing outcomes. Ridge medians, scaling and category encodings were fitted on training rows. The final fits used **730 daily labels** or **585,307 hourly labels** per model and delay. The 2025 outcomes stayed outside selection and fitting. [Baselines and splits](phase4/REPORT.md) · [Leakage guards](phase3a/access.py) · [Frozen protocol](phase8/PROTOCOL.md)

| Role | Frozen model | Why it was selected on development data |
|---|---|---|
| Daily AQI estimate | Full-weather XGBoost, Optuna trial 11 | Reduced three-hour mean absolute error (MAE) from 25.24 to 24.49 points and improved three of four quarters. |
| Hourly PM₂.₅ estimate | Fixed full-weather XGBoost | The best tuned candidate improved MAE by 0.79%, below the predefined 1% minimum. |
| Daily warning | Weather Ridge regression | Detected 13 of 17 severe days at three hours, with five false alarms. |
| Hourly warning | Weighted XGBoost without atmospheric mixing features | Severe rows received double weight. Removing mixing features kept the false-positive rate within 5% at both delays. |

Optuna ran 12 trials per product with SQLite checkpoints. Warning candidates needed at least 50% precision and at most 5% false positives among non-severe outcomes at both delays. The ranking used the lower of the two F1 scores, which balance precision and recall. [Search design](phase7/REPORT.md) · [Selection audit](phase8/REPORT.md)

## 2025 results

Each delay produced forecasts for **365 days and 332,880 station-hours**. Scoring used the same **364 days and 302,864 station-hours** with observed outcomes. MAE is the average absolute miss. Root mean squared error (RMSE) gives larger misses more weight. The baseline always predicts the median eligible training outcome.

| Product | Delay | Median baseline MAE | Point model MAE | Point model RMSE |
|---|---:|---:|---:|---:|
| Delhi AQI, points | 3 h | 88.05 | **20.83** | 28.11 |
| Delhi AQI, points | 6 h | 88.05 | 21.32 | 28.21 |
| Station PM₂.₅, µg/m³ | 3 h | 61.83 | **31.71** | 51.69 |
| Station PM₂.₅, µg/m³ | 6 h | 61.83 | 32.25 | 52.14 |

The warning regressors flag estimates **above 400 AQI** or **above 250 µg/m³**. Precision measures how often a flag was correct. Recall measures how many observed severe outcomes were flagged.

| Warning | Delay | Precision | Recall | False alarms | Misses |
|---|---:|---:|---:|---:|---:|
| Delhi AQI | 3 h | 41.67% | 62.50% | 7 | 3 |
| Delhi AQI | 6 h | 27.27% | 37.50% | 8 | 5 |
| Station PM₂.₅ | 3 h | 55.77% | 59.82% | 10,622 | 8,996 |
| Station PM₂.₅ | 6 h | 54.82% | 59.86% | 11,047 | 8,986 |

Only **eight severe days across four episodes** were observed. Daily precision missed the 50% requirement at both delays. Nearby stations and consecutive hours can describe the same episode. An earlier prototype also evaluated overlapping 2025 dates, which limits claims of fully independent hourly validation. [Frozen scores by season and station](phase8/historical_results/metrics.csv) · [Holdout audit](phase5/HOLDOUT_AUDIT.md)

### What influenced the forecasts?

SHAP attributes each prediction to a starting value and contributions from the inputs. In the 2024 quarterly predictions, pollution history accounted for **64.11%** of the daily point model's mean absolute contributions at three hours. These plots describe model behavior and cannot establish the causes of pollution. [Explanation methods and checks](phase9/REPORT.md)

| Daily point model · feature contributions across 2024 | Daily warning model · one severe case |
|---|---|
| [![SHAP beeswarm for daily AQI point estimates](phase10/screenshots/phase10-shap.png)](phase10/screenshots/phase10-shap.png) | [![SHAP waterfall for a daily Ridge warning](phase10/screenshots/phase10-waterfall.png)](phase10/screenshots/phase10-waterfall.png) |

## Serving and tests

| Engineering purpose | Implemented stack and design |
|---|---|
| Data processing | Python 3.13.3, pandas, NumPy and PyArrow for typed Parquet releases. ecCodes decodes GRIB2. SQLite stores resumable study and issue state. |
| Modeling | scikit-learn, XGBoost and Optuna for fitting and selection. TreeSHAP and linear contributions explain the frozen model choices. |
| Backend | [FastAPI and Pydantic](phase6a/api.py) validate requests. `POST /forecasts/daily-aqi` and `POST /forecasts/hourly-pm25` return values, timing, provenance and warnings in replay. `GET /models/provenance` exposes release metadata. |
| Dashboard | [Streamlit and Plotly](phase6b/app.py) call FastAPI over HTTP and show station coverage, missing inputs and warnings. Verified SHAP figures and published comparisons load separately. |
| Packaging and CI | [Docker Compose](compose.yaml) waits for API readiness. [GitHub Actions](.github/workflows/development.yml) runs dataset-free tests, builds both images and checks isolation, HTTP responses, the UI and restart behavior. |

**Release integrity.** Six native XGBoost UBJSON files and two Ridge JSON files preserve fitted models and preprocessing. The loader verifies the independently pinned manifest SHA-256, payload hashes, feature order and category types. Reloading preserved all **2,344,148 training threshold decisions**. A separate check rejected 14 damaged or incompatible copies. [Release manifest](phase10/releases/phase10a-v1.json) · [Serialization tests](phase10/REPORT.md)

**Runtime isolation.** Both containers run as non-root users with read-only roots, dropped capabilities and loopback ports. The [build allowlist](.dockerignore) excludes private inputs. Public access would require authentication and TLS. The recorded replay verification passed 136 backend and development tests plus 14 dashboard tests. [Deployment assessment](docs/DEPLOYMENT.md)

### Historical replay

Stop the demo first. Restore the verified model bundle, matching observation release, 2025 weather archive and, for the command below, Phase 9 explanations at the paths in [deploy/replay.env](deploy/replay.env). Git includes the model manifest and digest. The large inputs and fitted payloads are supplied separately.

```sh
docker compose --env-file deploy/replay.env -f compose.yaml -f compose.final.yaml -f compose.explanations.yaml up --build --wait --wait-timeout 120
python -B phase6c/smoke.py --final-delay 3
docker compose --env-file deploy/replay.env -f compose.yaml -f compose.final.yaml -f compose.explanations.yaml down
```

`AQI_RELEASE` and `AQI_RELEASE_SHA256` identify the bundle. `AQI_OBSERVATIONS` must match `AQI_DELAY_HOURS`. `AQI_WEATHER` points to the weather-only release. The final profile reads archive predictors and timing fields without outcomes and rejects caller-supplied features. [Six-hour settings and optional explanations](docs/CONTAINERS.md#verified-2025-replay) · [Native Python setup](phase10/REPLAY.md#run-locally)

### Offline verification

From a fresh clone, use PowerShell and uv with CPython 3.13.3. These 15 Phase 13 tests use fixtures and temporary storage. They require no credentials or provider requests.

```powershell
uv venv .venv-13a --python 3.13.3
uv pip install --python .venv-13a/Scripts/python.exe -r phase13a/requirements.txt
& .\.venv-13a\Scripts\python.exe -B -m unittest phase13a.test_live.Controls phase13a.test_trial -v
```

Run `python -B -m phase9.integrity` to verify the frozen configuration, 16 source files and historical metrics. The separate tuning-evidence report can show missing or mismatched files on a clean checkout. Strict verification requires the matching `phase7/results_multi_tier/` evidence. Refitting also needs the pinned development releases. [Reproduction requirements](phase10/REPORT.md)

The private runner additionally requires system curl, the checked model release and a data.gov.in key in `CPCB_API_KEY` for fresh inventory requests. Keep it in the environment or ignored local `.env`. Use the [operator runbook](phase13a/TRIAL.md) for an authorized issue. Running a second collector during an active trial can invalidate its evidence.

## Proposed Azure deployment

**Design only.** The verified deployment is local. The proposed Azure path would run a scheduled batch and serve only validated, approved snapshots.

```mermaid
flowchart TD
    A["Azure Container Registry"] --> B["Scheduled Azure Container Apps Job"]
    C["Azure Key Vault"] -->|Managed identity| B
    D["Private Blob Storage · models and receipts"] <--> B
    E["CPCB, OGD and NOAA"] --> B
    B --> F["Azure Monitor · failures and missed issues"]
    B --> G{"Valid issue and publication permitted?"}
    G -->|Yes| H["Blob Storage · target-specific JSON"]
    H --> I["Azure Static Web Apps · expiry-aware viewer"]
    G -->|No| J["Withhold snapshot"]
```

### Remaining milestones

1. **Validate prospectively.** Record on-time issues, missed deadlines, restart outcomes and station coverage. Compare saved forecasts with later observations before reporting operational accuracy.
2. **Resolve coverage and permissions.** Eight of 39 fitted station identities need review. One of 38 replay stations lacks verified coordinates and weather. Results cover monitored Delhi sites, with wider NCR performance untested. CPCB approval for recurring exports and derived publication remains unresolved. Confirm retention and attribution terms and reconcile the 2027 calendar with Delhi orders. [Open questions](phase13a/TRIAL.md#calendar-and-permissions)
3. **Pilot privately on Azure.** Package the batch, persist checkpoints across job restarts and test concurrent-run protection. Before public delivery, require the expected schema, tomorrow's IST target and `issue ≤ now < expires`. Hide missing or expired results.

## Repository guide

| Path | Contents |
|---|---|
| [phase2](phase2/) · [historical](historical/) · [meteorology](reports/meteorology/) · [phase2d](phase2d/) | Source verification, releases, weather recovery and calendar evidence |
| [phase3a](phase3a/) · [phase3b](phase3b/) · [phase4](phase4/) · [phase5](phase5/) · [phase5b](phase5b/) | Feature construction, baselines and warning experiments |
| [phase7](phase7/) · [phase8](phase8/) · [phase9](phase9/) | Optimization, frozen evaluation and explanations |
| [phase6a](phase6a/) · [phase6b](phase6b/) · [phase6c](phase6c/) · [deploy](deploy/) | API, dashboard, smoke tests, Dockerfiles and dependency locks |
| [phase10](phase10/) · [phase13a](phase13a/) | Model release, replay verification, transactional batch and private trial |
| [tests](tests/) · [src](src/) · [scripts](scripts/) | Early regression tests, legacy SQLite prototype and diagnostics. Later tests live alongside their phase code. |

<a id="what-the-prototype-benchmark-established"></a>

[Research history and sources](docs/RESEARCH.md) · [Prototype benchmark](docs/RESEARCH.md#what-the-prototype-benchmark-established) · [Earlier local workflows](docs/LOCAL_REPRODUCTION.md) · [Changelog](CHANGELOG.md)
