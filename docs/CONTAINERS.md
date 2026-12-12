# Containers and continuous integration

The default `compose.yaml` starts two non-root Linux containers. The API sets `PHASE6A_PROFILE=synthetic` and loads the repo's [handwritten fixture](../phase6a/synthetic_fixture.json). It uses the same request validation, forecast timing and point-warning policy as the fitted artifact profile. The fixture contains coefficients and hourly offsets invented for UI testing. It has no training metadata or accuracy scores. The dashboard connects to `http://api:8000` on the Compose network and opens in Synthetic demo.

The API container probes `/health/ready` before Compose starts the dashboard. The dashboard health check probes Streamlit and the API's readiness route. The host ports bind to loopback by default. The build context uses an explicit source allowlist, and the Dockerfiles copy individual runtime files. The dashboard carries published 2024 aggregate metrics, a CPCB station directory snapshot and the licensed Delhi outline. The images contain no private observations, weather cache, fitted artifacts, credentials, screenshots or virtual environments.

| Setting | Default or use |
| --- | --- |
| `AQI_API_PORT` | Host port 8000 |
| `AQI_DASHBOARD_PORT` | Host port 8501 |
| `PHASE6B_API_URL` | API address as seen by the dashboard process. Compose defaults to `http://api:8000`. |
| `PHASE6A_PROFILE` | `synthetic` in the default stack and `artifact` in the replay overlay. Running the Python API directly defaults to `artifact`. |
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

## Optional local replay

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

## Frozen replay and optional explanations

Use the default synthetic profile for an offline walkthrough. The legacy artifact overlay loads operator-trusted joblib files. Treat those as executable input. The final profile uses the Python 3.13.3 image, XGBoost CPU 3.4.1 and a pinned bundle of native tree models and numeric Ridge parameters. Its /models/provenance response includes the release inventory. The final API verifies the historical aggregate checksum, frozen source hashes, release manifest and payloads before scoring. It projects input columns only and validates the selected weather files when the request arrives.

Use `compose.final.yaml` with `compose.yaml`. Set AQI_RELEASE to the immutable training output directory and AQI_RELEASE_SHA256 to the digest recorded separately at publication. Set AQI_OBSERVATIONS to the appropriate Phase 3A directory and AQI_WEATHER to the 2025 weather-only release. Use AQI_DELAY_HOURS=3 with AQI_OBSERVATION_FOLDER=phase3a_v1 or 6 with phase3a_v1_delay6h. The primary and sensitivity deployments use distinct startup configurations. The overlay mounts only those three directories, read-only.

The optional `compose.explanations.yaml` overlay requires AQI_EXPLANATIONS and AQI_EXPLANATIONS_SHA256 for the full Phase 9 release. It displays 2024 development importance figures in Model comparison. A missing, partial or unverified release leaves those figures unavailable.

For an environment with a private HTTPS trust root, add a session-only BuildKit certificate bundle. For example on the managed Linux host, run these commands in order.

```sh
docker compose -p cloud9 config --quiet
docker build --secret id=ca,src=/etc/ssl/certs/ca-certificates.crt -f deploy/api.Dockerfile -t cloud9-api .
docker build --secret id=ca,src=/etc/ssl/certs/ca-certificates.crt -f deploy/dashboard.Dockerfile -t cloud9-dashboard .
AQI_API_PORT=18000 AQI_DASHBOARD_PORT=18501 docker compose -p cloud9 up --no-build --wait --wait-timeout 120
python -B phase6c/smoke.py --api http://127.0.0.1:18000 --dashboard http://127.0.0.1:18501
docker compose -p cloud9 exec -T dashboard python -B - --dashboard-app phase6b/app.py < phase6c/smoke.py
docker compose -p cloud9 down
```

Keep release directories immutable, record image IDs and digests, and check /health/ready plus a known replay issue after each change. To roll back, restore the previous image tags and matching model digest, archive paths and delay, then run the same Compose command with `--no-build --force-recreate --wait`. Keep the failed release for diagnostics. Use the synthetic profile explicitly for demonstration.

For Linux CI dependencies, regenerate with `uv pip compile --only-binary :all: --python-version 3.13.3 --python-platform linux deploy/test.in --output-file deploy/test.lock`. Genuine data checks run separately on the restored machine.
