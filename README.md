# Delhi-NCR Air Quality Forecasting

At **22:00 IST**, the system reconstructs two forecasts for the following day in Delhi. It estimates the citywide CPCB AQI bulletin published at 16:00 and predicts 24 hourly PM₂.₅ concentrations at a selected monitoring station. Each product has a separate model for severe warnings.

On the **2025 historical replay**, the primary models averaged **20.83 AQI points** and **31.71 µg/m³** of absolute error. Daily warning precision was only **41.67%**. The project is an experimental replay and demonstration system. **Live forecasts are unavailable.**

[Run the demo](#quick-start) · [Replay the archive](#historical-replay) · [Results](#2025-results) · [Deployment and security](docs/DEPLOYMENT.md)

![Anand Vihar on 1 January 2025 with a 3-hour reporting delay, daily AQI, hourly PM₂.₅, warnings and Delhi stations](phase10/screenshots/phase10-replay-3h.png)

The example shows why there are two hourly models. The point estimate peaks at 223.6 µg/m³, while the warning model flags four hours above 250 µg/m³. The red diamonds identify those hours on the point forecast.

[6-hour replay](phase10/screenshots/phase10-replay-6h.png) · [SHAP beeswarm](phase10/screenshots/phase10-shap.png) · [Severe-case explanation](phase10/screenshots/phase10-waterfall.png)

## Quick start

Use Docker Desktop or Docker Engine with Docker Compose v2 or later and Linux containers. The verified platform is Linux x86-64. The first build downloads the pinned base image and packages. The **synthetic demo** needs no API keys, data downloads or trained models.

```sh
git clone --branch experiment/cloud-phase9 https://github.com/Tanishqverma254997/delhi-ncr-aqi-forecasting.git
cd delhi-ncr-aqi-forecasting
docker compose up --build --wait --wait-timeout 120
```

Open the [dashboard](http://127.0.0.1:8501), move the synthetic PM₂.₅ slider and switch stations. Select **Model comparison** in the dashboard to see measured historical results separately. The [API documentation](http://127.0.0.1:8000/docs) includes request schemas. [Readiness](http://127.0.0.1:8000/health/ready) reports the selected profile, loaded artifacts and available data.

| Mode | What you can expect |
|---|---|
| [Synthetic demo](phase10/screenshots/phase10-synthetic.png) | A deterministic [handwritten fixture](phase6a/synthetic_fixture.json) responds to example inputs. Its outputs have no measured accuracy. |
| [Historical replay](phase10/REPLAY.md) | Verified local models, observation snapshots and forecast weather reconstruct 2025 forecasts. The final profile rejects caller-supplied features. |
| [Live](phase10/screenshots/phase10-live-unavailable.png) | The dashboard clears forecasts. The API returns HTTP 503 because there is no verified live feed. |

Run the optional HTTP smoke test with Python 3.13, then stop the demo.

```sh
python -B phase6c/smoke.py
docker compose down
```

## Historical replay

A fresh clone contains verification records and screenshots. Replay also needs the separately stored [model release](phase10/releases/phase10a-v1.json), matching Phase 3A observations, 2025 weather archive and, for explanations, Phase 9 figures. With those files in place, start the 3-hour stack from the repository root.

```sh
docker compose --env-file deploy/replay.env -f compose.yaml -f compose.final.yaml -f compose.explanations.yaml up --build --wait --wait-timeout 120
python -B phase6c/smoke.py --final-delay 3
docker compose --env-file deploy/replay.env -f compose.yaml -f compose.final.yaml -f compose.explanations.yaml down
```

[Archive paths, 6-hour replay and container checks](docs/CONTAINERS.md) · [Native Python setup](phase10/REPLAY.md#run-locally)

## Architecture

```mermaid
flowchart LR
    Browser[Browser] -->|localhost 8501| UI[Streamlit and Plotly]
    UI -->|HTTP to api on port 8000| API[FastAPI]
    API --> Demo[Synthetic fixture]
    API --> Replay[Historical replay]
    Models[Eight verified model files] --> Replay
    Archive[Observation and weather archives] --> Replay
    Metrics[Published evaluation tables] --> UI
    Plots[Verified 2024 SHAP figures] --> UI
```

Compose starts the dashboard after API readiness passes. The two non-root containers communicate over the Compose network. Only loopback ports are published. The final API validates the release and reads the requested forecast inputs without loading outcome columns. The dashboard shows the model version, issue time, observation cutoff and missing inputs.

## Data pipeline and methodology

```mermaid
flowchart TD
    A[CPCB station observations] --> B[Validate clocks and aggregate hourly]
    C[CPCB national bulletins] --> D[Align targets to the forecast calendar]
    B --> D
    E[Calendar and station metadata] --> F[Build issue-time features]
    D --> F
    G[Archived NOAA GFS forecasts] --> F
    F --> H[2023 and 2024 development]
    H --> I[Four chronological validation folds]
    I --> J[Freeze models and warning rules]
    J --> K[Fit on eligible development rows]
    K --> L[Save and reload eight artifacts]
    L --> M[2025 replay and evaluation]
    F -->|2025 inputs| M
```

1. **Align the clocks.** The daily target covers 16:00 to 16:00 IST. Hourly targets cover midnight to midnight. Each station-hour mean requires at least three valid quarter-hour readings. [Observation audit](phase2/REPORT.md) · [Feature definitions](phase3a/FEATURE_DICTIONARY.md)
2. **Respect availability.** At the 22:00 issue, the primary scenario accepts station intervals ending by 19:00. The 6-hour scenario moves that cutoff to 16:00. Bulletin labels have a 24-hour delay. Archived 06 UTC weather forecasts supply the weather inputs. [Weather integration](phase3b/REPORT.md)
3. **Validate in time order.** Each 2024 quarter was predicted using earlier data whose labels would have arrived by its first issue. The [frozen protocol](phase8/PROTOCOL.md) excludes late issue groups before filtering missing labels. No 2025 label entered model selection or fitting.
4. **Fit and package.** Daily AQI uses XGBoost for point estimates and Ridge for warnings. Hourly PM₂.₅ uses full-weather XGBoost and a separately weighted XGBoost without mixing features. Each delay used 730 daily and 585,307 hourly labels per model. [Serialization checks](phase10/REPORT.md) preserved all 2,344,148 training threshold decisions.
5. **Check replay.** The saved models reproduced all 192 historical point and warning metric rows within 10⁻⁸. The [Phase 9 explanations](phase9/REPORT.md) describe held-out 2024 predictions at the primary delay.

## 2025 results

Mean absolute error (MAE) measures the average size of a point forecast miss. Precision measures the share of warnings that were correct. Recall measures the share of observed severe events flagged at the daily or station-hour level.

| Product | Assumed delay | Point MAE | Warning precision | Warning recall | False alarms |
|---|---:|---:|---:|---:|---:|
| Delhi AQI | 3 h | 20.83 points | 41.67% | 62.50% | 7 |
| Delhi AQI | 6 h | 21.32 points | 27.27% | 37.50% | 8 |
| Station PM₂.₅ | 3 h | 31.71 µg/m³ | 55.77% | 59.82% | 10,622 |
| Station PM₂.₅ | 6 h | 32.25 µg/m³ | 54.82% | 59.86% | 11,047 |

Both delays forecast all 365 days and 332,880 station-hours. Scores use the 364 days and 302,864 station-hours with observed outcomes. [Frozen metrics](phase8/historical_results/metrics.csv) · [API parity checks](phase10/REPLAY.md)

## Limitations

- Daily warnings use a strict threshold above 400 AQI. Only eight severe days occurred across four episodes. Both scenarios missed the 50% precision requirement. **Unsuitable for public-health guidance.**
- The hourly threshold above 250 µg/m³ is experimental. Nearby station-hours are correlated. Hourly concentrations are different from official AQI categories.
- Historical receipt times are unknown. Reporting delays are assumptions. One of the 38 stations lacks verified coordinates and local weather. The dashboard flags sparse pollution histories.
- This repository targets Delhi monitoring stations. The results do not establish generalization across the entire NCR.

## Reproduction and history

[Deployment assessment](docs/DEPLOYMENT.md) · [CI workflow](.github/workflows/development.yml) · [Research history and sources](docs/RESEARCH.md) · [Earlier local workflows](docs/LOCAL_REPRODUCTION.md) · [Changelog](CHANGELOG.md)

<a id="what-the-prototype-benchmark-established"></a>
The [legacy SQLite prototype](docs/RESEARCH.md#what-the-prototype-benchmark-established) used a different forecast task. Its standalone charts and archived outputs are historical records.
