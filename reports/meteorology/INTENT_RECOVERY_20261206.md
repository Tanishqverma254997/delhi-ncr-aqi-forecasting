# Phase 2C.4 provider recovery and 2023–2024 acquisition

## Checkpoint audit

The failed run left 671 unresolved IST target dates. Of those, **670** reached the attempt limit while blocked behind **24** outstanding bulk submission intents. The remaining date was the 7 November 2024 target. GDEX and both tested NCSS endpoints lacked the +30, +33, +36 and +39 hour leads of the 6 November 06 UTC run. The original NOAA AWS archive retained all four.

The original queue and authenticated GDEX history are retained in the Git-ignored weather cache. The staged file hashes matched for all **885** dates at the start. Two complete NCSS pilot dates and the one repaired NOAA date passed the standard validation and were staged during this audit. The current counts are **888 overall**, **428 of 1,096** in the 2023–2025 release scope, and **63 of 731** in the new first-priority 2023–2024 release scope. The remaining **668** dates all target 2023 or 2024.

| IST target month | 2021 | 2022 | 2023 | 2024 | 2025 |
|---|---:|---:|---:|---:|---:|
| January | 0 | 31 | 0 | 1 | 31 |
| February | 2 | 28 | 0 | 0 | 28 |
| March | 31 | 31 | 0 | 0 | 31 |
| April | 30 | 30 | 0 | 0 | 30 |
| May | 31 | 31 | 0 | 0 | 31 |
| June | 30 | 1 | 0 | 0 | 30 |
| July | 31 | 0 | 0 | 0 | 31 |
| August | 31 | 0 | 0 | 0 | 31 |
| September | 30 | 0 | 0 | 0 | 30 |
| October | 31 | 0 | 0 | 1 | 31 |
| November | 30 | 0 | 0 | 29 | 30 |
| December | 31 | 0 | 1 | 31 | 31 |
| **Total** | **308** | **152** | **1** | **62** | **365** |

## GDEX reconciliation

The authenticated status request returned 20 retained records, 18 completed and two terminal errors. Its success confirms that the token worked for account history at audit time. The retained count agrees with the earlier observed account saturation. NCAR's API documentation describes a different general open-request limit, so treat 20 as an observed ceiling for this account. The previous queue retained the last error, so it does not prove the original rejection reason for each intent. The timestamps, rapid creation of 24 pending POST records and account status support capacity pressure as a likely shared trigger. [NCAR request status and staging policy](https://github.com/NCAR/gdex-api-client#status)

None of the 24 intents had an exact match. The only overlapping request, 1022686, covers surface data for the second half of October 2024. Its local counterpart already has a checkpoint. The outstanding October intent requests 2 m fields. Matching only by date would incorrectly reuse the surface request for screen-level weather. Automatic reconciliation compares both date endpoints, initialization selection, bounding box, native format, parameter, level and product codes to the confirmed group-specific controls. It adopts only a unique match and retains the original intent. Absence or ambiguity never authorizes a duplicate POST. A conservative capacity preflight also prevents a new GDEX batch from starting if the account already appears full. The optional release of November's temporary deliveries was deferred by automatic approval review pending stronger batch-wide evidence. This is no longer required for the proposed NCSS resume.

## Bounded recovery and cost

| 06 UTC issue | Native leads | NCSS response bytes | Transfer wall time | Local validation and staging |
|---|---:|---:|---:|---:|
| 1 December 2023 | 13/13 | 3,617,964 | 43.22 s | 3.29 s |
| 15 January 2024 | 13/13 | 3,617,948 | 50.41 s | 2.83 s |

The pilot used three concurrent lead transfers. Each day passed the same 25 × 25 grid, 13 native lead, station interpolation, accumulation conservation and cutoff checks as bulk GDEX. The narrow GDEX benchmark transferred about 0.63 MB per issue. NCSS used about 5.7 times as many bytes for a complete day. Its advantages are bypassing the staging queue and fetching only absent leads and groups. A straight extrapolation of the two timings to 668 full days is about **2.42 GB and 8–9 transfer hours**, before retry overhead and any savings from the existing GDEX surface delivery. These are planning estimates, not measured full-run results.

November's four exact leads required **47,115,525 bytes** from **52 original GRIB2 messages**. The recovery verified initialization, variable identities, pressure levels, units, exact lead or accumulation bounds, and the regional crop. The day was staged only after both forecast windows passed. Original message and subset hashes are retained with the recovery receipt. The higher cost makes these original-message ranges useful for isolated archive gaps. They are too expensive as a routine full-period fallback. [NOAA operational forecast archive](https://registry.opendata.aws/noaa-gfs-bdp-pds/)

## Resume 2023–2024 first

The alternate route shares one regional NCSS transfer per missing lead when multiple groups are absent. It reuses known GDEX request IDs and delivered files. It applies a fresh bounded attempt budget only to dates entering this recovery mode for the first time and archives their old failure reasons in the queue. It sends no new GDEX bulk requests. Publication remains gated on the exact selected cohort and the full checksum and clock audit. Phase 5B and the 2025 holdout performance files were outside this audit.

From the repository root with no other acquisition runner active:

```powershell
& .\venv\Scripts\python.exe -u -B .\reports\meteorology\run_historical.py --target-start 2023-01-01 --target-end 2024-12-31 --ncss-missing --publish
```

A successful run publishes `operational_weather_v1_target_20230101_20241231`. The separately scoped 2025 dates remain locally staged. The full 2023–2025 acquisition was not restarted.
