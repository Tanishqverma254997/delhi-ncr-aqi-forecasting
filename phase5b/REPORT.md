# Phase 5B · Severe pollution warning experiments

Giving severe training outcomes twice the weight improved recall over the original XGBoost at both delays. For daily AQI, bounded ridge still led on F1 and episode detection. For hourly PM2.5, the earlier classifier cutoff detected about 95% of severe hours and warned on about one in four non-severe hours. The results leave warning model selection open pending weather integration and subsequent evaluation.

## Daily Delhi AQI

The 366 scored days contained **17 severe days in eight episodes**. The earlier threshold trial selected 0.50 at each delay because every candidate had zero F1. The auxiliary classifier had seen just three severe training days and detected none of the 12 severe days in the threshold block. The 2024 classifier rows below therefore represent both cutoff rules.

| Delay | Model | Precision | Recall | F1 | PR-AUC | False alarms (rate) | Severe bias | Overall MAE | Episodes detected |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 3 h | Latest-bulletin persistence | 47.1% | 47.1% | 0.471 | 0.427 | 9 (2.58%) | −38.94 | 38.14 | 4/8 |
| 3 h | Bounded ridge | 68.4% | 76.5% | 0.722 | 0.819 | 6 (1.72%) | +4.13 | 31.10 | 7/8 |
| 3 h | Original XGBoost | 100.0% | 17.6% | 0.300 | 0.775 | 0 (0.00%) | −49.67 | 29.14 | 2/8 |
| 3 h | Weighted XGBoost | 100.0% | 29.4% | 0.455 | 0.758 | 0 (0.00%) | −45.24 | 28.73 | 2/8 |
| 3 h | Classifier at 0.50 | 75.0% | 17.6% | 0.286 | 0.648 | 1 (0.29%) | — | — | 2/8 |
| 6 h | Latest-bulletin persistence | 47.1% | 47.1% | 0.471 | 0.427 | 9 (2.58%) | −38.94 | 38.14 | 4/8 |
| 6 h | Bounded ridge | 61.1% | 64.7% | 0.629 | 0.737 | 7 (2.01%) | −6.14 | 32.43 | 6/8 |
| 6 h | Original XGBoost | 100.0% | 17.6% | 0.300 | 0.719 | 0 (0.00%) | −51.08 | 31.04 | 3/8 |
| 6 h | Weighted XGBoost | 80.0% | 47.1% | 0.593 | 0.723 | 2 (0.57%) | −44.38 | 30.31 | 5/8 |
| 6 h | Classifier at 0.50 | 100.0% | 5.9% | 0.111 | 0.634 | 0 (0.00%) | — | — | 1/8 |

Errors are in AQI points. At three hours, weighting flagged five severe days instead of three, all within the same two detected episodes. At six hours it flagged eight days and detected five episodes. The weighted model warned on **one of eight onsets** at either delay. Removing one episode at a time gives weighted-model recall ranges of **15.4–33.3%** and **33.3–53.8%**. The corresponding ridge ranges are **69.2–81.3%** and **58.3–68.8%**. Fourteen severe days came from Q4, and Q2 and Q3 had none. These few episodes limit how broadly the observed differences can generalize. [Daily and quarterly metrics](results/development_metrics.csv)

## Hourly station PM2.5

The paired population contained **23,628 severe and 242,366 non-severe station-hours**. It represented 3,944 of 4,067 observed station episodes. The earlier threshold trial selected 0.05 at each delay, the lowest candidate. It detected 9.3% and 7.0% of severe hours in the earlier block. With the 2024 refits it detected 95.2% and 94.7%, alongside 60,471 and 59,453 false alarms. The different training histories and evaluation periods limit the transfer of that cutoff.

| Delay | Model | Precision | Recall | F1 | PR-AUC | False alarms (rate) | Severe bias | Overall MAE | Episodes detected |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 3 h | Same-clock persistence | 53.5% | 53.6% | 0.535 | 0.545 | 11,032 (4.55%) | −68.10 | 43.21 | 2,149/3,944 |
| 3 h | Bounded ridge | 59.7% | 42.0% | 0.493 | 0.562 | 6,698 (2.76%) | −110.85 | 40.95 | 1,241/3,944 |
| 3 h | Original XGBoost | 64.5% | 39.5% | 0.490 | 0.570 | 5,133 (2.12%) | −125.41 | 38.32 | 1,358/3,944 |
| 3 h | Weighted XGBoost | 58.1% | 50.0% | 0.537 | 0.580 | 8,507 (3.51%) | −108.59 | 39.28 | 1,737/3,944 |
| 3 h | Classifier at 0.50 | 73.7% | 30.8% | 0.435 | 0.586 | 2,595 (1.07%) | — | — | 963/3,944 |
| 3 h | Classifier at 0.05 | 27.1% | 95.2% | 0.422 | 0.586 | 60,471 (24.95%) | — | — | 3,468/3,944 |
| 6 h | Same-clock persistence | 52.8% | 53.1% | 0.530 | 0.535 | 11,212 (4.63%) | −69.91 | 43.84 | 2,146/3,944 |
| 6 h | Bounded ridge | 59.1% | 40.7% | 0.482 | 0.549 | 6,650 (2.74%) | −112.89 | 41.79 | 1,197/3,944 |
| 6 h | Original XGBoost | 63.8% | 42.3% | 0.509 | 0.577 | 5,658 (2.33%) | −122.26 | 38.70 | 1,386/3,944 |
| 6 h | Weighted XGBoost | 55.7% | 51.4% | 0.535 | 0.564 | 9,673 (3.99%) | −107.77 | 40.13 | 1,807/3,944 |
| 6 h | Classifier at 0.50 | 72.4% | 33.1% | 0.454 | 0.578 | 2,981 (1.23%) | — | — | 1,018/3,944 |
| 6 h | Classifier at 0.05 | 27.3% | 94.7% | 0.424 | 0.578 | 59,453 (24.53%) | — | — | 3,429/3,944 |

Errors are in µg/m³. Weighting reduced severe underprediction and detected more episodes than the original XGBoost, at the cost of more false alarms and higher overall MAE. Same-clock persistence detected more episodes than either weighted fit at the physical cutoff. The classifier ranked hourly severity competitively across cutoffs, but its two tested alert rules gave very different balances of missed events and false alarms. [All baselines, quarterly metrics and onset recall](results/development_metrics.csv) · [Earlier threshold trials](results/threshold_selection.csv)

## Design

The comparison uses the four expanding 2024 validation quarters, three- and six-hour observation delays, and common scoring populations from Phase 4. These populations contain 366 Delhi AQI days and 265,994 hourly station targets. Severe means **above 400 AQI** for the national bulletin or **above 250 µg/m³** for the hourly station diagnostic. The 2025 holdout stayed closed. All models use the frozen pollution and calendar predictors. Weather and fire data were excluded. [Phase 4 folds](../phase4/results/folds.csv) · [Holdout guard](../phase5/HOLDOUT_AUDIT.md#development-guard)

- **Point forecasts.** The original Phase 5 XGBoost regressor keeps its settings and serves as a reference along with bounded ridge and all three persistence and rolling rules. The only fitting change in the weighted regressor is to give each severe training outcome twice the weight of an ordinary outcome. That makes large misses on severe observations count more in fitting. The weighted outputs use the Phase 5 physical bounds of 0–500 for AQI and zero as the minimum hourly concentration.
- **Binary classifier.** A separate XGBoost model learns whether each outcome exceeded the severe cutoff. It uses unweighted binary loss and 80 trees at learning rate 0.05. The depth caps are 2 for daily and 3 for hourly. Minimum child weights are 2 and 16, respectively, to discourage small groups from driving splits. The classifier returns a probability score. Its output has no AQI or concentration units.
- **Earlier probability cutoff.** For each product and delay, an auxiliary classifier fitted before the first October 2023 validation issue predicts the final quarter of 2023. Threshold selection uses only labeled rows already eligible for the first 2024 fit, ending on 30 December. The same overlap and label-delay rules purge whole issues. The trial cutoffs are 0.05, 0.10, 0.15, 0.20, 0.30, 0.40 and 0.50. We maximize F1 in that earlier block and break ties toward the higher cutoff, which produces fewer alerts. This threshold is fixed for all four 2024 runs. The final classifier in each quarter fits on the full eligible history. A 0.50 cutoff on those same scores is shown as a fixed reference. Neither threshold uses 2024 validation outcomes. The probability scores were used directly, without calibration. [Earlier threshold trials and timing](results/threshold_selection.csv)

The experiment uses two CPU threads, histogram-based trees and the pinned Phase 5 environment. Each quarter fits one original XGBoost model, one weighted model and one classifier, plus the ridge reference. The threshold block adds a single small classifier fit per product and delay. No iterative search over model settings was run. The original point-forecast results files remain the reference, and the evaluator checks benchmark counts, errors and severe alert decisions against them before publishing new results.

## Reading the metrics

Precision is the share of warnings that were correct. Recall is the share of observed severe targets that received warnings. F1 summarizes both, giving a low score if either is low. The false-positive rate is the share of non-severe targets warned about. The PR-AUC column is the trapezoidal area under the precision–recall curve using continuous forecast levels or probability scores. The CSV also includes average precision, a commonly used step-weighted summary of the same curve. A change in cutoff changes alerts, so the two classifier policies share the same PR-AUC and average precision.

Severe bias is the average forecast minus the actual value **on observed severe targets**. A negative bias indicates underprediction. Overall MAE averages absolute errors across all paired targets. Both measures apply to concentration or AQI forecasts. The classifier has blank values for these measures because a probability cannot be subtracted from a pollution reading.

An episode is a continuous run of measured severe days or, for hourly PM2.5, continuous severe hours at one station. A missing observation or time gap breaks the run. Simultaneous station episodes can reflect the same regional pollution event. Episode recall counts a scored episode as detected if at least one severe target in it received a warning. Onset recall only counts alerts on the episode's first target and uses only onsets in the scoring population. The CSV also gives equal weight to every episode when averaging within-episode recall. The leave-one-episode-out range recomputes ordinary recall after removing each scored episode in turn. This is a sensitivity check rather than a confidence interval.

## Reproduce

From the repository root, use the pinned [Phase 5 dependencies](../phase5/requirements.txt) and the existing Phase 3A development releases.

```powershell
$phase5bPy = ".\data\experimental\phase3a_env\Scripts\python.exe"
& $phase5bPy -m pip install -r phase5/requirements.txt
& $phase5bPy -B -m unittest phase5b.test_phase5b phase5.test_holdout_access phase5.test_phase5 phase4.test_phase4 phase3a.test_phase3a -v
& $phase5bPy -B -m phase5b.evaluate
```

All 38 development tests passed. The full-release test class was skipped. The new tests exercise weighted training rows, holdout rejection, the earlier label-availability cutoff, threshold independence from 2024, fixed scoring populations, and episode detection. A repeat of the daily replay reproduced both delay scenarios at the CSV's stored precision. The evaluator writes only aggregate tables to `phase5b/results/`.
