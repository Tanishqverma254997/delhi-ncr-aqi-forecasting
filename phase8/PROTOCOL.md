# Historical evaluation protocol · frozen 8 December 2026

**Estimand.** Evaluate a fixed-origin replay of next-day Delhi AQI and station-hour PM₂.₅ for physical target dates 1 January through 31 December 2025 in Asia/Kolkata. Daily assignment uses window end, hourly assignment uses interval start. The first forecast is issued 31 December 2024 at 22:00 IST (16:30 UTC). Treat 3h station latency as primary and always report the 6h sensitivity alongside it.

**Training.** Fit once per model and delay on the pinned 2023–2024 development tables. An issue group must precede the first forecast issue. Its latest target end must be at or before the first test window start (16:00 IST on 31 December for AQI, midnight on 1 January for PM₂.₅). That end plus the reporting delay must be at or before the first issue. Bulletin delay is 24h under both scenarios. Purge before filtering missing training labels. Learn Ridge preprocessing and tree category dictionaries from eligible training rows. The four selected configurations, cutoffs, sample weights, allowlists and versions are enumerated in [the manifest](frozen_models.json).

**Replay inputs.** Use the pinned Phase 3A issue-time features, including earlier observations as they become eligible at each issue. Keep model parameters fixed for the whole year. Join the archived 06 UTC forecast issued on the same UTC date using Phase 3B window aggregation and station-hour keys. Preserve rows with unavailable weather. Fail on version, hash, clock, schedule, or paired-outcome mismatches. Physical bounds are 0–500 AQI and nonnegative PM₂.₅.

**Comparators.** Report the median eligible training outcome for each product/delay as a constant baseline. Also report fixed full-weather Phase 3B XGBoost, which is the selected hourly point model. Compare the dedicated warning against thresholding the selected point model on the identical targets. These comparisons characterize the frozen choices. Use no holdout outcome for fitting, threshold adjustment, replacement, or model ranking.

**Scoring.** Predict every scheduled row and require finite predictions. Score every available finite label on the same rows for all candidates and both delays. Report scheduled, predicted, labeled, missing labels and missing weather points for the annual population, each release-defined season and each hourly station. Coverage equals predicted/scheduled and labeled/scheduled. Pool errors over rows within each group. Report MAE, RMSE, signed bias (forecast minus observed) and R². Report both absolute delay-specific scores and interpret their difference as 6h minus 3h.

**Warnings.** Exceedance is strictly greater than 400 AQI or 250 µg/m³. Record TP, FP, FN, TN, precision, recall, F1 and false-positive rate. Compare the observed precision and FPR with the development targets of at least 50% and at most 5%. Consecutive observed severe days or station-hours form one episode. Gaps, missing labels and station changes break runs. Determine onset before subgrouping. Report episodes detected/scored, episode recall and onset recall. A subgroup detects an episode when it issues an alert within its part of that episode. Undefined ratios and R² appear as blank CSV fields.

**Authorization and output.** Run from the project root only after separate authorization. The second command opens real holdout labels. It publishes one aggregate CSV and the freeze fingerprint together to the previously absent `phase8/historical_results/` directory. Preserve that output as the historical record.

```powershell
$py = ".\data\experimental\phase3a_env\Scripts\python.exe"
& $py -B -m unittest phase8.test_phase8 phase5.test_holdout_access -v
& $py -B -m phase8.evaluate --allow-holdout-labels
```
