# Delhi historical observations v1 · Phase 2

29 November 2026 · Experimental data release · 40 Delhi stations

**Decision.** Accept the hourly observations from 111 individually checked station-years as a historical measurement source. Withhold 46 station-years, including every station in 2022. The accepted subset is suitable for designing historical PM2.5 targets. A forecast replay that claims to know what was visible at 10 PM IST, or to reproduce tomorrow's published 4 PM Delhi AQI, still needs evidence of publication times and the actual bulletin labels.

## What the clock meant

The raw Parquet schema marks the timestamp UTC. For the 111 accepted station-years, the **digits** match the **start of the 15-minute interval in Indian Standard Time**. The timezone label and the clock reading describe different instants. For example, the IMD station on CRRI Mathura Road recorded 82.50 at raw `2023-10-11 00:00+00:00`. CPCB places it in the interval 00:00–00:15 IST on October 11. The corrected UTC instant is **18:30 on October 10**. The other three quarter-hours were 77.23, 69.28 and 69.93. Together they give **74.735 µg/m³** for midnight. The old database has **48.60** for that same station and hour.

The historical loader reads the archive URL, selects six pollutant columns, treats the timestamp as UTC, converts it to IST, removes the timezone and floors to an hour. Its arithmetic puts a verified local measurement 5 hours 30 minutes late. Because the offset contains a half-hour, two quarters from one true hour can be averaged with two from its neighbour. Once mixed, the two original hour averages cannot be recovered by shifting hourly rows. The feature pipeline then derives hour, day, lags and targets from that stored clock. Those operations inherit the misalignment. This audit measures the effect on observations. It yields no estimate of how the correction would change a model benchmark. [Legacy selection and conversion](../src/ingestion/fetch_cpcb_15min.py#L30) · [Conversion and binning](../src/ingestion/fetch_cpcb_15min.py#L96) · [Feature clock](../src/analysis/feature_engineering.py#L154) · [Historical targets](../src/analysis/feature_engineering.py#L196)

## Verification design and results

The policy was written before selecting a mapping. Its SHA-256 is `c8c1c760270c1cea423834893cae7a6db7d476e76cbec4d60f7f5dcc1f1b2d36`. For each station ID and source year, we selected the days nearest the 25th and 75th percentiles of dates with at least 80 distinct, nonnegative PM2.5 quarter readings. We used the first day to choose the mapping and reserved the second to confirm it. Both days had to pass independently with the same winner. Failed days stayed in the evidence. [Policy](policy.json) · [Frozen sampling plan](manifests/plan.json)

We obtained 314 separate station-day workbooks from the official CPCB reporting service. Each request specifies a station ID, day, PM2.5 and 15-minute averaging. The reader checks the returned station name, pollutant heading, interval bounds and uniqueness. Each workbook has a recorded hash. These are independent exports of the same monitoring observations. They can verify clock alignment but cannot certify sensor calibration. [CPCB export service](https://airquality.cpcb.gov.in/cpcb-common-report/api/excel/export) · [Request and parsing](verify.py#L70) · [Upstream Parquet archive](https://github.com/Vonter/india-cpcb-aqi)

We compared four interpretations using the **same nonmissing quarter-hours** for every candidate on a given day. This prevents a candidate from scoring well by skipping difficult periods. Each day needed at least 48 comparable quarters and ten distinct reference values. At least 90% had to agree within 0.11 µg/m³, mean absolute error (MAE) had to be at most 2.0 µg/m³, and the winner had to lead the runner-up by at least 20 percentage points. The second day also needed at least ten complete hourly pairs with at least 90% agreement within 0.11. MAE means the average size of a discrepancy regardless of its direction. [Comparison and decision](verify.py#L157)

| Source year | Station-years tested | Accepted | Withheld |
|---|---:|---:|---:|
| 2022 | 39 | 0 | 39 |
| 2023 | 39 | 39 | 0 |
| 2024 | 39 | 34 | 5 |
| 2025 | 40 | 38 | 2 |
| **Total** | **157** | **111** | **46** |

The next table pools only the 111 accepted station-years and gives all four candidates on equal denominators. It describes how strongly the samples distinguish the clocks. Selection-day and confirmation-day results for **all 157**, including failed gates, are in the decision manifest. Only its group-level `mapping` authorizes output. A sample's first-ranked candidate can have zero supporting pairs. [Per-date scores and decisions](manifests/verification.json)

| Meaning of raw clock | Selection matches / 10,113 | Selection MAE | Confirmation matches / 10,069 | Confirmation MAE |
|---|---:|---:|---:|---:|
| UTC interval start, the legacy interpretation | 95 | 39.167 | 148 | 26.185 |
| UTC interval end | 110 | 38.403 | 143 | 25.775 |
| IST interval start | **10,108** | **0.00332** | **10,061** | **0.00301** |
| IST interval end | 5,615 | 4.751 | 5,659 | 3.588 |

**Independent hourly check.** Against CPCB four-quarter means on the reserved days, 2,543 of 2,545 rebuilt hours agreed within 0.11 µg/m³ (99.92%). Two exceeded the tolerance. At Pusa IMD on 1 October 2025 at 05:00 IST, CPCB gave 10.9825 and the rebuild gave 11.5100. At Lodhi Road IMD on 7 October 2023 at 08:00 IST, the pair was 18.965 and 19.115. The source of these small value differences remains unverified. Across the 2,535 hours also present in the legacy database, its agreement was 8/2,535 (0.32%) with MAE 25.68935. The release agreed on 2,533/2,535 (99.92%) with MAE 0.000279. The ten-hour difference between denominators comes from requiring a nonmissing legacy reading for the paired comparison. These numbers measure timestamp reconstruction on selected days. They are not forecast accuracy. [Rebuilt-hour evidence](manifests/release.json) · [Paired comparisons by station](manifests/release-check.json)

**Where evidence ran out.** All 78 selected 2022 CPCB workbooks had zero usable reference values. In 2024, NSIT Dwarka had only 22% local-start agreement on the selection day. Mandir Marg and Sri Aurobindo Marg had less than the required lead on confirmation. At Chandni Chowk the candidates tied, and Lodhi Road had no usable confirmation values. In 2025, Jahangirpuri had 47 common quarters against a minimum of 48. Jawaharlal Nehru Stadium had insufficient separation on confirmation. A perfect value match can be ambiguous when adjacent quarters repeat. We kept the seven groups unresolved along with 2022.

Accepted groups span DPCC (68), IMD (21), CPCB (17) and IITM (5). The 222 accepted sample dates cover nine calendar months, concentrated in October (86), March (69), April (39) and September (19). February and December have two each. No accepted sample falls in January, July or November. Two successful days support applying the timestamp convention to that station-year, but cannot rule out a midyear change or a pollutant-specific feed delay. The clock evidence comes from PM2.5. All seven fields share the source row timestamp.

## Reconstruction and its effects

| Transformation | Purpose and observed effect |
|---|---|
| Read the four hash-pinned national Parquets and select Delhi | Retained 5,461,894 original quarter rows from 157 station-years. Checked station ID, station name and city within each year. The legacy SQLite table was used only for read-only comparisons. The random generator at `src/analysis/load_historical_data.py:98` and the table it seeds were excluded. |
| Preserve provenance and map accepted times | Every row carries source file, zero-based source row, original timestamp, and timestamp status. Verified rows carry IST and UTC interval starts and ends. The 1,609,450 unresolved rows retain original readings and null corrected times. The remaining 3,852,444 contributed quarter slots. |
| Check measurement keys and values | Across the source there were zero invalid/off-grid timestamps, duplicate station/timestamp excess rows, negative readings or non-null infinite readings. Raw nulls remain null. Equal duplicate values would contribute once. Contradictory values would mask that pollutant for the interval and flag the conflict. |
| Aggregate on the Delhi civil clock | A station hour contains the intervals starting at :00, :15, :30 and :45 IST. The equivalent UTC hour starts at :30. Only distinct valid quarters count for each pollutant. The released mean needs at least three, and retains its count. The original unit labels are checked by column name, including CO in mg/m³ and the other six in µg/m³. No concentration conversion or imputation was applied. |
| Represent gaps | For each station the hourly grid runs between its first and last verified readings. It has 1,009,067 station-hours, including 44,857 hours with zero source quarters and 4,062 with one to three source quarters. There are 183,824 missing quarter slots inside those grids. An empty hour can also lie inside a withheld station-year. The decision manifest distinguishes that case from a verified year with missing measurements. Periods outside the station grid do not enter this denominator. |
| Retain suspicious measurements | High concentrations, sequences of ≥16 identical consecutive quarters, and immediate PM2.5 jumps exceeding 150 µg/m³ receive review flags. On accepted data, 20,011 PM2.5 quarters exceeded 500 µg/m³, 7,924 were in flat sequences and 3,469 had large jumps. Flags can overlap. The maximum released hourly PM2.5 was 1,000 µg/m³ at Najafgarh. A flag invites review and keeps the observation usable under the same three-quarter rule. |
| Separate measurement and publication | Every historical `available_at_utc` is null in both layers. A quarter ending at 22:00 IST tells us when the interval finished. Its arrival at the forecast service could be later. The timestamp on a workbook downloaded in 2026 dates the export only. |

[Raw reader and units](common.py#L46) · [Duplicate handling](build.py#L39) · [IST aggregation and QC](build.py#L53) · [Source-row provenance and release construction](build.py#L126) · [Seeded data source](../src/analysis/load_historical_data.py#L98)

### How much data survives each coverage rule?

Raw missing percentages use all 5,461,894 original Delhi rows, before any year is withheld. Hourly columns count usable station-hours **inside verified station grids**. The final percentage uses 1,009,067 grid hours. These denominators answer different questions.

| Pollutant | Raw missing | ≥1 quarter | ≥3 quarters, released | 4 quarters | Released grid coverage |
|---|---:|---:|---:|---:|---:|
| PM2.5 | 9.40% | 902,295 | **888,945** | 841,598 | 88.10% |
| PM10 | 8.36% | 904,117 | 892,632 | 859,606 | 88.46% |
| NO₂ | 9.33% | 909,710 | 880,440 | 858,009 | 87.25% |
| SO₂ | 28.85% | 730,886 | 695,437 | 598,783 | 68.92% |
| NH₃ | 27.45% | 723,549 | 694,101 | 670,788 | 68.79% |
| CO | 12.94% | 892,175 | 860,326 | 765,123 | 85.26% |
| Ozone | 11.19% | 895,422 | 857,323 | 828,099 | 84.96% |

One quarter represents only 15 minutes of an hour. Requiring three removes 13,350 PM2.5 station-hours supported by fewer than 45 minutes. Requiring all four would remove a further 47,347. Coverage is assessed per pollutant so a missing NH₃ value does not discard a valid PM2.5 target. There are **28,780 of 42,045** station-calendar-days with all 24 released PM2.5 hours (68.45%). These are possible complete target days. Eligibility at a preceding 10 PM issue time needs a separate input-availability check.

### Before and after at station level

The original SQLite table contains 1,367,285 rows, 1,367,168 distinct station-hours and 1,274,178 distinct station-hours with PM2.5 after keeping the last stored row per key. The release covers 40 stations from 1 January 2023 to 31 December 2025 overall, with different spans by station. For an additional alignment check we allowed one quarter on both sides and paired clock labels with nonmissing PM2.5. Of 887,271 pairs, 882,729 (99.49%) changed by more than 0.011 µg/m³. Their mean absolute difference was 41.68 µg/m³. The independent CPCB comparison above determines which clock better matches observations.

| Station | Legacy PM2.5 median → rebuilt | Legacy 95th percentile → rebuilt |
|---|---:|---:|
| CRRI Mathura Road, IMD | 64.40 → 63.32 | 241.98 → 250.45 |
| Punjabi Bagh, DPCC | 79.00 → 76.25 | 327.34 → 342.00 |
| Vivek Vihar, DPCC | 72.00 → 69.25 | 327.00 → 338.25 |

The 95th percentile is the level below which about 95% of observed hours fall. These station summaries use each dataset's own available history. Changes reflect year coverage and quarter requirements as well as clock alignment. The manifest includes count, mean, median, 95th percentile and maximum by station and pollutant, plus null as the legacy comparison for NH₃, which the old loader omitted. [Station distributions and counts](manifests/release.json)

## Files, tests and replay

All project changes for this release are additions. The following paths are relative to the project root.

| Versioned paths | Purpose |
|---|---|
| `phase2/policy.json`, `phase2/requirements.txt`, `phase2/.gitattributes` | Fixed numerical choices, release environment and hash-preserving Git settings |
| `phase2/common.py`, `phase2/verify.py`, `phase2/build.py`, `phase2/check_release.py` | Raw reader and clock conversion, sampling and independent checks, isolated build, full-release and protection checks |
| `phase2/manifests/plan.json`, `verification.json` in the same directory | Raw checksums, selected days, CPCB workbook checksums, per-candidate metrics and station-year decisions |
| `phase2/manifests/release.json`, `release-check.json`, `protected-before.json` in the same directory | Output hashes and QC, independent paired comparisons, initial protected-file hashes |
| `tests/test_phase2_observations.py`, `phase2/REPORT.md` | Automated tests and this report |

Generated outputs are local under `data/experimental/observations_v1/`. The 157 quarter Parquets retain every source row. The 40 hourly Parquets have one row per station and IST hour, with concentrations, counts, and review and conflict flags. The 197 files occupy approximately 298 MB combined. The 314 CPCB workbooks and local copies of evidence manifests live separately under `data/experimental/phase2_evidence_v1/`. The repository's existing `data/` ignore rule covers both locations.

**Automated evidence.** Six Phase 2 tests passed for the four time hypotheses, ambiguous clocks, midnight and year crossings, IST bins, NH₃, duplicates and conflicts, negatives, invalid timestamps, gaps, extreme retention and the coverage alternatives. Seven existing benchmark and forecast-horizon tests passed. The full release check validated all 40 time grids for unique, consecutive hours, UTC correspondence, counts and null availability. Rebuilding in a fresh staging directory reproduced the release manifest and **all 197 Parquet SHA-256 hashes**. The 14 initial file hashes matched the production database, four raw Parquets, eight model artifacts and the forecast-history CSV. [Tests](../tests/test_phase2_observations.py) · [Full-release checks](check_release.py#L14) · [Immutable publish and comparison](build.py#L286)

To repeat the run, use Python 3.13.3 with the versions in `phase2/requirements.txt`, the four pinned source files, the matching SQLite comparison snapshot, and the archived CPCB workbooks in their evidence directory. From the project root run the commands below. The fetch step uses existing cached workbooks. A fresh download can change workbook bytes because CPCB includes report generation time, even for identical concentrations. Retain the original evidence cache alongside the raw data for exact reproduction. A different snapshot requires its own evidence version.

```text
python -m phase2.verify plan
python -m phase2.verify fetch
python -m phase2.verify verify
python -m phase2.build
python -m phase2.build
python -m phase2.check_release
python -m unittest discover -s tests -p test_phase2_observations.py -v
```

## Remaining limits and Phase 3 decision

1. **Historical measurements are ready for the verified subset.** For other station-years we need more discriminating evidence or another authoritative archive, especially for 2022. Two checked days per group leave room for an unobserved clock change. Winter samples are sparse, and PM2.5 value matching establishes the shared row clock without independently checking every pollutant or calibration.
2. **Historical 10 PM availability remains unknown.** The release can supply next-day outcomes. It cannot prove that a particular prior reading or weather forecast had arrived before issuance. Publication or ingestion logs, or an explicitly labelled assumption-based replay, would be required for that claim.
3. **The published 4 PM bulletin remains a separate label.** These station measurements do not identify which value CPCB actually published for Delhi that day. That target needs a dated bulletin archive and its own validation. A city-level mean calculated from this release would answer a different question.
4. **The December 2026 prospective window stays prospective.** All reconstructed measurements are from earlier years. This work generated no forecast, filled no missed issue time, and made no change to production training, the model, or deployment. Phase 3 requires a separate decision.
