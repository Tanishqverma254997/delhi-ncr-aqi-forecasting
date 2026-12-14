# Delhi historical data expansion · Phase 2B pilot decision

**30 November 2026 IST.** Eight additional station-years from 2016–2018 pass the frozen timestamp criteria. The 39 withheld 2022 station-years remain unresolved. Ten national bulletin labels, one from each year, were verified against original CPCB documents. Of 15 missing compilation dates, 11 have documented absences, one has a value in a regional CPCB report, and three lack a located national document. This is a pilot decision record. Neither proposed dataset has been built.

## Station observations

The sample used Shadipur (CPCB), Mandir Marg (DPCC), CRRI Mathura Road (IMD) and Chandni Chowk (IITM) wherever their annual source partitions existed. The sample days came from the original Phase 2A rule, independently of reference values. The first date selected a mapping, the second confirmed it. A separately designated January 15 check tested winter behaviour. The frozen policy hash begins `c8c1c760`. We compared UTC start, UTC end, IST start and IST end on the same quarters. Each core date required at least 48 common readings, ten distinct reference values, ≥90% agreement within 0.11 µg/m³, a ≥20 percentage-point lead and mean absolute error ≤2 µg/m³. Confirmation additionally required ≥10 complete hours and ≥90% hourly agreement. [Frozen policy](../../phase2/policy.json) · [Original comparison](../../phase2/verify.py#L157) · [Pilot decisions and samples](pilot-evidence.json)

**A second archival route made the early checks possible.** The current CPCB report export supplied 26 interval-labelled workbooks for the early years with zero usable PM2.5 reference readings. The separately preserved Pradushan archive contains both ends of each measurement interval. Its annual CSV headers identify the PM2.5 column. Matching the complete station string was important because the monthly files contain unquoted commas in the station names. We checked the pinned monthly files, all 70,656 interval widths and the original station identity before comparing concentrations. This tests the historical archive's interpretation of the station clock. Both collections ultimately observe the same instruments, so it cannot test sensor calibration. [Pinned interval archive](https://github.com/pradushan/cpcb/tree/92d8e37904b1b3473dcffd71d20810895b197907) · [Independent reader and hourly check](verify_early.py)

| Station-year | Selection date | Confirmation date | Confirmation quarters within tolerance / common | Rebuilt confirmation hours within tolerance / complete | January 15 check |
|---|---|---|---:|---:|---|
| Shadipur 2016 | Mar 8 | Aug 27 | 94/94 | 23/23 | Pass |
| Mandir Marg 2016 | Apr 18 | Oct 26 | 96/96 | 24/24 | Pass |
| Shadipur 2017 | Apr 5 | Nov 6 | 96/96 | 24/24 | Pass |
| Mandir Marg 2017 | Apr 7 | Sep 30 | 96/96 | 24/24 | Inconclusive, 37 common quarters |
| CRRI Mathura Road 2017 | Sep 30 | Dec 13 | 96/96 | 24/24 | Inconclusive, zero common quarters |
| Shadipur 2018 | Mar 21 | Oct 6 | 49/49 | 14/14 | Pass |
| Mandir Marg 2018 | Apr 2 | Oct 4 | 96/96 | 24/24 | Value discrepancy, see below |
| CRRI Mathura Road 2018 | Mar 26 | Sep 30 | 96/96 | 24/24 | Pass |

**All eight support IST interval start.** The printed clock digits identify when the sample started in Delhi. Thus a raw clock of 00:00 corresponds to 18:30 UTC on the preceding date. The winning mapping matched 737/737 selection and 719/719 confirmation quarters. On those same 719 confirmation quarters, IST interval end matched 311, UTC start matched 15 and UTC end matched three. Reusing the Phase 2A aggregator gave **181/181** matching complete confirmation hours. Chandni Chowk's 2017 and 2018 partitions had no usable PM2.5, so neither admitted a core test. The evidence makes no inference about other stations or years.

**Winter qualifies the result.** Five of eight early station-years also passed the January check. At Mandir Marg on 15 January 2018, 92/96 quarters matched, but mean absolute error was **2.77 µg/m³**, above the 2.0 limit. Only 20/24 complete hours matched. The core clock decision stands under the frozen rules. I recommend flagging that day for source-version review before releasing its values. Missing reference data explain the other two inconclusive winter checks. A second early research archive agreed within tolerance on 2,134/2,142 same-clock readings, but supplies one wall clock rather than paired interval boundaries. We treated it as a value cross-check only. [Mendeley archive](https://data.mendeley.com/datasets/snp7sbkb36/2) · [Per-date results](pilot-evidence.json)

For 2023–2025 we tested January 15 at four stations per year using the live CPCB report export. **Seven of 12** dates passed, all for IST start. Six strengthened already accepted groups. The seventh, Mandir Marg 2024, adds winter evidence but cannot replace the failed original confirmation. Shadipur 2023 and 2025 had only 45 and 46 common quarters. Chandni Chowk 2023 and 2024 and Mandir Marg 2025 had zero common quarters. The pilot assigned no new status to any v1 partition. [Prior station-year decisions](../../phase2/manifests/verification.json)

### Why 2022 remains withheld

The original 78 frozen dates covered 39 station-years. This pilot re-requested both fixed dates plus January 15 at four stations spanning CPCB, DPCC, IMD and IITM. All **12** interval-labelled reports again lacked usable PM2.5. The earlier feasibility check had already found 760/760 identical readings in official annual quarter files at these stations. Those files are upstream of the local data and supply a single clock.

We independently downloaded the official **hourly product** for these four stations and compared the four candidate rebinnings on eight fixed dates. Among 177 hours where every candidate had four valid quarters, IST start matched **177/177**, IST end **3/177**, UTC start **0/177** and UTC end **0/177**, assuming the hourly file's displayed clock labels its local hour start. This is stronger corroboration for these four stations. An hourly file shares the producer, has a single timestamp and cannot show which individual quarter carried a particular reading. Counting those hours as 708 independently labelled quarters would misstate the evidence. [Official CPCB repository](https://airquality.cpcb.gov.in/ccr/#/caaqm-dashboard-all/caaqm-landing/caaqm-data-repository) · [Hourly comparison](pilot-evidence.json)

OpenAQ's previously examined fixed-day files had at most 24 usable PM2.5 times per day. The Kajino research archive also contains 2022 observations, but its published comparison uses hourly averages and its Delhi CPCB figure series is a site average. Neither can resolve the station-specific quarter test. **Newly verified 2022 station-years: zero.** The specific missing evidence is a station-matched 2022 archive retaining both interval boundaries and PM2.5 on the original dates. A dated agency copy of the export, or another independently preserved version with those fields, would be suitable. [OpenAQ fixed-day evidence](../historical-expansion/source-evidence.json) · [Research methods and archive](https://doi.org/10.5194/acp-25-7137-2025)

## Published Delhi 4 PM AQI

We chose **2 March every year** before retrieving results. We checked the stated date, 4 PM reference, past-24-hours wording, Delhi row and AQI in the original CPCB national PDFs, and compared the result with the pinned UrbanEmissions compilation. The table rows were also rendered for visual review. Each PDF has a URL, SHA-256 and page reference in the evidence manifest. These are historical published outcomes. The 4 PM reporting clock supplies no historical arrival time for a 10 PM forecast system. [CPCB bulletin archive](https://cpcb.gov.in/AQI_Bulletin.php) · [Compiled source](https://github.com/urbanemissionsinfo/AQI_bulletins/tree/7795b59c3db79045fe36e52494a95c52713863a3/data/Processed)

| 2 March | 2016 | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Delhi AQI in PDF and compilation | 334 | 259 | 245 | 217 | 205 | 175 | 225 | 226 | 117 | 125 |
| PDF page, one-based | 1 | 1 | 2 | 2 | 2 | 3 | 4 | 5 | 4 | 4 |

**All 15 compilation gaps were investigated.** The archive's date-search form returned the same bytes as the known 2016 control PDF. It returned no document for the three unresolved dates or 1 January 2025. Direct national PDF paths for those four dates also returned HTTP 404. An unsuccessful lookup cannot establish whether a bulletin was originally published.

| Dates | What the original evidence shows | Disposition for a national-bulletin label |
|---|---|---|
| 9, 11, 13 and 14 Mar; 24 and 25 Jul; 4 Aug 2016 | Seven dated national bulletins explicitly list Delhi among cities with unavailable data. | Documented absence of a Delhi value. |
| 4, 21, 22 and 23 Jul 2016 | Four date-specific official PDF links return server-outage notices. Only the 23 July notice prints the date within the text. | Documented unavailability, with filename-based dating for the other three. |
| 6 Jun 2016; 18 Jun and 14 Oct 2017 | No original located using either official lookup route. | Three unresolved dates. Keep AQI null. |
| 1 Jan 2025 | CPCB's dated regional status report shows Delhi **328** at 4 PM. Its adjacent prior-year values are 346 and 259. | Verified regional value. Preserve separately unless an explicit fallback policy is approved or the national original is recovered. |

Therefore **zero new numbers meet a national-PDF-only rule among the 15 gaps**. Eleven should carry a documented reason for absence. Adding an estimate to any of them would turn an unreported day into a fictitious published target. The ten representative checks establish feasibility for all ten years, but do not certify the other 3,628 candidate labels in the compilation. [Example Delhi omission](https://cpcb.gov.in/upload/Downloads/AQI_Bulletin_20160309.pdf) · [Dated outage](https://cpcb.gov.in/upload/Downloads/AQI_Bulletin_20160723.pdf) · [Regional 4 PM report](https://cpcb.gov.in/uploads/AQM/AQ-NCR-01012025.pdf)

## Station identity, measurement units and provenance

The station directory snapshot links Shadipur to #113 (28.6515, 77.1473), Mandir Marg to #122 (28.6364, 77.2011), CRRI Mathura Road to #103 (28.5512, 77.2736) and Chandni Chowk to #5393 (28.6568, 77.2272). The annual source IDs and names remained consistent in the prior inventory. These coordinates identify the sites in a snapshot, without establishing a decade of location history. The Delhi government presentation on PDF page 16 groups Mathura Road under IITM, whereas the annual station feed and the directory label #103 IMD. Keep the original agency strings and distinguish station operator, network owner and reporting agency until an effective-dated record resolves the difference. [Directory snapshot](https://app.cpcbccr.com/ccr_docs/caaqms_list_All_India.pdf) · [Delhi government presentation](https://health.delhi.gov.in/sites/default/files/Health/circulars-orders/air_pollution_monitoring_and_management.pdf)

The Delhi Assembly action-taken report, PDF page 9, records that a 2022 siting review identified concerns at Anand Vihar, R.K. Puram and Jahangir Puri and that CAQM decided to retain their locations for continuity. It also attributes earlier data gaps partly to power interruptions and calibration of newly installed stations. This documents a specific decision for three sites. We found no effective-dated relocation, analyser replacement or calibration certificate history for the four pilot stations. Keep those fields unknown. A stable station ID cannot rule out a sensor replacement. [Delhi Assembly action-taken report](https://delhiassembly.delhi.gov.in/sites/default/files/2026-04/pollutionn.pdf)

The official concentration files and Vonter column headers distinguish CO in mg/m³ from PM2.5, PM10, NO₂, SO₂, ozone and NH₃ in µg/m³. OpenAQ can supply CO in µg/m³. Record the original unit and conversion factor before comparison. The early reference calls the field PM2_5; its numerical scale matches the labelled candidate. The clock tests use PM2.5. They do not validate every chemical channel, sensor calibration, or historical publication latency. Unusual concentrations remain visible.

| Source | Pilot use and reuse terms |
|---|---|
| Vonter | Three hash-checked national Parquets, 346,193,484 bytes. Publisher specifies ODbL 1.0 and CPCB rights in individual contents. [Source](https://github.com/Vonter/india-cpcb-aqi) |
| Pradushan | Pinned commit, four annual header prefixes and 24 station-month files. No licence file found in the inspected tree. Retain evidence and attribution locally; resolve redistribution terms before shipping its contents. [Source archive](https://github.com/pradushan/cpcb/tree/92d8e37904b1b3473dcffd71d20810895b197907) |
| CPCB | 50 reference workbooks, four hourly comparison CSVs, national and regional documents. Preserve official URLs and document hashes. Public download access alone does not establish permission to redistribute every original file. |
| Mendeley / Zenodo | Early research snapshot under CC BY 4.0 on Mendeley. The secondary Zenodo archive contains the same named raw CSV and a cleaned workbook; it supplies no additional independent clock decision. [Mendeley](https://data.mendeley.com/datasets/snp7sbkb36/2) · [Zenodo](https://zenodo.org/records/7595761) |
| UrbanEmissions | Pinned national Parquet used for the label cross-check. Metadata names GODL for the compiled data; the repository's software licence is GPL-3.0. [Data metadata](https://github.com/urbanemissionsinfo/AQI_bulletins/blob/7795b59c3db79045fe36e52494a95c52713863a3/data/Processed/metadata.json) |

**Measured storage and protection.** The local evidence cache contains 134 files totalling **399,258,251 bytes (399.26 MB)**, including retrieval diagnostics and duplicate control documents. Its four Parquets use 348.10 MB, the research RARs 25.16 MB, the CSVs 17.18 MB, the PDFs 7.81 MB and the workbooks 0.28 MB. The national annual zip headers were inspected by byte range. The machine-readable evidence records individual hashes and counts. All **197 existing observations_v1 Parquet hashes**, the release manifest and the frozen verification policy matched their pinned versions. All six Phase 2A observation tests passed. No model was run or retrained. No December 2026 prospective outcomes were read.

## Approval decision

1. **Observations.** Authorize a new version only for explicitly accepted station-years. Reuse the v1 partitions by hash. The eight pilot decisions are candidates for addition; retain the specific Mandir Marg winter discrepancy in QC. Before wider promotion, obtain station history where available, repeat the locked tests at every additional station-year and measure the coverage after the three-quarter hourly rule. Keep 2022 withheld pending independent quarter-level evidence.
2. **Bulletin labels.** Authorize document-by-document reconciliation independently of station reconstruction. Preserve the national PDF as the primary label. Store the regional value in a separately identified field pending a decision about fallback labels. For the remaining years record each city row, date, reference time, document version, page, reporting stations and missing-value reason.
3. **Forecasting.** Neither approval would authorize Phase 3. A verified observation clock or bulletin reference time still leaves open what data had actually arrived by 10 PM IST.

