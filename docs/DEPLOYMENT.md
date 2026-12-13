# Deployment and security assessment

**14 December 2026 · Local verification complete.** Docker Desktop 4.95.0, Engine 29.8.2 and Compose 5.6.0 ran Linux x86-64 containers on Windows. No external infrastructure was provisioned. The [synthetic walkthrough](../README.md#quick-start) is the reproducible public demo. The [archive setup](CONTAINERS.md#verified-2025-replay) requires separately supplied files.

## What ran

Each run created a new Compose network and containers, waited for both health checks, tested HTTP and the packaged Streamlit app, restarted both services, waited for readiness again, repeated HTTP assertions and removed the test containers and network. Times exclude the initial image build. They are single local observations.

| Profile | Startup | Restart | API / dashboard memory after checks | Outcome |
|---|---:|---:|---:|---|
| Synthetic | 11.9 s | 6.6 s | 156 / 73 MiB | Deterministic fixtures, no historical or live output |
| 3 h replay | 11.7 s | 6.6 s | 184 / 73 MiB | 328.9 AQI, four hourly warnings |
| 6 h replay | 12.0 s | 6.7 s | 187 / 74 MiB | 325.5 AQI, two hourly warnings |

Replay used 1 January 2025 at Anand Vihar. The [smoke test](../phase6c/smoke.py) checked the public manifest pin, eight entries, one city forecast, 24 hourly intervals, point and warning scores, warning counts, dashboard health, SHAP availability and disabled modes. The dashboard resolved `api` over the private Compose network. The API and dashboard passed `pip check`. Live requests returned 503. The [earlier full-year verification](../phase10/REPLAY.md) covers all stations and both delays. No new model fitting or historical scoring was necessary.

## External feasibility

The API and dashboard images measured 874 and 852 MiB respectively in Docker before accounting for shared layers. A local working set for replay consists of the following files.

| Read-only mount | Size |
|---|---:|
| Eight models and manifest | 1.58 MiB |
| 3 h or 6 h observation release | 5.67 or 5.68 MiB |
| 2025 weather forecast archive | 137.27 MiB |
| Optional Phase 9 figures and tables | 6.59 MiB |
| **One delay including explanations** | **151.11–151.12 MiB** |

Keeping both observation releases uses **156.78 MiB** in total with shared files counted once. The full training workspace, historical acquisition caches and virtual environments are unnecessary for serving. The highest recorded container memory peaks across the smoke runs were 302 MB for FastAPI and 183 MB for Streamlit. These are separate cgroup peaks. The checks did not measure concurrent user capacity.

For a small private demonstration, start with a Linux x86-64 host, 2 vCPUs, 2 GB RAM and at least 10 GB free for images, builds and logs. No GPU is required. Allow 4 GB for more headroom during builds and concurrent sessions. The [AWS Lightsail public IPv4 Linux price list](https://aws.amazon.com/lightsail/pricing/) lists **US$12/month** for 2 GB with 60 GB SSD and **US$24/month** for 4 GB with 80 GB SSD. These are planning estimates before taxes, backups, transfer overages or a domain. Verify regional pricing before any purchase. Running locally avoids a hosting subscription.

Keep the public example synthetic. Before exposing any service, provide TLS, access control, request limits and WebSocket support for Streamlit. Keep FastAPI internal. Before transferring the genuine archive, review source redistribution terms, restrict access and verify the independently recorded digests. The local Compose configuration binds only to loopback and supplies no public ingress or authentication.

## Repository and runtime audit

* Both services ran as UID 10001 with read-only roots, dropped capabilities and no new privileges. The model, observation, weather and explanation mounts were read-only. The [build allowlist](../.dockerignore) excludes raw archives, credentials and environments. The weather grid checkout preserves the original CRLF checksum on Linux and Windows.
* The branch history was scanned for private keys, common token formats, embedded URL credentials and literal secret assignments. No matches or tracked credential paths were found. Pattern scanning cannot prove secret absence. Ignore rules cover private keys and local environment files. The tracked [replay settings](../deploy/replay.env) contain only public paths, identifiers and hashes.
* The 72,078-byte forecast CSV in `data/` is an intentionally published prototype snapshot from `f719e6c`. The prototype chart and Phase 7 SQLite studies are historical evidence. They are excluded from the runtime images. No training Parquets, local final models or virtual environments are tracked.
* The API, dashboard and CI locks contain 26, 35 and 52 exact package pins respectively. Separate `pip-audit` checks reported no known advisories after updating the CI Requests pin from 2.32.5 to 2.34.2 for [PYSEC-2026-2275](https://osv.dev/vulnerability/PYSEC-2026-2275). The original Phase 2 requirements remain a historical record. Use the [patched setup](LOCAL_REPRODUCTION.md#experimental-releases-and-weather-census) for new environments. This check covers Python lock files, not OS packages or every historical environment.
* GitHub Actions uses read-only repository permissions, commit-pinned actions and dataset-free tests. Local regression results were 136 backend and development tests plus 14 dashboard tests. The [workflow](../.github/workflows/development.yml) also checks the grid digest, container isolation, dependencies, synthetic UI and restart behavior.
