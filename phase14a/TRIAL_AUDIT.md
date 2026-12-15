# 16 December 2026 · private issue audit

The 15 December 22:00 IST issue used the frozen 3-hour point models. The local file modification time was 22:00:01.321561 IST. The 25 complete station grids contained exactly 600 values. All matched the committed batch at the original two-decimal precision. The city PM2.5 cutoff median used 28 stations. Its contributor count is independent of the complete station forecasts.

The [auditor](audit.py) rechecks the original Phase 13 sidecar and payload validation, all 56 receipts, frozen release, predicted grid, feature coverage, SQLite integrity, single completed row and exact issued files. It does not predict. The two bulletin receipts were at 02:39 IST, directory and OGD at 02:51, all 13 NOAA files from 21:15:02 to 21:17:30 and all 39 workbooks from 21:17:31 to 21:19:09.638250. Verification finished at 21:19:16.327904 IST. The issue time is the model contract. Filesystem modification time is evidence of the local write only.

| Original item | SHA-256 |
|---|---|
| forecast.v1.json | `7df63b568d478b3413a1165aa990d984e6469cd0877763aea00dea4c02626156` |
| verified.json | `ec19f220ec796059ebc3f748990b73e8e84a640d4c055479290edb54d56a5d7b` |
| Receipt digest | `a01ae769cec6ffd58052c44f689cda49e683cb1bc8105f4d964cf37a36779acb` |
| SQLite batch | `9a69764f45374a6b533191785e62c96fd194a403ce4627d74719931cd51e9dc4` |
| Frozen manifest | `c3a08ce4be9c58c64cee611a209fbd2036dcc334cbb32dd8ce5744b2f0f436c8` |

The separate local evidence ZIP has SHA-256 `6cdf7512c0a5146828d6844c51c2ce1a72dbb37bc4c9fa1b4b8742d5d56cc605`. The derived v2 dashboard file has SHA-256 `0e3a7f7ca62534753c890ed257dbaadc3ac93f90caf42dfb9380fae1c54f7422`.

The originals remain in ignored `data/phase13a/2026-12-16/`. The separate ignored `data/phase14a/2026-12-16/` holds the local archive, its SHA-256, a machine-readable audit and the derived dashboard file. The archive contains 112 payload and receipt files, the three issued artifacts and nine model files plus the audit manifest. Local size was 2,145,031 compressed bytes. Keep the archive private. This copy shares a disk with the original. For recovery verify the ZIP checksum against the separate copy, extract to an empty private directory, verify every member against audit.json and compare the three pinned hashes. Never extract over an existing issue. Retain original UTC receipt strings even if copying changes file times.

## Why 14 sites were omitted

All 39 workbooks arrived. Identity passed at 31 sites and feature completeness passed at 26. Their intersection was 25. The [identity investigation](../phase13a/TRIAL.md) used the pinned CPCB directory and OGD names, agencies and coordinates. The [feature rules](../phase3a/FEATURE_DICTIONARY.md) require at least three valid quarters per hour and 18 valid hours per 24-hour pollutant summary. The hourly cutoff was 18:00–19:00 IST on 15 December. The 6-hour trend uses the cutoff and 12:00–13:00 endpoint. The 24- and 168-hour lags require the exact corresponding hour on 14 and 8 December. Neither substitutes a rolling mean.

| Site | Identity issue | Measured gaps that explain missing predictors |
|---|---|---|
| 103 CRRI Mathura Road | IMD vs IITM | SO₂ and NH₃ each 0/24 |
| 104 Burari Crossing | IMD vs IITM | SO₂ and NH₃ each 0/24 |
| 105 North Campus | Agency and coordinates | SO₂ and NH₃ each 0/24 |
| 106 IGI T3 | IMD vs IITM | SO₂ and NH₃ each 0/24. PM2.5 17/24, missing cutoff and 6-hour endpoint |
| 107 Pusa IMD | Agency and coordinates | SO₂ and NH₃ each 0/24. Missing PM2.5 6-hour endpoint |
| 108 Aya Nagar | IMD vs IITM | SO₂ and NH₃ each 0/24 |
| 109 Lodhi Road IMD | Agency and coordinates | SO₂ and NH₃ each 0/24 |
| 1563 Pusa DPCC | Coordinates | Complete predictors. Identity alone excluded this site |
| 115 NSIT Dwarka | Passed | NH₃ 16/24 |
| 125 Punjabi Bagh | Passed | Missing PM2.5 cutoff and 24-hour lag. PM10 16/24 |
| 1420 Ashok Vihar | Passed | Missing PM2.5 cutoff |
| 1435 Vivek Vihar | Passed | SO₂ 13/24 and NH₃ 11/24 |
| 301 Anand Vihar | Passed | Missing PM2.5 168-hour lag |
| 5395 Lodhi Road IITM | Passed | Missing PM2.5 cutoff and 24-hour lag. PM2.5, PM10, NO₂ and SO₂ each 15/24. NH₃, CO and ozone each 0/24 |

The missing cutoff also removes the PM2.5/PM10 ratio and the trend. Low PM2.5 counts remove the mean, minimum, maximum and standard deviation. Full missing-feature lists and valid counts are in the private audit. The evidence identifies unavailable inputs, not the cause at the instrument. Resolving every agency and location discrepancy would have recovered only Pusa DPCC on this date. No stations were remapped or imputed.

## Prospective evaluation protocol

Run from the repository root. All commands below are offline by default.

```powershell
$py = ".venv-13a/Scripts/python.exe"
& $py -m phase14a.audit
& $py -m phase14a.evaluate
```

The [evaluator](evaluate.py) pins the original snapshot and verification digest. It scores the issued rounded values. After authorization for outcome retrieval, add `--fetch` to the evaluation command for a single collection. For one pass, allow reporting time after 00:00 IST on 17 December. A run after 16:00 IST on 16 December can obtain just the official [national bulletin](https://cpcb.gov.in/backend/storage/daily_aqi_bulletin/AQI_Bulletin_20261216.pdf) if published. Verify the printed date, 24-hour ending window, unique Delhi row, AQI and category. A correction or ambiguous record requires review. The lag feature's 24-hour availability rule still applies to inference. Evaluation never supplies a predictor.

For the 25 issued IDs only, request the target civil day as CPCB 15-minute concentrations. Verify request ID, station header, bounds, species and interval. Reuse Phase 2 aggregation and align exact IST station-hours. Report signed forecast minus observation, absolute city error, hourly MAE, RMSE and bias, both pooled and per station, with matched count out of 600. No observations gives n=0 and no metric. Do not infer accuracy from this one issue. Incomplete or unavailable observations do not receive zero error. Successful evidence is reused with its true receipt. An interrupted unreceipted file, disputed revision or corrupt input requires review before a separate new capture. Outcome files and content-addressed scores stay separate from the prediction and training data.
