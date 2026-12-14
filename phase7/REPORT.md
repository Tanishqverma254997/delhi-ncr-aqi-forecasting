# Phase 7 · Bounded Optuna Optimization & Warning Model Evaluation

**8 December 2026 IST · Development verification.** Phase 7 runs on `experiment/multi-tier-alert-system`. SQLite studies and generated files for this implementation live under `phase7/results_multi_tier/`. The source checkpoints under `phase7/results/studies/` were copied with SQLite's backup API and left intact. Each active study starts with three completed trials and nine remaining slots. All modeling and scoring used the 2023–2024 development period.

---

## 1. Verified Starting Benchmarks (Phase 3B)

The [Phase 3B development CSV](../phase3b/results/development_metrics.csv) records weather XGBoost MAE of **25.23878562 AQI points** and **36.28713523 µg/m³**. Daily weather Ridge severe recall was **76.470588%**, and hourly weighted weather XGBoost severe recall was **60.315455%**. The fixed reference checks compare MAE and recall within `1e-6` and require exact false-positive counts.

| Product | Model & inputs | Overall MAE | Overall RMSE | Severe recall | Precision | F1 | False alarms (FPR) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Daily AQI | Weather XGBoost (`weather`) | **25.24** | 33.61 | 29.4% (5/17) | 83.3% | 0.435 | 1 (0.29%) |
| Daily AQI | Challenger XGBoost (`without_wind`) | 25.31 | **32.84** | 41.2% (7/17) | 100.0% | 0.583 | 0 (0.00%) |
| Daily AQI | Weather Ridge (`weather`) | 27.05 | 34.75 | **76.5%** (13/17) | 72.2% | **0.743** | 5 (1.43%) |
| Hourly PM₂.₅ | Weather XGBoost (`weather`) | **36.29** | 61.38 | 48.2% | 60.0% | 0.535 | 7,884 (3.06%) |
| Hourly PM₂.₅ | Challenger XGBoost (`without_mixing`) | **36.19** | **61.14** | 46.8% | 62.5% | 0.535 | 6,884 (2.68%) |
| Hourly PM₂.₅ | Weighted Weather XGBoost (`weather`) | 37.37 | 61.41 | **60.3%** | 53.9% | **0.570** | 12,635 (4.91%) |

---

## 2. Bounded Optuna Search Design & Justifications

### Trial Budget, Sampler, and Persistence

- **Hard trial cap:** **12 trials per forecasting product**, including any retained smoke-test trials (`MAX_TRIALS_PER_PRODUCT = 12`). Trials 0 and 1 are seeded as the fixed Phase 3B `weather` and ablation challenger (`without_wind` / `without_mixing`) anchor trials; Trials 2–11 explore the search space.
- **Sampler and CPU:** TPE uses four startup trials, seed 42 plus the number of previously started trials, and two CPU threads by default. Resuming reconstructs the sampler from persisted trials and a new seed. Suggestions after a resume can differ from an uninterrupted run. Record the Optuna and XGBoost versions, thread count, and run boundaries when reproducing a study.
- **Checkpoints:** Optimization and shortlist evaluation acquire the same nonblocking OS lock per study. Closing the process releases the lock. The lock file can stay on disk. Existing queued references are reused. Any stale `RUNNING` trial becomes `FAIL` and consumes a slot, as does a trial interrupted with Ctrl+C during fitting. Resume exports the parameter, fold, runtime, and failure records from SQLite.
- **Compatibility:** Both the stored configuration JSON and its SHA-256 must match the expected configuration, including the pinned development source hashes, minimization direction, fold protocol, search space, and objective. Optimization can repair missing metadata only when the study has no trials and any metadata already present matches.

### Search Spaces & Rationale

Fixed across all trials: `objective="reg:squarederror"`, `tree_method="hist"`, `max_bin=128`, `n_jobs=2`, `enable_categorical=True`, `random_state=42`. Keeping squared-error loss avoids collapsing right-tail extreme predictions (which L1/absolute loss suppresses at the median) and keeps comparisons directly comparable to Phase 3B/5.

| Product | Parameter | Search range / choices | Phase 3B anchor | Why this range is bounded & defensible |
| --- | --- | --- | --- | --- |
| `daily_aqi` | `feature_set` | `{"weather", "without_wind"}` | `"weather"` | Tests full weather vs Phase 3B wind-removal challenger (lower RMSE & 0 FP). |
| `daily_aqi` | `max_depth` | int `[2, 4]`, step `1` | `2` | Training folds only have 364–638 rows; depth > 4 risks memorizing individual days. |
| `daily_aqi` | `min_child_weight` | int `[4, 24]`, step `4` | `8` | Prevents leaf rules from fitting tiny groups of <4–24 days. |
| `daily_aqi` | `learning_rate` | log float `[0.02, 0.10]` | `0.05` | Gentle shrinkage around 0.05 stabilizes small-sample boosting. |
| `daily_aqi` | `n_estimators` | int `[80, 280]`, step `40` | `160` | Covers smaller regularized ensembles and slower-learning 280-tree ensembles without bloat. |
| `daily_aqi` | `subsample` | float `[0.7, 1.0]`, step `0.1` | `1.0` | Row subsampling reduces fold-to-fold variance on small daily histories. |
| `daily_aqi` | `colsample_bytree` | float `[0.7, 1.0]`, step `0.1` | `1.0` | Decorrelates collinear 24h pollution summaries and elapsed/future weather features. |
| `daily_aqi` | `reg_lambda` | log float `[1.0, 20.0]` | `5.0` | L2 leaf penalty prevents large weights on outlier pollution days. |
| `hourly_pm25` | `feature_set` | `{"weather", "without_mixing"}` | `"weather"` | Tests full weather vs Phase 3B mixing-removal challenger (lower MAE & 1,000 fewer FPs). |
| `hourly_pm25` | `max_depth` | int `[3, 6]`, step `1` | `4` | 303k–513k rows allow deeper station × lead × weather interactions while bounding CPU time. |
| `hourly_pm25` | `min_child_weight` | int `[32, 192]`, step `32` | `64` | Consecutive hours and nearby stations are strongly autocorrelated, so effective sample size is much smaller than raw row count. |
| `hourly_pm25` | `learning_rate` | log float `[0.03, 0.12]` | `0.05` | Balanced step-size window around 0.05 for large-table histogram boosting. |
| `hourly_pm25` | `n_estimators` | int `[80, 240]`, step `40` | `160` | Keeps 4-fold trial runtime ~16–40s on CPU without excessive tree growth. |
| `hourly_pm25` | `subsample` | float `[0.7, 1.0]`, step `0.1` | `1.0` | Prevents multi-hour smog runs from dominating tree splits. |
| `hourly_pm25` | `colsample_bytree` | float `[0.7, 1.0]`, step `0.1` | `1.0` | Reduces reliance on single redundant PM₂.₅ lag/rolling features. |
| `hourly_pm25` | `reg_lambda` | log float `[1.0, 20.0]` | `5.0` | Stabilizes leaf predictions in high-concentration tail splits. |

---

## 3. Evaluation Methodology, Retention Gate, and Safeguards

- **Chronological expanding folds:** Preserves the exact four 2024 quarterly validation folds (`Q1`–`Q4`) from `phase4.design.folds`, purging any prior issue whose target window has not ended and cleared its reporting delay (`24h` bulletin, `3h` or `6h` station monitor) before the quarter's first `22:00 IST` issue. Fold receipts are verified field by field against `phase4/results/folds.csv`.
- **Matched scoring population (`phase3b_labeled_2024`):** Every trial and evaluated model predicts 100% of scheduled 2024 targets (`366` daily rows; `298,656` hourly station-hours across 34 stations) and scores on the exact matched labeled population: **`366` daily labels** and **`281,788` hourly labels**. (Note: Earlier Phase 4–5B comparisons used a smaller `265,994`-hour subset where deterministic persistence rules also existed; Phase 7 verifies the scheduled and labeled counts and compares physical target keys and outcomes between delays.)
- **6-hour delay weather integration:** For `delay=6`, [data.py](data.py) loads `phase4.design.development_data(product, 6)` (`phase3a_v1_delay6h`) and performs a validated 1-to-1 join of the audited Phase 3B GFS weather features. The join verifies matching keys, target clocks, labels and hourly coordinates. It checks daily weather windows and the hourly lead and missingness rules.
- **2025 holdout & leakage protection:** All parquet loads pass through `phase3a.access.read_development_table` and `require_development_targets`, failing closed before preprocessing, Optuna trial execution, or scoring if any 2025 target row appears. Category vocabularies (`encode_categories`) and Ridge medians/scaling (`ridge_pipeline`) are fitted strictly on training folds.
- **Pre-declared model-retention rule (`RETENTION_RULE`):** Retain the original fixed Phase 3B `weather` XGBoost model unless the best Optuna candidate achieves:
  1. **>= 1.0% relative MAE reduction** on 2024 development data (i.e., `<= 24.99` AQI points daily, `<= 35.92` µg/m³ hourly), **AND**
  2. **<= 2.0% relative RMSE degradation** (guards against sacrificing tail error for small MAE gains), **AND**
  3. **Improvement in at least 2 of 4 validation quarters** (guards against single-quarter overfitting).

---

## 4. Warning Model Evaluation (Pre-Declared Criteria & 3h / 6h Observed Results)

### Pre-Declared Warning-Selection Criteria

Defined in [config.py](config.py) (`WARNING_CRITERIA`) before scoring candidates:

- **Physical severity definitions:** Daily national AQI `> 400`; hourly station PM₂.₅ `> 250` µg/m³.
- **Zero 2024 threshold tuning:** With only **17 severe AQI days across 8 observed episodes** in 2024 (one day shifts daily recall by ~5.9 percentage points), sweeping alert cutoffs on 2024 risks severe overfitting. All warning comparisons use the fixed experimental thresholds without post-hoc threshold tuning.
- **Operational reliability gates:** Must satisfy **false-positive rate `<= 5.0%`** (prevents chronic alert fatigue) and **precision `>= 50.0%`** (at least half of issued severe warnings reflect true severe outcomes).
- **Ranking among compliant models:** Highest **F1**, breaking ties by **episode recall** (`episodes_detected / episodes_scored`), **onset recall** (catching the *first* target of each severe episode), and overall **severe recall**. The cross-delay selection considers only candidates that qualify at both delays, ranking by the lower F1 and then by the lower values of the same tie-break metrics. Exact ties use ascending candidate ID. If no candidate qualifies, the selection is null.

### Observed 2024 Warning Comparison (`phase3b_labeled_2024`)

The tables show the original fixed-model warning comparison on the matched 2024 development population. Selection labels in each row are specific to that delay. [Detailed warning metrics](results/warning_baseline_comparison.csv)

#### Daily Delhi AQI (366 scored days · 17 severe days · 8 independent episodes)

| Delay | Candidate | MAE | Precision | Recall | F1 | False alarms (FPR) | Episodes detected | Onset recall | PR-AUC | Gate (`<=5%` FPR, `>=50%` P) |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| 3h | **`weather_ridge`** (selected) | 27.05 | 72.2% | **76.5%** (13/17) | **0.743** | 5 (1.43%) | **7/8 (87.5%)** | **4/8 (50.0%)** | **0.825** | Pass |
| 3h | `without_wind_xgboost` | 25.31 | **100.0%** | 41.2% (7/17) | 0.583 | 0 (0.00%) | 4/8 (50.0%) | 3/8 (37.5%) | 0.739 | Pass |
| 3h | `weather_weighted_xgboost` | 25.63 | 77.8% | 41.2% (7/17) | 0.538 | 2 (0.57%) | 5/8 (62.5%) | 3/8 (37.5%) | 0.632 | Pass |
| 3h | `weather_xgboost` | **25.24** | 83.3% | 29.4% (5/17) | 0.435 | 1 (0.29%) | 5/8 (62.5%) | 3/8 (37.5%) | 0.567 | Pass |
| 6h | **`weather_ridge`** (selected) | 27.58 | 63.2% | **70.6%** (12/17) | **0.667** | 7 (2.01%) | **6/8 (75.0%)** | **3/8 (37.5%)** | **0.795** | Pass |
| 6h | `weather_weighted_xgboost` | **26.61** | **100.0%** | 41.2% (7/17) | 0.583 | 0 (0.00%) | 5/8 (62.5%) | 2/8 (25.0%) | 0.726 | Pass |
| 6h | `without_wind_xgboost` | 26.98 | 100.0% | 23.5% (4/17) | 0.381 | 0 (0.00%) | 3/8 (37.5%) | 2/8 (25.0%) | 0.692 | Pass |
| 6h | `weather_xgboost` | 26.89 | 75.0% | 17.6% (3/17) | 0.286 | 1 (0.29%) | 3/8 (37.5%) | 2/8 (25.0%) | 0.622 | Pass |

*Leave-one-episode-out daily recall ranges (`weather_ridge`):* `69.2%–81.3%` at 3h; `61.5%–75.0%` at 6h. Why Ridge outperforms XGBoost on daily severe warnings: linear Ridge can extrapolate past `>400` AQI when pollution and stagnant weather predictors peak, whereas tree leaves average training observations and systematically underpredict rare extreme days (severe bias `-49.2` at 3h and `-54.8` at 6h for `weather_xgboost`, vs `+1.8` and `-8.9` for `weather_ridge`).

#### Hourly Station PM₂.₅ (281,788 labeled hours · 24,536 severe hours · 4,067 station episodes)

| Delay | Candidate | MAE | Precision | Recall | F1 | False alarms (FPR) | Episodes detected | Onset recall | PR-AUC | Gate (`<=5%` FPR, `>=50%` P) |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| 3h | **`weather_weighted_xgboost`** (selected) | 37.37 | 53.9% | **60.3%** | **0.570** | 12,635 (4.91%) | **2,148 / 4,067 (52.8%)** | **39.7%** | 0.606 | Pass |
| 3h | `without_mixing_weighted_xgboost` | 37.21 | 55.5% | 58.4% | 0.569 | 11,469 (4.46%) | 2,065 / 4,067 (50.8%) | 37.7% | **0.616** | Pass |
| 3h | `without_mixing_xgboost` | **36.19** | **62.5%** | 46.8% | 0.535 | **6,884 (2.68%)** | 1,661 / 4,067 (40.8%) | 26.1% | 0.606 | Pass |
| 3h | `weather_xgboost` | 36.29 | 60.0% | 48.2% | 0.535 | 7,884 (3.06%) | 1,686 / 4,067 (41.5%) | 27.1% | 0.584 | Pass |
| 3h | `weather_ridge` | 39.89 | 58.3% | 43.9% | 0.501 | 7,713 (3.00%) | 1,350 / 4,067 (33.2%) | 23.8% | 0.572 | Pass |
| 6h | **`without_mixing_weighted_xgboost`** (selected) | 37.91 | 54.6% | 60.0% | **0.572** | 12,227 (4.75%) | **2,097 / 4,067 (51.6%)** | **39.9%** | **0.606** | Pass |
| 6h | `weather_xgboost` | **36.54** | 60.9% | 48.3% | 0.539 | 7,601 (2.95%) | 1,688 / 4,067 (41.5%) | 27.1% | 0.581 | Pass |
| 6h | `without_mixing_xgboost` | 36.67 | **62.5%** | 46.2% | 0.531 | **6,798 (2.64%)** | 1,612 / 4,067 (39.6%) | 26.3% | 0.602 | Pass |
| 6h | `weather_ridge` | 40.67 | 57.8% | 43.1% | 0.494 | 7,713 (3.00%) | 1,332 / 4,067 (32.8%) | 23.9% | 0.563 | Pass |
| 6h | `weather_weighted_xgboost` | 37.97 | 53.6% | **62.0%** | 0.575 | 13,183 (**5.12%**) | 2,190 / 4,067 (53.8%) | 41.6% | 0.600 | **Fail** (`FPR > 5%`) |

**Key warning finding:** At `delay=3h`, `weather_weighted_xgboost` barely satisfies the `5.0%` false-positive ceiling (`4.91%`, `12,635` false alarms), whereas at `delay=6h`, degraded pollution recency pushes its false positives to `13,183` (**`5.12%` FPR**), failing the pre-declared reliability gate. Dropping GFS boundary-layer/gradient mixing features (`without_mixing_weighted_xgboost`) cuts false alarms by 956–1,166 hours, passes the `<= 5.0%` gate at **both** delays (`4.46%` at 3h, `4.75%` at 6h), preserves ~60% severe recall, and matches or leads PR-AUC (`0.616` at 3h, `0.606` at 6h).

---

The cross-delay ranking selects **weather Ridge** for daily AQI (minimum F1 0.667) and **weighted XGBoost without mixing** for hourly PM₂.₅ (minimum F1 0.569). These warning choices use fixed development thresholds. The available historical receipt times are unknown, so the two delays remain replay assumptions.

## 5. Bounded checkpoint verification

- SQLite integrity checks and full logical dumps matched after copying. Trial IDs 0–2, parameters, scores, and study metadata were preserved for both products. The six source trials remain `COMPLETE`. The stored JSON and SHA-256 matched the expected configuration after rehashing the pinned inputs. The digest was `c28369d82b3705d54dcfdfdcffbb064c86316dbb7bca88cc5f0e415bae61009a` for daily AQI and `c1cace38a432a0edcbcb96a49e8618efb44f6d459c396f079f98e1eaa28938a2` for hourly PM₂.₅.
- **30 focused tests passed.** The suite covers holdout access, temporal leakage and label availability, process-lock contention, queued reference deduplication, interrupted trials, partial initialization, incompatible metadata, budgets, finite objectives, matched populations, sample weights, and no qualified warning model.
- A study needs all 12 trial slots to reach a terminal state and a successfully recalculated candidate at the optimization delay before the shortlist can authorize a final point-model selection. Both delay evaluations must finish. Failed or pruned attempts consume budget and are reported. The three retention gates apply at 3h. The 6h comparison reports sensitivity.

### Current preliminary point-model results

| Product | Delay | Fixed MAE / RMSE | Trial 2 MAE / RMSE |
| --- | --- | ---: | ---: |
| Daily AQI | 3h | 25.2388 / 33.6100 | 24.6823 / 31.9595 |
| Daily AQI | 6h | 26.8863 / 36.3273 | 25.9208 / 34.0302 |
| Hourly PM₂.₅ | 3h | 36.2871 / 61.3792 | 36.0003 / 61.0260 |
| Hourly PM₂.₅ | 6h | 36.5383 / 61.6253 | 36.1821 / 61.0431 |

Daily AQI trial 2 MAE changed by +1.2385 from 3h to 6h (fixed model +1.6475). Hourly PM₂.₅ trial 2 MAE changed by +0.1818 from 3h to 6h (fixed model +0.2512).

Trial 2 reproduced its stored 3h objective within `1e-6` for each product. Both studies have three completed trials and the shortlist marked them preliminary. The warning ranking was verified from the fixed-candidate scores produced by the same shortlist replay.

## 6. PowerShell commands

Run from the repository root. Use the existing pinned Phase 3A environment or install [Phase 7 requirements](requirements.txt) into a Python environment.

```powershell
$py = ".\data\experimental\phase3a_env\Scripts\python.exe"

# 1. Daily AQI. Repeat the same command to resume.
& $py -B -m phase7.optimize --product daily_aqi --max-trials 12 --n-jobs 2

# 2. Hourly PM2.5. Repeat the same command to resume.
& $py -B -m phase7.optimize --product hourly_pm25 --max-trials 12 --n-jobs 2

# 3. Shortlist, objective parity, and 3h/6h sensitivity.
& $py -B -m phase7.evaluate --products daily_aqi hourly_pm25 --n-jobs 2

# 4. Fixed warning candidates and cross-delay selection.
& $py -B -m phase7.warnings --products daily_aqi hourly_pm25 --n-jobs 2

# 5. Focused development-only regression tests.
& $py -B -m unittest phase7.test_phase7 phase5.test_holdout_access phase4.test_phase4.SplitTests -v
```

The shortlist writes `selection_decision.json`, `shortlist_metrics.csv`, `shortlist_fold_metrics.csv`, `warning_comparison.csv`, and `folds.csv`. Warning evaluation writes `warning_selection_summary.json` and `warning_baseline_comparison.csv`. All generated files go under `phase7/results_multi_tier/` by default. The source files stay under `phase7/results/`. To resume the same trials from another checkout, transfer the compatible SQLite checkpoints into that checkout's `phase7/results_multi_tier/studies/`.

## 7. Interview Defense Quick Reference (Plain-English Summary)

- **Why cap Optuna at 12 trials instead of 100+?** Because we only have one development validation year (2024) with 366 daily targets and 8 severe AQI episodes. Searching hundreds of configurations overfits to 2024 noise and risks worse performance on unseen 2025 data. With a compact 8-parameter space and `n_startup_trials=4`, 12 trials cover both fixed references and focused Bayesian exploration without p-hacking.
- **Why chronological expanding folds instead of k-fold CV?** Time series cannot leak future weather or future pollution regimes into earlier predictions. Expanding folds simulate real operational forecasting: before each 2024 quarter begins, we freeze all preprocessing and fit only on earlier observations whose labels had already cleared reporting delays.
- **Why keep Ridge for daily severe warnings when XGBoost has lower MAE?** Tree ensembles predict weighted averages of training leaf targets, so they never extrapolate above the highest training cluster—pulling extreme `>400` AQI spikes downward (`-49` AQI severe bias). Ridge's linear combination extrapolates smoothly into severe events (`76.5%` recall at 3h, `7/8` episodes detected).
- **Why require a >= 1% MAE gain and >= 2/4 quarters improved to replace the fixed model?** A tiny gain (e.g., `0.2%`) on one year can easily be random noise from a single storm or Diwali night. The retention gate protects a verified, simpler baseline against brittle micro-optimizations.
- **Why evaluate at both 3-hour and 6-hour delays?** Historical CPCB receipt timestamps are unknown. Testing 6-hour sensor delays exposes fragility: `weather_weighted_xgboost` passes the `<= 5%` false-alarm gate at 3h (`4.91%` FPR) but fails at 6h (`5.12%`), whereas removing mixing predictors (`without_mixing_weighted_xgboost`) stays under `5%` at both delays.
