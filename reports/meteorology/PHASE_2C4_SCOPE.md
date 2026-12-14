# Phase 2C.4 revised historical weather scope

The mandatory period is **1 January 2023 through 31 December 2025, by IST target date**. It contains 1,096 archive-qualified dates (365, 366 and 365 by target year). The first forecast was initialized on 31 December 2022. The final forecast was initialized on 30 December 2025. This 38% smaller cohort takes precedence over the original 1,770-date acquisition plan. The older forecasts and their request history remain available for separate sensitivity experiments.

## Local checkpoint audit

| Measure | Verified or observed |
|---|---:|
| Staged dates across the frozen census | 461 |
| Staged dates by IST target year | 308 in 2021, 152 in 2022, 1 in 2024 |
| Staged dates within the mandatory period | 1 |
| Dates remaining in the mandatory period | 1,095 |
| Staged station and Delhi-reference weather rows | 885,120 |
| Missing native cells reported by staged receipts | 0 |
| Verified national AQI joins across staged dates | 461 |
| Verified PM2.5 joins with at least three quarters | 771 |
| Staged regional, hourly and receipt bytes | 180,537,887 |
| Separate cached historical TARs | 1,840 files, 293,868,544 bytes, excluding benchmark archives |

The staged weather matches the 16 October 2024 target in the revised period. The staged PM2.5 overlap comes from that date. The target period has 1,093 verified national AQI labels across 1,096 dates. Three label gaps remain null. The three missing labels do not affect weather eligibility.

## Acquisition strategy and limits

1. Reuse staged data and original request IDs. When acquisition is explicitly resumed, prioritize the most recent incomplete dates. Start with a short explicit period to confirm provider reliability, then use bounded same-month GDEX batches. The default dry run planned 38 batches without making requests. Keep the 06 UTC initialization and the existing 22:00 IST cutoff, required fields, masks, spatial grid and rain checks. Keep original publication and historical local receipt unknown.
2. The narrow benchmark projects about **729 MB** of transfer for 1,095 outstanding dates. The mean measured size of the staged grids, hourly tables and receipts projects about **429 MB** of additional staging. Both use decimal MB. The projections exclude transient files, extra transfers after errors and a second local copy for publication. [Measured benchmark](NARROW_BENCHMARK.md)
3. May 2022 request 1020739 is evidence about the delivery path. Ordinary streamed retrieval repeatedly stopped early. A complete explicit range delivered 22,558,720 bytes. All 1,573 TAR members passed inventory checks and 31 selected dates passed the numerical gates. The repeatable byte counts alone do not identify the faulty server or proxy component. Keep bounded retries and an isolated-archive checkpoint. Confirm an unchanged strong ETag before appending partial bytes. An uncertain submit must be reconciled with GDEX before another POST. [Recovery checkpoint](PROGRESS.md)
4. If GDEX bulk staging repeatedly fails, compare NCAR THREDDS NCSS on a few dates. It can subset the regional grid on the server and avoids the bulk-job queue and TAR delivery path. The existing 13-lead regional reference used 3.51 MB per issue in the pilot. Check availability of both humidity diagnostics and exact pressure levels before adopting NCSS, and compare on matching operational runs. NCSS uses the same archive, so it provides a separate retrieval route with correlated source risk. [NCAR access methods](https://gdex.ucar.edu/datasets/d084001/dataaccess/) · [Unidata NCSS reference](https://docs.unidata.ucar.edu/tds/current/userguide/netcdf_subset_service_ref.html)
5. NOAA AWS indexed GRIB ranges avoid those staging jobs and provide an independent delivery path, but each selected message still covers the global grid. The 13 cached indexes for the benchmark estimate an upper bound of 148.4 MB before removing duplicate precipitation descriptors, about 162 GB if scaled linearly to the missing dates. Use bounded GRIB retrieval for verification or isolated gaps, with original GRIB parameter, level and accumulation checks and local spatial cropping. Archive timing eligibility still comes from the frozen issue ledger. [NOAA GFS on AWS](https://registry.opendata.aws/noaa-gfs-bdp-pds/)

The remaining blocker is obtaining and validating the 1,095 missing dates. A metadata listing alone does not supply weather inputs. Use complete selected-period releases with target overlap documented and a later chronological evaluation period held aside from fitting and tuning. Neither future observations nor reanalysis may fill missing operational forecast values.

## Reproduction

From the repository root:

```powershell
python -B reports/meteorology/run_historical.py --dry-run
python -B reports/meteorology/run_historical.py --dry-run --target-start 2025-12-01 --target-end 2025-12-07
python -B -m unittest discover -s reports/meteorology -p 'test*.py'
```

The same inclusive dates are accepted by `publish_weather.py`. It refuses absent eligible dates and writes a distinct immutable release with scoped coverage and checksums. Prior releases and staging stay in place. Acquisition was not restarted as part of this revision.
