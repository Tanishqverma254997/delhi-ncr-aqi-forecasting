# Containers and continuous integration

The default `compose.yaml` starts two non-root Linux containers. The API sets `PHASE6A_PROFILE=synthetic` and loads the repo's [handwritten fixture](../phase6a/synthetic_fixture.json). It uses the same request validation, forecast timing and point-warning policy as the fitted artifact profile. The fixture contains coefficients and hourly offsets invented for UI testing. It has no training metadata or accuracy scores. The dashboard connects to `http://api:8000` on the Compose network and opens in Synthetic demo.

The API container probes `/health/ready` before Compose starts the dashboard. The dashboard health check probes Streamlit and the API's readiness route. The host ports bind to loopback by default. The build context uses an explicit source allowlist, and the Dockerfiles copy individual runtime files. The dashboard carries published 2024 and 2025 aggregate metrics, a CPCB station directory snapshot and the licensed Delhi outline. The images contain no private observations, weather cache, fitted artifacts, credentials, screenshots or virtual environments.

| Setting | Default or use |
| --- | --- |
| `AQI_API_PORT` | Host port 8000 |
| `AQI_DASHBOARD_PORT` | Host port 8501 |
| `PHASE6B_API_URL` | API address as seen by the dashboard process. Compose defaults to `http://api:8000`. |
| `PHASE6A_PROFILE` | `synthetic` in the default stack and `final` in the 2025 overlay, with `artifact` reserved for the legacy replay overlay. Running the Python API directly defaults to `artifact`. |
| `AQI_DAILY_BUNDLE`, `AQI_HOURLY_BUNDLE` | Host directories for trusted fitted artifacts in the replay overlay |
| `AQI_PHASE3A_RELEASE`, `AQI_PHASE3A_FOLDER` | Host Phase 3A release directory and its release name in the container. The name defaults to `phase3a_v1`. |

## Verify the default stack

Run from the repo root with Docker and Compose available. The HTTP smoke test needs only Python's standard library.

```powershell
docker compose config --quiet
docker compose up --build --wait --wait-timeout 120
python -B phase6c/smoke.py
Get-Content -Raw phase6c/smoke.py | docker compose exec -T dashboard python -B - --dashboard-app phase6b/app.py
docker compose down
```

On Bash, run the dashboard check with `docker compose exec -T dashboard python -B - --dashboard-app phase6b/app.py < phase6c/smoke.py`. It exercises the packaged Streamlit app against the running API, including mode changes and the published metrics view. The HTTP smoke test checks both forecast routes, absence of live and replay data in the synthetic stack, and rejection of 2025 replay requests. For alternate host ports, pass `--api` and `--dashboard` with the full URLs.

The [GitHub Actions workflow](../.github/workflows/development.yml) runs on pushes and pull requests. The Python test jobs use an explicit development-only test list. The independent container job builds both images, checks their non-root users and app directory contents, then runs both smoke checks with no historical releases. It has read-only repository permissions and keeps the images on the runner.

## Legacy 2024 replay

The replay overlay mounts the existing fitted artifacts and the one matching Phase 3A release directory read-only. Use trusted local joblib artifacts with Python 3.13.3 and the pinned runtime versions on both sides of the mount. The Phase 6A guard still limits replay to the loaded 2024 quarter and reads only predictors and timing keys for the selected request. Both example artifacts below use the 3-hour release.

```powershell
$env:AQI_DAILY_BUNDLE = "./data/serving/phase6a/daily_aqi/dev-q4-ridge-3h-v1"
$env:AQI_HOURLY_BUNDLE = "./data/serving/phase6a/hourly_pm25/dev-q4-xgboost-3h-v1"
$env:AQI_PHASE3A_RELEASE = "./data/experimental/phase3a_v1"
$env:AQI_PHASE3A_FOLDER = "phase3a_v1"
docker compose -f compose.yaml -f compose.replay.yaml up --build --wait --wait-timeout 120
docker compose -f compose.yaml -f compose.replay.yaml down
```

For two 6-hour bundles, use `phase3a_v1_delay6h` in both release variables. A stack that mixes delay scenarios needs both matching Phase 3A releases mounted. The overlay mounts only the one selected release. See the [local development guide](LOCAL_REPRODUCTION.md#phase-6a-model-serving) for the artifact contract and replay requests.

## Dependency locks and data attribution

The container locks pin the Linux runtime dependencies separately from the local Python environments. The API uses the CPU-only XGBoost wheel, while the dashboard installs Streamlit and Plotly with their runtime dependencies. The base image is pinned by version and digest. The API uses Debian's OpenMP runtime for CPU inference.

Regenerate the locks from the repo root when changing a dependency:

```sh
uv pip compile --only-binary :all: --python-version 3.13.3 --python-platform linux deploy/api.in --output-file deploy/api.lock
uv pip compile --only-binary :all: --python-version 3.13.3 --python-platform linux deploy/dashboard.in --output-file deploy/dashboard.lock
```

The offline map uses the public [CPCB station directory snapshot](../phase3a/stations.json) and the Delhi boundary by the DataMeet India community. [Boundary source](https://github.com/datameet/Municipal_Spatial_Data/tree/master/Delhi) · [CC BY-SA 2.5 India license](https://creativecommons.org/licenses/by-sa/2.5/in/)

## Verified 2025 replay

Use the default synthetic profile for an offline walkthrough. The legacy artifact overlay loads operator-trusted joblib files. Treat those as executable input. The final profile uses the Python 3.13.3 image, XGBoost CPU 3.4.1 and a pinned bundle of native tree models and numeric Ridge parameters. Its /models/provenance response includes the release inventory. The final API verifies the historical aggregate checksum, frozen source hashes, release manifest and payloads before scoring. It projects input columns only and validates the selected weather files when the request arrives.

Use `compose.final.yaml` with `compose.yaml`. Set AQI_RELEASE to the immutable training output directory and AQI_RELEASE_SHA256 to the digest recorded separately at publication. Set AQI_OBSERVATIONS to the appropriate Phase 3A directory and AQI_WEATHER to the 2025 weather-only release. Use AQI_DELAY_HOURS=3 with AQI_OBSERVATION_FOLDER=phase3a_v1 or 6 with phase3a_v1_delay6h. The primary and sensitivity deployments use distinct startup configurations. The overlay mounts only those three directories, read-only.

The optional `compose.explanations.yaml` overlay requires AQI_EXPLANATIONS and AQI_EXPLANATIONS_SHA256 for the full Phase 9 release. It displays 2024 feature importance, beeswarm and waterfall plots in Model comparison. A missing, partial or unverified release leaves those figures unavailable.

### Run and verify both delays

Run the following in a fresh PowerShell session at the project root. Stop the synthetic demo first. Use a Git checkout that respects [line endings](../.gitattributes). The archived weather release pins the original CRLF bytes of the station grid. Never replace the expected digest with one calculated from an unverified download.

The [replay settings](../deploy/replay.env) use relative paths and known public digests. No passwords or API tokens belong there. The 3-hour default uses `data/experimental/phase3a_v1`. For the 6-hour run only, set these two overrides **before** starting the stack.

```powershell
$env:AQI_DELAY_HOURS = "6"
$env:AQI_OBSERVATION_FOLDER = "phase3a_v1_delay6h"
```

For either delay, run the commands below. Omit `-f compose.explanations.yaml` from the arguments if the verified figures are unavailable.

```powershell
$stack = @("compose", "--env-file", "deploy/replay.env", "-f", "compose.yaml",
           "-f", "compose.final.yaml", "-f", "compose.explanations.yaml")
$delay = if ($env:AQI_DELAY_HOURS) { $env:AQI_DELAY_HOURS } else { "3" }
docker @stack config --quiet
docker @stack up --build --wait --wait-timeout 120
docker @stack ps
python -B phase6c/smoke.py --final-delay $delay
Get-Content -Raw phase6c/smoke.py | docker @stack exec -T dashboard python -B - --dashboard-app phase6b/app.py --final-delay $delay
docker @stack restart
docker @stack up --no-build --wait --wait-timeout 120
python -B phase6c/smoke.py --final-delay $delay
docker @stack down
```

The HTTP check verifies the release digest, 1 January 2025 predictions and warning counts for Delhi and Anand Vihar, unavailable modes and dashboard health. The Streamlit test runs inside the dashboard container and uses service DNS. It also checks the explanation panel if mounted. Both tests use inputs only. To return to the 3-hour default, open a new session or remove both overrides.

If readiness fails, inspect `docker @stack logs --tail 50`, check the selected observation directory, and verify the digests against the release records. Revert to the last trusted image and matching mounts to roll back. A missing artifact or invalid archive must never trigger an automatic switch to synthetic data.

For the CI lock, use `uv pip compile --only-binary :all: --python-version 3.13.3 --python-platform linux deploy/test.in --output-file deploy/test.lock`. Run `pip-audit --no-deps --disable-pip -r` separately for each lock file because the API and Streamlit environments have independent pins.
