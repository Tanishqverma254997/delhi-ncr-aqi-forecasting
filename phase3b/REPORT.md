# Phase 3B completion report

**7 December 2026 IST · 2024 development evaluation.** Adding forecast weather reduced average absolute error for all three models on both products. Among the six main comparisons per product, unweighted XGBoost with weather had the lowest MAE. Its gain was 3.90 AQI points (13.4%) and 1.88 µg/m³ for PM₂.₅ (4.9%). The gain depended on the season. Daily errors improved most during the monsoon, while hourly errors improved most in winter. The warning results favor a different model choice for each product.

## Model comparisons

Base uses Phase 3A pollution and calendar features, including station and lead information for hourly PM₂.₅. Weather adds the nine hourly variables or their 18 bulletin-window summaries. Each forecast is physically bounded to 0–500 AQI or nonnegative PM₂.₅. MAE is the average size of a miss in the product's units. RMSE gives larger misses more influence. R² describes how much squared error the model removes compared with always predicting the scored population's mean.

| Product | Model | Inputs | MAE | RMSE | R² | Severe recall | Precision | F1 | False alarms |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| AQI | Ridge | Base | 31.10 | 39.40 | .858 | 76.5% | 68.4% | .722 | 6 |
| AQI | Ridge | Weather | 27.05 | 34.75 | .890 | 76.5% | 72.2% | .743 | 5 |
| AQI | XGBoost | Base | 29.14 | 36.83 | .876 | 17.6% | 100% | .300 | 0 |
| AQI | XGBoost | Weather | 25.24 | 33.61 | .897 | 29.4% | 83.3% | .435 | 1 |
| AQI | Weighted XGBoost | Base | 28.73 | 36.73 | .877 | 29.4% | 100% | .455 | 0 |
| AQI | Weighted XGBoost | Weather | 25.63 | 33.65 | .896 | 41.2% | 77.8% | .538 | 2 |
| PM₂.₅ | Ridge | Base | 40.92 | 64.54 | .593 | 41.2% | 59.8% | .488 | 6,800 |
| PM₂.₅ | Ridge | Weather | 39.89 | 62.98 | .612 | 43.9% | 58.3% | .501 | 7,713 |
| PM₂.₅ | XGBoost | Base | 38.17 | 64.13 | .598 | 38.8% | 64.5% | .484 | 5,237 |
| PM₂.₅ | XGBoost | Weather | 36.29 | 61.38 | .632 | 48.2% | 60.0% | .535 | 7,884 |
| PM₂.₅ | Weighted XGBoost | Base | 39.12 | 63.58 | .605 | 49.4% | 58.1% | .534 | 8,717 |
| PM₂.₅ | Weighted XGBoost | Weather | 37.37 | 61.41 | .631 | 60.3% | 53.9% | .570 | 12,635 |

A severe event or alert exceeds 400 AQI or 250 µg/m³. Of 17 severe AQI days, weather Ridge detected 13 and issued five false alarms. Weather XGBoost detected five and issued one false alarm. Of 24,536 severe PM₂.₅ station-hours, weighting weather XGBoost detected 14,799, an additional 2,970 hits at a cost of 4,751 additional false alarms over its unweighted counterpart. A false alarm counts once per day for AQI and once per station-hour for PM₂.₅. Recall is the fraction of severe outcomes detected. Precision is the fraction of alerts that were correct. F1 balances the two. Neighboring stations and consecutive hours can describe the same pollution episode.

**Coverage.** Every model predicted all 366 AQI days and all 298,656 scheduled PM₂.₅ hours across 34 stations in 2024. All 366 days and 281,788 hours (94.35%) had verified outcomes. The 16,868 unlabeled hours count toward prediction coverage only. Every fit variant scored on exactly the same labeled population within its product. The older Phase 4–5B common population required persistence and seasonal baseline predictions at both delays and scored 265,994 hours. Compare each Phase 3B weather result with its base row above. [Historical scoring population](../phase4/REPORT.md) · [Complete metrics including confusion counts and false-positive rates](results/development_metrics.csv)

## Seasonal performance

Each entry shows MAE with base inputs → with weather. The seasonal blocks follow the target's IST date. Seasonal counts refer to labeled outcomes.

| Product | Season | Scored | Ridge | XGBoost | Weighted XGBoost |
| --- | --- | ---: | ---: | ---: | ---: |
| AQI | Winter · Dec–Feb | 91 | 41.08 → 34.06 | 35.74 → 33.71 | 35.17 → 33.26 |
| AQI | Pre-monsoon · Mar–May | 92 | 27.75 → 26.85 | 28.49 → 25.80 | 28.91 → 26.30 |
| AQI | Monsoon · Jun–Sep | 122 | 26.49 → 19.10 | 25.54 → 17.31 | 24.31 → 18.06 |
| AQI | Post-monsoon · Oct–Nov | 61 | 30.47 → 32.77 | 27.44 → 27.62 | 27.71 → 28.38 |
| PM₂.₅ | Winter | 71,066 | 59.76 → 56.81 | 59.73 → 54.30 | 61.20 → 56.01 |
| PM₂.₅ | Pre-monsoon | 70,623 | 31.98 → 32.91 | 30.10 → 29.32 | 30.34 → 29.92 |
| PM₂.₅ | Monsoon | 92,411 | 21.94 → 20.70 | 17.85 → 16.29 | 18.25 → 16.63 |
| PM₂.₅ | Post-monsoon | 47,688 | 62.82 → 62.19 | 57.36 → 58.50 | 59.66 → 60.79 |

October–November contained eight severe AQI days and 11,041 severe station-hours. It is a meaningful weakness despite the annual MAE improvement. Weather XGBoost also missed all 1,123 severe pre-monsoon station-hours. The daily pre-monsoon and monsoon blocks had zero severe days, so severe recall is undefined in those blocks. Undefined metrics are blank in the CSV. [Seasonal and quarterly metrics](results/development_metrics.csv)

## What each weather family added

Four fixed XGBoost runs per fold removed one family at a time. Each delta is **MAE after removal minus full-weather MAE**. A positive value means keeping those variables helped. The quarter counts show how often the sign favored retention. Ventilation uses both wind speed and mixing depth, so both relevant removal tests also drop ventilation.

| Family removed | AQI Δ MAE | Quarters helped | PM₂.₅ Δ MAE | Quarters helped |
| --- | ---: | ---: | ---: | ---: |
| Temperature and relative humidity | +1.29 | 3/4 | +0.43 | 3/4 |
| Wind components, speed and ventilation | +0.08 | 1/4 | +0.19 | 4/4 |
| Boundary-layer height, elevated gradient and ventilation | +0.38 | 3/4 | −0.10 | 2/4 |
| Precipitation | +0.80 | 3/4 | +0.17 | 4/4 |

Temperature and humidity together gave the largest average benefit for both products. Rain and wind helped hourly PM₂.₅ in all four quarters. Dropping mixing inputs gave a slightly lower hourly MAE of 36.19 and 1,000 fewer false alarms, while severe recall fell from 48.2% to 46.8%. For AQI, dropping wind changed MAE by just +0.08, improved RMSE to 32.84 and yielded seven severe hits with zero false alarms. These are conditional differences from refitting one model family over one development year. The correlated variables and shared ventilation term prevent adding the deltas together or attributing the temperature–humidity improvement to humidity alone.

## Engineering and evaluation decisions

- **Use the forecast available at issuance.** Each row joins to the audited 06 UTC GFS trajectory eligible at the common 22:00 IST cutoff. Daily AQI uses separate six-hour elapsed and 18-hour future summaries at the Delhi reference. A station-hour uses its own location and target interval. Withheld coordinates leave the row in place with missing weather and an audit flag. All eligible development stations had coordinates. ERA5 observations and empirical humidity adjustments play no part in this build. [Feature definitions, units and limits](FEATURE_DICTIONARY.md)
- **Reconcile bulletin status by date and value.** The immutable weather report counted 729 dates carrying the exact status `national_verified`. Its two excluded dates, 8 January and 15 November 2023, carry `national_verified_visual` in the national source. Both have a numeric national label and a complete weather window. The builder checked all 731 values against the Phase 3A daily release and retained all 731. The corrected count describes this join. The earlier release and its 729-count record remain reproducible. [Reconciliation code](build.py)
- **Simulate the quarterly decision.** Each quarter trains on expanding earlier issue groups. An issue's last outcome must have finished and cleared its delay before the first validation issue. All stations and all 24 leads stay together. The default delay is three hours for monitors and 24 hours for the national bulletin. All eight fold receipts match the corresponding published Phase 4 receipts. [Fold cutoffs and population counts](results/folds.csv)
- **Change one thing at a time.** Ridge uses training-fold medians, standardization, one-hot categories and α = 10. XGBoost uses 160 histogram trees, learning rate 0.05, L2 penalty 5, 128 bins and seed 42. Depth is 2 for AQI and 4 for hourly PM₂.₅, with minimum child weights 8 and 64. Severe weighting doubles the contribution of severe training rows. Validation outcomes never determine preprocessing, weights or cutoffs. The experiment used two CPU threads and 80 fits in total, including the 32 family-removal fits. [Ridge configuration](../phase4/baselines.py) · [XGBoost configuration](../phase5/models.py) · [Severe weights](../phase5b/models.py)

## Release and verification

| Local output under `data/experimental/` | Contents | Manifest SHA-256 |
| --- | --- | --- |
| `phase3b_development_v1/` | 731 AQI rows and 640,296 scheduled station-hours in 2023–2024, including 586,081 labeled PM₂.₅ hours. Two joined Parquets, one issue-provenance Parquet and a manifest. | `728aff3fec414492ef71771d9654ba4e0afd39b63db56fa5498203849505b276` |
| `operational_weather_v1_target_20250101_20251231/` | Separate weather-only release. All 365 dates, 700,800 point-window rows, 1,096 manifest-indexed files and 143,832,025 payload bytes. | `0ea4f302154ecf2bd2d020153419220f1dc21d367c52f4e9df9f03308841c880` |

The weather publisher used only the frozen census, station directory, and staged forecasts and receipts for the 2025 path. An independent audit reopened the published payload and checked hashes, membership, native grids, masks, accumulations and both forecast clocks. Its coverage contains weather dates and archive evidence only. Original publication and local historical receipt times remain unknown. Development reads were restricted by physical target time before returning labels. The application continues to serve its existing replay. [Weather publisher](../reports/meteorology/publish_weather.py) · [Independent audit](../reports/meteorology/audit_weather_release.py)

The joined development release reproduced from its pinned inputs on a second build. Independent audits passed on both published weather releases. All 38 development model, feature and holdout-guard tests and all 47 meteorology tests passed. The model checks include an independent comparison of the three base AQI results with the previously published MAE and severe-alert counts. [Phase 3B regression tests](test_phase3b.py)

## Recommendations for final optimization

1. **Daily AQI.** Carry full-weather XGBoost forward for the point forecast. Keep weather Ridge as the warning benchmark with 13 of 17 severe days detected. Evaluate the wind-removal variant as a simpler challenger. With only 17 severe days, a single changed hit moves recall by nearly six percentage points.
2. **Hourly PM₂.₅.** Carry the full-weather and mixing-removal XGBoost variants forward. Compare weighted XGBoost against an explicit acceptable false-alarm count before choosing a warning model. Review misses by station and episode in pre- and post-monsoon development data.
3. **By 11 December.** Use the same issue-level folds for a short, predeclared comparison of these candidates. Define the point-error objective and warning tradeoff, record the chosen features and configuration, then freeze them before any separately authorized holdout evaluation. This phase ran fixed configurations only.

## Reproduce from the repository root

Use the Phase 5 pinned environment (`phase5/requirements.txt`) with the local Phase 3A and development weather releases available. The weather-only publication command also needs the verified staged weather payload. Repeated publication checks the immutable release for equality.

```powershell
$py = ".\data\experimental\phase3a_env\Scripts\python.exe"
& $py -B -m phase3b.build
& $py -B -m phase3b.evaluate
& $py -B -m unittest phase3b.test_phase3b phase5.test_holdout_access phase4.test_phase4 phase5.test_phase5 phase5b.test_phase5b
& $py -B reports/meteorology/publish_weather.py --target-start 2025-01-01 --target-end 2025-12-31 --weather-only
& $py -B reports/meteorology/audit_weather_release.py --target-start 2025-01-01 --target-end 2025-12-31
& .\venv\Scripts\python.exe -B -m unittest discover -s reports/meteorology -p 'test_*.py'
```
