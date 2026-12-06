# Phase 5 · XGBoost versus the Phase 4 baselines

XGBoost had the lowest overall 2024 MAE and RMSE for both products at both observation delays. It detected only 3 of 17 severe AQI days at either delay and underpredicted every severe day. For hourly PM2.5, it missed more severe station-hours than same-clock persistence, with fewer false alarms. These results support keeping XGBoost in the point-forecast comparison while leaving severe-warning model selection open.

## Overall performance and coverage

MAE is the typical absolute miss. RMSE gives more weight to large misses. Higher R² means the forecasts explain more of the observed variation. Bias is prediction minus observation. Errors and bias are in AQI points for the bulletin and µg/m³ for hourly PM2.5.

| Product | Delay | Model | MAE | RMSE | R² | Bias |
|---|---:|---|---:|---:|---:|---:|
| Daily AQI | 3 h | Phase 4 ridge | 31.98 | 41.94 | 0.839 | +17.08 |
| Daily AQI | 3 h | Bounded ridge | 31.10 | 39.40 | 0.858 | +16.19 |
| Daily AQI | 3 h | XGBoost | **29.14** | **36.83** | **0.876** | +1.42 |
| Daily AQI | 6 h | Phase 4 ridge | 33.29 | 45.31 | 0.812 | +15.82 |
| Daily AQI | 6 h | Bounded ridge | 32.43 | 41.86 | 0.840 | +14.95 |
| Daily AQI | 6 h | XGBoost | **31.04** | **40.45** | **0.850** | +4.10 |
| Hourly PM2.5 | 3 h | Phase 4 ridge | 41.02 | 64.76 | 0.596 | +1.16 |
| Hourly PM2.5 | 3 h | Bounded ridge | 40.95 | 64.70 | 0.596 | +1.23 |
| Hourly PM2.5 | 3 h | XGBoost | **38.32** | **64.41** | **0.600** | −3.20 |
| Hourly PM2.5 | 6 h | Phase 4 ridge | 41.86 | 65.99 | 0.580 | +1.78 |
| Hourly PM2.5 | 6 h | Bounded ridge | 41.79 | 65.97 | 0.580 | +1.84 |
| Hourly PM2.5 | 6 h | XGBoost | **38.70** | **64.50** | **0.599** | −2.18 |

XGBoost and ridge each predicted all 366 scheduled days and all 298,656 scheduled station-hours at both delays. That gives 100% prediction coverage on the 366 daily and 281,788 hourly labeled rows. Hourly common scoring still uses 265,994 rows because some original baselines had missing inputs. The CSV includes all four original baselines, the raw and bounded model outputs, and results by quarter, season, lead, station and severity. [Full metrics and coverage](results/development_metrics.csv)

**Physical bounds.** The bounded forecasts use the same already-fitted models. A daily forecast below zero or above 500 is set to the nearest end of the AQI scale. An hourly concentration below zero is set to zero. Hourly PM2.5 has no upper cap. Every 2024 XGBoost forecast was already within its bounds, so raw and bounded validation scores are identical. Bounding ridge changed 4 and 3 daily outputs above 500 and 3,089 and 3,172 negative hourly outputs at the three- and six-hour delays. The daily correction substantially lowered ridge's severe error. The severe alert decisions stayed the same because both alert thresholds are inside the bounds. [Counts of out-of-range forecasts](results/severe_alerts.csv)

## Severe pollution and false alarms

An alert means the point forecast exceeds 400 AQI or 250 µg/m³ hourly PM2.5, using Phase 4's strict thresholds. Recall counts how many measured severe targets were flagged. The false-positive rate is the share of measured non-severe targets that triggered alerts. Bias on severe targets shows how far peaks were missed on average, including peaks that crossed the alert threshold.

| Product | Delay | Model | Severe MAE | Severe bias | Severe recall | False alarms (rate) |
|---|---:|---|---:|---:|---:|---:|
| Daily AQI | 3 h | Bounded ridge | 37.33 | +4.13 | 13/17 (76.5%) | 6 (1.72%) |
| Daily AQI | 3 h | XGBoost | 49.67 | −49.67 | 3/17 (17.6%) | 0 (0.00%) |
| Daily AQI | 6 h | Bounded ridge | 41.80 | −6.14 | 11/17 (64.7%) | 7 (2.01%) |
| Daily AQI | 6 h | XGBoost | 51.08 | −51.08 | 3/17 (17.6%) | 0 (0.00%) |
| Hourly PM2.5 | 3 h | Same-clock persistence | 132.08 | −68.10 | 53.6% | 11,032 (4.55%) |
| Hourly PM2.5 | 3 h | Ridge | 123.53 | −110.85 | 42.0% | 6,698 (2.76%) |
| Hourly PM2.5 | 3 h | XGBoost | 129.78 | −125.41 | 39.5% | 5,133 (2.12%) |
| Hourly PM2.5 | 6 h | Same-clock persistence | 132.82 | −69.91 | 53.1% | 11,212 (4.63%) |
| Hourly PM2.5 | 6 h | Ridge | 126.33 | −112.89 | 40.7% | 6,650 (2.74%) |
| Hourly PM2.5 | 6 h | XGBoost | 127.42 | −122.26 | 42.3% | 5,658 (2.33%) |

The 17 severe AQI days came from eight episodes. Each missed or detected day moves recall by about 5.9 percentage points. Latest-bulletin persistence detected 8 of 17 and produced nine false alarms under both delays. XGBoost issued three severe daily forecasts at each delay, and all three corresponded to severe days.

The hourly comparison scored 23,628 severe and 242,366 non-severe station-hours. XGBoost underpredicted 91.6% and 90.1% of severe hours at the two delays. It detected 573 fewer severe hours than ridge at three hours and 365 more at six hours. Averaging within each severe episode and then giving all 3,944 scored station episodes equal weight gives XGBoost MAEs of 112.76 and 111.40 µg/m³, compared with ridge's 113.68 and 114.70. The different results show how giving long episodes more weight changes the comparison. [Alert counts and rates](results/severe_alerts.csv) · [Episode metrics](results/development_metrics.csv)

## Training versus validation

Training errors come from the eligible labeled rows the model fitted. Validation errors use the Phase 4 paired rows in the following quarter. Each cell shows XGBoost's training MAE and the resulting validation MAE. The CSV includes MAE, RMSE, R² and bias for both model families and both output variants, with counts and error gaps for each quarter.

| Validation quarter | Daily AQI, 3 h | Daily AQI, 6 h | Hourly PM2.5, 3 h | Hourly PM2.5, 6 h |
|---|---:|---:|---:|---:|
| Q1 | 19.88 → 30.86 | 20.83 → 33.43 | 30.25 → 45.47 | 30.08 → 45.79 |
| Q2 | 21.04 → 28.79 | 22.97 → 27.48 | 32.69 → 28.33 | 32.41 → 28.42 |
| Q3 | 21.84 → 24.76 | 22.96 → 29.65 | 32.07 → 16.11 | 32.04 → 16.59 |
| Q4 | 21.10 → 32.14 | 22.54 → 33.57 | 29.98 → 61.60 | 30.01 → 62.25 |

Daily training MAE was consistently lower than validation MAE. In Q2, XGBoost fit the history better than ridge and had higher validation MAE at both delays. Hourly Q4 MAE increased by 31.62–32.23 µg/m³ from training to validation for XGBoost and by 27.87–28.73 for ridge. At three hours, XGBoost also had higher Q4 validation RMSE than ridge (95.72 versus 94.24 µg/m³). These gaps flag potential overfitting or difficulty transferring to a later pollution season. Because the training history and each validation quarter have different mixes of pollution levels and coverage, the gaps alone cannot tell how much is due to overfitting. [Quarterly fit metrics](results/fit_metrics.csv)

## How the comparison works

Both products use the four 2024 chronological validation quarters from Phase 4. Each fit uses the expanding history of labels available before the quarter's first issue. All targets for an issue stay together, and the same overlap and label-delay checks apply. The three-hour and six-hour station-delay replays train separately. The daily bulletin label keeps its 24-hour availability delay in both replays. The evaluator loads target rows dated 2023–2024 only. [Phase 4 fold boundaries](../phase4/results/folds.csv)

Each product keeps the same rows scored in Phase 4. A labeled row qualifies when all four original baselines predicted it in both delay scenarios. This gives 366 daily and 265,994 hourly targets. Coverage uses a separate denominator of all labeled targets, including the hourly targets excluded from paired scoring. The evaluator checks that every new forecast covers the fixed paired rows, then verifies the full set of baseline metrics and fold receipts against the published files before writing results. [Phase 4 scoring and coverage](../phase4/REPORT.md#overall-errors-and-prediction-coverage)

XGBoost fits a series of small decision trees. Each tree tries to correct some of the previous trees' errors. The model uses the same 30 issue-time pollution and calendar predictors as ridge. It treats station, season and weekday as categories and lead as a number. Category names come from that fold's training rows. Unseen categories and missing numeric readings follow the tree's learned missing-value path. Weather and retrospective fire data are excluded. [Phase 3A feature dictionary](../phase3a/FEATURE_DICTIONARY.md) · [XGBoost categorical inputs](https://xgboost.readthedocs.io/en/stable/tutorials/categorical.html)

| Setting | Daily AQI | Hourly PM2.5 | Reason |
|---|---:|---:|---|
| Trees and learning rate | 160 at 0.05 | 160 at 0.05 | Each tree makes a small correction. The fixed tree count bounds training time. |
| Maximum tree depth | 2 | 4 | The daily model starts with only 364 labels. The larger hourly sample supports more interactions between stations, leads and pollution history. |
| Minimum child weight | 8 | 64 | Under unweighted squared-error loss this requires at least this many examples per child. It discourages rules built on tiny groups of observations. |
| Leaf weight penalty | 5 | 5 | Reduces the size of each tree's corrections. |
| Training method | CPU histograms, 128 bins, two threads | Same | Groups nearby numeric values into bins so the model can search for splits efficiently. |

The loss squares the forecast error, giving large misses extra weight. It still rewards forecasts that are close on average across all pollution levels, so severe-day recall is measured separately. One configuration per product was specified before the run and reused in both latency scenarios. Validation labels enter scoring after fitting. There was no early stopping, parameter search, seasonal calibration or warning-threshold tuning. [XGBoost parameter reference](https://xgboost.readthedocs.io/en/stable/parameter.html)

## Reproduce

Use the existing Phase 3A environment from the project root with the pinned, local feature releases and accepted observation partitions used in Phase 4. The evaluation writes only aggregate CSVs to `phase5/results/`.

```powershell
$phase5Py = ".\data\experimental\phase3a_env\Scripts\python.exe"
& $phase5Py -m pip install -r phase5/requirements.txt
& $phase5Py -B -m unittest phase5.test_phase5 phase5.test_holdout_access phase4.test_phase4 phase3a.test_phase3a -v
& $phase5Py -B -m phase5.evaluate
```

The initial regression command included three Phase 3A release-integrity tests that read 2025 labels. The recorded tests returned pass results. The 2024 model comparison used development data only. The reproduction command now skips full-release tests by default. [Holdout exception, safeguards and final-evaluation status](HOLDOUT_AUDIT.md)

The original development-only run passed 25 tests. The subsequent holdout audit ran its own no-fit regression checks. A repeat of the original comparison took about 9 minutes 24 seconds locally and reproduced all three CSVs byte for byte.
