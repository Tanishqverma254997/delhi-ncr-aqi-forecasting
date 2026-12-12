# Phase 9 · Explainable AI and Model Interpretability

**8 December 2026 IST · Branch `experiment/antigravity-phase9`.** This phase explains the behavior of all four frozen Phase 8A configurations using strictly training-only preprocessing and 2024 out-of-sample development predictions. No hyperparameters, features, weights, or warning thresholds were changed, and no 2025 holdout labels were opened for model revision.

---

## 1. Plain-English Overview (Interview Guide)

Our forecasting pipeline issues next-day air quality predictions every evening at **22:00 IST** under two assumed monitoring delays (**3h primary**, **6h sensitivity**). Because point accuracy and severe-pollution early warning have different failure modes, Phase 8A froze four separate models in [the frozen manifest](../phase8/frozen_models.json):

| Model Key | Task | Frozen Model Family & Feature Set | Primary Metric (2024 Dev, 3h) | Historical Replay (2025, 3h) |
| --- | --- | --- | --- | --- |
| `daily_point` | Next-day Delhi AQI (point forecast) | Optuna-tuned Weather XGBoost (`trial 11`, 48 features) | **24.49** MAE / **32.53** RMSE | **20.83** MAE / **28.11** RMSE (`R² = 0.927`) |
| `daily_warning` | Severe Delhi AQI warning (`> 400`) | Weather Ridge (`alpha=10`, 48 features) | **76.5%** recall, **72.2%** precision, `F1 = 0.743` | **62.5%** recall, **41.7%** precision (`5 TP, 7 FP` — **below 50% gate**) |
| `hourly_point` | Station-hour PM₂.₅ (point forecast) | Fixed Phase 3B Full-Weather XGBoost (`trial 0`, 39 features) | **36.29** MAE / **61.38** RMSE | **31.71** MAE / **51.69** RMSE (`R² = 0.684`) |
| `hourly_warning` | Severe station-hour warning (`> 250 µg/m³`) | Weighted XGBoost without atmospheric mixing (`weight=2.0`, 36 features) | **58.4%** recall, **55.5%** precision, `4.46%` FPR | **59.8%** recall, **55.8%** precision, `3.79%` FPR |

### What SHAP and Linear Attribution Mean in Simple Terms

Think of every model prediction as starting from a **baseline expectation** $E[f(X)]$ (the average prediction over the training data) and adding **feature attributions** ($\phi_j$, one number per input feature) to arrive at the **raw model prediction**:

$$\text{Raw Prediction} = E[f(X)] + \sum_{j=1}^{p} \phi_j$$

- **SHAP (SHapley Additive exPlanations)** borrows a concept from cooperative game theory: if features are teammates working together to push a forecast above or below the seasonal average, a feature's SHAP value is its fair average marginal contribution across all possible feature combinations.
- **TreeSHAP for XGBoost**: Uses the exact tree structure learned during training (`pred_contribs=True` via XGBoost's native C++ engine) to compute exact Shapley values in seconds, natively handling `NaN` missing values and categorical columns (`station_id`, `season`, `day_of_week`) without altering any split logic. *(Note: `shap.TreeExplainer(..., feature_perturbation="interventional")` rejects `pd.Categorical` columns in `shap 0.54.1`, whereas XGBoost's native `pred_contribs=True` matches `shap.TreeExplainer(model)` identically while supporting categoricals and nulls.)*
- **Linear Explanation for Ridge**: A Ridge pipeline is already additive! After imputing missing values with training medians, scaling numeric columns by training mean/standard deviation, and one-hot encoding categories, each feature's contribution relative to the training reference mean $\bar{z}_{\text{train}}$ is simply:
  $$\phi_{i,m} = w_m \cdot (z_{i,m} - \bar{z}_{\text{train}, m})$$
  We compute this via `shap.LinearExplainer` with the full training-fold reference distribution (`Independent` masker over `Z_train`), then sum one-hot columns (such as the 4 seasonal indicators in `bulletin_season`) back to each original feature so Ridge and XGBoost are directly comparable on the same 48 features.

---

## 2. Methodology, Sampling, and Scientific Safeguards

- **Chronological out-of-sample evaluation (primary explanations)**: Rather than explaining in-sample training rows of the final 2023–2024 year-boundary model, primary explanations come from the **four chronological expanding 2024 quarterly folds (`Q1`–`Q4`)** built by [`phase7.data.prepare_context`](../phase7/data.py). Every explained 2024 day or hour is predicted strictly **out-of-sample** using a model, category dictionary, median imputer, and scaler fitted only on eligible prior training rows (`available <= first_issue`).
- **Deterministic bounded sampling**:
  - `daily_aqi`: **All 366** labeled 2024 development days are explained (100% coverage, zero sampling variance).
  - `hourly_pm25`: Out of 281,788 labeled 2024 station-hours, **4,000 rows** (`1,000` per quarter, sampled uniformly without replacement using fixed `np.random.default_rng(42 + quarter)`) are explained globally. This keeps memory under ~2 MB and TreeSHAP runtime fast while avoiding oversampling bias in global `mean(|SHAP|)`.
  - **Representative case studies**: Selected deterministically from the full 2024 labeled population (`366` daily; `281,788` hourly) across **normal**, **elevated**, and **severe** regimes, plus diagnostic divergence cases between point and warning models.
- **Year-boundary stability & 6h delay sensitivity**: We separately fit the frozen year-boundary configuration on eligible 2023–2024 `training_rows` (`730` daily / `585,307` hourly rows, zero 2025 target access) to check whether feature importance rankings match the 2024 development folds, and re-run 2024 explanations under the **6-hour station delay** assumption.
- **Separate explainability environment**: A dedicated Python 3.13 environment (`.venv-phase9`, [Phase 9 requirements](requirements.txt)) installs `shap==0.54.1` and `matplotlib==3.11.2` alongside the exact Phase 8 package pins, leaving the frozen `data/experimental/phase3a_env` untouched.

---

## 3. Additivity Verification and Prediction Clipping

Every prediction in the pipeline passes through [`constrain`](../phase5/models.py) after the model outputs a raw number: Daily AQI is clipped to `[0, 500]` and Hourly PM₂.₅ is clipped to `[0, +∞)`. Because SHAP and linear attributions explain the **unclipped raw model output** $f(x)$, any clipping creates an explicit boundary adjustment $\Delta_{\text{clip}} = \hat{y}_{\text{clipped}} - \hat{y}_{\text{raw}}$.

| Model Key | Explained Rows | Max Additivity Error (vs Raw) | Mean Additivity Error | Full 2024 Rows Clipped | Raw Range (Min → Max) | Clipped Range | Max \|Clipping Δ\| |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `daily_point` | 366 | `0.000217` | `0.000047` | **0 / 366** (`0.0%`) | `63.74 → 411.07` | `63.74 → 411.07` | `0.00` |
| `daily_warning` | 366 | `1.14e-13` | `~0.0` | **4 / 366** (`1.09%`: 1 low, 3 high) | `-13.19 → 641.88` | `0.00 → 500.00` | **`141.88`** |
| `hourly_point` | 4,000 | `0.000305` | `0.000029` | **0 / 298,656** (`0.0%`) | `10.98 → 428.57` | `10.98 → 428.57` | `0.00` |
| `hourly_warning` | 4,000 | `0.000273` | `0.000029` | **0 / 298,656** (`0.0%`) | `7.59 → 432.54` | `7.59 → 432.54` | `0.00` |

*Source: [additivity_and_clipping_audit.csv](results/tables/additivity_and_clipping_audit.csv)*

**Key finding:** None of the three XGBoost models triggered clipping anywhere across 2024 (`366` daily and `298,656` hourly predictions stayed strictly inside `[0, 500]` and `[0, ∞)`), and TreeSHAP satisfies exact additivity within float32 precision (`<= 0.00031`). By contrast, **Daily Warning Ridge** linearly extrapolates beyond physical limits on extreme days—clipping **4 of 366 days** in 2024 (one clean monsoon day clipped up from `-13.19` to `0.0`, and three severe November days clipped down from raw peaks up to `641.88` to `500.00`). Whenever Ridge clips at `500`, the raw SHAP sum (`641.88`) intentionally exceeds the final bulletin cap (`500.00`) by `141.88` AQI points.

---

## 4. Feature-Group Comparison Across All Four Models

Every predictor is partitioned cleanly into four mutually exclusive groups:
1. **Pollution history** (`aqi_lag_*`, `pm25_*`, `pm10_*`, gaseous pollutants, `pm25_age_hours`)
2. **Meteorological** (`wx_*` from 06 UTC GFS forecasts: temperature, humidity, winds, mixing, rain)
3. **Calendar & clock** (`season`, `day_of_week`, `days_from_diwali`, holidays, rush hours, `lead_hours`)
4. **Station & network** (`station_id`, `latitude`, `longitude` for hourly; `network_pm25_station_count_at_cutoff` for daily)

![Feature-group importance comparison](results/figures/group_comparison.png)

| Model Key | Pollution History (% / Mean \|SHAP\|) | Meteorological (% / Mean \|SHAP\|) | Calendar & Clock (% / Mean \|SHAP\|) | Station & Network (% / Mean \|SHAP\|) |
| --- | ---: | ---: | ---: | ---: |
| `daily_point` (48 feats) | **64.1%** (`86.79` sum; `68.32` net) | **31.5%** (`42.64` sum; `24.59` net) | **2.8%** (`3.82` sum; `2.75` net) | **1.6%** (`2.13` sum; `2.13` net) |
| `daily_warning` (48 feats) | **47.2%** (`118.93` sum; `58.99` net) | **41.5%** (`104.61` sum; `26.26` net) | **10.6%** (`26.64` sum; `10.13` net) | **0.8%** (`1.97` sum; `1.97` net) |
| `hourly_point` (39 feats) | **47.3%** (`50.68` sum; `44.69` net) | **29.6%** (`31.72` sum; `19.93` net) | **17.6%** (`18.89` sum; `11.62` net) | **5.4%** (`5.77` sum; `5.77` net) |
| `hourly_warning` (36 feats) | **51.2%** (`63.24` sum; `55.08` net) | **22.2%** (`27.46` sum; `16.90` net) | **21.4%** (`26.47` sum; `16.45` net) | **5.2%** (`6.45` sum; `6.45` net) |

*Note: `sum` sums individual feature `mean(|SHAP|)` values inside the group; `net` equals `mean(|sum_{f in group} SHAP_f|)`. Notice in `daily_warning` Ridge, summed meteorological `mean(|SHAP|)` is `104.61` AQI while net meteorological shift is only `26.26` AQI—reflecting large opposing coefficients across correlated weather features that partially cancel!*

*Source: [group_comparison_summary.csv](results/tables/group_comparison_summary.csv)*

---

## 5. Model-by-Model Explanations

### 5.1 Daily AQI Point (`daily_point`: Optuna Weather XGBoost, Trial 11)

- **Top global drivers**: `pm25_at_cutoff` dominates (**33.45 AQI**, **24.7%** of total importance), followed by `pm25_mean_24h` (`15.06`, `11.1%`), `pm25_min_24h` (`12.56`, `9.3%`), `wx_future_rh_pct` (`9.39`, `6.9%`), `pm10_mean_24h` (`6.42`, `4.7%`), and `wx_future_rain_mm` (`6.30`, `4.7%`). [Full table](results/tables/global_importance_daily_point.csv)
- **Why it wins on MAE (`24.49` dev / `20.83` 2025) yet misses severe days**: With shallow `max_depth=2` trees and L2 regularization (`reg_lambda=1.00`, `subsample=0.7`, `colsample_bytree=0.7`), the dependence plot below shows `pm25_at_cutoff` rising smoothly from `-35` AQI on clean days up to a **hard plateau near `+77 to +85` AQI once cutoff PM₂.₅ exceeds ~250 µg/m³**. Because tree leaves average historical training targets in that top bin, extreme days (`>450` AQI) get pulled downward (**`-47.3` AQI mean bias across all 17 severe days in 2024**).
- **Non-causal weather patterns**: `wx_future_rh_pct` shows strong *negative* Spearman correlation (`-0.947`) with its SHAP contribution: high forecast humidity (`>50%`) subtracts `-10 to -20` AQI because high humidity in Delhi coincides with the clean monsoon season, whereas dry post-monsoon/winter days carry positive SHAP. Rain (`wx_future_rain_mm`) subtracts up to `-20` AQI via wet scavenging, and `bulletin_days_from_diwali` jumps sharply from `-1` AQI before October to `+6 to +9` AQI from `-15` to `+60` days post-Diwali.

| Feature Importance Bar | Beeswarm Summary | Dependence Curves |
| --- | --- | --- |
| ![Daily point importance](results/figures/importance_bar_daily_point.png) | ![Daily point beeswarm](results/figures/beeswarm_daily_point.png) | ![Daily point dependence](results/figures/dependence_daily_point.png) |

---

### 5.2 Daily AQI Warning (`daily_warning`: Weather Ridge)

- **How preprocessing shapes the Ridge equation** ([full coefficient & encoding table](results/tables/ridge_encoded_coefficients_daily_warning.csv)):
  1. **Imputation**: Numeric missing values (1–8 early-2023 training days in features like `pm25_lag_168h` or `pm25_at_cutoff`, 0 missing in 2024 validation) are filled with **training-only medians**.
  2. **Standardization**: Each imputed numeric column is z-scored on the training fold. The fitted Ridge coefficient $w_j$ measures the **AQI shift per +1 training standard deviation** (e.g., `+21.97` AQI per +1 SD [`+67.0 µg/m³`] of `pm25_at_cutoff`, or `+0.328` AQI per raw µg/m³).
  3. **One-hot categorical encoding**: `bulletin_season` and `bulletin_day_of_week` enter unscaled as binary indicators (`winter = +8.77`, `post_monsoon = +7.12`, `pre_monsoon = -6.52`, `monsoon = -9.37` AQI in Q4; weekdays Mon–Wed `+1.69 to +3.39` vs Thu–Sun `-0.95 to -2.69` AQI). Unseen categories map to zero indicators cleanly (`handle_unknown="ignore"`).
- **Direction, magnitude, and collinearity sign flips**: Top global drivers by mean `|SHAP|` are `pm25_at_cutoff` (`18.54`, `7.4%`), `wx_future_pbl_m` (`17.56`, `7.0%`), `pm25_max_24h` (`13.84`, `5.5%`), `pm10_mean_24h` (`13.30`, `5.3%`), and `wx_future_ventilation_m2s` (`12.96`, `5.1%`). Crucially, because `ventilation_m2s = pbl_m * speed10_ms`, Ridge splits weight with **opposite signs**: `wx_future_pbl_m` (`-16.82` AQI/SD) and `wx_future_speed10_ms` (`-14.34` AQI/SD) push AQI *down* as dispersion rises, while `wx_future_ventilation_m2s` flips *positive* (`+15.26` AQI/SD) as a quadratic/collinearity compensation term! Similarly, `pm25_lag_24h` (`-7.59`) partially offsets `pm25_at_cutoff` (`+21.97`).

![Ridge standardized and OHE coefficients](results/figures/ridge_coefficients_daily_warning.png)

- **Why Ridge catches severe episodes AND why it failed the 2025 historical precision gate**:
  Look at the tail comparison below (`2024` out-of-sample days `>= 200` AQI):
  - **Strength (extrapolation)**: Ridge adds linear terms without leaf ceilings, giving **`+1.8` AQI bias** on 2024 severe days (vs `-47.3` for XGBoost), catching **13/17 severe days** (`76.5%` recall, `72.2%` precision) at 3h in 2024 and **4/4 episodes** (`62.5%` recall, `75.0%` onset recall) at 3h in 2025.
  - **Weakness (borderline over-prediction & historical precision failure)**: Ridge exhibits positive overall bias (`+6.49` AQI in 2024 dev, `+16.2` on `<200` AQI days; `+3.29` overall in 2025 historical) and relies on additive accumulation near `400`. In **2025 historical evaluation**, only **8 severe days** (`>400` AQI) occurred across 4 episodes (half of 2024's 17). Ridge issued **12 alerts at 3h (`5 TP, 7 FP -> 41.67%` precision)** and **11 alerts at 6h (`3 TP, 8 FP -> 27.27%` precision)**, **failing the pre-declared `>= 50%` historical precision criterion at both delays** (while remaining under the `<= 5%` FPR ceiling at `1.97%` and `2.25%`). Even though Ridge was selected rigorously from 2024 development evidence, rare-event precision is unstable when severe prevalence drops from `4.6%` (17/366 in 2024) to `2.2%` (8/364 in 2025). Frozen configurations remain untouched.

![Daily Ridge vs XGBoost upper-tail behavior](results/figures/daily_ridge_vs_xgb_tail.png)

| Ridge Importance Bar | Ridge Beeswarm | Ridge Dependence Curves |
| --- | --- | --- |
| ![Daily warning importance](results/figures/importance_bar_daily_warning.png) | ![Daily warning beeswarm](results/figures/beeswarm_daily_warning.png) | ![Daily warning dependence](results/figures/dependence_daily_warning.png) |

---

### 5.3 Hourly PM₂.₅ Point (`hourly_point`: Fixed Full-Weather XGBoost)

- **Top global drivers** (`n = 4,000` sampled 2024 hours): `pm25_mean_24h` (**18.46 µg/m³**, **17.2%**), `pm25_at_cutoff` (`17.34`, `16.2%`), `pm25_mean_168h` (`10.50`, `9.8%`), `wx_ventilation_m2s` (`9.38`, `8.8%`), `lead_hours` (`7.06`, `6.6%`), `wx_rh_pct` (`6.74`, `6.3%`), `days_from_diwali` (`6.73`, `6.3%`), and `station_id` (`5.77`, `5.4%`). [Full table](results/tables/global_importance_hourly_point.csv)
- **Clear physical & diurnal structure**:
  - `wx_ventilation_m2s` shows a textbook nonlinear boundary-layer trap: ventilation `< 500 m²/s` adds `+10 to +24 µg/m³`, crossing zero near `1,000 m²/s` and dropping to `-10 to -15 µg/m³` under windy/deep mixing.
  - `lead_hours` captures Delhi's **diurnal boundary-layer cycle**: nocturnal and early-morning hours (`lead 2–10` = `00:00–08:00 IST` and `lead 23–25` = `21:00–23:00 IST`) receive positive SHAP, while afternoon convective mixing (`lead 14–21` = `12:00–19:00 IST`) drops by `-5 to -30 µg/m³`.
  - **Missing-value routing**: Where `pm25_at_cutoff` or `pm25_mean_24h` is `NaN` (`2.9%–4.0%` of sampled hours), XGBoost routes missing readings cleanly along learned fallback paths (visible as `x` markers in the dependence plot) without manual imputation.

| Hourly Point Importance Bar | Hourly Point Beeswarm | Hourly Point Dependence |
| --- | --- | --- |
| ![Hourly point importance](results/figures/importance_bar_hourly_point.png) | ![Hourly point beeswarm](results/figures/beeswarm_hourly_point.png) | ![Hourly point dependence](results/figures/dependence_hourly_point.png) |

---

### 5.4 Hourly PM₂.₅ Warning (`hourly_warning`: Weighted XGBoost Without Mixing)

- **Why doubling severe training weights (`weight=2.0`) and removing mixing (`wx_pbl_m`, `wx_gradient_k_km`, `wx_ventilation_m2s`) works**:
  1. **Higher base rate**: Severe-row weighting shifts the expected base prediction upward by ~`+15 µg/m³` (`108.7` vs `93.8` in Q4; `119.1` vs `102.7` in Q3), pushing borderline severe episodes across `250 µg/m³`.
  2. **Feature substitution without noisy mixing**: Dropping the 3 mixing predictors lowers meteorological share from `29.6%` to `22.2%`, while **`wx_speed10_ms` surges from `4.5%` (`4.77 µg/m³`) to `10.4%` (`12.82 µg/m³`)** and **`lead_hours` rises from `6.6%` (`7.06`) to `11.3%` (`14.01`)**. In effect, near-surface wind speed + diurnal clock (`lead_hours`) substitute cleanly for noisy GFS boundary-layer height/gradient forecasts—explaining why Phase 7 found removing mixing reduced false positives by ~`1,000` hours and preserved `FPR <= 5%` at both delays in 2024 (`4.46%`/`4.75%`) and 2025 (`3.79%`/`3.94%`, precision `55.8%`/`54.8%`). [Full table](results/tables/global_importance_hourly_warning.csv)

| Hourly Warning Importance Bar | Hourly Warning Beeswarm | Hourly Warning Dependence |
| --- | --- | --- |
| ![Hourly warning importance](results/figures/importance_bar_hourly_warning.png) | ![Hourly warning beeswarm](results/figures/beeswarm_hourly_warning.png) | ![Hourly warning dependence](results/figures/dependence_hourly_warning.png) |

---

## 6. Representative Individual Prediction Explanations (2024 Development)

Every waterfall plot below decomposes a single 2024 out-of-sample prediction from its training baseline $E[f(X)]$ to its raw prediction $f(x)$ (and documents clipping when applicable). [Summary table](results/tables/case_studies_summary.csv) · [All feature contributions](results/tables/case_study_contributions.csv)

### 6.1 Daily AQI Case Studies (Same Dates Compared Side-by-Side)

| Case | Date (IST) | Observed AQI | `daily_point` (XGBoost) | `daily_warning` (Ridge) | What Happened & Top Drivers |
| --- | --- | ---: | ---: | ---: | --- |
| **Normal** | `2024-07-17 16:00` (Monsoon) | `95.0` | `93.7` (TN) | `83.9` (TN) | Clean cutoff PM₂.₅ (`27 µg/m³`: `-31.3` XGB / `-14.8` Ridge) + monsoon RH (`47.3%`) and rain pull far below baseline (`~210`). |
| **Elevated** | `2024-11-01 16:00` (Post-monsoon) | `316.0` | `303.7` (TN) | `370.1` (TN) | Post-Diwali (`pm25_mean_24h = 254.0`, `pm25_max_24h = 665.5` Diwali night spike!): XGBoost stays calm (`+30.1` on 24h mean, `-11.8` on dropped cutoff `58.5`), while Ridge's `+88.0` on `pm25_max_24h` overshoots by `+54.1` AQI. |
| **Severe (Both Hit)** | `2024-12-16 16:00` (Winter) | `433.0` | `409.5` (TP) | `450.3` (TP) | High cutoff (`282.5`: `+77.3` XGB / `+70.2` Ridge) + stagnant PBL (`232 m`: `+24.7` Ridge) and slow wind (`1.01 m/s`: `+19.4` Ridge). |
| **XGB Miss / Ridge Hit** | `2024-11-17 16:00` (Post-monsoon) | **`494.0`** | **`379.9` (FN)** | **`521.9` → clipped `500.0` (TP)** | Cutoff PM₂.₅ hit `454.5 µg/m³` + 24h mean `351.6`. XGBoost's leaf plateau capped cutoff SHAP at `+77.5` (`-114.1` underprediction!), whereas Ridge extrapolated linearly (`+126.6` cutoff, `+53.2` max, `+44.9` PM₁₀) to raw `521.9`, clipped `-21.9` to `500.0`. |
| **Ridge False Positive** | `2024-11-20 16:00` (Post-monsoon) | `371.0` | `384.2` (TN) | **`408.3` (FP)** | High 7-day background (`pm25_mean_168h = 371.2`: `+40.0` Ridge) + 2-day lag AQI `460` (`+28.5` Ridge) nudged Ridge `+8.3` past `400` despite lower cutoff (`160.5`), illustrating how borderline accumulation drives Ridge false alarms. |

| Normal (`daily_point`) | Severe (`daily_point`) | XGB Miss vs Ridge Hit (`daily_point` vs `daily_warning`) |
| --- | --- | --- |
| ![Daily point normal](results/figures/waterfall_daily_point_normal.png) | ![Daily point severe](results/figures/waterfall_daily_point_severe.png) | ![Daily warning XGB miss Ridge hit](results/figures/waterfall_daily_warning_xgb_miss_ridge_hit.png) |

*(Additional waterfalls: [daily_point elevated](results/figures/waterfall_daily_point_elevated.png), [daily_point xgb_miss](results/figures/waterfall_daily_point_xgb_miss_ridge_hit.png), [daily_warning normal](results/figures/waterfall_daily_warning_normal.png), [daily_warning elevated](results/figures/waterfall_daily_warning_elevated.png), [daily_warning severe](results/figures/waterfall_daily_warning_severe.png), [daily_warning FP](results/figures/waterfall_daily_warning_ridge_false_positive.png).)*

### 6.2 Hourly PM₂.₅ Case Studies (Same Station-Hours Compared Side-by-Side)

| Case | Station & Time (IST) | Observed PM₂.₅ | `hourly_point` | `hourly_warning` | Key Attribution Contrast |
| --- | --- | ---: | ---: | ---: | --- |
| **Normal** | `2024-08-15 20:00` · Rohini (`site_1430`, Monsoon) | `35.0` | `35.0` (TN) | `38.7` (TN) | Low 24h mean (`36.9`: `-21.6` / `-32.6`) and low cutoff (`36.0`: `-12.6` / `-22.3`) dominate both forecasts. |
| **Elevated** | `2024-10-29 09:00` · Nehru Nagar (`site_1429`, Post-monsoon) | `180.0` | `180.2` (TN) | `207.3` (TN) | 2 days before Diwali (`days_from_diwali=-2`) + `pm25_mean_24h=191.0` (`+38.4` / `+39.5`); `hourly_warning`'s `+15.0` higher base and calm-wind weight (`+15.9` on `1.90 m/s`) push it `+27.3` above observed. |
| **Severe (Both Hit)** | `2024-11-22 00:00` · Anand Vihar (`site_301`, Post-monsoon) | `320.0` | `320.5` (TP) | `328.9` (TP) | Midnight hour (`lead=2`), hotspot station (`site_301`: `+21.8` / `+23.1`), weekly background `423.6` (`+33.0` / `+32.5`), and calm wind `0.74 m/s` (`+19.5` in warning). |
| **Warning Hit / Point Miss** | `2024-12-27 06:00` · Wazirpur (`site_1434`, Winter) | **`280.0`** | **`249.7` (FN)** | **`265.7` (TP)** | Morning inversion (`06:00 IST`), `pm25_mean_24h=223.9`, `pm25_at_cutoff=168.0`: `hourly_point` falls `0.33 µg/m³` short of `250`, whereas `hourly_warning`'s elevated weighted baseline (`108.7` vs `93.8`) and stronger pollution weights (`+47.6`, `+37.7`, `+31.3`) cross the warning threshold cleanly. |

| Normal (`hourly_point`) | Elevated (`hourly_point`) | Severe (`hourly_warning`) | Warning Hit / Point Miss (`hourly_warning`) |
| --- | --- | --- | --- |
| ![Hourly point normal](results/figures/waterfall_hourly_point_normal.png) | ![Hourly point elevated](results/figures/waterfall_hourly_point_elevated.png) | ![Hourly warning severe](results/figures/waterfall_hourly_warning_severe.png) | ![Hourly warning hit point miss](results/figures/waterfall_hourly_warning_warning_hit_point_miss.png) |

---

## 7. Stability Checks: 6h Delay Sensitivity & Year-Boundary Consistency

1. **Year-boundary model consistency (2023–2024 training eligibility, zero 2025 access)** ([table](results/tables/fold_vs_boundary_stability.csv)):
   Global SHAP importance rankings on the 2024 out-of-sample folds align strongly with the frozen year-boundary models fitted through `2024-12-31 22:00 IST`: Spearman rank correlation is **0.945** (`daily_point`, 5/5 top-5 feature overlap), **0.883** (`daily_warning`, Ridge coefficient Pearson `r = 0.953`), **0.970** (`hourly_point`, 5/5 top-5 overlap), and **0.983** (`hourly_warning`, 4/5 top-5 overlap).
2. **3h vs 6h station latency shift** ([table](results/tables/delay_sensitivity_comparison.csv)):
   Under a 6-hour station reporting delay (cutoff moves from `18:00–19:00 IST` back to `15:00–16:00 IST` afternoon dispersion minimum), all three XGBoost models shift reliance away from `pm25_at_cutoff` (`33.45 → 21.77` AQI in `daily_point`; `17.34 → 9.34` in `hourly_point`; `22.28 → 11.90 µg/m³` in `hourly_warning`) and lean harder on **`pm25_mean_24h`** (`15.06 → 26.88` AQI; `18.46 → 22.12`; `23.40 → 27.81 µg/m³`). Overall importance rankings remain highly stable (`Spearman r = 0.918–0.982`).

---

## 8. Limitations: Attribution Is Not Causality, and Predictors Are Correlated

1. **Attribution ≠ Causality**: SHAP and Ridge coefficients measure how *this trained model* uses inputs to predict AQI/PM₂.₅—not physical cause-and-effect. For instance, `wx_future_rh_pct` carries negative SHAP (`-10 to -20` AQI at high RH) because high humidity in Delhi strongly signals the monsoon washout season, not because humidity directly removes particulate matter. Similarly, `bulletin_days_from_diwali` acts partly as a seasonal post-monsoon/winter proxy.
2. **Correlated predictors split and invert weights**: Pollution lags (`pm25_at_cutoff`, `pm25_mean_24h`, `pm25_max_24h`, `pm10_mean_24h`, `aqi_lag_2d`) and weather summaries (`wx_future_pbl_m`, `wx_future_speed10_ms`, `wx_future_ventilation_m2s = pbl * speed`) are highly collinear.
   - In **XGBoost**, `colsample_bytree` and greedy tree splits arbitrate between correlated lags—so `pm25_at_cutoff` vs `pm25_mean_24h` shares can trade off without changing predictions.
   - In **Ridge**, L2 regularization spreads weight across correlated columns and flips signs (`wx_future_ventilation_m2s = +15.26` compensating `-16.82` PBL and `-14.34` wind speed), making individual linear coefficients unsafe to read in isolation. Grouping attributions (`pollution_history` vs `meteorological`) provides a much more reliable summary.
3. **TreeSHAP background choice**: Native XGBoost `pred_contribs=True` uses Lundberg's `tree_path_dependent` TreeSHAP (averaging conditional expectations along tree splits weighted by training node cover). Because features are correlated, path-dependent TreeSHAP can assign small credit to correlated features absent from specific splits, whereas interventional TreeSHAP on `pd.Categorical` + `NaN` columns is unsupported in `shap 0.54.1`.
4. **No model revision from 2025 results**: The daily Ridge warning model's 2025 precision shortfall (`41.7%` at 3h, `27.3%` at 6h vs the `>= 50%` criterion) reflects real-world threshold instability across small severe sample counts (`8` severe days in 2025 vs `17` in 2024) combined with Ridge's positive bias and linear additivity. Per the scientific freeze, no thresholds or model families were modified.

---

## 9. Standalone PowerShell Commands

Run from the repository root. The frozen `data/experimental/phase3a_env` environment stays untouched; Phase 9 runs in its own `.venv-phase9` environment.

```powershell
# 1. One-time setup: create dedicated Phase 9 explainability environment (Python 3.13)
py -3.13 -m venv .venv-phase9
$p9Py = ".\.venv-phase9\Scripts\python.exe"
& $p9Py -m pip install --upgrade pip
& $p9Py -m pip install -r phase9/requirements.txt

# 2. Run Phase 9 regression tests (alignment, TreeSHAP/Ridge additivity, clipping, sampling, freeze integrity)
& $p9Py -B -m unittest phase9.test_phase9 -v

# 3. Optional fast smoke run on 2024 development data (writes to a separate smoke directory)
& $p9Py -B -m phase9.run --smoke --output-dir phase9/results_smoke

# 4. Generate full Phase 9 explanation tables, plots, case studies, stability & 6h sensitivity checks
& $p9Py -B -m phase9.run

# 5. Verify frozen Phase 8 environment and untouched Phase 8/7/5 regression tests
$frozenPy = ".\data\experimental\phase3a_env\Scripts\python.exe"
& $frozenPy -B -m unittest phase8.test_phase8 phase7.test_phase7 phase5.test_holdout_access -v
```
