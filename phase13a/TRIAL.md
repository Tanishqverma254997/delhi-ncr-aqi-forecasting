# Phase 13 · Private issue trial

From the repository root, with the [Phase 13A environment and checked model bundle](README.md#running-the-experiment), run once on **15 December 2026 IST**.

```powershell
.venv-13a/Scripts/python.exe -u -m phase13a.trial --target 2026-12-16
```

Add `--check` to verify the calendar, release, cached bulletin pair and inventory if present, and key availability if OGD still needs fetching. This makes no requests or predictions. A fresh target needs the existing data.gov.in key in `CPCB_API_KEY`. Keep the computer awake with an accurate clock and network through completion. A local one-time Codex run was scheduled for this issue. The repository itself installs no timer.

## Timing and recovery

1. The runner waits until 21:15 IST. It reuses checked files, collects the 06 UTC GFS cycle (f003–f039 every three hours), and requests the CPCB quarter-hour histories ending at 19:00 IST. Collection is serial. Phase 10 retries transport failures, 408 and 5xx. One delayed retry of an exhausted source is allowed if time remains. Throttling, invalid evidence and incomplete required inputs stop the run.
2. Before 22:00 IST, verify all transfers, bulletin lags, matching sites, normalized provider coverage and complete projected point inputs. The 3 h models use the matched network for city inputs and only stations with all predictors for all 24 hours for PM2.5. Save the verification time, release, selected IDs and a digest of receipt sidecars in `verified.json` under `data/phase13a/<target>/`. A missing checkpoint at 22:00 means no issue.
3. At 22:00 IST, run the frozen point models via the existing Phase 10 SQLite batch. Write a validated local `forecast.v1.json` by atomic replacement from a temporary file. No external publication or warning output occurs.
4. After interruption, rerun the identical command. An open SQLite write transaction excludes concurrent runners for that target. A completed source retains its original receipt. Recovery rechecks the verified inputs, reuses the committed batch or retries interrupted inference, and rejects a differing existing snapshot. Never edit receipts or force a missed issue. At target midnight the trial expires.

## Static file contract

`delhi-forecast/1` contains `experimental`, `target`, `issue`, `expires`, `timezone`, `model_sha256` (release manifest) and `delay_hours`. Times include offsets. `aqi.value` represents Delhi's 24-hour window from `aqi.start` to `aqi.end` at 16:00 IST on the target. Each key in `pm25.stations` is a [frozen station ID](../phase3a/stations.json) with 24 numbers in µg/m³, starting at `pm25.start` (midnight IST) and spaced by `pm25.step_hours`. Values are rounded to two decimals. Missing stations have no entry.

A future static client should fetch the target-specific file, reject unknown schemas, require tomorrow's IST target and `issue <= now < expires`, recheck expiry on display and hide missing or expired forecasts. Never fall back to yesterday's snapshot. Keep raw inputs and receipts private.

## Evidence before the window

On 15 December, both CPCB national bulletins ([14 December](https://cpcb.gov.in/backend/storage/daily_aqi_bulletin/AQI_Bulletin_20261214.pdf) and [9 December](https://cpcb.gov.in/backend/storage/daily_aqi_bulletin/AQI_Bulletin_20261209.pdf)) passed verification. Receipts were at 02:39 IST. The pinned directory and [OGD inventory](https://data.gov.in/resource/real-time-air-quality-index-various-locations) arrived at 02:51 IST. OGD returned 413 records across 59 Delhi sites, labelled 02:00 IST. These four files are only the early inputs. Station eligibility depends on the remaining 13 GFS files and 39 workbooks.

31 of 39 fitted sites matched on name, operator and coordinates. The [Delhi station list](https://aqi.delhi.gov.in/stations) was useful for identity checks only. Its readings were dated 13 December. Use neither that page nor OGD summary values for model concentrations.

| Frozen IDs | Unresolved discrepancy |
|---|---|
| 103, 104, 106, 108 | CRRI Mathura Road, Burari Crossing, IGI T3 and Aya Nagar are within 0.0001° on both axes. OGD says IITM, the frozen directory says IMD. |
| 105, 107, 109 | North Campus, Pusa and Lodhi Road have both agency and coordinate conflicts. OGD also lists a separate IMD Lodhi Road under IITM. |
| 1563 | Pusa DPCC has a coordinate conflict. The frozen Pusa sites share coordinates while OGD distinguishes them. |

All eight stay excluded pending authoritative ID continuity or relocation evidence. No aliases or coordinate substitutions were added.

## Calendar and permissions

For 2027, [DoPT memorandum 12/2/2023-JCA, 16 July 2026, Annexure I](https://cdnbbsr.s3waas.gov.in/s3kv05c620bb840f3c37721275743f5e1a/uploads/2026/12/2026120276.pdf#page=4) covers central offices in Delhi/New Delhi. PDF SHA-256 is `cbf5fba667f408d9005f298555993f410908a4791de4d7d8a52293b45b1813ea`. The experimental calendar includes 17 observances on 16 dates, with two on 15 August, Diwali on 29 October and no restricted holidays. Phase 2D's following-day eligibility applies. This is a proxy for 2027 only. Reconcile with [Delhi GAD](https://gad.delhi.gov.in/notifications) general-office orders and any later amendments before relying on jurisdictional equivalence. A bank calendar cannot establish that equivalence.

[CPCB copyright](https://www.cpcb.gov.in/copyright-policy) and [website policy](https://cpcb.gov.in/website-policy) describe personal download and printing and approval for other uses. No explicit permission for recurring automated exports or publishing derived model outputs, or numeric export quota, was verified. Before recurring use or public launch, ask CPCB at `ccb.cpcb@nic.in` to confirm permitted request frequency (one daily batch, up to 39 station exports), caching and retention, attribution, and publication of independent AQI and PM2.5 predictions without raw records. OGD terms do not resolve the separate CPCB export question. No approval has been obtained.

Run the same offline controls as CI with `.venv-13a/Scripts/python.exe -B -m unittest phase13a.test_live.Controls phase13a.test_trial -v`. Test clocks and example rows stay isolated from real issue directories.
