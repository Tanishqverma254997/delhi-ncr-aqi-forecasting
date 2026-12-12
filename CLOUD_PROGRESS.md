# Cloud recovery checkpoints

Branch `experiment/cloud-phase9`, starting revision `a958acb`. Each checkpoint runs `python -B -m phase9.integrity` and inspects the staged diff. See Git history for individual commit IDs.

## 0 · Baseline

- Reran 114 backend, legacy and scientific tests and 9 dashboard tests in isolated Python 3.13.5 environments using the deployment locks and CPU XGBoost. All passed. The earlier full-release class was skipped by the holdout guard. Historical datasets, final artifacts and generated SHAP tables are absent.
- Manifest and historical freeze receipt match f868795527c309f09b2b9a04d76e734d15145af7718db243c36e493cef2c95c0. All 16 LF-normalized source checks passed. Historical metrics hash 6f07acb0d915f0748a3177222136c0a119d358ef56187fe5fe23fc0931816d41.
- Evidence inventory has 4 matches, 9 mismatches against earlier checkpoints and 4 missing files. Restore the final Phase 7 results_multi_tier directory from the laptop. Keep original studies and Phase 8 protected. Strict verification deliberately blocks publication until recovery.
- Prior smoke checks passed on the host. Default Docker builds encountered certificate errors, then vfs exhausted storage after a temporary CA mount.

## 1 · Phase 9 corrections

15 tests passed, including six new recovery tests. Strict provenance, forecast parity and complete-run checks precede publication. The prior unverified report remains linked by revision. No historical explanations were regenerated. The missing final evidence and development tables block real runs.

## 2 · Phase 10A

18 Phase 9 and serialization tests passed. All eight model and delay pairs round-tripped on clearly synthetic, temporary fixtures. Native UBJSON and JSON Ridge state require a separately supplied manifest digest. Real training awaits complete provenance and source releases.

## 3 · FastAPI

19 API, demo and artifact tests passed. Final mode selects 3h or 6h at startup, checks an external digest and projects only input columns for the requested 2025 issue. Historical replay needs the pinned archives. Live mode returns 503. Final contract tests used a temporary synthetic release and mocked reader.

## 4 · Dashboard

12 dashboard tests passed. Legacy development replay retains its date guard. The frozen schema uses the 2025 archive and displays observation metadata, the daily precision limitation and aggregate results. SHAP figures require a separately trusted full-run digest.

## 5 · Operational preparation

Four mocked tests passed for concurrency, retry, validation and recovery. The command stages normalized files and the library accepts a pure forecast callback. Real provider adapters, receipt contracts and live scoring remain disabled pending verification.

## 6 · Packaging and CI

Python 3.13.3 with the Linux test lock passed 129 tests, the dashboard lock passed 12, and Ruff passed. Default Compose and combined final/explanation configuration validated. Removed only the failed project builds' large cache layers. Sequential BuildKit builds with temporary certificate mounts are in progress. Recheck both images and smoke tests at the next checkpoint.
