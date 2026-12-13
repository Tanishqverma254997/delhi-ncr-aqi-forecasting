# Phase 10B and 10C · Verified local replay

On 14 December 2026 the local FastAPI and Streamlit workflow reproduced forecasts using all eight [Phase 10A artifacts](REPORT.md). The final profile serves historical forecasts only. Live forecasts remain unavailable. No external deployment was performed.

## 2025 verification

For each delay the [read-only audit](verify_replay.py) used 365 verified weather cycles and both observation archives. It generated point and warning predictions for 365 daily bulletins and 332,880 station-hours. Scoring used 364 daily and 302,864 hourly observations per delay. Only frozen predictors entered inference. The API reads input columns and clocks without labels.

| Product | Delay | Point MAE | Warning precision | Warning recall |
|---|---:|---:|---:|---:|
| Daily AQI | 3 h | 20.83 points | 41.67% | 62.50% |
| Daily AQI | 6 h | 21.32 points | 27.27% | 37.50% |
| Hourly PM₂.₅ | 3 h | 31.71 µg/m³ | 55.77% | 59.82% |
| Hourly PM₂.₅ | 6 h | 32.25 µg/m³ | 54.82% | 59.86% |

Phase 8 retained [aggregate metrics](../phase8/historical_results/metrics.csv). All **192 point and warning rows** across overall, seasonal and station breakdowns matched within 1e-8 absolute tolerance. The maximum absolute difference was 1.42 × 10⁻¹⁴. Individual checks compared 88 successful API batches with the full-year predictions from the verified release, covering all 38 stations, both year boundaries, midyear and daily warning cases. The audit does no fitting and writes no historical output.

Daily warning precision fell below the 50% requirement at both delays. Only eight severe days were observed. Warnings are experimental and unsuitable for public-health guidance. Hourly flags use the separate warning estimate above 250 µg/m³. Red diamonds mark the corresponding hours on the point forecast. The daily flag uses the separate warning estimate above 400 AQI.

## What changed

* The API now takes its station inventory from verified 2025 coverage. The training vocabulary included two absent stations and omitted `site_6060`. This station remains selectable without coordinates or weather. The dashboard maps the other 37 stations. The fitted models handle the unseen category as missing.
* The old input check excluded 14,880 station-hours at 3 h and 15,336 at 6 h with no cutoff, 24-hour mean or weekly mean PM₂.₅. The final profile follows Phase 8 and retains those verified rows. The dashboard warns when recent readings are missing.
* Model comparison verifies the Phase 9 manifest and selected PNG before showing feature importance, beeswarm and severe-case waterfall plots for each role and product. These explain 2024 development predictions at 3 h, independently of the selected 2025 comparison delay.

## Tests and screenshots

136 backend and development tests and 14 dashboard tests passed. The real-release audit exercised `/health`, `/health/ready`, `/models`, `/models/provenance`, `/forecasts/daily-aqi` and `/forecasts/hourly-pm25`. It checked invalid dates, malformed or unknown stations, extra fields, injected features, incorrect policies and unavailable modes. Synthetic regression tests also checked failed startup and late observations.

Browser tests connected Streamlit to local Uvicorn for both delays and the separate synthetic profile. On 1 January 2025 at Anand Vihar, the dashboard showed 328.9 AQI and four flagged hours at 3 h, then 325.5 AQI and two flagged hours at 6 h. Streamlit checks also exercised sparse and unmapped stations, 31 December and all 12 SHAP figure selections. Live mode cleared the charts. The API returned HTTP 503 without forecasts.

[3 h replay](screenshots/phase10-replay-3h.png) · [6 h replay](screenshots/phase10-replay-6h.png) · [Beeswarm](screenshots/phase10-shap.png) · [Waterfall](screenshots/phase10-waterfall.png) · [Synthetic demo](screenshots/phase10-synthetic.png) · [Live unavailable](screenshots/phase10-live-unavailable.png)

## Run locally

Use Python 3.13.3 with [API dependencies](../phase6a/requirements.txt) and the verified local release, Phase 3A archives and 2025 weather archive. Start in the repository root. To change the delay, restart the API with `AQI_DELAY_HOURS` set to `6`.

```powershell
$env:PHASE6A_PROFILE = "final"
$env:AQI_RELEASE = "data/serving/phase10/phase10a-v1"
$env:AQI_RELEASE_SHA256 = (Get-Content phase10/releases/phase10a-v1.sha256 -Raw).Trim()
$env:AQI_DELAY_HOURS = "3"
python -B -m uvicorn phase6a.api:app --host 127.0.0.1 --port 8000
```

In a second terminal with [dashboard dependencies](../phase6b/requirements.txt), use the corrected Phase 9 results. The explanation panel stays unavailable if its evidence is absent or fails verification.

```powershell
$env:PHASE6B_API_URL = "http://127.0.0.1:8000"
$env:AQI_EXPLANATIONS = "phase9/results"
$env:AQI_EXPLANATIONS_SHA256 = "e648843681bff3597e160a7c04e8634d8a087c31d684d538b02ea0ac84d46afc"
python -B -m streamlit run phase6b/app.py --server.address 127.0.0.1 --server.port 8501 --theme.base light
```

For an authorized, offline parity check only, run `python -B -m phase10.verify_replay --allow-holdout-labels` in the API environment. This separate process opens 2025 outcomes for comparison. Normal dashboard use requires no label access.
