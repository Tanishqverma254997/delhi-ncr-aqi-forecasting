# Delhi-NCR Air Quality Forecasting

A next-day air quality forecasting project for Delhi. Both products use a **22:00 IST issue time**. The daily product forecasts the next day's citywide CPCB AQI bulletin, and the station product forecasts **24 hourly PM₂.₅ concentrations per monitoring station**. FastAPI serves them to a Streamlit dashboard with station locations, severe warning flags, and published model comparisons.

![Delhi air quality dashboard showing the 1 January 2025 replay for Anand Vihar at a three-hour delay](phase10/screenshots/phase10-replay-3h.png)

The screenshot uses the verified Phase 10A models and 2025 archives. The fresh-clone demo opens in **Synthetic demo** mode. [Phase 10B/C verification and setup](phase10/REPLAY.md) · [6-hour replay](phase10/screenshots/phase10-replay-6h.png) · [SHAP explanations](phase10/screenshots/phase10-shap.png) · [Synthetic demo](phase10/screenshots/phase10-synthetic.png)

## Quick start

Install Docker Desktop or Docker Engine with the Compose plugin, then run:

```sh
git clone -b experiment/cloud-phase9 https://github.com/Tanishqverma254997/delhi-ncr-aqi-forecasting.git
cd delhi-ncr-aqi-forecasting
docker compose up --build --wait --wait-timeout 120
```

Open the [dashboard](http://127.0.0.1:8501) and move the synthetic pollution slider or switch stations. The [API docs](http://127.0.0.1:8000/docs) show the request and response fields. The images build from public packages and the repo's handwritten synthetic fixture. No dataset downloads or credentials are required.

With Python available, run the HTTP smoke test from the repository root:

```sh
python -B phase6c/smoke.py
docker compose down
```

| Mode | What the dashboard shows |
| --- | --- |
| **Synthetic demo** | Handwritten response curves for illustrating the API, charts, and warning states. These outputs have no measured accuracy. |
| **Historical replay** | The final profile reconstructs 2025 forecasts from local observations and archived weather forecasts. The older development profile uses 2024 windows. |
| **Live** | An availability message until the backend has a verified issue-time feature feed. |

Use the [container setup guide](docs/CONTAINERS.md) to change ports, mount trusted local replay artifacts, or run the full smoke suite.

## Development benchmarks

**Phase 10A final training.** The four frozen configurations were fitted at both observation delays on eligible 2023–2024 data. Reloading the eight local artifacts preserved all 2,344,148 threshold decisions. [Training report and verification steps](phase10/REPORT.md) · [Checksummed model inventory](phase10/releases/phase10a-v1.json) · [Phase 9 development explanations](phase9/REPORT.md)

**Phase 8A model freeze.** Both development studies completed 12/12 trials. Daily AQI uses full-weather XGBoost trial 11 (3h MAE 24.4945). Hourly PM₂.₅ retains fixed Phase 3B XGBoost (36.2871 µg/m³). Daily weather Ridge and hourly weighted XGBoost without mixing lead warnings across both delays. The [historical results](phase8/historical_results/metrics.csv) remain fixed. [Scientific audit](phase8/REPORT.md) · [Frozen configuration](phase8/frozen_models.json) · [Evaluation protocol and commands](phase8/PROTOCOL.md)

**Phase 3B weather experiment.** On four chronological 2024 folds, adding archived GFS forecasts reduced XGBoost MAE from **29.14 to 25.24 AQI points** and from **38.17 to 36.29 µg/m³** for hourly PM₂.₅. All six model/input combinations predicted every scheduled target. Each comparison scored the same 366 daily labels and 281,788 hourly labels. Weather Ridge caught 13 of 17 severe AQI days with five false alarms. Hourly weighted XGBoost caught 60.3% of severe station-hours with 53.9% precision. The report explains the post-monsoon error increase and the temperature, humidity, wind, mixing and rain experiments. [Phase 3B report](phase3b/REPORT.md) · [Weather feature dictionary](phase3b/FEATURE_DICTIONARY.md) · [All model comparisons](phase3b/results/development_metrics.csv)

### Historical application benchmarks

Mean absolute error on the same paired 2024 walk-forward targets, with a three-hour assumed observation delay.

| Candidate | Daily AQI, points · 366 days | Hourly PM₂.₅, µg/m³ · 265,994 station-hours |
| --- | ---: | ---: |
| Latest-value persistence · Phase 4 | 38.14 | 49.22 |
| Bounded Ridge · Phase 5 | 31.10 | 40.95 |
| XGBoost · Phase 5 | 29.14 | 38.32 |
| Weighted XGBoost · Phase 5B | 28.73 | 39.28 |

At that delay, the bounded Ridge warning detected 13 of 17 severe AQI days and original XGBoost detected 3. For hourly PM₂.₅, weighting raised XGBoost severe recall from 39.5% to 50.0%. The dashboard shows precision and false alarms alongside recall. The corrected 2025 holdout remains guarded. [Baseline results](phase4/REPORT.md) · [Point-forecast results](phase5/REPORT.md) · [Warning results](phase5b/REPORT.md) · [Holdout audit](phase5/HOLDOUT_AUDIT.md)

## How it fits together

- **Forecasts.** The AQI target is the next day's 16:00 IST national CPCB bulletin. The station PM₂.₅ target covers each hour of the next IST calendar day. [Feature dictionary](phase3a/FEATURE_DICTIONARY.md)
- **Serving.** FastAPI validates the inputs, supplies a point forecast and applies a separate warning policy. Streamlit reads the forecast windows, inputs and model provenance over HTTP. [API](phase6a/api.py) · [Dashboard](phase6b/app.py)
- **Verification.** GitHub Actions runs development-only tests, builds both images, checks readiness and tests the synthetic forecasts and dashboard. [Workflow](.github/workflows/development.yml)

## Weather acquisition

**7 December 2026 IST.** The immutable local NOAA GFS weather release covers **731 of 731 IST target dates in 2023–2024**, with **1,403,520** hourly rows across 39 station points and a Delhi reference point. Phase 3B independently validated a separate published **2025 weather-only release** covering all 365 dates and 700,800 rows. Across the archive, 1,556 of 1,770 eligible issue dates are staged. The release uses archived operational forecasts and records distributor timing evidence. Historical publication and project receipt times remain unknown. [Development weather audit](reports/meteorology/PROGRESS.md#phase-2c4-20232024-weather-release) · [2025 weather-only publication](phase3b/REPORT.md#release-and-verification) · [Frozen availability census](reports/meteorology/CENSUS_FINAL.md)

## Research and reproduction

- [Research history, data releases and legacy prototype benchmark](docs/RESEARCH.md)
- [Local development reproduction, including Phases 6A and 6B](docs/LOCAL_REPRODUCTION.md)
- [Container setup, smoke checks and data attribution](docs/CONTAINERS.md)
- [Changelog](CHANGELOG.md)

<a id="what-the-prototype-benchmark-established"></a>
See [the legacy prototype benchmark](docs/RESEARCH.md#what-the-prototype-benchmark-established) for the earlier SQLite pipeline and its separate evaluation.
