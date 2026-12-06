# Phase 4 · Delhi forecast baselines, 2024 development results

Ridge had the lowest overall MAE and RMSE of the four baselines for both products and both observation delays. At a three-hour delay it missed the daily bulletin by **31.98 AQI points** and the hourly station concentration by **41.02 µg/m³** on average. Its advantage weakened during severe pollution. Latest-bulletin persistence had a smaller error on severe AQI days, and same-clock seasonal persistence detected more severe station-hours. The 2025 Phase 3A holdout scores remain unopened. These results establish development benchmarks. Model selection is still open.

## Overall errors and prediction coverage

All eight model-and-delay combinations for each product share one scoring population. A row enters the comparison only when its observed target and all eight predictions exist. “Missing” counts labeled rows on which that individual baseline could not predict. “Coverage” uses all labeled rows as its denominator. Predictions on rows with a missing observation count toward scheduled prediction coverage in the accompanying file. [Full metrics and counts](results/development_metrics.csv)

**Daily Delhi bulletin.** All 366 scheduled days had a national target and all eight predictions. Errors and bias are in AQI points. The three bulletin-only rules have the same inputs under both station-delay scenarios.

| Observation delay | Baseline | MAE | RMSE | R² | Mean bias | Missing | Coverage |
|---|---|---:|---:|---:|---:|---:|---:|
| 3 h | Latest bulletin | 38.14 | 51.35 | 0.759 | +0.89 | 0 | 100% |
| 3 h | Same weekday last week | 52.33 | 70.80 | 0.541 | +2.21 | 0 | 100% |
| 3 h | Seven-day average | 39.89 | 54.67 | 0.726 | +1.82 | 0 | 100% |
| 3 h | Ridge | **31.98** | **41.94** | 0.839 | +17.08 | 0 | 100% |
| 6 h | Latest bulletin | 38.14 | 51.35 | 0.759 | +0.89 | 0 | 100% |
| 6 h | Same weekday last week | 52.33 | 70.80 | 0.541 | +2.21 | 0 | 100% |
| 6 h | Seven-day average | 39.89 | 54.67 | 0.726 | +1.82 | 0 | 100% |
| 6 h | Ridge | **33.29** | **45.31** | 0.812 | +15.82 | 0 | 100% |

**Hourly station PM2.5.** Of 298,656 scheduled station-hours across 34 stations, 16,868 had no observed target. Of the 281,788 labeled hours, **265,994 (94.40%)** had all eight predictions. The remaining 15,794 labeled hours stay in the coverage accounting. Errors and bias are in µg/m³.

| Observation delay | Baseline | MAE | RMSE | R² | Mean bias | Missing | Coverage |
|---|---|---:|---:|---:|---:|---:|---:|
| 3 h | Latest station reading | 49.22 | 80.83 | 0.370 | −25.35 | 0 | 100% |
| 3 h | Same clock hour | 43.21 | 74.06 | 0.471 | +0.02 | 9,866 | 96.50% |
| 3 h | 24-hour average | 43.24 | 70.27 | 0.524 | −0.03 | 10,407 | 96.31% |
| 3 h | Ridge | **41.02** | **64.76** | 0.596 | +1.16 | 0 | 100% |
| 6 h | Latest station reading | 53.54 | 87.57 | 0.260 | −29.53 | 0 | 100% |
| 6 h | Same clock hour | 43.84 | 75.14 | 0.456 | +0.05 | 9,970 | 96.46% |
| 6 h | 24-hour average | 43.62 | 71.04 | 0.513 | −0.003 | 9,967 | 96.46% |
| 6 h | Ridge | **41.86** | **65.99** | 0.580 | +1.78 | 0 | 100% |

MAE gives each absolute miss equal weight. RMSE gives larger misses more weight. Bias is prediction minus observation, so a negative value means underprediction. R² compares squared error with the variation of the observations in that same group. It can be negative and is undefined for a constant or empty group. Results pool individual validation targets across folds. A station with more usable hours therefore contributes more to the overall PM2.5 result. Outages can change which cases enter the paired comparison.

## Severe pollution episodes

For daily AQI, severe means a published value above 400. For hourly PM2.5, the project uses an exceedance of 250 µg/m³ as a station-hour diagnostic. Each consecutive run of severe days in Delhi, or severe hours at one station, is one episode. A missing observation or time gap breaks a run. Episodes are identified on the full observed calendar before applying the common prediction mask. Simultaneous runs at several stations count separately. Recall is the proportion of severe, commonly scored targets for which the point forecast also exceeded the threshold.

| Severe subset | Delay | Ridge MAE | Ridge bias | Ridge recall | Comparison |
|---|---|---:|---:|---:|---|
| 17 bulletin days in 8 episodes | 3 h | 56.43 | +23.23 | 13/17 (76.5%) | Latest bulletin MAE 52.82, recall 8/17 |
| Same bulletin days | 6 h | 60.36 | +12.42 | 11/17 (64.7%) | Latest bulletin MAE 52.82, recall 8/17 |
| 23,628 severe station-hours | 3 h | 123.53 | −110.85 | 42.0% | Same-clock MAE 132.08, recall 53.6% |
| Same station-hours | 6 h | 126.33 | −112.89 | 40.7% | Same-clock MAE 132.82, recall 53.1% |

The unconstrained daily ridge exceeded the bulletin scale maximum of 500 on four days at 3 h and three days at 6 h. Its largest forecasts were 716.69 and 787.31. Scores retain those overshoots. Ridge also forecast severe AQI on six and seven observed non-severe days respectively. With only 17 severe days, changing one threshold crossing moves recall by about six percentage points.

There were 24,536 observed severe station-hours in 4,067 station episodes. The paired comparison covered 3,944 episodes. Giving each represented episode equal weight yields ridge MAEs of 113.68 and 114.70 µg/m³ at 3 h and 6 h. The small overall hourly bias masks substantial underprediction at the peaks. The full metrics include coverage, RMSE, bias and recall for each baseline within the severe subset. [Episode and subgroup metrics](results/development_metrics.csv)

## Season, horizon and station

| Season | Daily ridge MAE, 3 h | Daily, 6 h | Hourly ridge MAE, 3 h | Hourly, 6 h |
|---|---:|---:|---:|---:|
| Winter, Dec–Feb | 41.47 | 45.40 | 59.88 | 61.51 |
| Pre-monsoon, Mar–May | 27.75 | 27.50 | 32.02 | 32.32 |
| Monsoon, Jun–Sep | 26.49 | 26.92 | 21.50 | 22.13 |
| Post-monsoon, Oct–Nov | 35.22 | 36.70 | 62.75 | 63.61 |

The daily bulletin has one city and one horizon, 18 hours from issue to the end of its reporting window. Hourly horizons measure time to the **start** of each target hour. At leads 2, 12 and 25, three-hour-delay ridge MAE was 40.54, 39.75 and 45.88 µg/m³. At six hours it was 41.83, 40.24 and 46.84. Since the issue clock is fixed, a horizon also identifies a time of day.

Among the 34 stations, ridge MAE ranged from 25.76 at IHBAS, Dilshad Garden (7,192 paired hours) to 61.26 at Anand Vihar (5,489 paired hours) under the three-hour delay. At six hours the corresponding errors were 26.30 and 62.04. The results file includes all 24 leads, all 34 stations, all four seasons and each validation quarter for every baseline and delay. [Metrics by group](results/development_metrics.csv)

## Independent Phase 3A audit

The Phase 2C.4 station-weather coverage code counted only rows with status `national_verified`. Phase 3A also accepted `national_verified_visual`. Applying both predicates to the frozen census of 1,096 IST target dates and the same national release reproduced **1,093** and **1,095**. There were exactly two differing rows. Independent inspection of the rendered, hash-matched original CPCB pages confirmed both. [Frozen census](../reports/meteorology/CENSUS_DATES.csv) · [Historical release manifest](../historical/manifests/bulletin_aqi_v1.json)

| Bulletin date | Original national evidence | Delhi result |
|---|---|---|
| 8 Jan 2023 | Page 5, row 51, 4 PM, 38 monitoring stations | **371, Very Poor**. The automatic row parser missed this entry. [Original bulletin](https://cpcb.gov.in/upload/Downloads/AQI_Bulletin_20230108.pdf) |
| 15 Nov 2023 | Page 4, row 73, 4 PM, 35 of 40 stations | **398, Very Poor**. The text layer omitted the number and gave a different category. [Original bulletin](https://cpcb.gov.in/upload/Downloads/AQI_Bulletin_20231115.pdf) |

The sole remaining national gap is 1 January 2025. Its separately sourced regional value of 328 stays outside the national series. This is a label-provenance check across the release period. The evaluation loader has a separate, earlier cutoff. [Date-level national evidence](../historical/manifests/document-index.json)

Both manifest hashes and all listed source hashes matched. The audit independently gathered the exact eligible observation slots for **every issue** in each release, calculated counts, minima, maxima, means, population standard deviations, trends, paired ratios, ages and lags, and compared values and null masks. It checked the city median and five-station minimum per pollutant, the paired-station ratio, 18-of-24 and 126-of-168 rolling minimums, and the 168-hour limit on the Phase 3A age feature. Concentration comparisons allowed float32 rounding. Timing, issue membership and source interval keys were checked separately.

For each replay this covered 1,096 daily rows and 973,176 station-hour rows, 111 accepted station-years and all 30 allowlisted predictors per product. Station histories reset across quarantined years. Every hourly target matched the accepted source hour, including missing targets. The 24 leads shared their issue-time pollution snapshot. Calendar values matched the issue-aligned Phase 2D release, and its holiday tests checked publication dates. Bulletin lags matched the national series and passed their own end-plus-24-hour gate. No target value, receipt metadata, weather or fire field is in the fitted input matrix. The two deterministic PM2.5 persistence rules use time-checked historical station readings as reference forecasts. Those readings never become added regression columns. [Independent audit](audit.py) · [Feature dictionary](../phase3a/FEATURE_DICTIONARY.md) · [Forecast windows](../reports/meteorology/CENSUS_FINAL.md#two-products-one-issuance)

## Walk-forward design and baseline rules

1. **Replay four quarters.** Use IST target dates. Train first on eligible 2023 outcomes, freeze the fit before the first validation issue of January, and predict the quarter. Refit on the expanding history before April, July and October. Each 2024 issue is predicted exactly once. A later issue can use a newly available reading even while the fitted coefficients stay frozen.
2. **Purge whole issues.** Across all stations and leads for an issue, take the latest scheduled target end, including intervals with missing outcomes. It must precede or equal the first validation target start, and that end plus its label delay must precede or equal the first validation issue. The delay is 24 hours for AQI and 3 or 6 hours for PM2.5. One prior issue is purged at every quarterly boundary. Missing labels are removed only after split assignment. The first fold fits 364 national labels and 303,418 station-hours. [Complete fold boundaries and counts](results/folds.csv)
3. **Freeze model inputs.** The evaluator verifies the pinned release manifest and Parquet hashes. Ridge selects the manifest's explicit feature list. The target and timing metadata have separate roles. A fresh pipeline learns numeric medians, means, scales, category vocabulary and coefficients from that fold's labeled training rows. Unknown categories yield all-zero indicators. Station, season, weekday and hourly lead use one-hot encoding. Ridge penalizes large coefficients, with a fixed penalty of 10, an intercept and one shared hourly model across stations and leads. Predictions retain their original numerical scale without clipping or calibration.
4. **Define daily references.** Latest persistence carries forward the last known eligible national bulletin from the released two-date lag. Seasonal persistence uses the same weekday seven dates earlier. The rolling baseline averages the latest seven scheduled eligible bulletin slots with at least five values. Under the 24-hour bulletin delay, the bulletin dated the evening of issuance is still unavailable.
5. **Define hourly references.** Latest persistence uses the last nonmissing observation in the station's accepted development history with interval end plus delay at or before issue. It can return a stale value during a prolonged outage. Same-clock persistence tries yesterday’s target hour only if its interval has ended and the delay has elapsed. Otherwise it uses the same hour two days back. A missing chosen slot stays missing. At 22:00 with a three-hour delay, yesterday-relative-to-target 18:00–19:00 qualifies exactly, while 19:00–20:00 requires the older day. With six hours the last eligible start is 15:00. The rolling baseline uses the allowlisted 24-hour station mean with at least 18 measurements.

The delay comparison is a replay assumption. The historical archive lacks actual receipt times and cannot establish what an operator saw at each issue. A single development year also limits conclusions about rare episodes. The main evaluation filters the Parquet reads to 2023–2024 by target date, checks the target years again at splitting and accepts only 2024 issues for scoring. A 31 December issue for a 1 January 2025 target stays outside this path.

## Reproduce

From the project root, use the pinned Phase 3A environment and the existing immutable releases, calendar files and archived bulletin evidence. The evaluation uses two numerical-library threads, writes two small CSVs under `phase4/results/` and took about one minute locally. The independent audit only reads the data releases and their evidence.

```powershell
$phase4Py = ".\data\experimental\phase3a_env\Scripts\python.exe"
& $phase4Py -m pip install -r phase4/requirements.txt
& $phase4Py -B -m unittest phase4.test_phase4 phase3a.test_phase3a phase2d.test_features -v
& $phase4Py -B -m phase4.evaluate
```

The original 28 evaluation, feature and calendar tests passed. They include a future-observation perturbation across both delays, target and preprocessing perturbations, an overlapping-window example, exact cutoff equality, missing reference slots, grouped splits on shuffled rows, identical target masks, missing-prediction denominators and the December issue at the holdout boundary.

The default test command now skips full-release label checks. The separate provenance audit reads the complete 2023–2025 release. An authorized rerun uses `python -B -m phase4.audit --allow-holdout-labels`. The baseline evaluator uses development data. [Holdout access audit](../phase5/HOLDOUT_AUDIT.md)
