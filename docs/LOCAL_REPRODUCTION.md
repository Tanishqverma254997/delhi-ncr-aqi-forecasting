# Local reproduction with development data

## Install and reproduce

For the current project, use the [synthetic demo](../README.md#quick-start) or [verified 2025 replay](../phase10/REPLAY.md). The instructions below preserve earlier development workflows. Run from the repository root with Python 3.13.3.

### Phase 6A model serving

| Mode | Feature source and response |
| --- | --- |
| `historical_replay` | Reads the verified Phase 3A feature snapshot for the requested date and station under the artifact's assumed observation delay. Outputs are reconstructed 2024 forecasts. The replay query selects only input features and time keys. |
| `demonstration` | Runs the fitted model against caller-supplied synthetic values. Use a date in the artifact's 2024 quarter to show the schedule. The response identifies the synthetic source. |
| `live` | Requires real observations with verified availability at the scheduled issue time. The current service returns HTTP 503 with `live_unavailable` and no forecast values. |

Build one artifact per product with Python 3.13.3 and the matching local Phase 3A releases. The commands below select two Q4 2024 examples to exercise the different regression families. The builder reuses the Phase 4 chronological cutoff, including the gap for late labels. It fits only the labeled training slice for the selected quarter. The 2025 holdout guard applies to training and replay, and Phase 2C.4 can run independently. [Phase 4 fold rules](../phase4/REPORT.md#walk-forward-design-and-baseline-rules) · [Development holdout guard](../phase5/HOLDOUT_AUDIT.md#development-guard)

```powershell
py -3.13 -m venv data/serving/env
$servePy = ".\data\serving\env\Scripts\python.exe"
& $servePy -m pip install -r phase6a/requirements.txt
& $servePy -B -m unittest phase6a.test_phase6a phase5b.test_phase5b phase5.test_holdout_access -v

& $servePy -B -m phase6a.train daily_aqi --family ridge --delay 3 --quarter 4 --version dev-q4-ridge-3h-v1 --classifier
& $servePy -B -m phase6a.train hourly_pm25 --family xgboost --delay 3 --quarter 4 --version dev-q4-xgboost-3h-v1 --classifier

$env:PHASE6A_DAILY_ARTIFACT = "data/serving/phase6a/daily_aqi/dev-q4-ridge-3h-v1"
$env:PHASE6A_HOURLY_ARTIFACT = "data/serving/phase6a/hourly_pm25/dev-q4-xgboost-3h-v1"
& $servePy -B -m uvicorn phase6a.api:app --host 127.0.0.1 --port 8000
```

Use a new `--version` to package another candidate. The CLI accepts `ridge`, `xgboost` and `weighted_xgboost`, observation delays of 3 or 6 hours, and any 2024 quarter. Artifacts are stored under `data/serving/phase6a/<product>/<version>/`. Each contains an ordered feature schema with types and fitted category vocabularies, release checksums, the training cutoff and counts, model settings, runtime versions, and the checksummed fitted estimators. Load only bundles built or supplied by a trusted operator because joblib can deserialize executable Python objects.

In another PowerShell window, send a historical daily request and a synthetic hourly request. `site_301` is Anand Vihar. The interactive API reference is at [localhost:8000/docs](http://127.0.0.1:8000/docs).

```powershell
$api = "http://127.0.0.1:8000"
Invoke-RestMethod "$api/health"
Invoke-RestMethod "$api/health/ready"
Invoke-RestMethod "$api/models" | ConvertTo-Json -Depth 10

$daily = @{ mode = "historical_replay"; target_date = "2024-10-15" } | ConvertTo-Json
Invoke-RestMethod -Uri "$api/forecasts/daily-aqi" -Method Post -ContentType "application/json" -Body $daily |
    ConvertTo-Json -Depth 8

$hourly = @{
    mode = "demonstration"
    target_date = "2024-10-15"
    station_id = "site_301"
    features = @{ pm25_at_cutoff = 140; pm25_mean_24h = 120 }
    warning_policy = "classifier_threshold"
} | ConvertTo-Json
Invoke-RestMethod -Uri "$api/forecasts/hourly-pm25" -Method Post -ContentType "application/json" -Body $hourly |
    ConvertTo-Json -Depth 8
```

- **Read the response.** Each prediction has its time window, unit, lead and missing feature names. Daily lead measures time to the end of the bulletin window. Hourly lead measures time to the start of each hour. `/models` shows the active quarter, station inventory, feature schema and warning policies. Readiness reports which artifacts and matching replay sources loaded.
- **Handle missing inputs.** Demo requests can omit predictors or send JSON `null`. The server derives the weekday and season, and for PM2.5 it derives the station feature and all 24 leads from the request. Ridge fills missing numeric predictors with its training medians. XGBoost uses its fitted missing-value paths. Each row needs at least one PM2.5 cutoff reading, lag or rolling mean, or a daily AQI lag. If the input is too sparse, the API returns an error with a request ID. [Feature definitions](../phase3a/FEATURE_DICTIONARY.md)
- **Choose a warning policy.** The default `point_threshold` flags forecasts above 400 AQI points or above 250 µg/m³ hourly PM2.5. With a bundle built using `--classifier`, `classifier_threshold` flags scores at or above 0.50. Changing the warning policy leaves the point forecast unchanged. The classifier scores are uncalibrated, and the hourly threshold is a project diagnostic. [Phase 5B warning results](../phase5b/REPORT.md)
- **Trace a request.** The server emits JSON prediction and error events with request IDs. Prediction events include the source, artifact version, forecast and warning counts, prediction range and latency. Request feature values stay out of the logs.

A future weather model can ship a new artifact schema and a feature source that supplies the same ordered batch interface. The forecast clocks, response format and warning policy can be reused. An operational source needs actual receipt times for pollution inputs and an eligible forecast run for any weather inputs.

### Phase 6B Streamlit dashboard

The dashboard uses the existing Phase 6A API and local artifacts. The date picker uses the loaded artifacts' 2024 replay windows. Historical replay uses archived issue-time features, and Synthetic demo sends a labeled sample pollution profile to the same backend. Live mode shows the feed's availability and displays forecasts only when the service reports verified live inputs. The 2025 holdout stays outside the dashboard and its model comparisons. The dashboard reads artifact versions, station inventories and feature metadata from the API so a weather-enhanced model can use the same forecast views.

![Phase 6B dashboard showing a historical AQI forecast, hourly PM2.5 outlook, and Delhi station map](../phase6b/screenshots/historical-replay.png)

[Model comparison screenshot](../phase6b/screenshots/model-comparison.png) · [Synthetic warning example](../phase6b/screenshots/synthetic-demo.png) · [Mobile replay screenshot](../phase6b/screenshots/mobile-replay.png)

From the project root, use the environment and two trusted local bundles from [Phase 6A](#phase-6a-model-serving). Set `$apiPy` to the Python executable used to build the bundles so their pinned runtime matches. Set either artifact variable to a different installed development version to switch candidates.

```powershell
# PowerShell window 1
$apiPy = ".\data\serving\env\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $apiPy)) { $apiPy = ".\data\experimental\phase3a_env\Scripts\python.exe" }
$env:PHASE6A_DAILY_ARTIFACT = "data/serving/phase6a/daily_aqi/dev-q4-ridge-3h-v1"
$env:PHASE6A_HOURLY_ARTIFACT = "data/serving/phase6a/hourly_pm25/dev-q4-xgboost-3h-v1"
& $apiPy -B -m uvicorn phase6a.api:app --host 127.0.0.1 --port 8000
```

```powershell
# PowerShell window 2
Invoke-RestMethod http://127.0.0.1:8000/health/ready
$apiPy = ".\data\serving\env\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $apiPy)) { $apiPy = ".\data\experimental\phase3a_env\Scripts\python.exe" }
& $apiPy -m venv data/serving/phase6b-env
$dashboardPy = ".\data\serving\phase6b-env\Scripts\python.exe"
& $dashboardPy -m pip install -r phase6b/requirements.txt
& $dashboardPy -B -m unittest phase6b.test_phase6b -v
$env:PHASE6B_API_URL = "http://127.0.0.1:8000"
& $dashboardPy -B -m streamlit run phase6b/app.py --server.address 127.0.0.1 --server.port 8501 --global.developmentMode false --browser.gatherUsageStats false --theme.base light --theme.primaryColor "#6246d9" --theme.backgroundColor "#f4f7fc" --theme.secondaryBackgroundColor "#ffffff" --theme.textColor "#17233c"
```

Open [the local dashboard](http://127.0.0.1:8501). For a quick walkthrough, use **Historical replay** on 15 October 2024 at Anand Vihar with the example Q4 artifacts. Hover over the hourly curve for an interval and its warning, switch station using the selector, then try **Synthetic demo** and adjust its PM2.5 level. **Model comparison** remains available if the API is offline. It shows paired 2024 point-forecast errors and severe warning trade-offs by product and assumed observation delay. [Phase 4 results](../phase4/REPORT.md) · [Phase 5 results](../phase5/REPORT.md) · [Phase 5B results](../phase5b/REPORT.md)

The monitoring map works offline with the CPCB directory snapshot and the Delhi boundary by DataMeet India community, licensed under Creative Commons Attribution-ShareAlike 2.5 India. [Station snapshot](../phase3a/stations.json) · [DataMeet source](https://github.com/datameet/Municipal_Spatial_Data/tree/master/Delhi) · [Boundary license](https://creativecommons.org/licenses/by-sa/2.5/in/)

### Prototype inference and tests

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt tzdata
python -m unittest discover -s tests -v
```

With the trusted local `models/forecast_bundle.joblib` and `data/aqi_history.db` containing a populated `aqi_features` cache, run:

```powershell
python src/predict_live.py --station "Anand Vihar, Delhi - DPCC" --json
```

Inference marks a past target as historical. For a **legacy rebuild in a disposable checkout**, run `python src/ingestion/fetch_cpcb_15min.py`, then `python src/analysis/feature_engineering.py` and `python src/models/train_model.py`. These commands write the legacy database or model bundle and use the legacy clock path. To replay the matched historical comparison, use `python scripts/compare_benchmark.py --previous-db data/benchmark_previous/holdout.db --previous-models data/benchmark_previous` with the corresponding previous and revised local artifacts.

### Experimental releases and weather census

Use a separate virtual environment. The [Phase 2 environment record](../phase2/requirements.txt) preserves the original Requests version. For a new environment use the same numerical pins with a patched Requests release for [PYSEC-2026-2275](https://osv.dev/vulnerability/PYSEC-2026-2275).

```powershell
python -m pip install -r phase3a/requirements.txt requests==2.34.2 scipy pypdfium2==5.13.0
python -B -m unittest discover -s historical -p "test_*.py" -v
```

- **Phase 2A.** Follow the [clock verification and build commands](../phase2/REPORT.md#files-tests-and-replay) with the pinned Parquets and CPCB workbooks. The release check also uses the matching legacy comparison snapshot.
- **Phase 2B.** Run `python historical/replay.py` with the hash-matched source and evidence caches and the published local releases. Replay rebuilds into a temporary directory and compares every output. [Input and recovery notes](../historical/PROGRESS.md)
- **Phase 2C.** With the retained pilot and census caches, run `python -B reports/meteorology/finish_census.py` to rebuild the offline ledger and reports. Run `python -B -m unittest discover -s reports/meteorology -p "test_*.py" -v` to check the cached evidence and window calculations. Preview the selected acquisition locally with `python -B reports/meteorology/run_historical.py --dry-run`. Both the runner and release tool accept inclusive `--target-start` and `--target-end` dates. [Weather resume notes](../reports/meteorology/PROGRESS.md)
- **Phase 3A.** Use the [pinned Phase 3A environment](../phase3a/requirements.txt). Run `python -B -m unittest phase3a.test_phase3a -v` for development checks. Rebuilding both full releases reads 2025 labels and requires explicit authorization. [PowerShell setup and verification](../phase3a/PROGRESS.md#reproduce-locally)
- **Phase 5.** In the pinned Phase 3A environment, install `phase5/requirements.txt` and run `python -B -m phase5.evaluate`. The evaluator checks the published Phase 4 metrics before writing the 2024 comparison. [Development-only test command](../phase5/REPORT.md#reproduce)

Git contains the code, reports and manifests. Reproducing the results from a fresh clone requires the matching local datasets, evidence and, for prototype inference, the existing model bundle. Source archives can replace files at the same URL. Review provider terms before redistributing downloaded data. [Source and licensing notes](../historical/PHASE_2B_FINAL.md#reproducibility-files-and-storage)
