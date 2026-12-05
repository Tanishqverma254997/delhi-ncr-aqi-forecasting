# Delhi historical reconstruction, 2016–2025

**Decision on 30 November 2026 IST.** Both versioned datasets are ready for historical preprocessing within their verified scope. Delhi has **3,637 published national AQI values** in a calendar of 3,653 days. The station release has **1,246,107 usable hourly PM2.5 observations**, up from 888,945. Its six verified years fall into two separate periods, 2016–2018 and 2023–2025. The longest continuous stretch is three calendar years. The historical data cannot establish which readings had arrived by 10 PM on an individual day.

## What survived the interruption

The Git checkout had no tracked diff on resumption. The pilot report and the historical reconstruction directory contained untracked work. The local cache had 245 station-year decisions, 3,606 new national PDF downloads plus pilot originals, 2,454 failed PDF parsing checkpoints and two partial annual downloads. The parser had attempted to open a PDF page using a context-manager interface unsupported by the installed library. The downloaded PDFs were usable. Correcting the reader recovered the text without downloading those files again. The 22 incomplete national downloads were retried.

Two annual-download workers briefly overlapped across the interrupted sessions. Partial byte streams did not pass as inputs. The final 2016–2025 annual files passed all ten publisher SHA-256 checks, including the recovered 2020 and 2021 assets. Source retrieval now uses an operating-system writer lock. The completed integrity scan checked 4,209 cached or frozen files, including all 197 existing v1 Parquets. A further audit traced station checks to 880 distinct reference files. [Cache audit](audit_cache.py) · [Retrieval](obtain_history.py) · [Station evidence](manifests/station-verification.json)

## Where the two products overlap

| Year | Candidate station-years | Accepted | Accepted with January 15 pass | Usable PM2.5 station-hours | Days with 24 PM2.5 hours at one or more stations | Verified national AQIs / days |
|---|---:|---:|---:|---:|---:|---:|
| 2016 | 10 | 9 | 5 | 41,946 | 346 | 353 / 366 |
| 2017 | 39 | 13 | 3 | 52,068 | 361 | 363 / 365 |
| 2018 | 39 | 37 | 13 | 263,148 | 365 | 365 / 365 |
| 2019 | 39 | 0 | 0 | 0 | 0 | 365 / 365 |
| 2020 | 39 | 0 | 0 | 0 | 0 | 366 / 366 |
| 2021 | 39 | 0 | 0 | 0 | 0 | 365 / 365 |
| 2022 | 39 | 0 | 0 | 0 | 0 | 365 / 365 |
| 2023 | 39 | 39 | 32 | 304,293 | 365 | 365 / 365 |
| 2024 | 39 | 34 | 31 | 281,788 | 366 | 366 / 366 |
| 2025 | 40 | 38 | 31 | 302,864 | 365 | 364 / 365 |
| **Total** | **362** | **170** | **115** | **1,246,107** | **2,168** | **3,637 / 3,653** |

A station-hour is one monitoring station observed for one hour. Multiple stations measuring the same afternoon contribute different observations. Across the six represented years, **2,192 distinct dates** have a valid PM2.5 hour somewhere in Delhi, and **2,176** also have a verified national label on that date. The network supplied **39,955 complete station-days** with all 24 PM2.5 hours. These are coverage counts. The number of usable forecast examples will depend on target station, lead time, lag history and the eventual policy for late data. The COVID lockdown period falls in the four-year observation gap. Historic label coverage alone cannot test a pollution-input model in that period. [Annual and seasonal statistics](manifests/coverage.json)

## How we verified station clocks

A station-year is one station considered separately for one source year. The source Parquet stores a timestamp with a UTC timezone tag. For each accepted group the clock digits matched the **start of the 15-minute interval in Delhi local time**. For example, a printed 00:00 on January 1 becomes 18:30 UTC on December 31. Binning on an ordinary UTC hour would combine the last half of one Delhi hour with the first half of the next. The reconstruction first resolved each quarter in IST and then grouped it into a Delhi clock hour.

The frozen design chose the 25th- and 75th-percentile dates among days with at least 80 nonnegative PM2.5 readings. On each date we compared four hypotheses against the same reference quarters. Passage required at least 48 common quarters, ten distinct reference values, 90% agreement within 0.11 µg/m³, a lead of 20 percentage points over second place, and mean absolute error at most 2 µg/m³. Both dates had to select the same clock. Confirmation required at least ten complete hours and 90% hourly agreement within 0.11 µg/m³. January 15 provided a separate winter check wherever evidence was available. Missing confirmation could not be replaced by a successful January sample. [Frozen policy](../phase2/policy.json) · [Scoring](../phase2/verify.py) · [Source selection](station_sources.py)

- **111 previously accepted station-years** reused their v1 quarter files byte for byte. Their station-wide hourly files were split at local year boundaries. The prior verified hourly values and checks were reused.
- **59 accepted early station-years** comprise all eight pilot decisions plus 51 additional decisions. New hourly files were rebuilt from original 15-minute rows. Across the entire release, **3,892 of 3,894** complete confirmation hours matched the independent reference within tolerance. This measures clock and aggregation agreement on the sample dates. Both archives may ultimately rely on the same instruments.
- **192 of 362 station-years remain quarantined.** In 2019 the pinned archive supplies January–April. Thirty-five stations passed selection, but all 39 lacked usable independent confirmation on the prescribed date. The 2020, 2021 and 2022 confirmation samples also supplied zero usable PM2.5 reference series. Empty workbooks and ineligible raw dates are individually recorded. A single timestamp in another annual file cannot distinguish an interval's beginning from its end.
- **115 of 170 accepted groups also passed the January check.** Examples of inconclusive winter comparisons include Anand Vihar 2018, Jawaharlal Nehru Stadium 2023 and Punjabi Bagh 2025. Each matched all common quarters under IST start. The runner-up clock was too close to meet the required 20-point margin. A slowly changing concentration can make a 15-minute shift difficult to distinguish.
- **2022 remains a separate sensitivity candidate.** Its 39 unmapped v1 quarter files retain station IDs and hashes. During the pilot, the alternative hourly reference matched 177/177 fully comparable hours at four stations under IST start. That reference did not preserve individual quarter boundaries. Use of the quarantined material in any later experiment would require a separate label, explicit assumption and approval. [Quarantine inventory](manifests/quarantine.json) · [Pilot evidence](../reports/phase2b/PHASE_2B.md)

### Mandir Marg in winter 2018

The two fixed clock tests passed. A January discrepancy required checking the readings themselves. We compared all twelve pinned station-month files with the annual source. Of **33,129 paired valid PM2.5 quarters**, **110** disagreed by more than 0.11 µg/m³. Four occurred on January 15. The disagreements touched **105 hours**. After masking only the disputed PM2.5 quarters, **seven** hours fell below the three-quarter requirement. Both reported concentrations and all times are in the review ledger. The quarter Parquet keeps the original PM2.5 values and an explicit disagreement flag. The shared hourly conflict and review fields identify the affected hours. Raw values for other pollutants remain available. The evidence establishes disagreement, but does not establish which historical publisher copy was correct. [Paired evidence](manifests/mandir-review.json) · [Comparison](mandir_review.py) · [Aggregation](release.py)

## Coverage and quality

The denominator for hourly missingness is **1,490,232 possible hours** across the 170 accepted station-years, including hours before or after the available part of a station-year. The stored files contain **1,482,155 hourly grid rows**, including **12,244** empty hours inside represented spans. Missing intervals outside a partition's observed span count as missing in coverage. The percentage of missing data would be higher against all 362 candidate station-years. Counts below use the original concentration units, µg/m³ for all channels except CO, which uses mg/m³.

| Pollutant | v1 usable hours | v2 ≥1 quarter | v2 ≥3 quarters, released | v2 all 4 quarters | Missing at ≥3 | Raw null readings | Hours flagged for review |
|---|---:|---:|---:|---:|---:|---:|---:|
| PM2.5 | 888,945 | 1,269,817 | 1,246,107 | 1,181,081 | 16.4% | 914,098 | 19,230 |
| PM10 | 892,632 | 1,211,050 | 1,194,237 | 1,153,017 | 19.9% | 1,109,086 | 41,900 |
| NO₂ | 880,440 | 1,271,403 | 1,223,658 | 1,182,234 | 17.9% | 946,807 | 3,015 |
| SO₂ | 695,437 | 1,010,902 | 960,906 | 836,820 | 35.5% | 2,075,329 | 2,982 |
| NH₃ | 694,101 | 987,016 | 946,422 | 908,354 | 36.5% | 2,064,402 | 875 |
| CO | 860,326 | 1,232,001 | 1,186,799 | 1,066,538 | 20.4% | 1,175,949 | 27,422 |
| O₃ | 857,323 | 1,222,356 | 1,169,658 | 1,126,909 | 21.5% | 1,158,603 | 2,093 |

The original input row and source timestamp remain traceable for all **5,869,985** accepted quarter records. Within those records we found **zero** off-grid or missing timestamps, duplicate keys, negative concentrations or nonfinite non-null concentrations. Missing concentrations remain null. High concentrations, abrupt PM2.5 jumps and long constant sequences produce review flags. A genuine pollution spike can be flagged and still contribute to the mean. Each hourly concentration carries its own count of valid quarters. Three out of four means at least 45 minutes of measurements represent that hour. No interpolation was used. [Quality counts](manifests/quality.json) · [Original aggregation and flag definitions](../phase2/build.py)

| Season | Months | Possible station-hours | Usable PM2.5 hours | Coverage |
|---|---|---:|---:|---:|
| Winter | Dec–Feb | 368,232 | 312,041 | 84.7% |
| Pre-monsoon | Mar–May | 375,360 | 309,763 | 82.5% |
| Monsoon | Jun–Sep | 497,760 | 402,753 | 80.9% |
| Post-monsoon | Oct–Nov | 248,880 | 221,550 | 89.0% |

Coverage varies with pollutant, season and station. The accepted network expands from nine stations in 2016 to 37 in 2018. A changing citywide average may therefore reflect a changing mix of stations as well as changing pollution. The station ledger supports comparisons restricted to the same sites. Station IDs and agency strings trace the source records. Historical relocation, calibration and instrument replacement histories remain incomplete. The pilot documents the Mathura Road operator-name inconsistency. [All seven pollutants by season](manifests/coverage.json) · [Station history evidence](../reports/phase2b/PHASE_2B.md)

## Published Delhi bulletin labels

The target is the numeric AQI published for **Delhi** in the national CPCB bulletin, referenced to **4 PM IST** and described as the average of the preceding 24 hours. The table has one row per Delhi calendar date, with separate columns for the compiled candidate, verified national value, regional fallback, lookup URL, document hash, page, status, printed category and actual availability time. Window times describe the scheduled target even on days with a missing label. All historical availability timestamps remain null.

All **3,638 candidate dates** were compared to an original PDF. **3,633** passed automated checks for the printed date, reporting window, Delhi row, numerical AQI, category and candidate agreement. **Four** additional numeric labels passed visual review of the actual page. The 16 national nulls comprise the original 15 compilation gaps and one misdated original. The label series grew from ten pilot control dates to **3,637 verified dates (99.56%)**. [National archive](https://cpcb.gov.in/AQI_Bulletin.php) · [Date-level provenance](manifests/document-index.json) · [Release manifest](manifests/bulletin_aqi_v1.json)

| Date or group | Final disposition |
|---|---|
| 24 Feb 2018 | Page 1 prints AQI **300** and category **Very Poor**. The numeric value is clear and matches the compilation. Preserve the publisher's category discrepancy when interpreting warnings. |
| 2 Oct 2018; 8 Jan 2023; 15 Nov 2023 | The rendered Delhi rows show **200 / Moderate**, **371 / Very Poor**, and **398 / Very Poor**, respectively. On 15 November the machine-readable text layer said “Severe” and omitted the value. |
| 1 Apr 2016 | Both the official dated link and the archive search return the very same bytes as the 31 March bulletin. The compilation repeats **269**. The April 1 national value is null. |
| 9, 11, 13, 14 Mar; 24, 25 Jul; 4 Aug 2016 | Seven national documents list Delhi as unavailable. |
| 4, 21, 22, 23 Jul 2016 | Four official date-linked outage notices. Only the 23 July notice prints the date within its own text. |
| 6 Jun 2016; 18 Jun and 14 Oct 2017 | No national original located through the pilot searches. |
| 1 Jan 2025 | The dated regional CPCB document gives **328**. The national target remains null and the regional value has its own source and hash. |

All 3,638 candidate PDFs were also scanned for revision or correction wording. None contained the audited revision phrases in the extracted text. Two PDFs, 11 April 2020 and 1 July 2021, retained an earlier embedded version. Both earlier versions gave the same Delhi row, date and window. File hashes identify the versions retrieved. Earlier separately published versions overwritten on the server and their original arrival times remain unknown. [Version audit](revisions.py) · [Embedded PDF comparison](document_index.py) · [Date-search receipt](manifests/2016-04-01-archive-lookup.json)

## Reproducibility, files and storage

Both releases were written in staging and published under new names. A second build from the cached inputs created a fresh temporary copy and compared every file in its manifest. **510 observation files and one bulletin file reproduced byte for byte**, as did both manifests. The 510 comprise 170 raw-quarter partitions, 170 hourly partitions and 170 station-year receipts. **16 automated tests passed** across the original Phase 2A suite, the historical release suite and the original-PDF suite. They cover IST midnight and year boundaries, aggregation, conflicts and spikes, frozen sample dates, immutable publication, misdated documents, regional separation and PDF layout failures. [Replay receipt](manifests/replay.json) · [Historical tests](test_historical.py) · [PDF tests](test_bulletin_pdf.py) · [Phase 2A tests](../tests/test_phase2_observations.py)

| Local item | Measured bytes |
|---|---:|
| observations_v1, original release | 298,283,658 |
| observations_v2, new release | 402,117,683 |
| bulletin_aqi_v1, new release | 561,891 |
| Phase 2B pilot cache | 399,258,251 |
| Full-run historical evidence cache at final revision audit | 1,673,329,901 |
| Interrupted or rejected annual file fragments, included in that cache | 364,293,888 |

Release sizes include local manifests. Cache totals count locally occupied file lengths, exclude temporary replay copies and exclude national source files already stored elsewhere in the project. Unverified fragments are outside both datasets. The national annual source hashes appear in the observation manifest. Generated observations, labels and downloaded originals stay under the Git-ignored data directory.

**Files added in this phase.** `obtain_history.py` resumes source retrieval. `audit_cache.py` validates local files and the label-candidate calendar. `station_sources.py` and `mandir_review.py` collect station evidence. `bulletins.py`, `check_date_lookup.py`, `revisions.py` and `document_index.py` check documents and record provenance. `release.py` and `labels.py` build the two products. `quality.py`, `evidence.py` and `replay.py` audit the finished files. The two new test modules, progress file, final report and versioned manifests complete the handoff. The existing Phase 2A code and pilot decisions remain the verification foundation.

**Reproduction environment.** Run from the repository root. The observation build used Python 3.13.3 with the versions in `phase2/requirements.txt`. The PDF reader used pypdfium2 5.13.0. Manual layout investigation also used pdfplumber 0.11.9. For an offline rebuild with the retained evidence, run `python historical/replay.py`. For individual release verification use `python historical/release.py` and `python historical/labels.py`. Rebuilding from another machine requires transferring the hash-matched original data, pilot evidence, reference workbooks and PDF cache or recovering identical publisher snapshots. Git contains code and manifests. The public servers can replace a file at an existing URL. [Replay code](replay.py) · [Progress and recovery](PROGRESS.md)

**Reuse and redistribution.** Vonter identifies ODbL 1.0 and CPCB rights in individual contents. The inspected Pradushan repository had no explicit data redistribution licence. CPCB source documents and workbooks are publicly accessible, but blanket redistribution rights have not been established. UrbanEmissions identifies GODL in its data metadata and GPL-3.0 for repository software. Retain attribution and resolve third-party rights before distributing data or source documents externally. [Vonter](https://github.com/Vonter/india-cpcb-aqi) · [Pinned interval archive](https://github.com/pradushan/cpcb/tree/92d8e37904b1b3473dcffd71d20810895b197907) · [Compilation metadata](https://github.com/urbanemissionsinfo/AQI_bulletins/blob/7795b59c3db79045fe36e52494a95c52713863a3/data/Processed/metadata.json)

## Accepted station-years by station

Every listed station passed the frozen rule independently in the years shown. An absent year has no released hourly partition for that station. The quarantine manifest distinguishes a withheld candidate from a station that had no candidate partition in that year.

| Source station ID | Source station and agency | Accepted years |
|---|---|---|
| site_103 | CRRI Mathura Road, Delhi - IMD | 2017, 2018, 2023, 2024, 2025 |
| site_104 | Burari Crossing, Delhi - IMD | 2017, 2018, 2023, 2024, 2025 |
| site_105 | North Campus, DU, Delhi - IMD | 2017, 2018, 2023, 2024, 2025 |
| site_106 | IGI Airport (T3), Delhi - IMD | 2017, 2018, 2023, 2024, 2025 |
| site_107 | Pusa, Delhi - IMD | 2017, 2018, 2023, 2024, 2025 |
| site_108 | Aya Nagar, Delhi - IMD | 2018, 2023, 2024, 2025 |
| site_109 | Lodhi Road, Delhi - IMD | 2017, 2018, 2023, 2024, 2025 |
| site_113 | Shadipur, Delhi - CPCB | 2016, 2017, 2018, 2023, 2024, 2025 |
| site_114 | IHBAS, Dilshad Garden, Delhi - CPCB | 2016, 2017, 2018, 2023, 2024, 2025 |
| site_115 | NSIT Dwarka, Delhi - CPCB | 2018, 2023, 2025 |
| site_117 | ITO, Delhi - CPCB | 2016, 2017, 2018, 2023, 2024, 2025 |
| site_118 | DTU, Delhi - CPCB | 2016, 2018, 2023, 2024, 2025 |
| site_119 | Sirifort, Delhi - CPCB | 2016, 2018, 2023, 2024, 2025 |
| site_122 | Mandir Marg, Delhi - DPCC | 2016, 2017, 2018, 2023, 2025 |
| site_124 | R K Puram, Delhi - DPCC | 2016, 2017, 2018, 2023, 2024, 2025 |
| site_125 | Punjabi Bagh, Delhi - DPCC | 2016, 2017, 2018, 2023, 2024, 2025 |
| site_301 | Anand Vihar, Delhi - DPCC | 2016, 2017, 2018, 2023, 2024, 2025 |
| site_1420 | Ashok Vihar, Delhi - DPCC | 2018, 2023, 2024, 2025 |
| site_1421 | Dr. Karni Singh Shooting Range, Delhi - DPCC | 2018, 2023, 2024, 2025 |
| site_1422 | Dwarka-Sector 8, Delhi - DPCC  | 2018, 2023, 2024, 2025 |
| site_1423 | Jahangirpuri, Delhi - DPCC | 2018, 2023, 2024 |
| site_1424 | Jawaharlal Nehru Stadium, Delhi - DPCC | 2018, 2023, 2024 |
| site_1425 | Major Dhyan Chand National Stadium, Delhi - DPCC | 2018, 2023, 2024, 2025 |
| site_1426 | Narela, Delhi - DPCC | 2018, 2023, 2024, 2025 |
| site_1427 | Najafgarh, Delhi - DPCC | 2018, 2023, 2024, 2025 |
| site_1428 | Okhla Phase-2, Delhi - DPCC | 2018, 2023, 2024, 2025 |
| site_1429 | Nehru Nagar, Delhi - DPCC | 2018, 2023, 2024, 2025 |
| site_1430 | Rohini, Delhi - DPCC | 2018, 2023, 2024, 2025 |
| site_1431 | Patparganj, Delhi - DPCC | 2018, 2023, 2024, 2025 |
| site_1432 | Sonia Vihar, Delhi - DPCC | 2018, 2023, 2024, 2025 |
| site_1434 | Wazirpur, Delhi - DPCC | 2018, 2023, 2024, 2025 |
| site_1435 | Vivek Vihar, Delhi - DPCC | 2018, 2023, 2024, 2025 |
| site_1560 | Bawana, Delhi - DPCC | 2018, 2023, 2024, 2025 |
| site_1561 | Mundka, Delhi - DPCC | 2018, 2023, 2024, 2025 |
| site_1562 | Sri Aurobindo Marg, Delhi - DPCC | 2018, 2023, 2025 |
| site_1563 | Pusa, Delhi - DPCC | 2018, 2023, 2024, 2025 |
| site_5024 | Alipur, Delhi - DPCC | 2018, 2023, 2024, 2025 |
| site_5393 | Chandni Chowk, Delhi - IITM | 2023, 2025 |
| site_5395 | Lodhi Road, Delhi - IITM | 2023, 2025 |
| site_6060 | IIT Delhi, Delhi - IITM | 2025 |

## Readiness for preprocessing

The bulletin calendar can supply the daily outcome on its verified dates. For hourly PM2.5 the release supports station-level preprocessing in the two verified blocks. A 3-, 5-, 7- or 10-year lookback can cover very different amounts of usable data once the four-year gap is applied. Any later comparison should count actual training dates, use the same evaluation dates and avoid forming lags across a gap. Exact 10 PM retrospective simulation still needs evidence of what measurements and weather forecasts had arrived by issuance. This phase evaluated historical data integrity only. The production database, model and forecast history were outside the write paths. The reserved December 2026 outcomes were outside all historical input ranges. Further preprocessing and modelling await approval.
