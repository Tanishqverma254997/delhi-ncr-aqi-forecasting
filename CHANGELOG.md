# Changelog

Dates follow the repository milestones in IST. Earlier entries describe the state at each checkpoint.

## 2026-12-18 · V1.0 portfolio edition

- Added a static portfolio dashboard with original synthetic forecast and observation examples, accessible hourly tables and the published aggregate 2025 evaluation scores.
- Updated the project guide and added interview notes. The private Azure pilot remains disabled after its single successful offline smoke test.
- Preserved the frozen model release, original metrics, existing deployment assets and historical V1.0 tag.

## 2026-12-14 · Phases 11 and 12

- Verified clean local startup, service networking, health checks and restarts for the synthetic demo and both genuine 2025 replay delays. Added [replay settings](deploy/replay.env), smoke checks and a [hosting and security assessment](docs/DEPLOYMENT.md).
- Preserved weather grid bytes across platforms, patched the CI Requests dependency and updated the README, diagrams, runbooks and results.

## 2026-12-14 · Historical evaluation, explanations and final serving

- Recorded [Phase 8 historical metrics](phase8/historical_results/metrics.csv) separately from the development studies. Verified [Phase 9 explanations](phase9/REPORT.md) and corrected diagnostic plots.
- [Serialized eight models](phase10/REPORT.md) and verified [FastAPI and Streamlit replay](phase10/REPLAY.md) against the frozen results. No live profile was enabled.

## 2026-12-08 · Phase 8A scientific audit and freeze

- Verified 24 completed trials, the retention and warning decisions, matching populations and three independent development objective replays. Froze four model configurations and their provenance.
- Added a guarded historical evaluator and predeclared reporting protocol. All 35 focused tests passed. The 2025 pollution holdout remains closed. [Audit](phase8/REPORT.md) · [Protocol](phase8/PROTOCOL.md)

## 2026-12-08 · Phase 7 checkpoint and selection safeguards

- Added per-study process locks for optimization and shortlist evaluation, verified checkpoint JSON and fingerprints against pinned development sources, and isolated this branch's SQLite copies and outputs under `phase7/results_multi_tier/`.
- Preserved the six completed smoke trials. Added interrupted-run and queue recovery checks, non-finite objective rejection, matched scoring populations, and objective parity checks. Preliminary diagnostics report six-hour sensitivity while final point-model selection requires the full bounded study.
- Require warning models to qualify at both delays for cross-delay selection. Return an empty selection when no model qualifies. [Verification and commands](phase7/REPORT.md)

## 2026-12-07 · Phase 7 bounded Optuna framework and warning evaluation

- Added a standalone, SQLite-backed Optuna optimization framework (`phase7/optimize.py`, `phase7/config.py`, `phase7/data.py`, `phase7/evaluate.py`) capped at 12 trials per product with fixed seeds, bounded CPU threads (`n_jobs=2`), SHA-256 config compatibility checks, stale `RUNNING` recovery, 2025 holdout guard enforcement, and a pre-declared `>= 1.0%` MAE retention rule.
- Added bounded 3-hour and 6-hour warning evaluation (`phase7/warnings.py`) using fixed physical thresholds (`>400` AQI, `>250` µg/m³) and pre-declared reliability gates (`FPR <= 5.0%`, `precision >= 50.0%`), reporting precision, recall, F1, FPR, episode recall, and onset detection on the matched `366` daily and `281,788` hourly `phase3b_labeled_2024` populations.
- Executed 12 new Phase 7 regression tests (59 total across Phases 3A–7 with the holdout full-release class skipped), a 3-trial bounded smoke test per product (`3/12` retained, verifying Phase 3B benchmark reproduction and SQLite resume), and the 3h/6h warning benchmark comparison. [Phase 7 report](phase7/REPORT.md) · [Warning results](phase7/results/warning_baseline_comparison.csv)

## 2026-12-07 · Phase 3B weather integration and bounded ablation

- Joined the audited 06 UTC forecasts to Phase 3A on both product clocks for all 731 development dates. Reconciled two visually verified national AQI labels and retained issue-level source receipts and coordinate missingness.
- Compared Ridge, XGBoost and severe-weighted XGBoost on four identical chronological 2024 folds. Added four weather-family removal tests. Weather reduced unweighted XGBoost MAE by 13.4% for daily AQI and 4.9% for hourly PM₂.₅. Published annual, quarterly and seasonal scores and alert counts. [Completion report](phase3b/REPORT.md) · [Feature dictionary](phase3b/FEATURE_DICTIONARY.md)
- Published and independently audited the separate 365-day 2025 weather-only release with 700,800 rows. Added tests for the forecast windows, missing coordinates, physics, paired scoring, label reconciliation and weather-only publication.

## 2026-12-07 · Phase 2C.4 2023–2024 weather release

- Recovered three failed 06 UTC GFS issue dates from matching regional archive copies. Added guards for malformed headers, ambiguous or mistimed coordinates, and corrupt payloads. Preserved the original responses, 728 valid staged dates and provider request records.
- Published and independently audited the 731-date 2023–2024 weather release. Audited all 365 staged 2025 weather dates without scoring the holdout. [Release manifest details and recovery evidence](reports/meteorology/PROGRESS.md#phase-2c4-20232024-weather-release)

## 2026-12-07 · Phase 6C containers and reproducibility

- Added non-root FastAPI and Streamlit images with pinned runtimes, Compose readiness gates and a dataset-free synthetic demo. Trusted local 2024 replay uses a separate read-only mount configuration.
- Added development-only GitHub Actions and end-to-end checks for both forecasts, the dashboard and the 2025 holdout guard.
- Moved research history into linked documentation, brought the screenshot and benchmark results into the README quick start, and refreshed weather coverage from verified stage receipts. [Container setup](docs/CONTAINERS.md) · [Research history](docs/RESEARCH.md)

## 2026-12-06 · Phase 6B Streamlit dashboard

- Added a responsive dashboard backed by the Phase 6A API, with Delhi AQI categories, hourly Plotly forecasts, an offline station map, severe warnings and model provenance.
- Added 2024 replay controls, a labeled synthetic mode, a verified-feed requirement for live forecasts, and a comparison of published Phase 4, 5 and 5B metrics.
- Added dashboard tests, browser screenshots and local setup commands. [Dashboard walkthrough](docs/LOCAL_REPRODUCTION.md#phase-6b-streamlit-dashboard)

## 2026-12-06 · Phase 6A model serving and inference

- Added versioned Ridge, XGBoost and weighted XGBoost development artifacts for both next-day products, with feature schemas, training cutoffs and optional severe classifiers.
- Added FastAPI health, model and forecast routes, with explicit historical replay and synthetic demonstration modes. Live requests return an availability error. Added schema and missing-input checks, structured logs and serving tests.
- Reused the guarded Phase 4 training windows and kept Phase 2C.4 independent. [Setup and request examples](docs/LOCAL_REPRODUCTION.md#phase-6a-model-serving)

## 2026-12-06 · Phase 5B severe warning experiments

- Compared double-weighted XGBoost regression and binary classification with the original point forecasts and baselines. Fixed probability cutoffs using out-of-sample 2023 predictions and evaluated the existing 2024 folds at both delays. [Warning metrics and episode results](phase5b/REPORT.md)

## 2026-12-06 · Holdout access audit and development guard

- Traced the three release-integrity tests that read 2025 labels and checked the Phase 5 training and scoring path against the archived 2024 results. Added fail-closed development checks, explicit full-release access and synthetic regression tests. [Audit and final-evaluation status](phase5/HOLDOUT_AUDIT.md)

## 2026-12-06 · Phase 5 XGBoost development comparison

- Replayed both forecast products at three- and six-hour observation delays with fixed CPU XGBoost fits and verified the Phase 4 folds, baseline metrics and scoring populations.
- Published raw and physically bounded results, severe-pollution detection and false alarms, and quarterly training and validation errors. [Results and reproduction](phase5/REPORT.md)

## 2026-12-05 · Phase 4 chronological baselines

- Reconciled the two omitted visually verified national bulletin dates and checked both Phase 3A replays against their source intervals, station eligibility, calendar, lag and missing-data rules. [Audit and evidence](phase4/REPORT.md#independent-phase-3a-audit)
- Added grouped walk-forward validation, label-availability and overlap gates, training-only preprocessing, four baselines and leakage tests. Published 2024 metrics for both observation delays, including prediction coverage, season, station, horizon and severe episodes. The 2025 Phase 3A holdout scores remain unopened. [Results and reproduction](phase4/REPORT.md)

## 2026-12-05 · Phase 3A model-ready historical datasets

- Published 1,096 daily national AQI rows and 973,176 hourly station PM2.5 rows for 2023–2025, with missing outcomes retained and verified station-year boundaries enforced.
- Added a three-hour station-delay replay, a six-hour sensitivity replay, issue-aligned features, provenance manifests and regression tests. Both scenarios reproduced byte for byte. [Completion report](phase3a/PROGRESS.md) · [Feature dictionary](phase3a/FEATURE_DICTIONARY.md)

## 2026-12-05 · Phase 2D calendar release and fire pilot

- Added reproducible, issue-aligned daily and hourly calendar tables for 2023–2025, a sourced Delhi holiday ledger and tests for publication dates, Diwali, leap day, weekends, rush hour and both target windows.
- Sampled four preselected NASA FIRMS archive days across MODIS and VIIRS. Retained regional counts, fire radiative power and a directional example for optional retrospective evaluation. [Phase 2D results](phase2d/PROGRESS.md)

## 2026-12-05 · Phase 2C.4 scope and reliability

- Narrowed required weather acquisition to 1,096 IST target dates in 2023–2025. Audited 461 verified staged dates across the full archive cohort, one of which is in the revised period.
- Recovered an existing May 2022 request via an explicit validated byte range. Preserved the forecast cache and provider request records. Hardened timeout and interrupted-transfer recovery.
- Added recent-first planning, a network-free dry run and immutable releases keyed by inclusive IST target dates. Full acquisition is paused. [Revised scope and evidence](reports/meteorology/PHASE_2C4_SCOPE.md)

## 2026-12-01 · Phase 2C weather investigation and census

- Completed the bounded NOAA GFS pilot, the 2016–2025 metadata census and the 10 PM cutoff checks for both forecast windows.
- Recorded 1,770 archive-evidence dates, 19 pilot dates with validated PM-window values, and unknown historical project receipt times. Compared archived forecasts against ERA5 and Delhi airport observations. Documented the humidity discrepancy and projected regional acquisition costs.
- Rebuilt the portfolio README around the verified phase history and documented the local reproduction paths. [Census report](reports/meteorology/CENSUS_FINAL.md) · [Availability](reports/meteorology/AVAILABILITY.md)

## 2026-11-30 · Phase 2B historical releases

- Released `observations_v2` with 170 verified station-years and 1,246,107 usable PM2.5 station-hours. Preserved the 192 unresolved station-years in quarantine.
- Released `bulletin_aqi_v1` with 3,637 verified national Delhi labels and 16 national nulls. Preserved regional values separately. Reproduced both releases from cached evidence. [Final report](historical/PHASE_2B_FINAL.md) · [Pilot report](reports/phase2b/PHASE_2B.md)

## 2026-11-29 · Phase 2A clock verification

- Established the IST interval-start interpretation for 111 station-years using independent CPCB exports and a frozen verification policy.
- Rebuilt `observations_v1` from original quarter-hour observations with provenance, QC flags and IST hourly aggregation. [Phase 2A report](phase2/REPORT.md)

## Phase 1 · Forecast design before Phase 2A

- Defined a common 10 PM IST issue time for tomorrow's official Delhi 4 PM CPCB AQI and tomorrow's 24 station-level PM2.5 hourly means.
- Kept published bulletin labels, calendar-day station measurements and historical availability evidence distinct. [Phase 2A design constraints](phase2/REPORT.md#remaining-limits-and-phase-3-decision)

## 2026-11-27 · Phase 0 prototype revisions

- Reworked the station-hour feature pipeline, fitted the legacy residual PM2.5 prototype and consolidated the regression and tier classifiers into one bundle. Compared the revised pipeline against the previous live settings and persistence on matched historical hours. [Comparison](scripts/compare_benchmark.py)

## 2026-08-31 to 2026-09-07 · Phase 0 audit and warning tiers

- Corrected nowcasting, station-major split and future-weather leakage issues. Documented the weak early regression advantage over persistence and investigated tiered station alerts. [Audit and implementation history](PROJECT_STATUS.md)
