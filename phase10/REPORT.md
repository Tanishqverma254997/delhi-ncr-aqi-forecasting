# Phase 10A · Final training and serialization

On 14 December 2026, the cloud trainer published **eight fitted models** in `data/serving/phase10/phase10a-v1/`. Git retains the [manifest](releases/phase10a-v1.json) and [external SHA-256 digest](releases/phase10a-v1.sha256). The fitted files and source datasets stay local. This checkpoint ends before Phase 10B.

## How to explain it in an interview

I built a repeatable way to turn historical data into saved forecasting models. First I checked the fingerprints of the input files and the software versions. Then I asked which outcomes would actually have arrived by 22:00 IST on 31 December 2024. For example, the 30 December AQI bulletin was eligible after its 24-hour reporting delay. The 31 December bulletin would only arrive on 1 January. Including it would let the model learn from the future.

Each product has one model to estimate pollution and another to flag severe conditions. I trained each twice because stations may report three or six hours late. Those delays change which observations are available when we make the forecast. They leave the forecast horizon unchanged.

Saving a model also means saving how it interprets its inputs. For instance, replacing a missing reading with a different median or changing the station codes can change a prediction. I saved the fitted transformations and column order, reloaded each model and compared every training prediction and threshold decision. This checks that saving and loading preserve behavior. Forecast accuracy on unseen dates is a separate question covered by the [historical evaluation](../phase8/historical_results/metrics.csv).

## Training population

The [frozen protocol](../phase8/PROTOCOL.md) and [configurations](../phase8/frozen_models.json) are unchanged. The source manifests, Parquet checksums, weather alignment, physical target dates and training counts passed verification for each product and delay. All 16 frozen source hashes and 17 development evidence hashes matched.

Both delays used the same labeled targets from 1 January 2023 through 30 December 2024, inclusive. The eligibility check uses the latest target end in each issue group before removing rows with missing labels. No 2025 labels entered the fits. No candidate selection, threshold adjustment or historical scoring took place.

| Product | Labels per fit | Issue groups | Latest group available on 31 Dec 2024, IST (3h / 6h) |
|---|---:|---:|---|
| Delhi daily AQI | 730 | 730 | 16:00 / 16:00 |
| Hourly PM₂.₅ across 39 stations | 585,307 | 730 | 03:00 / 06:00 |

The hourly warning model gives observations strictly above 250 µg/m³ twice the weight of other rows. The daily warning threshold is strictly above 400 AQI. Predictions are bounded to 0–500 AQI and nonnegative PM₂.₅.

## Run measurements

The eight fit times total **29.219 seconds** using the displayed precision. Publication took **42.815 seconds** including input verification, training, saving, reloading and comparison. The eight model files total 1,630,307 bytes. The manifest adds 26,203 bytes for a release of 1,656,510 bytes.

| Model | Features | Delay | Fit (s) | File (bytes) | Largest absolute prediction difference |
|---|---:|---:|---:|---:|---:|
| Daily point · XGBoost trial 11 | 48 | 3h | 0.334 | 185,389 | 0 |
| Daily point · XGBoost trial 11 | 48 | 6h | 0.302 | 184,989 | 0 |
| Daily warning · Ridge | 48 | 3h | 0.064 | 5,848 | 1.14 × 10⁻¹³ |
| Daily warning · Ridge | 48 | 6h | 0.013 | 5,887 | 1.71 × 10⁻¹³ |
| Hourly point · full-weather XGBoost | 39 | 3h | 7.031 | 311,289 | 0 |
| Hourly point · full-weather XGBoost | 39 | 6h | 7.433 | 312,117 | 0 |
| Hourly warning · weighted XGBoost without mixing | 36 | 3h | 7.587 | 311,900 | 0 |
| Hourly warning · weighted XGBoost without mixing | 36 | 6h | 6.455 | 312,888 | 0 |

All 2,344,148 bounded predictions passed an absolute tolerance of 0.000001 with zero relative tolerance. **Zero threshold decisions changed.** Each target contributes four comparisons across roles and delays. The trainer checks all rows before publishing the staged directory and refuses to replace an existing version.

The six XGBoost files use native UBJSON. The loader compares the feature order, number of boosting rounds, category levels and their types with the fitted trees. The two Ridge JSON files hold training medians, means, scales, one-hot levels, coefficients and intercepts. The manifest binds each payload checksum to a model, delay, training population, input schema, sources and software version.

## Verification

| Record | SHA-256 |
|---|---|
| Phase 8 freeze | `f868795527c309f09b2b9a04d76e734d15145af7718db243c36e493cef2c95c0` |
| Historical metrics | `6f07acb0d915f0748a3177222136c0a119d358ef56187fe5fe23fc0931816d41` |
| Phase 9 manifest, 50 files verified | `e648843681bff3597e160a7c04e8634d8a087c31d684d538b02ea0ac84d46afc` |
| Phase 10A manifest | `c3a08ce4be9c58c64cee611a209fbd2036dcc334cbb32dd8ce5744b2f0f436c8` |

In a separate process the loader accepted all eight originals and rejected 14 temporary copies. Three had truncated files (UBJSON, Ridge JSON or manifest). Eleven had a new checksum but incompatible software, source digest, row count, freeze, version, feature order, threshold, category values, category type, inventory or cutoff. The original release loaded again afterward.

All 135 tests in the [backend and development suite](../.github/workflows/development.yml) passed locally in 89.628 seconds. These included the holdout guards, synthetic Phase 7 study recovery, Phase 8 fitting rules, Phase 9 explanations, serialization and synthetic API integration. The tests used temporary fixtures for study recovery and API replay. The published Phase 7 studies passed the same checksum checks afterward.

Use Python 3.13.3 with [the development requirements](../phase7/requirements.txt). The verified environment used NumPy 2.3.0, pandas 2.3.0, PyArrow 25.0.1, SciPy 1.18.0, scikit-learn 1.9.0, XGBoost 3.4.1, Optuna 4.9.0 and threadpoolctl 3.6.0. Training works without the API dependencies.

From the repository root, verify a trusted local copy with the independently recorded digest. Keep the digest separate from the files being checked.

```python
from pathlib import Path
from phase10.artifacts import load_release

pin = Path("phase10/releases/phase10a-v1.sha256").read_text().strip()
manifest, models = load_release(Path("data/serving/phase10/phase10a-v1"), pin)
print(manifest["version"], len(models))
```

To reproduce with the matching Phase 3A, Phase 3B and Phase 7 inputs restored, choose a fresh version. The version is part of the manifest, so record the new digest printed by the trainer.

```sh
python -B -m phase9.integrity --strict
python -B -m unittest phase5.test_holdout_access phase8.test_phase8 phase10.test_artifacts
python -B -m phase10.train --version phase10a-repeat
python -B -m phase9.integrity --strict
```
