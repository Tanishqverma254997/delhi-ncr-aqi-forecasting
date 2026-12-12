# Phase 9 · Development explanations

The [recovered narrative](https://github.com/Tanishqverma254997/delhi-ncr-aqi-forecasting/blob/a958acb10eb7bb724a302d4ecd477d87c8d9bcd8/phase9/REPORT.md) predates the cloud corrections. Its numerical findings lack the corresponding generated artifacts. Regeneration is pending restoration of the development tables, weather manifest, final Phase 7 evidence and exact training environment.

## Interpretation

Four expanding-window models explain their own held-out 2024 rows for each frozen configuration. Each XGBoost contribution is native path-dependent TreeSHAP in raw output units. The last contribution column is the tree ensemble's bias term derived from its training path cover and base score. Weighting can change that reference. Ridge uses the mean transformed training vector with median imputation, scaling and one-hot encoding. Contributions from each category block are summed back to the source variable. The coefficient table summarizes Q4. Both decompositions reconstruct the raw prediction. Clipping is reported separately.

Attributions describe model behavior conditional on the fitted model and reference. Correlated predictors can share credit. A difference between folds and a year-boundary fit also reflects different reference populations. A concentration alert above 250 µg/m³ is an experimental station-hour rule. Official daily Delhi AQI uses the next 16:00 IST bulletin and a separate strict >400 rule. The issue time is 22:00 IST on the preceding day. Its bulletin window starts at 16:00 on that preceding day.

## Sampling and publication

The same physical keys are selected for both delays, sorted before seeded sampling. Full runs use all 366 labeled daily rows and up to 1,000 labeled station-hours per quarter. Feature and group means weight each sampled row by its quarter's labeled count divided by that quarter's sample size. Scatterplots, beeswarms, quantiles, sample dispersion and rank correlations describe the sample. Nominal features use labels, with value-color gradients and rank correlations suppressed.

Run `python -B -m phase9.integrity --strict` and `python -B -m phase9.run` from the repository root after recovery. Full runs produce a new immutable directory at `phase9/results`. Smoke and reduced runs default to sibling directories. Each publication includes a checksummed inventory and the exact freeze identity. Keep the manifest digest in a trusted location separate from the mounted results. A missing or invalid manifest makes the run unavailable.
