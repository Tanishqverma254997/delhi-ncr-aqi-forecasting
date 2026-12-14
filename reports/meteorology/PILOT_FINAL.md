# Delhi operational weather pilot

**19 of 40 issue dates passed both the archive timing and decoded regional-value gates.** 24 cycle-days passed numerical decoding, including diagnostic older subsets. Archive eligibility means the archived provider copy has a timestamp by 16:30 UTC. Original first publication and actual project receipt in 2016–2025 remain unknown. Forecast values are extracted from the matching GDEX operational product, with contemporary timing and field membership checked on the NOAA AWS copy when available. Byte identity of two global mirror objects was not tested. No retrospective observations supply missing forecasts.

## Predeclared design

The frozen criteria in [PROGRESS.md](PROGRESS.md) use four issue dates each year, 15 January, April, July and October. Outcomes belong to the following date. The issue cutoff is 16:30 UTC (22:00 IST). The 12 UTC run needs +6 through +33 hours, the 06 UTC run +12 through +39, and the 00 UTC fallback +18 through +45, each sampled every three hours. A cycle must pass every required object, variable, level and endpoint. A six-hour assumed delivery lag would exclude every 12 UTC run and provisionally allow the 06 UTC runs with complete fields; it is a scenario, excluded from the verified date count. First-seen receipt, initialization, file modification and valid time are distinct.

## Results by issue date

Archive columns count required lead files with passing timestamps and field checks (10 needed). An early failed timestamp can end that check immediately. The GDEX catalogue column counts listed leads at 12/06/00 UTC out of 10 each. Listing a migrated or next-day copy proves existence only. The 00 UTC timing check is conditional on both preferred runs failing. A blank cycle has no selected set of 24 operational-input intervals.

|Issue date|GDEX listed 12/06/00|Archive passes 12/06/00|Selected UTC|Decoded 24h cycles|
|---|---|---|---|---|
|2016-01-15|10/10/10|0/0/0|—|6, 12|
|2016-04-15|10/10/10|0/0/0|—|6, 12|
|2016-07-15|10/10/10|0/0/0|—|12|
|2016-10-15|10/10/10|0/0/0|—|—|
|2017-01-15|10/10/10|0/0/0|—|—|
|2017-04-15|10/10/10|0/0/0|—|—|
|2017-07-15|10/10/10|0/0/0|—|—|
|2017-10-15|10/10/10|0/0/0|—|—|
|2018-01-15|10/10/10|0/0/0|—|—|
|2018-04-15|10/10/10|0/0/0|—|—|
|2018-07-15|10/10/10|0/0/0|—|—|
|2018-10-15|10/10/10|0/0/0|—|—|
|2019-01-15|10/10/10|0/0/0|—|—|
|2019-04-15|10/10/10|0/0/0|—|—|
|2019-07-15|10/10/10|0/0/0|—|—|
|2019-10-15|10/10/10|0/0/0|—|—|
|2020-01-15|10/10/10|0/0/0|—|—|
|2020-04-15|10/10/10|0/0/0|—|—|
|2020-07-15|10/10/10|0/0/0|—|—|
|2020-10-15|10/10/10|0/0/0|—|—|
|2021-01-15|10/10/10|0/0/0|—|—|
|2021-04-15|10/10/10|10/10/–|12|12|
|2021-07-15|10/10/10|10/10/–|12|12|
|2021-10-15|10/10/10|10/10/–|12|12|
|2022-01-15|10/10/10|10/10/–|12|12|
|2022-04-15|10/10/10|10/10/–|12|12|
|2022-07-15|10/10/10|10/10/–|12|12|
|2022-10-15|10/10/10|10/10/–|12|12|
|2023-01-15|10/10/10|10/10/–|12|12|
|2023-04-15|10/10/10|10/10/–|12|12|
|2023-07-15|10/10/10|10/10/–|12|12|
|2023-10-15|10/10/10|10/10/–|12|12|
|2024-01-15|10/10/10|10/10/–|12|12|
|2024-04-15|10/10/10|10/10/–|12|12|
|2024-07-15|10/10/10|10/10/–|12|12|
|2024-10-15|10/10/10|6/10/–|6|6|
|2025-01-15|10/10/10|10/10/–|12|12|
|2025-04-15|10/10/10|10/10/–|12|12|
|2025-07-15|10/10/10|10/10/–|12|12|
|2025-10-15|10/10/10|10/10/–|12|12|

The sharp change in timing evidence around 2021 reflects archive coverage. A late preservation timestamp cannot establish that NOAA distributed the original forecast late. On 15 October 2024 the AWS 12 UTC +6 file has a 17:04:09 UTC timestamp, already past the cutoff. The earlier cycle therefore warrants an independent check. Review [per-file timestamps and checksums](PILOT_MANIFEST.json).

## Forecast values and regional interpretation

All accepted cutouts contain 25 × 25 quarter-degree points over 27–33°N, 73–79°E. The box includes Delhi and much of the Punjab/Haryana upwind agricultural corridor, plus cross-border and foothill cells. It supports regional wind and mixing diagnostics. At 5 m/s, air travels about 432 km in 24 hours, so boundary sensitivity matters. Near the mountains pressure surfaces intersect terrain. Mask affected levels per cell before deriving transport or stability features. No fire data were acquired.

Decoded 10 m U/V, 2 m temperature/RH, boundary layer height, surface pressure, precipitation, and 925/850 hPa temperature and geopotential height. Heights and temperatures provide an elevated lapse-rate or inversion proxy; shallow surface inversions may occur beneath 925 hPa. Bilinear weights use four neighboring cells at Delhi (28.65, 77.30) and Shadipur (28.6515, 77.1473). Both points must have finite corners. Full-box finite coverage was not required at subterranean pressure levels.

A 00:00 IST hour begins at 18:30 UTC on the issue date. Integration uses 25 local day boundaries, piecewise-linear instantaneous fields and one common initialization. Rain uses the shortest matching interval where available. A six-hour accumulation sharing its start with the preceding three-hour total is differenced; at a reset a fresh three-hour total is used. Rain is spread uniformly within a native interval and checked against the independently clipped daily mass to 0.001 mm. This loses within-step shower timing. Wind speed is the magnitude of the averaged vector and can differ from a mean of scalar speeds.

For the official bulletin, the target window starts at 16:00 IST on issue day, six hours before cutoff. The hourly pilot focuses on tomorrow’s calendar day. A decade build must additionally retrieve weather covering today 16:00 through midnight and integrate the correct bulletin window ending tomorrow 16:00. A 12 UTC run starts after 16:00 IST. Use an eligible earlier run or genuinely available elapsed-segment observations for the leading portion.

## Retrospective comparisons

ERA5 is accessed through the explicit Open-Meteo ERA5 archive model at Delhi, UTC. For a local hourly mean the instantaneous analysis is integrated across the half-hour offset, while preceding-hour rain amounts are split by overlap. CPCB weather at Shadipur uses only accepted station-year clock mappings, three or more measured quarters per hour, and simple plausible-range screening. These are verification references. Publication latency and station exposure remain unknown. Decimal errors below are forecast minus reference. The diagnostic rows use all fully decoded 12 UTC samples and may overlap the selected rows.

|Population and reference|Variable|Paired hours|MAE|Bias|
|---|---|---:|---:|---:|
|diagnostic12, Delhi|RH|504|31.951|-31.951|
|diagnostic12, Delhi|T|504|3.325|3.267|
|diagnostic12, Delhi|pressure|504|2.203|-2.201|
|diagnostic12, Delhi|rain|504|0.241|-0.069|
|diagnostic12, Delhi|speed|504|0.873|0.302|
|diagnostic12, Shadipur|RH|285|26.028|-25.184|
|diagnostic12, Shadipur|speed|310|2.055|2.037|
|timely, Delhi|RH|456|33.261|-33.261|
|timely, Delhi|T|456|3.428|3.382|
|timely, Delhi|pressure|456|2.381|-2.381|
|timely, Delhi|rain|456|0.173|-0.008|
|timely, Delhi|speed|456|0.805|0.139|
|timely, Shadipur|RH|256|25.407|-25.039|
|timely, Shadipur|speed|276|1.794|1.778|

T is °C, RH percentage points, speed m/s, rain mm/hour interval and pressure hPa. Model-to-reanalysis errors include analysis and interpolation uncertainty. Comparisons with Shadipur test one urban exposure. These small seasonal samples do not measure annual forecast skill.

## Acquisitions and performance

|Payload type|Responses with receipts|Successful payload bytes|Median request seconds|
|---|---:|---:|---:|
|.nc|245|61,135,980|26.57|
|.idx|380|15,650,711|0.44|
|-objects.xml|120|6,248,850|0.78|
|-catalog.xml|40|4,954,844|22.05|
|-era.json|40|99,937|0.25|

Successful decoded HTTP payload total 88,090,322 bytes. Local pilot-cache file lengths total 89,223,430 bytes including receipts and derived validation records. Sum of request elapsed times 31,361.3 seconds across concurrent workers; local validation 6.1 seconds. These are application-level payloads and elapsed measurements. HTTP headers, TLS, retries and server-side processing costs are outside the byte count. The script capped geographic requests at three simultaneous downloads following server throttling. No full global GRIB was acquired.

## Version changes, limits and decade-scale decision

GFS transitioned from the spectral core to FV3 on 12 June 2019 and to v16 on 22 March 2021 with increased vertical resolution. Model physics, surface fields and precipitation metadata can change at implementation boundaries. GDEX historical products expose a common three-hour cadence whereas modern NCEP GFS offers hourly early leads. The pilot deliberately holds output cadence at three hours; interpolated values are not native hourly forecasts. Changes in native grid physics can affect calibration even on a fixed 0.25° output grid. Pin cycle-specific parameter identities and accumulation bounds. [NOAA implementation history](https://www.emc.ncep.noaa.gov/emc/pages/numerical_forecast_systems/gfs/implementations.php) · [GDEX archive, CC BY 4.0](https://gdex.ucar.edu/datasets/d084001/) · [NOAA archive](https://registry.opendata.aws/noaa-gfs-bdp-pds/) · [ERA5](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels).

At the measured median of 270,112 bytes per cutout, ten leads per day for 3,653 dates would occupy about 9.87 GB before receipts, fallback cycles and the additional bulletin segment. At median request latency and three workers, a rough transfer-time projection is 89.9 hours, excluding throttling and outages. Prefer provider-side bulk geographical subsetting with the same field and time gates, chunk by year and model version, and checkpoint each object.

Prioritize a metadata-only decade inventory, including dated distribution evidence for the pre-AWS years. Keep assumed-delay experiments explicitly separate. Retrieve regional values for complete eligible runs, add bulletin-specific leads, and extend station checks across agencies and seasons. Preserve the Phase 2B gap in station targets through 2019–2022. The city bulletin can support additional dates where the forecast evidence qualifies. Record live first-seen times going forward. Full acquisition requires approval.

Automated tests cover the 40-date boundary, UTC–IST intervals and lead brackets, bilinear interpolation, invalid corners, and rain resets/negative increments. Use python -m unittest discover -s reports/meteorology -p test_weather.py. Pilot code, acquisition receipts, status ledger and validation results support offline replay. See [progress](PROGRESS.md).

## Decision and test evidence

All 40 issue dates have retrospective ERA5 reference windows. All 40 returned grid point 28.75°N, 77.25°E and zero UTC offset. Both 12 and 06 UTC were assessed on every issue date. 18/40 and 19/40, respectively, passed the archive metadata gate. 21 dates have no certified complete set in the predeclared fallback chain. Unknown delivery times are not interpreted as evidence of an actual historical outage.

Across the selected runs there are 456 unique target-hour intervals and 912 point-hours at the two evaluation locations. ERA5 and CPCB values entered only the error calculation. Acceptance was fixed before forecast error was measured.

Six automated tests passed, including an archived complete 2016 day and the October 2024 timing exception. Beyond those tests, the decoder checked every selected lead for reference and valid time, field units and levels, coordinates and interpolation corners. It verified daily precipitation conservation over the delivered intervals. The city AQI bulletin window and genuinely observed availability by 22:00 remain separate acquisition requirements.

Authorize only a metadata census as the next decade-scale step. Separate strict archive-evidence dates from assumed-latency dates. Verify retained mirror equivalence with provider checksums where possible, and record first receipt prospectively before calling a replay operational. Compare later pollution-model results on identical eligible issue dates so missing weather runs cannot bias the benchmark.

## Quality decision

On the 456 selected Delhi hours the GFS humidity estimate averaged 33.26 percentage points below ERA5. Shadipur also showed a dry difference, averaging 25.04 points below the station reference on 256 paired hours. These are substantial discrepancies even though the clock and field checks passed. Station temperature had zero usable selected pairs. Investigate grid representativeness, dew-point consistency, sensor exposure and model/season effects before applying a correction. These data do not establish a general humidity correction or a pollution forecast score.
