# Phase 2C.4 historical acquisition checkpoint

On 4 December 2026 the eight cached 26–27 February 2021 TARs passed SHA-256 verification. Their 06 UTC forecasts cover both target windows. All 25 legacy-layout issue dates, from 26 February through 22 March 2021 inclusive, subsequently passed. The 15 October 2024 benchmark was reused for its historical partition. Current totals appear in [PROGRESS.md](PROGRESS.md).

| Frozen check on the first two dates | Measured result |
|---|---|
| Native forecast coverage | 13 leads per date, from +3 through +39 hours, with all 13 requested field/level combinations |
| Regional values | 211,250 field/level/cell values, zero missing |
| Hourly PM weather | All 24 intervals of the following IST calendar day on both dates |
| Bulletin weather | Each run covers six hours from 16:00 to 22:00 IST on issuance day and eighteen hours from cutoff to the next 16:00 IST |
| Local timing | All forecast inputs from the same 06 UTC run. Latest admissible archive timestamp 16:30 UTC on issuance day. Local receipt and original publication unknown |
| Rain | Regional three-hour maxima of 10.375 and 10.3125 mm respectively. Zero negative increments. Both local reference series had zero total rain |
| Station alignment | 39 directory stations and one Delhi reference point; 1,920 rows per issue across the two products. Some clock hours occur in both products |
| Target overlap | Both following dates have verified national AQI labels. The verified hourly pollution release has zero 2021 partitions |

For the initial 26 staged dates, 26 following dates have verified national AQI labels. The October target contributes 771 matched station-hours with at least one quarter of observed PM2.5, 771 with at least three quarters and 730 with all four. These counts require a weather row at the same station and interval. They are dataset coverage counts. No pollution model has been evaluated.

The CPCB directory provides one coordinate snapshot for 39 Delhi stations. Site 6060 (IIT Delhi) is absent. Station history and effective dates remain unknown. The Delhi reference point is a fixed location; it does not measure spatial variation across the entire city. Keep station identifiers even where two agencies' points share coordinates. [Directory extraction and SHA-256](STATION_GRID_POINTS.json)

GDEX staged multiple initialization cycles in some date-range TARs. HTTP byte ranges allowed recovery of just the required 06 UTC members. The downloader verifies the returned byte range, member names and sizes before checkpointing. The regional grids, point inputs, retrieval IDs, hashes and partial overlap evidence live under the Git-ignored weather census cache. Staging and final publication are separate operations. [Historical range handling](range_cycles.py) · [Window validator](verify_batch.py) · [Station/grid staging](stage_weather.py) · [Overlap audit](staged_coverage.py)

## GDEX capacity and monsoon coverage

The provider rejected two April submissions with 17 completed and three queued requests. Both rejections gave a generic server message. Four individually identified completed staging copies for 28 February–22 March were released after checksum verification of the local 06 UTC archives and derived partitions. The next two submissions succeeded. This supports an account-capacity explanation without establishing a published numeric quota. GDEX returned 8 and 9 December 2026 as expiry dates for the other completed jobs in that status snapshot. The source archive and the local datasets are independent of this temporary delivery space.

The 1–31 July 2021 surface control is cached in full. Its overlapping rain accumulations passed the −0.001 mm threshold across all 625 regional cells for all 31 issue dates. Surface-only dates do not count toward complete acquisition. Automated offline tests now include a cache recovery check that disables network access.
