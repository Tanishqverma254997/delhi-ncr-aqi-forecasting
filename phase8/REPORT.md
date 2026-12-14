# Phase 8A · Scientific audit and configuration freeze

**Verdict, 8 December 2026 — ready for a separately authorized historical replay.** All four proposed selections passed verification on `experiment/multi-tier-alert-system`. The audit used development labels and weather-only data. The real 2025 pollution labels and scores stayed closed. This verdict concerns evaluation readiness. Predictive performance in 2025 remains unknown.

## Point forecasts

| Frozen choice | 3h MAE / RMSE | 6h MAE / RMSE | Selection evidence at 3h |
| --- | ---: | ---: | --- |
| Daily AQI · full-weather XGBoost, trial 11 | 24.494496 / 32.5257 | 26.097200 / 35.0272 | MAE improved 2.949%, RMSE fell 3.226%, and 3 of 4 quarters improved against fixed full-weather XGBoost. |
| Hourly PM₂.₅ · fixed Phase 3B full-weather XGBoost, reference trial 0 | 36.287135 / 61.3792 | 36.538327 / 61.6253 | Best trial 2 reached 36.000273 MAE and improved 3 quarters. Its 0.791% MAE gain fell short of the required 1%. |

The daily fixed comparator had MAE 25.238786 at 3h and 26.886301 at 6h. Hourly trial 2 had MAE 36.182069 at 6h. The six-hour sensitivity increased selected-model MAE by 1.602703 AQI points and 0.251192 µg/m³. The predefined decision uses the 3h comparison and permits at most 2% RMSE degradation.

## Severe warnings

| Frozen warning | Delay | Precision | Recall | F1 | False alarms / FPR | Episodes detected | Onset recall |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Daily weather Ridge | 3h | 72.2% | 76.5% | .743 | 5 / 1.43% | 7/8 | 50.0% |
| Daily weather Ridge | 6h | 63.2% | 70.6% | .667 | 7 / 2.01% | 6/8 | 37.5% |
| Hourly weighted XGBoost without mixing | 3h | 55.5% | 58.4% | .569 | 11,469 / 4.46% | 2,065/4,067 | 37.7% |
| Hourly weighted XGBoost without mixing | 6h | 54.6% | 60.0% | .572 | 12,227 / 4.75% | 2,097/4,067 | 39.9% |

Recomputing eligibility from the confusion counts and ranking eligible candidates by their lower F1 across delays reproduced both warning selections. The gate requires precision ≥50% and FPR ≤5% at both delays. Full-weather weighted hourly XGBoost caught more severe hours (60.3% and 62.0% recall) but issued 12,635 and 13,183 false alarms. Its 6h FPR reached 5.12%. Removing mixing excludes boundary-layer height, vertical gradient and ventilation. Severe training rows receive weight 2 in the hourly warning model. Daily Ridge uses equal weights.

## Audit evidence

- **Trials and provenance.** Both locked SQLite studies contained exactly 12 completed trials. The exported trial parameters and objectives matched SQLite for all 24 trials. Validation-count-weighted quarterly MAEs reproduced each objective within the CSV precision. Fresh four-fold development fits reproduced daily trial 11, hourly trial 2 and hourly reference trial 0 within the declared absolute tolerance of 0.000001. Both stored study configurations and their SHA-256 fingerprints matched configurations rebuilt from verified input releases. Study, evidence, training-release, weather-release and evaluator hashes are in the manifest.
- **Availability and chronology.** The Phase 3A snapshot anchors hourly history at the last eligible completed interval. Its latest assumed arrival never exceeded issue time in either verified development release. Daily bulletin lags apply the 24h reporting rule. Phase 3B weather uses the audited 06 UTC forecast cycle, daily six-hour elapsed and eighteen-hour future segments, and station-specific forecast hours. The evaluator uses the same feature construction. Training-only Ridge transforms and tree category vocabularies are fitted separately per delay.
- **Populations.** All 16 product/delay/quarter receipts matched Phase 4. Grouped splits purge overlapping target windows and labels still awaiting release. Scheduled physical keys and outcomes matched across delays, with 366/366 daily rows labeled and 281,788/298,656 hourly rows labeled. For the frozen year-boundary fit, 730 daily labels and 585,307 hourly labels are eligible per delay. Latest eligible daily labels became available at 16:00 IST on 31 December 2024. The hourly issue groups cleared their delays at 03:00 or 06:00 that day, before the 22:00 issuance.
- **Holdout isolation.** Default execution rejects access before opening inputs. The future authorized reader restricts Parquet to the physical 2025 target clock. A separate weather-only preflight verified the pinned weather manifest, station directory, receipts and forecast payloads, constructing 365 bulletin feature rows and 341,640 station-hour weather rows. The latter describes the weather grid. Actual pollution coverage will be measured during authorized evaluation.
- **Verification.** 35 tests passed across Phase 8, the Phase 3A feature tests, Phase 3B, Phase 4 splits and the holdout guards. Synthetic tests exercised each frozen estimator, issue-group purging, strict thresholds, episode onset, missing-label coverage, and the gated reader with an artificial calendar and a deliberately late observation.

## Interpretation and reproducibility

Historical model initialization and archive timestamps support a retrospective replay. Original publication, local receipt times and historical coordinate effective dates are unknown. Three and six hours are assumed observation delays. Prior integrity tests accessed corrected 2025 labels for provenance, and a legacy hourly prototype used overlapping 2025 dates for benchmarking. Earlier audits found no corrected holdout scores in model selection. The hourly evaluation therefore cannot establish a completely untouched validation history. [Holdout access audit](../phase5/HOLDOUT_AUDIT.md)

Feature ablations, weighting experiments and 12 Optuna trials reused four 2024 quarters. The winning development MAE can be optimistic. Daily warning recall rests on 17 severe days in eight episodes, and nearby station-hours are correlated. The predeclared gates limit selection discretion. They do not supply independent replications or uncertainty bounds.

The [frozen manifest](frozen_models.json) records ordered allowlists, estimator settings, software versions, sampled and fixed model identities, hashes, eligibility cutoffs, severe weights and thresholds. Reproduction uses the pinned environment, two CPU threads and seed 42. The future evaluator verifies the [freeze digest](freeze.sha256) and normalized source/protocol hashes before opening evaluation inputs. The [historical protocol and PowerShell commands](PROTOCOL.md) specify the frozen comparisons and release procedure. No historical evaluation or serving deployment was performed.
