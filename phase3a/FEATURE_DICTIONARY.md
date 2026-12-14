# Phase 3A feature dictionary

Both Parquets contain 30 predictors. The local release manifest lists `feature_columns`, `metadata_columns`, `target_column`, Arrow types and null counts for each product. Use the feature list to select inputs. Numeric predictors retain nulls. Concentrations use µg/m³ except CO, which uses mg/m³. Concentration predictors use float32 and the hourly target preserves the source float64 value.

## Keys, timing evidence and targets

| Column | Product | Definition |
| --- | --- | --- |
| `issue_time_utc` | Both | 22:00 IST (16:30 UTC) on the day before the target date. |
| `bulletin_date_ist` | Daily | Official CPCB bulletin date in ISO calendar format. |
| `window_start_ist`, `window_end_ist` | Daily | Half-open bulletin window from 16:00 on issuance day to 16:00 the next day. |
| `interval_start_ist`, `interval_end_ist` | Hourly | Half-open one-hour target interval. The 24 intervals start at 00:00 through 23:00 IST the next day. |
| `obs_latest_eligible_end_utc` | Both | Observation end-time ceiling `E = issue_time_utc − sensor delay`. A slot can be eligible even when its reading is missing. |
| `pm25_latest_end_utc` | Both | End of the latest valid PM2.5 observation among the 168 eligible slots. Daily validity uses the city coverage rule below. Null when no qualifying reading exists. |
| `pm25_latest_assumed_available_at_utc` | Both | Latest valid observation end plus the scenario delay. Original receipt time is unknown. |
| `target_national_aqi` | Daily | Nullable numeric Delhi AQI from the original national CPCB bulletin. The 1 January 2025 national label is null. |
| `target_pm25` | Hourly | Nullable released mean for the exact station-hour. The source requires at least three valid quarters. |

The daily row key is `bulletin_date_ist`. The hourly row key is `station_id` and `interval_start_ist`. The hourly output groups the 24 leads by issue and station in chronological issue order.

## Shared pollution predictors

Each station has its own series, segmented at missing or quarantined station-years. For the daily product, each input hour is an equal-weight median of released Delhi stations, independently by pollutant. A city hour requires at least five contributing stations for that pollutant. The participating stations can change between hours. These city summaries describe nearby pollution conditions and the bulletin supplies the official city label.

The cutoff slot is `[E − 1 hour, E)`. With the three-hour delay it covers 18:00–19:00 IST on issuance day. With the six-hour delay it covers 15:00–16:00. Rolling windows contain the cutoff slot and end at `E`. A lag of 24 or 168 hours moves the cutoff slot back by that many clock hours. An empty exact lag stays null.

| Predictor | Definition | Purpose |
| --- | --- | --- |
| `pm25_at_cutoff` | PM2.5 in the cutoff slot. | Recent concentration. |
| `pm25_lag_24h`, `pm25_lag_168h` | PM2.5 at the same issue-relative slot one and seven days earlier. | Match the daily and weekly clock pattern. |
| `pm25_mean_24h`, `pm25_min_24h`, `pm25_max_24h`, `pm25_std_24h` | Mean, low, high and population standard deviation of available PM2.5 in 24 slots. Require at least 18 observations. | Separate background level, episodes and variability. |
| `pm25_mean_168h` | Mean of available PM2.5 in 168 slots, requiring 126 observations. | Smoothed weekly background. |
| `pm25_trend_6h_per_hour` | Cutoff PM2.5 minus the value exactly six hours earlier, divided by six. Both endpoints must exist. | Direction and speed of recent change in µg/m³ per hour. |
| `pm10_mean_24h`, `no2_mean_24h`, `so2_mean_24h`, `nh3_mean_24h`, `co_mean_24h`, `ozone_mean_24h` | Each pollutant's 24-slot mean, requiring 18 observations of that pollutant. | Give other pollutants one sustained level each. |
| `pm25_pm10_ratio_at_cutoff` | PM2.5 divided by positive PM10 at the same station and slot. Daily version is the median across at least five valid station ratios. | Describe particle mix with paired measurements. |
| `pm25_valid_hours_24h`, `pm25_valid_hours_168h` | Counts of valid PM2.5 hours in the exact rolling windows. | Show how much history supports the statistics. |
| `pm25_age_hours` | Hours from the latest valid PM2.5 interval end to issue. Search the 168 eligible slots within the same accepted history segment. Null if those slots contain no valid reading. | Distinguish missing fresh readings from stale history. |

## Daily AQI predictors

| Predictor | Definition |
| --- | --- |
| `aqi_lag_2d`, `aqi_lag_7d` | Verified national value two or seven bulletin dates before the target. The prior bulletin's window end plus 24 hours must be at or before issue. The one-day lag misses this gate by 18 hours. |
| `network_pm25_station_count_at_cutoff` | Number of stations with released PM2.5 in the cutoff slot, even if fewer than five report. |
| `bulletin_day_of_week` | Day of week of the bulletin date, Monday = 0. |
| `bulletin_season` | Delhi season of the bulletin date. |
| `bulletin_days_from_diwali` | Signed number of days from the target year's verified Diwali date. Zero means Diwali and negative means before. |
| `public_holiday_hours` | Hours in the bulletin window falling on a known public holiday from the Phase 2D ledger. |
| `diwali_hours`, `diwali_evening_hours` | Hours in the bulletin window on Diwali, and hours on Diwali from 18:00 to midnight. |
| `rush_am_hours`, `rush_pm_hours` | Hours in the bulletin window inside the weekday commute proxies. |

## Hourly PM2.5 predictors

| Predictor | Definition |
| --- | --- |
| `station_id` | Categorical source station identifier. It identifies agency-specific sites even where coordinates coincide. |
| `latitude`, `longitude` | Coordinates in decimal degrees from the CPCB directory snapshot shared by Phase 2C. Identity is checked against station ID, name and agency. IIT Delhi (`site_6060`) has null coordinates. Historical effective dates are unknown. |
| `lead_hours` | Hours from issue to the start of the target interval, 2 at midnight through 25 at 23:00 IST. |
| `day_of_week`, `season` | Target date's weekday (Monday = 0) and Delhi season. |
| `public_holiday` | Target date appears as a holiday in the Phase 2D ledger using notices eligible at issue. |
| `days_from_diwali` | Signed day offset from the target year's verified Diwali. |
| `diwali_evening` | Target hour starts on Diwali at or after 18:00 IST. |
| `rush_am`, `rush_pm` | Target hour starts within the eligible weekday commute proxies. |

Phase 2D seasons are winter (Dec–Feb), pre-monsoon (Mar–May), monsoon (Jun–Sep) and post-monsoon (Oct–Nov). The weekday rush windows are 08:00–11:00 and 17:00–21:00 IST, excluding issue-eligible holidays. These clock-based flags are proxies for commuting. The first daily window contains eight hours of 2022 outside the Phase 2D holiday and Diwali ledger, so those three exposure totals are null. [Phase 2D definitions and announcement timing](../phase2d/PROGRESS.md)

Separate Saturday, Sunday and weekend flags duplicate information in weekday. For this fixed 22:00 issue, target clock hour equals lead minus two. The hourly Diwali-day indicator equals a signed day offset of zero. The release keeps the more expressive columns from these groups. A separate missing flag for every concentration would duplicate its null mask. Counts and age provide information about data supporting each PM2.5 snapshot.
