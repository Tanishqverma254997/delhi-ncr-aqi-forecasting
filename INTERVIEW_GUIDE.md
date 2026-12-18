# Delhi-NCR AQI forecasting · Interview guide

This is an independent student portfolio project. Use the [public demo](https://tanishqverma254997.github.io/delhi-ncr-aqi-forecasting/) to show the interface, then open the [frozen evaluation](phase8/historical_results/metrics.csv) to discuss measured results. The demo values are synthetic.

## 30-second introduction

I built an experimental next-day air-quality forecasting pipeline for Delhi. One issue at 22:00 IST predicts the next official city AQI bulletin and 24 hourly PM₂.₅ values per eligible station. I designed the processing around what can be known at issue time and corrected a timestamp error by comparing against reference observations. In the 2025 replay, the three-hour scenarios achieved 20.83 AQI-point MAE for Delhi and 31.71 µg/m³ MAE for station PM₂.₅. I shipped a reproducible Docker replay and deployed a disabled Azure pilot that passed an offline smoke test.

## Two-minute explanation

The project forecasts two differently defined quantities on the same schedule. The city model predicts the official CPCB Delhi AQI bulletin for the 24-hour window ending at 16:00 the next day. The station model predicts PM₂.₅ concentration for each hour of the next IST calendar day. The two targets have different units and windows.

The first engineering problem was trustworthy observation time. One archive had UTC tags on timestamps that represented local interval starts. I compared candidate interpretations against reference pairs and rebuilt hourly readings using at least three valid quarters. I kept missing readings and unavailable labels explicit. I joined verified station identity, calendar features, pollution lags and rolling summaries, and weather forecasts from a fixed NOAA GFS cycle. Observation time, issue time and model generation time are separate. The historical replay uses assumed observation availability because historical receipt clocks were unavailable.

For model selection I used chronological development folds and compared XGBoost candidates and Ridge warning models against baseline forecasts. I excluded overlapping issue groups and unavailable labels, froze selection before the final 2025 replay, and kept the 3 h and 6 h delay scenarios separate. On the primary run, daily AQI MAE was 20.83 over 364 observed days and hourly PM₂.₅ MAE was 31.71 over 302,864 observed station-hours. Daily warnings reached 41.67% precision and missed the 50% requirement. Some earlier hourly experiments overlap 2025, which limits a fully independent holdout claim.

The serving layer verifies the nine-file release and runs deterministic historical replay in Docker through FastAPI and Streamlit. I deployed a separate Azure Container Apps job with managed identity, private Blob containers and Key Vault. A manual offline cloud smoke test passed in 56 seconds. Actual frozen inference was independently replayed offline at 0.5 vCPU and 1 GiB. Cloud live forecasting remains disabled. The recruiter-facing Pages demo is isolated and uses original synthetic examples.

## Architecture walkthrough

| Stage | Explain | Evidence |
|---|---|---|
| Data engineering | Validate annual archive hashes, station identity, timestamp conventions, complete interval bounds and labelled national bulletin revisions. Keep valid observations and audit flags in Parquet. | [Data audit](phase2/REPORT.md), [historical evidence](historical/PHASE_2B_FINAL.md) |
| Features and forecasting | Build as-of pollutant lags and rolling windows, city medians, calendar and NOAA weather features. Model Delhi's national bulletin target and the 24 station-hours separately. | [Feature definitions](phase3a/FEATURE_DICTIONARY.md), [weather integration](phase3b/FEATURE_DICTIONARY.md) |
| Model selection | Four expanding developmental folds. Freeze eight combinations of product, role and delay. Use point models for numeric forecasts and separate warning regressors. | [Selection](phase7/REPORT.md), [evaluation protocol](phase8/PROTOCOL.md) |
| Runtime | Check manifest digest, model file hashes, estimator format, feature order, category types and runtime versions. Construct requests in FastAPI and chart results in Streamlit. | [Release](phase10/REPLAY.md), [Docker instructions](docs/CONTAINERS.md) |
| Operational pilot | Bind receipts and eligible stations to each issue. Use create-only checkpoint objects, an issue lock and SQLite transactions. Keep forecast outputs private and provide a scoped read-only monitor. | [Operations](phase14a/OPERATIONS.md), [Bicep](phase14a/azure/main.bicep) |
| Public demo | Static HTML, CSS and JavaScript with an accessible hour table. Cases are invented and clearly labelled. An independent section reports published metrics. | [Portfolio source](portfolio/) |

## Decisions and trade-offs

- **Local interval starts.** Choosing the correct temporal convention raised matched PM₂.₅ agreement from 8 to 2,533 of 2,535 paired hours in the comparison. A date label alone does not establish the interval convention.
- **Withhold incomplete issues.** Strict timing, coverage and identity checks protect the published contract. They can omit a station or the entire issue when inputs are unavailable. The latest value is not used to silently fill a missing exact lag.
- **Forward validation.** Chronological folds preserve the forecasting direction. An overlapping forecast window or delayed label can leak information even when row timestamps appear ordered.
- **Accuracy and warnings.** Point estimates minimize concentration or AQI error. Warning thresholds have asymmetric practical consequences and are scored separately. A good aggregate MAE does not imply reliable alert precision.
- **Private and public boundaries.** Consumption jobs avoid an always-on backend. Private storage and Key Vault use Entra and managed identity. The static demonstration costs less to operate and requires no connection to research evidence or the forecast job.

## Interview questions and answers

### Data engineering

1. **How did you detect the timestamp error?** Compare candidate interpretations on the same matched station intervals, keep ambiguity quarantined, and verify the rebuilt hourly values against an independent interval-labelled reference.
2. **What makes the inputs reproducible?** Versioned Parquet releases, hash-pinned inputs, explicit issue timestamps and stable station IDs. Operational batches bind the receipt hashes, model release and eligible stations.
3. **What happens if the source sends a late or incomplete workbook?** Validate first, preserve the original receipt, and withhold the issue if the verified checkpoint misses the deadline. A later retry cannot turn a late receipt into a timely one.
4. **Why distinguish AQI and PM₂.₅?** AQI is an index with an official bulletin definition and reporting window. PM₂.₅ is a physical concentration in µg/m³ at a particular station-hour.

### Machine learning

1. **Why use MAE and RMSE together?** MAE reports a typical absolute error in the target's units. RMSE penalizes large misses more, which helps assess extreme episodes.
2. **How did you address leakage?** Fit preprocessing within each training fold, exclude unmatched observation windows and labels unavailable at the training cutoff, and hold 2025 outcomes outside final selection and fitting.
3. **Why keep fixed XGBoost for the hourly point model?** The strongest tuned alternative improved development MAE by 0.79%, below the predefined 1% switch threshold.
4. **Would a SHAP result prove causes?** SHAP decomposes a fitted prediction relative to a background. The contributions describe model behavior under its inputs and do not identify causal effects.
5. **How would you change observation providers?** Verify location, effective sensor identity, units, native intervals, eligibility and arrival times. Compare matched features and paired errors before deciding whether frozen weights remain valid.

### MLOps, DevOps and Azure

1. **What exactly is deployed?** A disabled Container Apps job, a Consumption environment, private release and issues containers, a dedicated Key Vault and scoped managed identity grants. One offline Azure smoke test passed. Live cloud forecasts have not run.
2. **Why pin by digest?** A digest identifies exact image content. A tag can be moved. The separate release manifest pins the fitted artifacts so changes are detectable.
3. **How is recovery made safe?** Conditional creation avoids overwriting verified checkpoints, the per-issue lock rejects a duplicate run, and committed SQLite results can be reused without changing generation time.
4. **What does the monitor measure?** It independently checks execution history and the presence and consistency of private outputs. It identifies missed starts and outputs even when job-reported failures are absent.
5. **What does the public site connect to?** It serves static HTML, JavaScript and invented fixtures through GitHub Pages. The registry exposes the audited code-only job image. Models, evidence and credentials remain outside the public site and image.

## Questions to anticipate

- **“Is this proven in production?”** No prospective accuracy or schedule reliability is established. The 2025 metrics are retrospective. Azure passed one offline smoke run, and the privately staged live path remains disabled.
- **“Does this cover all of NCR?”** Evaluation covers 38 monitored Delhi stations. The separate attended local issue could release only 25 complete station tracks. Wider NCR performance remains untested.
- **“Can I trust the severe alerts?”** The daily warning missed the precision requirement. Very few independent severe episodes were available, so the point score provides no substitute for alert validation.
- **“What could change reported accuracy?”** Earlier hourly work overlap, historical availability assumptions, network changes, missing labels and operational source drift can all change conclusions. Report coverage and error together.
- **“What about licences and data access?”** The public portfolio uses invented data and already-published aggregate metrics. A live provider and derived publication require source-specific verification, including the exact official Delhi 16:00 AQI target.

## Three résumé bullets

- Corrected a UTC/IST timestamp defect in a Delhi air-quality pipeline, improving PM₂.₅ agreement with reference data from **8 to 2,533 of 2,535 paired hours**.
- Built and packaged next-day Delhi AQI and station-hour PM₂.₅ forecasting pipelines, achieving **20.83 AQI-point MAE** and **31.71 µg/m³ MAE** in a frozen 2025 replay under a three-hour reporting-delay assumption.
- Deployed a disabled **Azure Container Apps** forecasting job using Bicep, private Blob Storage and Key Vault managed identity, and verified a **56-second offline cloud smoke test**. Reproduced **601 rounded predictions** in a separate constrained offline inference run.
