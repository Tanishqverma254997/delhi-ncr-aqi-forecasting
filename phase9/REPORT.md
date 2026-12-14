# Phase 9 · Explaining Delhi air quality forecasts

**Full development run completed on 14 December 2026.** All four frozen models reproduced their Phase 7 scores at both observation delays. Recent pollution was the largest group of inputs for every model. The clearest exception to stable feature rankings was the daily warning model, which kept only three of its five leading features when refitted at the year boundary.

These results supersede the [earlier narrative](https://github.com/Tanishqverma254997/delhi-ncr-aqi-forecasting/blob/a958acb10eb7bb724a302d4ecd477d87c8d9bcd8/phase9/REPORT.md). The analysis used only 2023–2024 development targets. Model choices, training settings, thresholds and the Phase 8 freeze stayed fixed.

## How to explain the project in an interview

I rebuilt the forecasts one quarter at a time. For each quarter of 2024, I trained on earlier records whose outcomes would have arrived by the first forecast. I then predicted that quarter and explained those predictions. This prevents information from the future leaking into training.

The difficult part was keeping the right observation attached to each forecast. A station reports many times a day, and a daily bulletin covers a window that starts the previous afternoon. I matched records by issue time, station and target start, checked the lead time and observed value, and compared each explained prediction with the original forecast for that row.

SHAP breaks a prediction into a starting value and a set of additions and subtractions. **On 18 November 2024**, the daily warning model started at 192.90 AQI. The latest PM2.5 reading added 126.64 points. All features together added 329.04, giving 521.94. The forecast was capped at 500. The observed AQI was 494, while the point forecast was 379.92 and missed the warning threshold. On 21 November the warning model predicted 408.29 against 371 observed, a false alarm. These examples illustrate the trade-off. The counts below measure it over the year.

## Forecast checks

MAE is the average absolute miss. RMSE gives larger misses more weight. Both use the published, bounded predictions. Daily errors are in AQI points and hourly errors in µg/m³. Hits and false alarms below use the primary 3-hour delay.

| Frozen model | 3h MAE | 3h RMSE | 6h MAE | 6h RMSE | 3h hits / events | 3h false alarms |
|---|---:|---:|---:|---:|---:|---:|
| Daily point · XGBoost trial 11 | 24.49 | 32.53 | 26.10 | 35.03 | 7 / 17 | 0 |
| Daily warning · Ridge | 27.05 | 34.75 | 27.58 | 35.99 | 13 / 17 | 5 |
| Hourly point · weather XGBoost | 36.29 | 61.38 | 36.54 | 61.63 | 11,829 / 24,536 | 7,884 |
| Hourly warning · weighted XGBoost without mixing features | 37.21 | 61.11 | 37.91 | 61.86 | 14,317 / 24,536 | 11,469 |

- Delhi forecasts issued at 22:00 IST target the next 16:00 bulletin. Its window starts at 16:00 on the issue date. The daily rule is strictly above 400 AQI. The experimental hourly rule is strictly above 250 µg/m³ at one station. Consecutive station-hours can belong to the same episode.
- All 366 days were scored. Of 298,656 scheduled station-hours, 281,788 had observations. The 16,868 missing outcomes were excluded from scoring and sampling.
- All eight comparisons matched Phase 7 scheduled and scored counts and all four alert counts exactly. MAE and RMSE differed by less than 0.000000005 against the archived scores, within the 0.000001 tolerance. The historical evidence supports aggregate parity. Separately, sampled and case predictions matched their full quarterly forecasts within 0.00000001 before and after clipping.

## What changed when readings arrived later

The table shows the share of total mean absolute SHAP contributed by each group at 3h. The last two columns show the change in the average absolute contribution of two PM2.5 inputs from 3h to 6h, in the model's output units.

| Model | Pollution history | Weather | Calendar and clock | Station and network | Latest PM2.5 | 24h mean PM2.5 |
|---|---:|---:|---:|---:|---:|---:|
| Daily point | 64.11% | 31.49% | 2.82% | 1.57% | 33.45 → 21.77 | 15.06 → 26.88 |
| Daily warning | 47.17% | 41.49% | 10.56% | 0.78% | 18.54 → 22.52 | 7.85 → 0.57 |
| Hourly point | 47.35% | 29.56% | 17.70% | 5.39% | 17.37 → 9.33 | 18.53 → 22.15 |
| Hourly warning | 51.15% | 22.18% | 21.44% | 5.22% | 22.29 → 11.87 | 23.46 → 27.76 |

With a longer reporting delay, both hourly models assigned roughly half as much importance to the latest reading and relied more on the 24-hour mean. Daily Ridge moved in the opposite direction. Related measurements can share credit, so a feature's contribution can shift even when the overall ranking stays similar. SHAP describes what the model used. It cannot establish what caused pollution.

## Attribution checks

Spearman correlation compares the order of features by mean absolute contribution. A value of 1 means identical rankings. The boundary check compares the quarterly explanations with a separate 3h fit on eligible history at year end. It uses all 730 daily training rows and 1,000 sampled rows from 585,307 hourly training rows. Both the training history and the reference population change, so this is a sensitivity check. It cannot measure future performance.

| Model | 3h vs 6h rank correlation | Quarterly vs boundary | Shared top five | Max reconstruction error 3h / 6h | Clipped forecasts 3h / 6h |
|---|---:|---:|---:|---:|---:|
| Daily point | 0.918 | 0.945 | 5 | 2.17e-4 / 2.82e-4 | 0 / 0 |
| Daily warning | 0.925 | 0.883 | 3 | 1.14e-13 / 1.14e-13 | 4 / 3 |
| Hourly point | 0.970 | 0.970 | 5 | 3.05e-4 / 1.97e-4 | 0 / 0 |
| Hourly warning | 0.980 | 0.983 | 4 | 2.73e-4 / 4.12e-4 | 0 / 0 |

- **Matched sampling.** After sorting by physical forecast keys, the pipeline selected all 366 daily targets and 1,000 labeled station-hours per quarter without replacement. The same rows appeared in the same order for both models and delays. Each sampled row represents its quarter's labeled population divided by its sample size in feature and group means. Scatterplots, quantiles and value correlations describe the sample. Category labels have no numeric color scale or rank correlation.
- **Reconstruction.** Native path-dependent TreeSHAP uses the ensemble bias as its starting value. Training weights can affect it. Ridge uses the average transformed training input. Its calculation includes median filling, scaling and grouping one-hot columns back into the original feature. The pipeline cross-checks the linear formula and reports Q4 coefficients. Their Pearson correlation with the boundary fit was 0.953.
- **Clipping.** Contributions must sum with the starting value to the raw prediction within 0.01 for trees and 1e-8 for Ridge. The 3h Ridge run had one value below zero and three above 500. The largest adjustment was 141.88 AQI points. Separating clipping keeps that adjustment out of the feature contributions.

## Reproduction and evidence

The recovered environment matched Python 3.13.3, NumPy 2.3.0, pandas 2.3.0, PyArrow 25.0.1, SciPy 1.18.0, scikit-learn 1.9.0, XGBoost 3.4.1, Optuna 4.9.0, threadpoolctl 3.6.0, SHAP 0.54.1 and Matplotlib 3.11.2. Package dependency checks passed. The runner used seed 42 and two threads.

For both products and delays the Phase 3A observation and Phase 3B weather manifests, Parquet hashes, weather source manifest, predictor lists and quarterly splits matched the frozen release. The last eligible daily group was available at 16:00 IST on 31 December 2024. The last hourly group was available that day at 03:00 or 06:00 IST according to delay. The 16 frozen sources, 17 evidence files and historical metrics passed strict checks before and after regeneration.

The final run took 113.26 seconds. All 50 files listed in `phase9/results/manifest.json` passed SHA-256 verification, including 33 figures, 16 CSVs and the run summary. The initial run remains in `phase9/results_initial`. All CSV results agreed across runs within output rounding. The final charts show the full daily prediction range, separate waterfall labels and reproducible beeswarm placement. Each colored beeswarm row now represents a single feature.

| Record | SHA-256 |
|---|---|
| Phase 8 freeze | `f868795527c309f09b2b9a04d76e734d15145af7718db243c36e493cef2c95c0` |
| Historical metrics, LF | `6f07acb0d915f0748a3177222136c0a119d358ef56187fe5fe23fc0931816d41` |
| Final Phase 9 manifest | `e648843681bff3597e160a7c04e8634d8a087c31d684d538b02ea0ac84d46afc` |

The generated directories stay local. Under `phase9/results/tables`, see `prediction_parity.csv`, `additivity_and_clipping_audit.csv`, `delay_sensitivity_comparison.csv`, `fold_vs_boundary_stability.csv` and `case_study_contributions.csv` for the checks above. The manifest digest identifies this particular run, including its runtime. Keep it separate from the results when verifying a copy.

From the repository root with the pinned environment active, use a fresh output directory for each rerun. The runner refuses to overwrite an existing publication and only publishes a complete inventory after validation.

```sh
python -B -m phase9.integrity --strict
python -B -m unittest discover -s phase9 -t . -v
python -B -m phase9.run --output-dir phase9/results_repeat
python -B -m phase9.integrity --strict
```
