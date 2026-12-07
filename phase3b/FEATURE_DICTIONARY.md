# Phase 3B feature dictionary

Every weather predictor comes from the archived operational NOAA GFS 0.25° forecast initialized at 06:00 UTC on the issue date. At 22:00 IST that run is 10 hours 30 minutes old. Phase 2C.4 sampled the grid at the station coordinates and at the Delhi reference point using bilinear interpolation. It integrated the three-hour forecast knots into one-hour intervals. Phase 3B consumes the checksummed hourly tables from that release. The 30 existing predictors and their reporting delays are documented separately. [Phase 3A features](../phase3a/FEATURE_DICTIONARY.md) · [Weather acquisition and timing](../reports/meteorology/CENSUS_FINAL.md)

## Which hours go into a prediction?

| Product | Point and window in IST | Predictor naming |
| --- | --- | --- |
| National AQI | Delhi reference (28.65° N, 77.30° E). Six elapsed hours from 16:00 to 22:00 on issue day and 18 future hours from 22:00 to 16:00 the following day. Both segments use the same forecast run. | `wx_elapsed_` or `wx_future_` followed by a suffix below. Each segment uses its mean for state variables and its sum for rainfall. A missing hour value makes that segment's statistic null. |
| Station PM₂.₅ | Each station's exact one-hour interval between midnight and the following midnight on the target day. Leads to interval start range from 2 through 25 hours after issue. | `wx_` followed by a suffix below. Each row uses its own hour. |

For example, a forecast issued on Tuesday evening uses weather from Tuesday 16:00 through Wednesday 16:00 for Wednesday's bulletin. A Wednesday 23:00 station forecast uses just Wednesday 23:00–Thursday 00:00. A change in the evening forecast after Wednesday 16:00 cannot alter the bulletin predictors. The elapsed segment also uses archived forecast values, so it requires no retrospective observations.

## Weather variables

| Suffix | Source or calculation | Why include it and how to interpret it |
| --- | --- | --- |
| `temperature_c` | GFS 2 m temperature in kelvin minus 273.15, in °C | Describes near-surface thermal conditions that change with the daily heating cycle. |
| `rh_pct` | GFS 2 m relative humidity, % | Particle water uptake and haze can vary with humidity. Seasonal errors in GFS humidity can affect this predictor. Values retain the archive scale. |
| `u10_ms`, `v10_ms` | Eastward and northward 10 m wind components, m/s | The sign distinguishes air moving in opposite directions. Components also work at calm wind speeds without assigning a compass bearing. |
| `speed10_ms` | Square root of the sum of the squared hourly components, m/s | Measures transport strength. For a bulletin segment, average the hourly speeds so opposing winds do not cancel. |
| `rain_mm` | Released precipitation depth over the interval, mm | Rain can remove airborne particles. The release accounts for forecast accumulation resets and distributes each three-hour amount by interval overlap. The predicted timing of an individual shower is approximate. |
| `pbl_m` | Forecast planetary boundary-layer height, m | A shallow layer can concentrate emissions near the ground. Negative depth gives a null. |
| `gradient_k_km` | 1,000 × (temperature at 850 hPa − temperature at 925 hPa) / (geopotential height at 850 hPa − height at 925 hPa), K per geopotential km | Positive means the upper layer is warmer, an elevated inversion signal. Only defined when surface pressure is at least 92,500 Pa and layer thickness is positive. Shallow inversions below 925 hPa can be missed. |
| `ventilation_m2s` | Hourly boundary-layer height × hourly 10 m wind speed, m²/s | Combines mixing depth and near-surface transport. A shallow layer with slow wind gives a small value. Actual ventilation also depends on winds aloft. Daily features average the hourly products. |

All nine hourly quantities are evaluated before any bulletin averaging, giving nine hourly and 18 daily weather columns. Surface pressure and the pressure-level quantities support the gradient calculation. The evaluator reads an explicit predictor list and fits imputation, scaling and category handling within each training fold. [Feature implementation](features.py) · [Model comparison](evaluate.py)

## Missing coordinates and provenance

Station rows join by issue, station ID and interval start. An absent coordinate pair or a partially missing pair leaves all weather predictors null and sets the audit field `weather_point_missing`. A missing weather row for a station with known coordinates fails the build. No station borrows another station's or the Delhi reference forecast. In this development release, all 640,296 scheduled station-hours had matching weather and all nine weather variables. IIT Delhi (`site_6060`) lacks directory coordinates and contributed no scheduled Phase 3A rows in these two years. Directory coordinates have unknown historical effective dates.

For each issue, `issue_provenance.parquet` records the UTC cutoff and initialization, the distributor evidence code, the evidence and receipt SHA-256 digests, and the two unknown publication and receipt fields. All 731 development issues carry evidence code S (modern NOAA AWS). The checksum identifies the exact source receipt, including any recovered leads. Archive timestamps establish availability on the distributor by cutoff. They cannot establish what a local forecaster received that evening. The release manifest records both parent manifest digests, target reconciliation, predictor lists, missingness and file digests. Provenance fields and label-verification statuses are excluded from model inputs. [Evidence codes](../reports/meteorology/AVAILABILITY.md) · [Development builder](build.py)
