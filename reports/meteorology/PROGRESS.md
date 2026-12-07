# Bounded GFS pilot v1
Frozen before archive inspection. Issue dates are January 15, April 15, July 15 and October 15 every year 2016â€“2025. Issue at 16:30 UTC, verify the following IST calendar day. Evaluate 12 and 06 UTC and use 00 UTC only when neither passes. Use the common three-hour grid. Retrieve bracketing instants from 18 UTC on issue day to 21 UTC next day inclusive (10 steps); for each hourly amount require forecast accumulation bounds spanning the interval. Regional box 27â€“33Â°N, 73â€“79Â°E, Delhi point 28.65Â°N 77.30Â°E. No whole global files.
Required at every relevant step: 10 m U/V, PBL height, 2 m temperature/RH, surface pressure, precipitation accumulation, and temperature/geopotential height at 925 and 850 hPa for an elevated stability proxy. Require 100% valid required field/level inventories, matching initialization and lead, 10/10 required GRIB objects with contemporaneous archive timestamps no later than cutoff for archive eligibility. Original first publication and local receipt remain separate unknowns. A 6-hour assumed lag is a sensitivity case only. For decoded readiness require 24/24 complete IST hour intervals, finite four-corner values, bilinear weights summing to 1 within 1e-9, no negative precipitation below -0.001 mm and redistribution error below 0.001 mm over full source intervals. Do not declare a date operationally replayed from an inventory alone. Report paired forecast errors without using them for selection. Checkpoint under data/experimental/weather_pilot_v1. Status: protocol frozen, inventory and subset investigation pending.

40/40 ERA5 references retrieved. Checked AWS inventory and object evidence for 12/06 and conditional 00 UTC. 19 dates qualify for detailed value checks, including a switch to 06 UTC in October 2024. Earlier GDEX regional samples are diagnostic until sufficient delivery evidence is available. Reused completed regional cutouts and changed acquisition order to avoid spending resources on every late cycle. GDEX allows four simultaneous requests. Use one catalogue worker and three geographical subset workers. Resume via eligible.py and catalogs.py, then validate_weather.py. No global GRIB bodies requested.

Complete. All 40 date catalogues and ERA5 windows were checked. All 190 intended forecast-eligible regional cutouts finished, with zero remaining acquisition errors. The cache also retains 55 older diagnostic cutouts. 19 dates passed timing and decoded-value criteria, 18 from 12 UTC and one from 06 UTC. The 21 earlier issue dates lack qualifying delivery evidence. All 456 hourly intervals were reconstructed at both locations. Six automated tests passed. See PILOT_FINAL.md for results and PILOT_MANIFEST.json for receipts, decisions, checksums and metrics. Substantial dry and warm differences remain for follow-up. No acquisition jobs remain. The pilot ends here.

## Historical weather availability and quality investigation, 1 December 2026 IST

The decade NOAA S3 month inventory and all 1,826 listed issue days are complete. Both legacy and modern layouts have been checked for the March 2021 transition. The bounded original-GRIB, ERA5 two-site and NOAA airport diagnostics have finished. Secondary metadata and joint bulletin-window validation are in progress. Receipts and restartable day/cycle checkpoints are under data/experimental/weather_census_v1. See CENSUS_PROGRESS.md.

Resumed on 1 December. The old GDEX worker had stopped. Verified 730 existing HTTP 200 catalogue receipts and their directory dates, hash fields and UTC timestamps. Of these, four list fewer than 48 candidate objects. Preserve those gaps for lead-by-lead checks. Restarted only the 1,178 missing catalogues. AWS, Google, airport, dew-point, regional grids and dual-window checks are cached and complete. After the worker finishes, rebuild summarize_census.py, availability_report.py and run the meteorology tests.

## Completed archive reconciliation

Complete. The 730 validated GDEX checkpoints were reused. All 1,908 planned early daily catalogues are accounted for. The issue ledger has 3,653 dates, 1,770 qualifying PM windows and 1,770 qualifying full-union windows at the file-timing gate. Historical local receipt remains unknown. 13 meteorology tests passed.

Read CENSUS_FINAL.md for the year, season and cycle tables. AVAILABILITY.md, CENSUS_DATES.csv, CENSUS_RESULTS.json and QUALITY_RESULTS.json retain the evidence. For an offline rebuild from the existing caches run python -B reports/meteorology/finish_census.py from the repository root. The early_catalog.py collector skips completed dates on a future recovery.

## Historical weather acquisition checkpoint Â· 1 December 2026

Stopped at the user-specified authentication gate. GDEX requires an ORCID-linked login for custom subsetting and a profile bearer token for API submission. The public d084001 control template is already cached. No configured GDEX API token was identified in the project environment. No bulk job was submitted, no new forecast values were downloaded, and no operational weather dataset was released.

Resume with the bounded 15 October 2024 06 UTC comparison after local authentication is available. The individual-subset reference already contains all 13 regional grids at leads +3 through +39 hours in three-hour steps. Compare identical fields, levels, units, times, masks, accumulation bounds and values before authorizing the 1,770-date build under the existing conditional approval. Measure bulk queue, transfer and processing times separately. Keep credentials out of logs and manifests. [GDEX account](https://gdex.ucar.edu/accounts/profile/) Â· [Submission requirements](https://github.com/NCAR/gdex-api-client#submit)
Phase 2C.4 resumed 4 December 2026. Authenticated bulk benchmark submitted, GDEX request 1018469, one 2024-10-15 06 UTC initialization. Control and request checkpoint under data/experimental/weather_census_v1/bulk-2024101506-*.json. Reuse this request on resume.

GDEX request 1018469 completed. All 13 bulk regional NetCDF files were retrieved and the regional archive SHA-256 was recorded in the ignored bulk-1018469 benchmark cache. Against 13 hash-verified cached grids, all 625 coordinates, initialization, leads, precipitation bounds and required-field masks agreed. Largest absolute differences were 0.0078125 Pa in surface pressure, 0.00024414 m in mixing height and 0.00012207 gpm in geopotential height. Other required fields matched. The all-level control carried dew point and specific humidity plus surplus vertical levels. Transfer was 10,823,680 bytes in 10.15 s versus 3,506,472 reference bytes and 361.47 summed historical request-seconds. Bulk queue/processing time is additional. Scaling this control projects 19.16 GB instead of the prior 6.22 GB. Stopped before historical expansion at the requested unexpected-cost gate. Next bounded comparison should select only surface, 2/10 m and 925/850 hPa levels. Retain these outputs to validate a narrower request.
Narrow extraction benchmark in progress. Surface, 2 m, 10 m and 925/850 hPa requests 1018472â€“1018475. Poll history and controls are checkpointed in weather_census_v1/narrow-2024101506. Reuse narrow_bulk.py and validate_narrow.py.
The four narrower controls passed. All 105,625 comparisons and their masks matched. See NARROW_BENCHMARK.md. Historical acquisition started with 26â€“27 February 2021. Reuse the four job IDs and inventories under weather_census_v1/historical-2021-02-26-2021-02-27. The census has 25 legacy and 1,745 modern AWS-timed dates at 06 UTC. The existing 13 meteorology tests passed.
26 and 27 February 2021 passed SHA-256, field/level, UTC clock, regional grid and precipitation checks. Both issue dates have 6 elapsed + 18 future bulletin intervals and 24 next-day PM intervals at the Delhi pilot point and Shadipur. Verified GDEX mixed-cycle TAR ranges can retrieve only 06 UTC data. Per-day output is cached alongside the four batch job records.
Native regional grids and 39 station plus one Delhi reference-point hourly series are now staged for both February dates. Station coordinates come from the existing CPCB snapshot. Historical coordinate effective dates remain unknown; IIT Delhi site_6060 is absent from the snapshot. Both following-day national bulletin labels are verified. No matching 2021 hourly PM2.5 partitions exist in observations_v2. 14 meteorology tests passed. The 28 Februaryâ€“22 March batch uses requests 1019791â€“1019794. run_historical.py continues month-by-month from that checkpoint.

## GDEX account-capacity checkpoint, 4 December 2026

The 2021-02-26 through 2021-04-30 partitions and the cached October 2024 partition passed. All 65 have a following-day verified national bulletin, and they match 771 usable PM2.5 station-hours under the three-quarter rule. Fifteen offline tests passed. See [acquisition evidence](HISTORICAL_ACQUISITION.md).

April surface request 1019826 listed a separate 601,276,416-byte converter crash dump. It was excluded. The weather-only TAR had a different order than the provider inventory. Its 1,521 members and sizes were checked by name; all 390 requested 06 UTC files passed downstream validation.

GDEX accepted May surface and 2 m requests 1019859 and 1019860, then rejected the wind submission. The July surface-only request 1019818 is already downloaded. Reuse these receipts. The 20th occupied slot coincided with repeated submission errors. Temporary provider copies for 1019791–1019794 were released after local verification. Automatic approval review declined recurring deletion of dynamically selected server-side batches because the scope of irreversible cleanup needs explicit authorization. Further submissions await the user's retention choice or provider expiry. The two pending May groups can be collected independently with the partial-batch collector. The published phase reports and final release are still pending.

## Resume on 5 December 2026

All local archive checksums matched. May surface and screen are complete locally (31 dates per group). July surface is complete. No jobs were active during reconciliation. The scalar interpolation comparison had computed fractional weights with float32 coordinates. With float64 coordinates it agrees with station staging at the original relative and absolute tolerances. The two February comparison receipts were regenerated offline. All 16 tests passed.

Run `venv/Scripts/python.exe -B reports/meteorology/run_historical.py --release-completed-staging` after checking for an existing runner. The user authorized release of only validated Phase 2C.4 provider staging jobs. The runner verifies exact member counts, source and partition hashes, local validation records, provider status and request provenance. It excludes benchmark jobs. Existing May and July group requests are reused. The approved runner resumed, confirmed release for 1019806–1019809, 1019826 and 1019829–1019831, and checkpointed the missing May wind and pressure requests as 1020584 and 1020585. After all 1,770 dates pass, `python -B reports/meteorology/publish_weather.py` verifies the exact cohort and creates the immutable local release and target overlap manifest.

May passed all 31 dates. The runner released its four staging copies after validation. June requests 1020594, 1020595, 1020597 and 1020598 are checkpointed. The 96 staged dates match 96 national bulletin labels and 771 hourly PM2.5 targets with at least three quarters.

## Standalone network recovery, 5 December 2026

The pre-recovery audit verified **430 complete issue dates** from staged file hashes and the frozen census. It excluded the incomplete May 2022 batch. May surface, wind and pressure were already complete. The outstanding 2 m delivery was GDEX request 1020739. Its separate converter crash dump was excluded. Small repeated byte ranges succeeded. HEAD reported 22,558,720 bytes. The explicit full-object byte range succeeded, and the weather-only TAR matched all 1,573 member names and lengths. The 31 eligible 06 UTC subsets passed checksum, field, clock, both forecast-window, and precipitation checks. The exact new staged count is **461 of 1,770**, with 885,120 point-window rows, 461 verified national AQI matches, and 771 hourly PM2.5 matches under the three-quarter rule. No request was regenerated and no provider copy was released during recovery.

GET polling and downloads retry up to four times with exponential backoff and jitter. Partial body bytes are reused only if the same strong ETag is confirmed on a valid range response. GDEX omitted that validator on request 1020739, so recovery fetched one bounded explicit range and checked the complete archive. The earlier repeatable errors establish a failing delivery path, while successful extraction and numerical validation show this copy was recoverable. The diagnostic cannot identify the failing proxy or server component. Exhausted or invalid archive transfers leave an isolated archive record in the corresponding group checkpoint and retain local data. The runner stops at that gate. Inspect its saved provider ID and inventory before considering regeneration of only that control. A lost submission response leaves a durable .submission intent. Reconcile the exact group, levels and dates with GDEX account status and record a confirmed request ID before clearing an intent. A failed status GET or interrupted delivery never causes a second submit.

Resume from the repository root in PowerShell after checking that the previous standalone process has exited:

```powershell
& .\venv\Scripts\python.exe -u -B .\reports\meteorology\run_historical.py --release-completed-staging 2>&1 | Tee-Object -FilePath .\data\experimental\weather_census_v1\historical-runner.log -Append
```

The runner holds an OS lock and keeps timestamped, credential-free HTTP error events in network-errors.jsonl beside the console log. It will reuse the validated May partition receipts before it considers server-side cleanup. Keep the logs and partial files in the ignored data cache. Automated meteorology suite: 23 tests, including injected disconnect, short body, status timeout, entity replacement, invalid range, TAR termination and ambiguous submission cases.

## Revised mandatory weather period, 5 December 2026

The 2023–2025 IST target period has 1,096 archive-qualified dates. Exactly one is staged. The other 460 validated dates and all existing request checkpoints stay in place. The runner defaults to the selected period, skips verified partitions, reuses saved provider requests and processes the most recent incomplete batches first. The issue date for 1 January 2023 is 31 December 2022. Publication requires complete coverage of the explicitly selected eligible dates and creates a distinct period-specific release.

Acquisition is paused. The unqualified resume command above is historical. Inspect the new plan with `python -B reports/meteorology/run_historical.py --dry-run`. The offline plan covered all 1,095 remaining dates in 38 batches. See [revised requirements, fallback comparisons and limitations](PHASE_2C4_SCOPE.md). The meteorology suite passed 27 tests.

## Seven-day December 2025 pilot

Seven targets from 1–7 December passed using requests 1022132–1022135. The 28 TARs contained 364 group-level files across 91 native leads and 739,375 values with zero missing cells. All 91 source timestamps passed the cutoff. Staging produced 13,440 point-window rows, seven matched national bulletins and 6,069 PM2.5 hours under the three-quarter rule. The independent regional samples agreed across 13,750 grid values. Transfer was 4,426,240 bytes in 40.90 seconds and first submission to validation took 300.84 seconds. Evidence is in the ignored seven-day batch folder. The pilot temporary copies were released after local validation to free provider capacity. The remaining December batch reused surface 1022148, 2 m 1022149 and wind 1022150. After checking that the failed pressure submission had no matching provider request, the replacement checkpoint was saved as 1022153.

## November precipitation recovery

Four precipitation fields were missing from GDEX request 1022166, leads +3 and +6 on the 17 and 18 November 2025 06 UTC runs. The original NOAA inventories showed the required accumulations. Retrieved the exact four fields via NCSS and verified each field's cycle, bounds, units and grid. The staged receipts retain URLs and hashes. All 29 November issue dates passed. Verified staging copies 1022166–1022169 were released. All original local files remain available.

## Assisted 2023–2025 acquisition

The independent runner took over at October and keeps the OS lock. October and September passed all 61 issue dates. The eight completed temporary provider copies 1022233–1022236 and 1022251–1022254 were released after local validation. August is next. The launcher performs period-scoped publication and an independent audit of copied hashes, exact membership, windows and target joins. The cached pilot passed the release audit and the audit rejected a corrupted test payload. All 29 automated tests passed.

August surface request 1022265 finished with a provider error but its inventory contained all 403 required 06 UTC NetCDF members. The runner recovered those exact files individually, packaged them by issue, verified the checksums and passed all 31 August dates. Provider request ID preserved. The other three validated August staging copies 1022266–1022268 were released. The recovery path checks the exact inventory before any direct downloads and reuses valid day TARs. All 30 meteorology tests passed. July requests 1022293–1022296 are queued. The resumed runner logs to historical-takeover.log.

July had one missing original forecast lead across all four GDEX groups, 13 July 2025 06 UTC +3 h. NOAA listed the original lead. Retrieved the same run and lead via NCSS, preserved the raw NetCDF and checksum, and packaged only the missing required regional layers. Checked the original clock, coordinates, units, pressure levels, accumulation bounds and missing-value masks. Original GDEX TARs and request records remain intact. All 31 July dates passed both windows. The takeover runner continued from its local checkpoints without Antigravity.

June's 30 dates passed, and temporary requests 1022324–1022327 were released after validation. May is processing under the same takeover launcher. Surface delivery is locally complete, and the runner is collecting or waiting for the other three groups. At this checkpoint 214 of 1,096 target dates are verified. The unattended launcher calls the gated release audit after the final batch. The full dataset has not yet been published.

## Standalone resume regression audit, 6 December 2026

Verified the stored payload checksums for all 735 staged issue dates. All 29 November dates are complete on this checkout. The former November KeyError came from directly looking up a field that was absent in four GDEX NetCDF members (+3 h and +6 h on 17 and 18 November). The recovery files were already local. They use the NCSS surface precipitation names, and naming differences do not explain the absence of the original GDEX fields. In 3,562 cached surface members inside the revised scope, 3,558 carried the canonical field and only those four omitted it. Unacquired batches were not represented in the scan.

The verifier and staging now use one precipitation decoder for GDEX aliases and verify the same NCSS fallback receipts for missing GDEX rain. Selection requires the same run, native grid, units and exact accumulation interval. A valid end-to-end receipt takes precedence over batch state. Reusing a window-only checkpoint checks its identity, expected windows, and the original and fallback source hashes. The standalone runner invokes all children and optional publication in the same Python environment. PyArrow was installed in the existing venv, and release validation compares UTC instants independently of the pandas timestamp storage unit.

An offline runner regression replayed both November fallback days in a disposable cache, once with no window receipt and once with an existing window receipt but no staged partition. The native precipitation and masks matched the existing verified output exactly. A second run skipped both dates. All 34 meteorology tests passed. The default scope still has 275 of 1,096 verified dates and 821 remaining.

The latest actual stop was a March surface submission whose response was interrupted. Two read-only account checks found no matching March request. The original intent and audit evidence are retained alongside the March batch as surface.submission-reconciled.json. No new requests were sent. The standalone dry run starts with the 1–31 March 2025 issue batch.

From the repository root, with no other runner active:

```powershell
& .\venv\Scripts\python.exe -u -B .\reports\meteorology\run_historical.py --target-start 2023-01-01 --target-end 2025-12-31 --release-completed-staging --publish
```

## Autonomous inventory recovery, 6 December 2026

GDEX surface request 1022658 for 1–31 March 2025 reported Error. Its inventory contains 273 of 403 required 06 UTC NetCDF members and no duplicates. The exact omissions are all 13 three-hour leads (+003, +006, …, +039) on each date from 22 through 31 March 2025. The full list is saved locally in historical-2025-03-01-2025-03-31/inventory-audit-surface-1022658.json. Existing screen, wind and pressure request IDs 1022659–1022661 are preserved.

The collector retains valid partial deliveries and records exact inventory gaps and duplicate counts. Direct duplicates are checked for length and forecast identity. Byte-identical valid copies can be deduplicated. Conflicting valid copies are withheld for NCSS recovery. The verifier requests only the absent parameters or absent forecast member's group, with the original 06 UTC cycle, exact lead, required grid, units and accumulation interval. Data and provenance from previously staged dates stay in place. At most 13 new full missing group-leads are fetched per date per pass.

The runner attempts healthy batches during each pass before revisiting unresolved dates. The persistent unresolved-weather-dates.json queue records attempt counts, batch and reason, with a maximum of three attempts per date across restarts. A 25-minute provider polling deadline defers a pending batch so other batches can proceed. An uncertain POST still retains its original intent and prevents duplicate submissions. The command exits nonzero if any selected date remains unresolved, and publication independently requires the exact cohort. A valid release can never represent partial coverage as complete.

The two live March 22 NCSS surface probes (+3h and +6h) passed, transferring 12,012 and 12,016 bytes in 6.09 and 4.49 seconds. If representative, the 130 missing surface files require about 1.56 MB. This favors targeted NCSS repair over rerunning and transferring a whole monthly batch. The previous full regional NCSS reference used about 3.51 MB per issue, versus about 0.63 MB per date in the narrow bulk pilot. Keep bulk GDEX for healthy batches and use NCSS selectively for omissions. The full acquisition was not restarted here. The ten affected dates were added to the queue with zero attempts. All 37 meteorology tests passed, including the existing network, interrupted TAR and submission tests, and new tests for partial inventories, conflicting duplicates, missing full group-days and continuing past a deferred date.

From the repository root, with no other acquisition runner active:

```powershell
& .\venv\Scripts\python.exe -u -B .\reports\meteorology\run_historical.py --target-start 2023-01-01 --target-end 2025-12-31 --release-completed-staging --publish
```

## GDEX intent recovery and 2023–2024 priority

The original 671-date queue contained 670 dates blocked by 24 unmatched intents and one date missing four native leads. Verified all 885 original staged dates. Two bounded NCSS days passed and were staged. Recovered the four exact November leads via 52 NOAA GRIB messages and staged the remaining November issue date. The cache now has 888 hash-verified dates, including 428 in 2023–2025 and 63 in 2023–2024. All 668 remaining dates are in the prioritized period. See [the recovery audit and exact unattended command](INTENT_RECOVERY_20261206.md).

## Phase 2C.4 verified acquisition totals

1,556 issue dates from the full census have staged regional and hourly data. The hourly tables contain 2,987,520 point-window rows. Each date uses the same 06 UTC initialization for both products. Staged dates span 2021-02-26 to 2025-12-30 with gaps. Membership is defined by individual receipts under `data/experimental/weather_census_v1/operational-staging/YYYY-MM-DD/`.

The mandatory 2023–2025 IST target period has 1,096 of 1,096 dates staged. Use `python -B reports/meteorology/run_historical.py --dry-run` to inspect the plan without starting acquisition. Check existing request IDs before any resume. Staging is provisional until all release checks and target-overlap checks finish. A date's archive timing evidence describes availability on a distributor. Original publication and local historical receipt remain unknown.

## Phase 2C.4 2023–2024 weather release

7 December 2026 IST. Recovered exactly three issue dates. Each replacement is the same NOAA GFS 0.25° operational run, 06 UTC initialization, and lead from the UCAR THREDDS NCSS archive endpoint. Only three regional forecast leads were replaced. The failed source bytes and their hashes, provider requests, other leads and all 728 previously staged partitions were retained. Each new receipt records the alternate endpoint, SHA-256 and the failed source it superseded. The original failed-date queue was archived locally before resolving its three entries.

| Issue date | Lead | Original response | Verified replacement |
| --- | ---: | --- | --- |
| 2024-09-17 | +3 h | A Delhi accumulation of 97,964.488 mm produced a −97,964.488 mm increment at the next lead. Surface pressure was 176.95–186.87 Pa, and other fields also contained corrupt values. | Native 0–3 h rain ranged from 0 to 2.6875 kg/m². Its values and masks matched a separate rain-only request at all 625 grid cells. The entire affected lead was replaced so pressure, temperature and the other fields came from the same sound delivery. |
| 2024-04-07 | +6 h | The response contained +3 h instantaneous fields and 0–3 h rain despite its +6 h request. Searching for the correct timestamp returned zero records, causing the scalar conversion error. | Exactly one +6 h record at every required level and 0–6 h accumulated rain from 0 to 7.1875 kg/m². |
| 2023-07-26 | +39 h | The file had the NetCDF signature but its internal header was unreadable. | Readable field grids and a uniquely matched 36–39 h accumulation in the mixed-interval precipitation product, ranging from 0 to 11.875 kg/m². |

Instantaneous fields require a unique matching valid time and the correct dimensions and level. For rain, NCSS can label the time coordinate at the midpoint of an accumulation. The exact start and end bounds identify the period. Converting cumulative rain to hourly amounts uses the original conservation and nonnegative checks. The decoder reports the exact run and lead on failure and checks new source files before creating a successful cache receipt. Broad pressure and temperature bounds detect scrambled responses while the original precipitation threshold, allowed windows and cutoff evidence still apply.

The immutable local release is `data/experimental/operational_weather_v1_target_20230101_20241231/`. It covers all **731** IST targets (365 in 2023 and 366 in 2024), corresponding to issue dates 2022-12-31 through 2024-12-30. The manifest indexes **2,194** files, excluding itself, with **330,131,924 bytes** of payload (about 315 MiB). Manifest SHA-256 is `39c009eb03d055e8c3c12c8fa66896a4cb77b2e6f5606bcc2f9f06b1a7247843`. It contains **1,403,520** hourly rows for 39 station points and one Delhi reference across both forecast products. Weather coverage overlaps **729** observed national AQI labels and **586,081** verified station PM₂.₅ hours under the three-quarter rule (**553,481** under the four-quarter rule).

The independent audit reopens release payloads and checks exact membership, all checksums, native grid and lead coordinates, masks, rain units and increments, 06 UTC provenance, unique point-window keys, and the 6 elapsed + 18 future bulletin and 24 PM₂.₅ target-hour intervals. The separate weather-only audit verified **365 of 365** staged 2025 targets, with no missing dates in any month and **700,800** hourly rows. It does not access pollution outcomes or holdout scores. The 2025 data remains in weather staging. Archive timing codes are retained, and original publication and project receipt remain unknown.

All **46 meteorology tests** passed. The six new regression tests cover timestamp selection, corrupt values, exact rain bounds, unreadable headers, immutable replacement receipts, and replay against all three original and corrected cached payloads.

Reproduce both audits and run the meteorology tests from the repository root:

```powershell
& .\venv\Scripts\python.exe -B .\reports\meteorology\audit_weather_release.py --target-start 2023-01-01 --target-end 2024-12-31
& .\venv\Scripts\python.exe -B .\reports\meteorology\audit_weather_release.py --staging-only --target-start 2025-01-01 --target-end 2025-12-31
& .\venv\Scripts\python.exe -B -m unittest discover -s reports/meteorology -p 'test_*.py'
```
