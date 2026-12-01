# Delhi weather evidence for a 22:00 IST forecast

## Decision

The daily metadata ledger covers 3,653 issue dates from 1 January 2016 through 31 December 2025. The annual and seasonal counts, cycle choices and six-hour-delay sensitivity are in [Historical availability](AVAILABILITY.md). A listed forecast can be suitable for a historical experiment only if the predictor could have obtained everything it needs by that evening. An archive timestamp supports one part of that judgment. The project has no historical local receipt log for these dates. The prior seasonal pilot has 19 dates with independently checked fields and decoded PM-window values. The additional checks below verify one complete bulletin-window example. Daily object counts are an upper bound on usable inputs pending field and value validation.

GFS near-surface air was genuinely **warmer and drier in the sampled forecasts** than both the Delhi retrospective reference and independent airport reports. Direct decoding, units, humidity arithmetic and interpolation checks explain why a large part of the relative-humidity difference appears. They cannot assign it to a specific model physics scheme. Retain the original forecasts and their moisture diagnostics. A fixed humidity adjustment would hide the considerable variation with season and site.

## What the historical clocks establish

Each ledger row is indexed by the evening of issuance. 22:00 IST is 16:30 UTC. Initialization identifies the model run. Valid time identifies the hour the prediction describes. Original publication is when the producer first made a particular output available. Receipt is when a project recorded it locally. An AWS last-modified time, Google Cloud object-generation creation time, or NCAR file modification time is evidence about that copy. A migration can replace an earlier timestamp. An old preserved timestamp can also predate the operation of a particular mirror. Read the results as **dated archive evidence**. No file inspection today can recreate a missing receipt log from 2016.

The NOAA AWS census lists all 120 monthly prefixes and independently checks 12, 06 and 00 UTC on every returned day. The old pre-v16 directory and the newer `atmos/` directory both matter around 22 March 2021. Google Cloud creation times were queried for cycles the primary layout could not establish. GDEX annual catalogues cover the decade. The 2021 index contains an extra directory named 20200101, which was excluded from counts for 2021. Daily older GDEX catalogues record the modification time of each relevant forecast file. Each window is tested within a single mirror and cycle. All required native three-hour instants must have matching keys and timestamps between initialization and cutoff inclusive. Never stitch together different model runs to claim a complete run. Dates with missing or post-cutoff evidence remain available for separately labelled sensitivity work. [NOAA AWS](https://registry.opendata.aws/noaa-gfs-bdp-pds/) · [GDEX](https://gdex.ucar.edu/datasets/d084001/) · [NOAA implementation history](https://www.emc.ncep.noaa.gov/emc/pages/numerical_forecast_systems/gfs/implementations.php)

For older dates the public GDEX origin offers a second directory interface. Compared with three cached July THREDDS catalogues from 2018, 2019 and 2020, all 1,116 forecast file names and whole-second modification times agreed. The origin reports whole seconds. Its lower precision was accepted only when every one of the 48 candidate cycle/lead files was present and even the rounded-down timestamp of every file was already past cutoff. Ambiguous, missing or potentially eligible cases stayed with the higher-precision THREDDS check. Both interfaces describe the same archive. [GDEX origin check](origin_catalog.py)

### Distribution evidence for 2016–2020

| Source examined | What it contributes | How it enters the decision |
|---|---|---|
| NCEP Central Operations duty-meteorologist messages | 82 NOUS42 headers in dated responses from 20 seasonal issue mornings, queried through 16:30 UTC. On 15 January 2017 NCO specifically reported that the 12 UTC GFS had begun on time. | Evidence that real runs occurred. A start/status message cannot certify that the last required lead and variables had reached a distributor. [Dated NCO archive query](https://mesonet.agron.iastate.edu/cgi-bin/afos/retrieve.py?pil=ADMNFD&center=KWNO&sdate=2017-01-15T00%3A00Z&edate=2017-01-15T16%3A31Z&fmt=text&limit=100) |
| GDEX operational forecast archive | Dated files by run and lead, including pre-AWS forecasts. Daily file timestamps and directory names have different evidentiary value. | A cycle must independently pass the complete window test. A later timestamp leaves original dissemination unknown. [Archive](https://gdex.ucar.edu/datasets/d084001/) |
| NOAA public AWS and Google Cloud raw copies | Neither public bucket returned a `gfs.YYYY` prefix for 2016–2020 in the tested namespace. Overlapping 2021–2025 date/object listings reveal reingestion and real cycle-specific timing differences. | Useful for recent object evidence. Their early blanks say nothing about the existence of the original NOAA forecast. [AWS](https://registry.opendata.aws/noaa-gfs-bdp-pds/) |
| Google Earth Engine | Archived GFS from 2015. Its early product ends at +36 h before the July 2017 change. That covers the 12 UTC PM window, while 06 and 00 UTC need +39 and +45. Boundary-layer height starts in January 2025 in this collection. | Useful for selected surface fields. Forecast creation and valid time do not provide historical receipt of the complete feature set. [Band and cadence history](https://developers.google.com/earth-engine/datasets/catalog/NOAA_GFS0P25) |
| NCEI, NOAA READY/ARL and current production status | NCEI lists multiple GFS grid products. ARL supplies transport-oriented repackaged archives. Current NCO status describes current operations. | Product identity, historical cycle, complete field set and file-level delivery would each have to be matched. None supplied a qualifying early full-window delivery record in this investigation. [NCEI](https://www.ncei.noaa.gov/products/weather-climate-models/global-forecast) · [ARL](https://www.ready.noaa.gov/archives.php) · [NCO](https://www.nco.ncep.noaa.gov/pmb/nwprod/prodstat/index.html) |

## Humidity and temperature

Bias below means forecast minus reference. A humidity difference of −28 percentage points means, for example, a forecast of 52% against a reference of 80%. These are weather diagnostics on a seasonal sample. The 190 timestamps at each grid site come from only 19 issue dates. Adjacent leads share the same weather event.

| Reference and common support | Paired samples | Temperature bias °C | RH bias, percentage points |
|---|---:|---:|---:|
| Delhi ERA5, original 24 hourly intervals | 456 | +3.38 | −33.26 |
| Delhi ERA5, identical native UTC instants | 190 | +3.43 | −33.96 |
| Ludhiana ERA5, identical native UTC instants | 190 | +1.68 | −30.03 |
| Indira Gandhi International Airport, exact UTC METAR observations | 177 of 190, 18 issue dates | +3.04 | −27.89 |
| Shadipur CPCB, eligible measured-hour pairs from the pilot | 0 temperature, 256 RH | unavailable | −25.04 |

**1. Verify the original fields.** Four samples use the operational 12 UTC GFS on 15 January, April, July and October 2025, lead +12, valid next day 00 UTC or 05:30 IST. Each of 24 bounded GRIB2 messages passed parameter, level, initialization, lead and file-integrity checks. In discipline 0, the category/parameter pairs were 0/0 temperature, 0/6 dew point, 1/1 RH and 1/0 specific humidity. Each has fixed surface 103 at 2 m. Surface pressure is 3/0 at surface 1, mean-sea-level pressure 3/1 at surface 101. They use GRIB packing template 5.3. Decimal and binary scale factors are recorded per message. GDAL returns decoded temperatures in °C, the regional NetCDF declares kelvin and requires subtracting 273.15 exactly once. RH is already a percent. Specific humidity is a mass fraction. Original NOAA GRIB vs independently decoded GDEX NetCDF at the Delhi point agreed to within 0.00003 °C, 0.00011 RH points and 0.003 Pa across the four cases. The archives distribute the same forecast, so this is a decoding and delivery-path test. [Raw parameters, scaling, hashes and source URLs](QUALITY_RESULTS.json)

**2. Check moisture without using the reported RH field.** Dew point is the temperature at which the existing water vapour would saturate the air. Calculate RH as 100 times the saturation vapour pressure at dew point divided by that at air temperature. A second calculation uses specific humidity and actual surface pressure to obtain vapour pressure. Across the four original forecasts, the largest discrepancies from archived RH were 0.202 and 0.245 percentage points, respectively. Ordinary rounding, nonlinear interpolation and formula choices are large enough to matter at this small scale. They cannot account for a 25–43 point seasonal difference in these comparisons. [Calculation and four seasonal examples](QUALITY_RESULTS.json) · [ECMWF humidity guidance](https://confluence.ecmwf.int/pages/viewpage.action?pageId=179741903)

**3. Separate warmer air from too little water vapour.** Warm air can hold more water before it saturates. For the Delhi sample, substituting the forecast temperature while holding ERA5 vapour pressure fixed gives −13.29 RH points. Substituting the forecast vapour pressure at the forecast temperature adds −20.66 points. The ERA5 dew-point formula closes to −0.01 points on average. In Ludhiana the corresponding temperature and vapour terms were −6.04 and −23.98 points. These components sum by construction. Their relative size depends on substitution order. The repeatable finding is that *both* warmth and a moisture deficit contribute. Soil moisture, mixing, irrigation, fog physics, urban exposure, initialization error and reference downscaling remain possible physical explanations. This sample cannot isolate them.

| Sampled season | Delhi ΔT °C | Delhi ΔRH points | Ludhiana ΔT °C | Ludhiana ΔRH points |
|---|---:|---:|---:|---:|
| January, winter | +3.72 | −43.09 | +1.13 | −38.69 |
| April, pre-monsoon | +3.62 | −25.41 | +2.30 | −24.09 |
| July, monsoon | +3.07 | −29.98 | +2.23 | −26.08 |
| October, post-monsoon | +3.39 | −39.18 | +0.94 | −33.01 |

**4. Check location and clock.** Mean RH at the nearest model cell differed from four-corner bilinear interpolation by −0.55 points in Delhi and −0.29 in Ludhiana. Native UTC and integrated local-hour comparisons have similar biases. At the airport, the daytime subset (06–18 IST, 72 pairs) was +2.89 °C and −22.59 points, the nighttime subset (105 pairs) +3.15 °C and −31.53 points. The ERA5 point service returned grid centres (28.75°N, 77.25°E) and (31.00°N, 75.75°E), with reported elevations 208 and 250 m. GFS interpolated terrain was 217.94 and 246.00 geopotential metres. Airport GFS terrain was 224.59 gpm versus NCEI station elevation 236.82 m. For scale, a 6.5 °C/km lapse rate across 12 m gives about 0.08 °C. This is an illustration, not a correction. A quarter-degree grid averages over urban land, farms and other exposures. None of these comparisons represents street-level weather.

**5. Explain the missing station temperatures.** Shadipur site_113 had zero non-null air temperatures among 34,461 stored rows in 2021, 34,339 in 2023, 34,463 in 2024 and 33,487 in 2025. Its 94 temperatures in 2022 belong to a quarantined year. Other Delhi sites do contain readings. Missing source values explain the zero eligible Shadipur pairs. The evidence cannot distinguish sensor failure from a reporting or export gap. The independent airport comparison uses NCEI station 42181099999, FM-15 reports, quality codes 1/5, exact UTC matches, plausible ordering of temperature and dew point and one unambiguous pair per instant. The October 2025 NCEI query returned zero station records. Airport MAE was 3.09 °C and 28.25 RH points. Airport observations and ERA5 enter comparison only. [Station results and query receipts](QUALITY_RESULTS.json) · [NCEI Integrated Surface Database](https://www.ncei.noaa.gov/products/land-based-station/integrated-surface-database)

**6. Keep pressure definitions explicit.** Surface pressure is the weight of the air above the model terrain. Mean-sea-level pressure extrapolates it down to sea level. ERA5 MSL minus surface pressure averaged 23.75 hPa in Delhi and 28.56 hPa in Ludhiana. At the Delhi point on the January cross-check, GFS gave about 992.11 hPa at the surface and 1,018.04 hPa reduced to sea level. The pilot surface-to-surface bias was −2.38 hPa. Store the two fields separately in Pa and convert once for reporting. Use surface pressure for humidity from specific humidity and for below-ground pressure-level masks. Use MSL pressure for synoptic patterns. Airport altimeter settings and station barometer data require a documented pressure definition.

## Two products, one issuance

Let D be the issue date in Delhi. Use half-open intervals. A sample at the right edge is needed to interpolate the last interval but does not create a 25th target hour.

| Quantity | Interval in IST | UTC boundaries relative to D at 00 UTC | Three-hour knots, same UTC origin |
|---|---|---|---|
| PM2.5 weather for 24 target hours | D+1 00:00 to D+2 00:00 | +18.5 through +42.5 h | +18 to +45, 10 knots |
| Elapsed part of bulletin weather | D 16:00 to 22:00 | +10.5 through +16.5 h | +9 to +18, 4 knots |
| Future part of bulletin weather | D 22:00 to D+1 16:00 | +16.5 through +34.5 h | +15 to +36, 8 knots |
| Full bulletin weather | D 16:00 to D+1 16:00 | +10.5 through +34.5 h | +9 to +36, 10 knots |
| Single-cycle union of both products | D 16:00 to D+2 00:00 | +10.5 through +42.5 h | +9 to +45, 13 knots |

Subtract the cycle hour to obtain a forecast lead. For a single 06 UTC trajectory, both products need +3 through +39. A 12 UTC run has a negative lead at the start of the bulletin and cannot provide the entire trajectory. For PM plus the bulletin's future segment, 12 UTC needs +3 through +33, eleven knots. The official *published* bulletin remains the AQI label. A 24-hour weather window is a predictor design and does not replace CPCB's pollutant-specific aggregation or published number.

**Recommended historical default.** For PM use the freshest whole eligible run. For a simple uniform bulletin replay use the freshest whole run covering the full bulletin, normally 06 or 00 UTC. The two products share the clock and may have different run IDs. If minimizing transfer is paramount, evaluate the same earlier eligible full-window run for both. Record the cost of giving up the fresher PM run. For a separately identified hybrid, use elapsed observations only where each measurement *ended* by the cutoff and its actual publication or receipt was known by then. Otherwise fill that segment with a qualifying earlier operational forecast and label the source, run and age. For the following 18 hours always use the eligible forecast frozen at issuance. Exclude retrospective corrections, future observations, reanalysis, and late pollution readings from predictor construction. If an essential segment lacks an eligible source, mark the product unavailable. Never backfill a missed issue with a later run.

**Replayed case.** The 15 October 2024 06 UTC fallback used 13 regional grids, ten cached and three new. Delhi had 24 PM intervals and a bulletin split of 6 elapsed + 18 future intervals. Mean bulletin-window temperature was 30.00 °C (30.98 elapsed, 29.67 future). Rain was zero, and hourly totals conserved the native amount. An automated nonzero-rain case separately checks partition at the cutoff. Integrate instantaneous fields between UTC knots. For rainfall, use accumulation bounds, difference overlapping totals before interpolation and allocate by interval overlap. Keep a cadence flag because a three-hour source cannot locate a shower to the exact hour. [Replay](bulletin_check.py) · [Results](QUALITY_RESULTS.json)

## Variable decisions

| Feature | Decision and quality gate |
|---|---|
| 10 m U/V wind | Keep components and derive speed and direction after spatial interpolation. Treat direction as missing in calm winds. Pilot speed MAE was 0.81 m/s against Delhi ERA5 and 1.79 m/s against Shadipur. |
| Boundary-layer height and ventilation | Keep PBL height and U/V. Derive a labelled ventilation proxy in m²/s from height × wind speed, with the chosen wind level recorded. It measures a tendency to disperse pollutants. Local mixing depth has no independent observed skill estimate here. |
| 2 m temperature, dew point, specific humidity and RH | Preserve original values. Prefer T with a moisture-content variable for interpretation. Keep RH visible with seasonal quality flags. Evaluate any later learned correction using training periods alone. Dew point/specific humidity still need per-era field inventory checks before becoming required. |
| Rain | Keep accumulated water, valid interval and reset metadata. Prefer totals, wet/dry and multi-hour coverage over precise interpolated shower timing. Pilot hourly rain MAE was 0.17 mm against ERA5. |
| Pressure and stability | Keep separate surface and MSL pressure fields. Use 925/850 hPa temperature and geopotential for an elevated inversion proxy only where pressure exceeds the relevant level and heights increase. A shallow surface inversion can occur below 925 hPa. |
| Calendar, model version and missingness | Store cycle age, lead, model era, grid coordinates, run source and timing-evidence class. Seasonal comparison and later evaluation need these fields. Solar/cloud, soil moisture and shallow profiles remain optional pending comparable field and clock coverage. |

## Acquisition cost and strategy

1. **Prove eligibility before moving values.** Use the daily ledger, then check field/level/unit and rain bounds in each selected inventory. Keep raw source identifiers, initialization, valid interval, copy timestamp, optional actual receipt, unmodified inventory hash and model version. File-level eligibility can still fail field validation.
2. **Subset once for the region.** Use 27–33°N, 73–79°E at 0.25°, 25 × 25 cells. GDEX's actual control-file template supports initialization selection, several forecast products, variable/level selections and geographic bounds. Separate surface, 2/10 m and pressure-level requests when their vertical selectors differ. Partition jobs by model era, cycle and manageable date range. Benchmark a small authenticated provider job before estimating queue or bulk job speed. No bulk job was submitted. [Control-file template](https://gdex.ucar.edu/api/control_file_template/d084001) · [GDEX subset service](https://gdex.ucar.edu/datasets/d084001/dataaccess/)
3. **Consider batch point access for station-only checks.** A single request for four Delhi grid corners, two variables and leads 0–33 inclusive on 15 July 2025 transferred 8,478 bytes in 2.71 s. On 40 native corner/lead pairs per field it matched GDEX within 0.107 °C and 0.20 RH points. The service preserves initialization and snapshot ID. Its time-optimized product begins May 2021 and serves selected variables. It cannot supply the entire historical regional box and vertical stack with that one query. Keep raw-GRIB spot checks. [Dynamical forecast product](https://dynamical.org/catalog/noaa-gfs-forecast/) · [Batch API](https://dynamical.org/api/)
4. **Use byte ranges for audits.** The 24 original GRIB messages totalled 19.57 MB in 85.42 summed request-seconds (229 kB/s). This moves a global field per message, so it is expensive for regional production. The 245 pilot regional responses transferred 61.14 MB in 30,022 summed request-seconds (2.04 kB/s including waiting). Median response was 26.57 s and 270,112 bytes. The three additional regional subsets transferred 805,280 bytes in 46.40 summed seconds (17.36 kB/s). Server waiting and retries strongly affect throughput. These are application payload bytes and rates, not measured network capacity.
5. **Keep selected levels losslessly.** For 19 cached ten-lead days, reducing each regional NetCDF to the required 11 field/level grids, coordinates, initialization, leads and rain bounds, then compressing, took 2.71 s wall and 1.97 s CPU. Source size was 51,276,728 bytes, packed size 3,033,920 bytes, a 94.1% reduction. Every packed array was compared exactly with its extracted input. Much of the saving comes from omitting unused vertical levels. The benchmark used in-memory NPZ; a released chunked format also needs units, attributes, missing masks, provenance, hashes and a manifest. Preserve raw archives by checksum or location as licensing and retention permit. [Benchmark](storage_check.py)
6. **Checkpoint and validate each issue independently.** Key local objects by product, init, lead, field set, bounds and source revision. Use atomic writes with checksum verification, immutable release manifests, recorded HTTP retries and a retry budget. For live forecasts record first-seen time per required object and successful end-to-end receipt per product. An interrupted regional extraction may resume without recreating earlier successful downloads.

At the median regional payload, each 1,000 issue dates cost about **2.70 GB for PM only, 2.97 GB for PM plus future bulletin from a common run, or 3.51 GB for both full windows from a common older run**. The corresponding hypothetical 3,653-date totals are 9.87, 10.85 and 12.83 GB. Linear extrapolation of the lossless level-selection benchmark gives roughly 0.58, 0.64 and 0.76 GB for packed arrays alone. A two-cycle policy retaining the whole 12 UTC PM bundle and an independent 06 UTC bulletin bundle can require 20 files per day (~19.73 GB over 3,653 dates). Cache overlap only for identical initializations and leads. Budget space separately for raw objects, manifests, retries, partial downloads and new variables. At three workers, 47,489 individual responses for the 13-knot envelope imply about 117 h at the pilot median latency or 539 h at its mean latency. These are sensitivity calculations, not bulk-service benchmarks. The measured local packing CPU extrapolates to roughly eight minutes for that envelope; decoding, fetching, QC and durable writes add work.

## Readiness and reproducibility

The [date ledger](CENSUS_DATES.csv) and [grouped manifest](CENSUS_RESULTS.json) support selection by year, season and cycle. Use [quality receipts](QUALITY_RESULTS.json) for bounded comparisons and [progress](PROGRESS.md) for restart instructions. Production datasets and models are outside these diagnostic paths. Historical pollutant coverage still excludes the four quarantined station years 2019–2022. City labels exist on 3,637 of 3,653 historical dates. Weather timing, target availability and pollution-lag availability each constrain a later experiment. Their intersection must be computed on **target date D+1**, and common evaluation dates must be fixed before comparing models. No prediction skill for AQI or PM2.5 follows from this weather investigation.

A release decision would next require field inventories on selected dates, variable-specific QC, and a small transfer comparison between authenticated bulk extraction and regional subsets, followed by explicit approval for value acquisition. Use an assumed-latency historical extension only as a labelled sensitivity analysis. A defensible evaluation can use fewer years than the archive contains.

## Completed decade census

**1,770 of 3,653 issue dates (48.5%) have archive-timed PM-window objects. 1,770 have archive-timed objects for a single run spanning both full windows.** The six-hour assumed-delay sensitivity has 3,653 PM candidates with complete archived files. Historical project receipts are unknown on all 3,653 dates. The seasonal pilot independently validated required fields and decoded the full PM window on 19 dates.

The first and last qualifying PM issue dates are 2021-02-26 and 2025-12-31. Dates refer to the preceding evening. The 31 December 2025 issue forecasts 1 January 2026. The 1 January 2016 target would require the 31 December 2015 issue, outside this census.

### Eligibility by year and cycle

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

### Eligibility by season and cycle

DJF is December–February, MAM March–May, JJAS June–September, ON October–November. Year is always the calendar year of the issue date. For every year × season × cycle, including separate counts for the elapsed, future, PM, full bulletin and shared-run windows, see the grouped JSON.

|Season|Issue days|PM archive by cycle|PM selected by cycle|Any PM|Future bulletin by cycle|Full bulletin by cycle|Full union, any|Assumed PM, any|
|---|---:|---|---|---:|---|---|---:|---:|
|DJF|903|393/395/395|393/2/0|395|394/395/395|0/395/395|395|903|
|MAM|920|459/460/459|459/1/0|460|459/460/459|0/460/459|460|920|
|JJAS|1220|610/610/610|610/0/0|610|610/610/610|0/610/610|610|1220|
|ON|610|303/305/305|303/2/0|305|304/305/305|0/305/305|305|610|

### Eligibility within each year and season

Each cell gives the number of issue dates with archive evidence for the PM window at 12/06/00 UTC, respectively. A date can qualify for several cycles. The machine-readable manifest also gives every year–season combination for the bulletin and the full union.

|Issue year|Dec–Feb|Mar–May|Jun–Sep|Oct–Nov|
|---|---|---|---|---|
|2016|0/0/0|0/0/0|0/0/0|0/0/0|
|2017|0/0/0|0/0/0|0/0/0|0/0/0|
|2018|0/0/0|0/0/0|0/0/0|0/0/0|
|2019|0/0/0|0/0/0|0/0/0|0/0/0|
|2020|0/0/0|0/0/0|0/0/0|0/0/0|
|2021|34/34/34|92/92/91|122/122/122|61/61/61|
|2022|88/90/90|91/92/92|122/122/122|61/61/61|
|2023|90/90/90|92/92/92|122/122/122|61/61/61|
|2024|91/91/91|92/92/92|122/122/122|59/61/61|
|2025|90/90/90|92/92/92|122/122/122|61/61/61|

For the full bulletin, each cell below gives qualifying runs in the same 12/06/00 UTC order. The 12 UTC cycle starts after the bulletin window has opened.

|Issue year|Dec–Feb|Mar–May|Jun–Sep|Oct–Nov|
|---|---|---|---|---|
|2016|0/0/0|0/0/0|0/0/0|0/0/0|
|2017|0/0/0|0/0/0|0/0/0|0/0/0|
|2018|0/0/0|0/0/0|0/0/0|0/0/0|
|2019|0/0/0|0/0/0|0/0/0|0/0/0|
|2020|0/0/0|0/0/0|0/0/0|0/0/0|
|2021|0/34/34|0/92/91|0/122/122|0/61/61|
|2022|0/90/90|0/92/92|0/122/122|0/61/61|
|2023|0/90/90|0/92/92|0/122/122|0/61/61|
|2024|0/91/91|0/92/92|0/122/122|0/61/61|
|2025|0/90/90|0/92/92|0/122/122|0/61/61|

Earlier cycles supplied the PM window on these issue dates: 2022-01-06, 2022-01-24, 2022-05-05, 2024-10-15, 2024-10-16.

Across 2016–2020, 0 PM issue dates passed the archive clock check. During 2021–2025, 1,770 passed. All 1,908 planned GDEX catalogue checks have an outcome ({200: 986, 207: 922}). 4 successful catalogues contained fewer than the possible 48 cycle/lead objects. Each product was evaluated against its own required leads.

**Validation:** 13 meteorology tests passed. The final offline checks also reconciled all 40 year–season groups with their year totals, checked that each qualifying full union covers its component windows, and verified the ledger checksum. All original issue-date and local-receipt restrictions remain in force.
