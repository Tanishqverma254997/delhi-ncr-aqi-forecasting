# Historical forecast availability at 22:00 IST

**1,770 of 3,653 issue dates (48.5%) have archive-timed PM-window objects. 1,770 have archive-timed objects for a single run spanning both full windows.** The six-hour assumed-delay sensitivity has 3,653 PM candidates with complete archived files. Historical project receipts are unknown on all 3,653 dates. The seasonal pilot independently validated required fields and decoded the full PM window on 19 dates.

The first and last qualifying PM issue dates are 2021-02-26 and 2025-12-31. Dates refer to the preceding evening. The 31 December 2025 issue forecasts 1 January 2026. The 1 January 2016 target would require the 31 December 2015 issue, outside this census.

## By issue year

The three cycle counts are in 12/06/00 UTC order. A day can qualify at multiple cycles. Selected counts use the freshest qualifying whole run. Full bulletin uses a single run covering both the six elapsed and eighteen future hours. The last column assumes exactly six hours of dissemination delay and requires the listed files to exist.

|Year|Issue days|PM archive by cycle|PM selected by cycle|Any PM|Future bulletin by cycle|Full bulletin by cycle|Full union, any|Assumed PM, any|
|---|---:|---|---|---:|---|---|---:|---:|
|2016|366|0/0/0|0/0/0|0|0/0/0|0/0/0|0|366|
|2017|365|0/0/0|0/0/0|0|0/0/0|0/0/0|0|365|
|2018|365|0/0/0|0/0/0|0|0/0/0|0/0/0|0|365|
|2019|365|0/0/0|0/0/0|0|0/0/0|0/0/0|0|365|
|2020|366|0/0/0|0/0/0|0|0/0/0|0/0/0|0|366|
|2021|365|309/309/308|309/0/0|309|309/309/308|0/309/308|309|365|
|2022|365|362/365/365|362/3/0|365|363/365/365|0/365/365|365|365|
|2023|365|365/365/365|365/0/0|365|365/365/365|0/365/365|365|365|
|2024|366|364/366/366|364/2/0|366|365/366/366|0/366/366|366|366|
|2025|365|365/365/365|365/0/0|365|365/365/365|0/365/365|365|365|
|Total|3653|1765/1770/1769|1765/5/0|1770|1767/1770/1769|0/1770/1769|1770|3653|

## By issue season

DJF is December–February, MAM March–May, JJAS June–September, ON October–November. Year is always the calendar year of the issue date. For every year × season × cycle, including separate counts for the elapsed, future, PM, full bulletin and shared-run windows, see the grouped JSON.

|Season|Issue days|PM archive by cycle|PM selected by cycle|Any PM|Future bulletin by cycle|Full bulletin by cycle|Full union, any|Assumed PM, any|
|---|---:|---|---|---:|---|---|---:|---:|
|DJF|903|393/395/395|393/2/0|395|394/395/395|0/395/395|395|903|
|MAM|920|459/460/459|459/1/0|460|459/460/459|0/460/459|460|920|
|JJAS|1220|610/610/610|610/0/0|610|610/610/610|0/610/610|610|1220|
|ON|610|303/305/305|303/2/0|305|304/305/305|0/305/305|305|610|

## Audit trail

Inspected 3,653 GDEX date directories in annual listings and 1,908 daily listings through 22 March 2021 (HTTP status counts {200: 986, 207: 922}). The supplemental NOAA duty-meteorologist sample contained 82 NOUS42 headers across twenty date windows. The thirteen-knot union reuses the same lead wherever both products require it. Timely file identity still needs a separate field and value gate.

In the date CSV, S means modern NOAA AWS, L legacy NOAA AWS, G Google Cloud generation and N NCAR/GDEX. Multiple letters indicate overlapping evidence. The value late denotes a complete retained bundle outside the admissible timestamp interval. Unknown means incomplete evidence. Pre_init marks a window that starts before that run's initialization. The metadata hash fingerprints the input digests used for each date. The grouped manifest records the CSV checksum. An early archive gap must never be interpreted as a historical NOAA outage.

The six-hour scenario admits 06 or 00 UTC when a complete retained bundle exists. The assumption by itself proves neither original publication nor project receipt. The cycle-selection policy and operational input masks can therefore be compared on common dates without treating an assumed delay as evidence.

For 1,770 full-union candidate issue dates, 13 regional files at 270,112 bytes each project to 6.22 GB of transfer. Losslessly packed required levels project to 0.37 GB, before metadata and additional fields.

[Daily decisions](CENSUS_DATES.csv) · [All year × season counts](CENSUS_RESULTS.json) · [Investigation report](CENSUS_FINAL.md)
