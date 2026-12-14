# Audit of the 2025 holdout access exception

**6 December 2026 IST.** The initial Phase 5 regression command selected the complete Phase 3A test module. That included three full-release integrity tests that read real 2025 labels. This audit used the recorded test output, source code, existing 2024 results and synthetic fixtures. It generated no model fits or performance scores.

## Which tests accessed the labels

All three tests belonged to `phase3a.test_phase3a.PublishedTests`. In the recorded verbose run each line showed the test name and `ok`. The runner reported 34 tests and `OK` overall. These tests execute assertions in memory. The recorded run printed no label values, forecast errors, performance summaries or failure diagnostics. A failing array comparison could expose values, which is one reason full-release checks now require explicit authorization. [Release tests](../phase3a/test_phase3a.py)

| Test | What it read and checked | Information returned |
|---|---|---|
| `test_daily_target_matches_every_national_source_value` | National CPCB values and window clocks from the source bulletin Parquet, and the three-hour daily feature release. It compared clocks and all published daily labels against their source and checked the documented single national gap on 1 January 2025. | `ok`. The label, clock and null assertions passed. |
| `test_hourly_grid_and_every_target_match_the_accepted_partitions` | The three-hour hourly release's station IDs, start clocks and PM2.5 labels. It read released observations for every accepted station-year, including 2025, and checked inventory, hourly grids and target equality including nulls. | `ok`. The inventory, grids and labels matched. |
| `test_latency_scenarios_change_features_but_preserve_outcomes` | The three- and six-hour Parquets for both products, including 2025 target keys, labels and three timing or pollution features. It verified checksums and provenance, compared keys and labels across delays, and checked the expected timing and feature changes. | `ok`. Outcomes matched across delays and the feature assertions passed. |

These were the three real-label readers in the Phase 5 test exception. Phase 3A's synthetic 2025 cases use invented observations. Earlier release publication and the Phase 4 provenance audit deliberately processed the full period for data verification. The old Phase 4 reproduction command also selected the entire Phase 3A test module. The year was therefore already accessible for release verification, even though the Phase 4 and 5 evaluators scored 2024. [Phase 3A release history](../phase3a/PROGRESS.md) · [Phase 4 release audit](../phase4/REPORT.md#independent-phase-3a-audit)

## Did the labels influence modelling or scoring?

| Step | Evidence |
|---|---|
| Training inputs and folds | Before this audit's guard was added, the Phase 4 loader already passed an IST 2023–2024 target-date filter to Parquet. It used window end for daily AQI and interval start for hourly PM2.5. A December issue for a January 2025 target therefore stayed outside development. Folds independently checked the target year and fitted only eligible labeled history before each 2024 quarter. Hourly reference reads used the station-years in the filtered frame. |
| Feature construction and preprocessing | Phase 3A's pollution features use timestamp-keyed history up to the issue cutoff. Bulletin lags use earlier eligible windows. Ridge fitted imputation, scaling and encoding inside each training split. XGBoost built category vocabularies from the training rows and fitted on those rows. The integrity tests returned no objects to either evaluator and wrote no model inputs. |
| Hyperparameters and model selection | The Phase 5 source fixed one XGBoost configuration per product before the replay. The evaluator has no parameter search, validation-driven early stopping or route from the release assertions into a model choice. The run logs and report record 2024 comparisons. No final candidate was declared on the basis of 2025 performance. |
| Performance evaluation | The scoring path restricts the reporting population to 2024 and compares it with the published Phase 4 metrics and fold receipts. I checked all 16 existing fold receipts and all 64 Phase 5 fit rows against those development counts. The three existing Phase 5 CSV hashes match the previously recorded run. The release assertions did not call the model or scoring path. |

This verifies the recorded Phase 5 workflow. The evidence supports that no 2025 label values or holdout performance feedback entered Phase 5 fitting, preprocessing, model choices, hyperparameters or scoring. The audit can establish the recorded code and run behaviour. It cannot reconstruct undocumented human decisions. [Feature code](../phase3a/features.py) · [Development folds](../phase4/design.py) · [Baseline preprocessing](../phase4/baselines.py) · [XGBoost settings](models.py) · [Phase 5 evaluator](evaluate.py) · [Fold receipts](../phase4/results/folds.csv) · [Fit metrics](results/fit_metrics.csv)

## Development guard

- Phase 4 and 5 read only the fixed 2023–2024 slice. The loader checks returned target timestamps before converting label and feature columns into pandas. Fitting and hourly reference reads reject out-of-range targets before preprocessing or reading source station partitions. Scoring checks that the target date and issue agree and that the target belongs to 2024.
- Ordinary discovery of the Phase 3A test module skips the full-release class before it opens any dataset. Full Phase 3A rebuilds, its raw label loaders and the Phase 4 release audit also fail closed by default. An expressly authorized release operation can use the dedicated `--allow-holdout-labels` flag. That flag cannot unlock the Phase 4 or 5 development evaluators.
- The guard applies to these repository entry points. Full-file checksum verification and Parquet storage can still touch bytes shared by both periods. The protection controls which labeled records reach development code. Direct reads through other tools require separate access control. [Guard implementation](../phase3a/access.py) · [Synthetic regression tests](test_holdout_access.py)

The audit command below ran 25 tests successfully and skipped the full-release class. The tests used synthetic labels and made no model fits. Direct invocations of the build and release-audit commands without the opt-in both exited before starting their full-release operations.

```powershell
$auditPy = ".\data\experimental\phase3a_env\Scripts\python.exe"
& $auditPy -B -m unittest phase5.test_holdout_access phase5.test_phase5.ReplayTests.test_holdout_rejected_before_building_reference_predictions phase5.test_phase5.ComparisonTests phase4.test_phase4.SplitTests phase4.test_phase4.ScoringTests phase3a.test_phase3a -v
```

## Is 2025 still valid for final evaluation?

**Yes, for a final Phase 4/5 pipeline frozen before its first 2025 scoring run.** The integrity assertions checked data consistency and provided no prediction feedback to guide Phase 5 development. The exception therefore did not invalidate the statistical comparison for a pipeline and scoring protocol fixed using development data. Freeze the features, model configuration, preprocessing, alert thresholds, latency scenarios and scoring rules before running that evaluation.

The repo separately documents a legacy PM2.5 prototype benchmark scored on a reused 2025 period. Its calendar dates overlap this holdout, and the corrected release uses a different clock reconstruction and target pipeline. This audit did not measure exact station-hour overlap. The corrected 2025 hourly result can evaluate the frozen Phase 4/5 pipeline. A claim of entirely fresh hourly validation for choices informed by the legacy benchmark would require data beyond that prior exposure. The legacy benchmark covered station PM2.5. This audit found no comparable prior scoring of the corrected daily national AQI product. [Legacy benchmark history](../README.md#what-the-prototype-benchmark-established) · [Legacy split dates](../src/models/train_model.py)
