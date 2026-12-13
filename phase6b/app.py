"""Streamlit presentation layer. Forecasts always come from FastAPI."""

from datetime import date, datetime, timedelta
from html import escape
import json
import os
from pathlib import Path

import streamlit as st

from phase6b.charts import AQI_BANDS, aqi_category, hourly_chart, point_comparison, station_map
from phase6b.client import DAILY, HOURLY, IST, ApiClient, ApiError, replay_window, synthetic_features
from phase6b.evaluation import comparison
from phase6b.evidence import historical, importance_png

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
API_URL = os.environ.get("PHASE6B_API_URL", "http://127.0.0.1:8000")
MODE_NAMES = {"historical_replay": "Historical replay", "demonstration": "Synthetic demo", "live": "Live"}
POLICY_NAMES = {"dedicated_regression": "Experimental regressor", "point_threshold": "Point threshold", "classifier_threshold": "Severe classifier"}
PRODUCT_NAMES = {DAILY: "Daily Delhi AQI", HOURLY: "Hourly station PM₂.₅"}
SOURCE_NAMES = {"frozen_weather_archive": "Verified Phase 3A + forecast weather", "phase3a_archive": "Phase 3A archive", "caller_supplied_synthetic": "Synthetic pollution inputs"}
CPCB = "https://cpcb.nic.in/displaypdf.php?id=bmF0aW9uYWwtYWlyLXF1YWxpdHktaW5kZXgvRklOQUwtUkVQT1JUX0FRSV8ucGRm#page=20"
MAP_SOURCE = "https://github.com/datameet/Municipal_Spatial_Data/tree/master/Delhi"
CHART_CONFIG = {"displaylogo": False, "scrollZoom": False}


def model_info(base_url):
    return ApiClient(base_url).models()


def fetch_forecast(base_url, product, mode, day, policy, station=None, features=None):
    return ApiClient(base_url).forecast(product, mode, day, policy, station, features)


@st.cache_data(show_spinner=False)
def station_directory():
    source = ROOT / "phase3a" / "stations.json"
    return {item["id"]: item for item in json.loads(source.read_text(encoding="utf-8"))["stations"]}


@st.cache_data(show_spinner=False)
def delhi_boundary():
    path = HERE / "delhi_boundary.geojson"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def error_text(error):
    if isinstance(error, ApiError) and error.request_id:
        return f"{error} Request ID: {error.request_id}"
    return str(error)


def mode_notice(mode, fixture_profile, final_delay=None):
    descriptions = {
        "historical_replay": "Forecasts reconstructed from archived inputs with assumed observation delays.",
        "demonstration": "The pollution values are synthetic. Forecasts illustrate how the fitted models respond.",
        "live": "Genuine live forecasts need a verified issue-time feed.",
    }
    if fixture_profile:
        descriptions["historical_replay"] = "No archive is connected to the synthetic demo."
        descriptions["demonstration"] = (
            "Handwritten fixture outputs for the dashboard walkthrough. All pollution values are synthetic."
        )
    if final_delay:
        descriptions["historical_replay"] = (
            f"2025 archive · {final_delay} h observation delay · Reconstructed from recorded inputs and archived weather forecasts."
        )
        descriptions["demonstration"] = "Synthetic inputs are disabled for the final models."
    st.html(
        f'<div class="mode-notice" role="status"><strong>{MODE_NAMES[mode]}</strong>{descriptions[mode]}</div>'
    )


def display_warning(text, severe):
    css = "warning-label is-severe" if severe else "warning-label"
    st.html(f'<span class="{css}">{escape(text)}</span>')


def date_text(day):
    return f"{day.day} {day:%b %Y}"


def daily_card(result, error):
    st.subheader("Delhi AQI")
    st.caption("Next-day CPCB bulletin forecast")
    if result is None:
        st.warning(error)
        return
    row = result.rows[0]
    _, category, color = aqi_category(row.value)
    bands = "".join(f'<span style="background:{band_color}"></span>' for _, _, band_color in AQI_BANDS)
    st.html(
        f'<div class="aqi-value">{row.value:.1f} <small>AQI points</small></div>'
        f'<span class="severity-pill" style="color:{color}">{category}</span>'
        f'<div class="aqi-scale" aria-hidden="true">{bands}<i style="left:{row.value / 5:.2f}%"></i></div>'
        '<div class="aqi-ticks" aria-hidden="true"><span>0</span><span>250</span><span>500</span></div>'
    )
    display_warning("Severe warning" if row.severe else "No severe warning", row.severe)
    if result.policy == "classifier_threshold":
        st.caption(f"Classifier score {row.warning_score:.2f} · cutoff {row.threshold:.2f}")
    elif result.policy == "dedicated_regression":
        st.caption(f"Warning model {row.warning_score:.1f} AQI · flags above {row.threshold:g}")
    st.caption(
        f"{date_text(row.start)} {row.start:%H:%M} to {date_text(row.end)} {row.end:%H:%M} IST"
    )
    st.caption(f"[CPCB AQI categories]({CPCB})")


def hourly_card(result, error, station):
    st.subheader("Hourly PM₂.₅")
    st.caption(station["name"] if station else "Monitoring station forecast")
    if result is None:
        st.warning(error)
        return
    rows = result.rows
    severe = sum(row.severe for row in rows)
    peak = max(rows, key=lambda row: row.value)
    st.plotly_chart(hourly_chart(result), theme=None, width="stretch", config=CHART_CONFIG, key="hourly-chart")
    st.caption(f"Peak {peak.value:.1f} µg/m³ at {peak.start:%H:%M} IST · 24 hourly intervals")
    display_warning(f"{severe} of 24 hours carry a severe warning" if severe else "No severe hours flagged", severe)
    if result.policy == "classifier_threshold":
        st.caption(f"Warning markers use the classifier cutoff of {rows[0].threshold:.2f}.")
    elif result.policy == "dedicated_regression":
        history = {"pm25_at_cutoff", "pm25_mean_24h", "pm25_mean_168h"}
        if any(history.issubset(row.missing) for row in rows):
            st.warning("The archive lacks recent PM₂.₅ readings. These estimates rely on other inputs.")
        if severe:
            st.caption("Red diamonds mark hours when the separate warning model exceeds 250 µg/m³.")


def station_card(stations, selected):
    st.subheader("Monitoring network")
    boundary = delhi_boundary()
    mapped = sum(item.get("latitude") is not None and item.get("longitude") is not None for item in stations)
    st.caption(f"{mapped} of {len(stations)} stations on map" if stations else "Station inventory unavailable")
    if mapped:
        st.plotly_chart(station_map(stations, selected, boundary), theme=None, width="stretch",
                        config=CHART_CONFIG, key="station-map")
        if boundary:
            st.caption(f"CPCB station coordinates · [DataMeet Delhi boundary]({MAP_SOURCE})")
    if any(item["id"] == selected and
           (item.get("latitude") is None or item.get("longitude") is None) for item in stations):
        st.caption("The selected station has no verified coordinates in the directory.")


def provenance(models, results):
    with st.container(border=True, key="surface_provenance"):
        st.subheader("Model and data availability")
        cols = st.columns(2)
        for product, col in zip((DAILY, HOURLY), cols, strict=True):
            model = models.get(product, {})
            artifact = model.get("artifact", {})
            result, _ = results[product]
            col.markdown(f"**{PRODUCT_NAMES[product]}**")
            version = result.version if result else artifact.get("version")
            if version is None:
                col.caption("Artifact unavailable")
                continue
            schema = result.feature_schema if result else artifact.get("feature_schema", "Unspecified")
            col.text(version)
            col.caption(f"Feature schema {schema}")
            if result:
                missing = max(len(row.missing) for row in result.rows)
                source = SOURCE_NAMES.get(result.source, result.source.replace("_", " "))
                fixture = artifact.get("family") == "synthetic_fixture"
                issue_label = "Example issue" if fixture else "Issued"
                col.caption(f"{issue_label} {date_text(result.issue)} at {result.issue:%H:%M} IST · {source}")
                availability = f"Up to {missing} missing inputs per forecast row"
                if not fixture:
                    delay_label = "Assumed station delay" if result.source in ("phase3a_archive", "frozen_weather_archive") else "Artifact station delay"
                    availability = f"{delay_label} {result.delay} h · {availability}"
                col.caption(availability)
                if result.cutoff:
                    col.caption(f"Observation cutoff {result.cutoff:%d %b %H:%M} IST")
                    if result.latest:
                        col.caption(f"Latest PM₂.₅ {result.latest:%d %b %H:%M} IST")
                    else:
                        col.caption("Latest PM₂.₅ time unavailable")
            window = replay_window(model)
            if window:
                if artifact.get("family") == "synthetic_fixture":
                    status = "Synthetic fixture date range"
                else:
                    status = "Archive available" if model.get("historical_replay_available") else "Archive unavailable"
                col.caption(f"{status} · {date_text(window[0])} to {date_text(window[1])}")


def product_forecast(models, product, mode, day, policy, station, demo_level):
    model = models.get(product, {})
    if model.get("status") != "loaded":
        return None, "No loaded artifact for this forecast product."
    if mode != "live":
        window = replay_window(model)
        if not window or not window[0] <= day <= window[1]:
            return None, "The selected date is outside this model’s replay window."
    if mode == "historical_replay" and not model.get("historical_replay_available"):
        return None, "The corresponding Phase 3A feature archive is unavailable."
    if product == HOURLY and station is None:
        return None, "The model did not provide a monitoring station inventory."
    try:
        artifact = model["artifact"]
        features = synthetic_features(artifact, demo_level, station) if mode == "demonstration" else None
        station_id = station["id"] if station else None
        result = fetch_forecast(API_URL, product, mode, day, policy, station_id, features)
        if (result.version != artifact["version"] or result.delay != artifact["station_delay_hours"]
                or result.feature_schema != artifact["feature_schema"]):
            raise ApiError("The loaded release changed. Refresh to get the current forecast.")
        return result, None
    except ApiError as error:
        return None, error_text(error)


def forecasts_page():
    with st.spinner("Connecting to the forecast API…"):
        try:
            inventory = model_info(API_URL)
        except ApiError as error:
            st.error(error_text(error))
            st.button("Retry connection")
            st.caption("Published results are available in Model comparison.")
            return
    models = inventory["models"]
    fixture_profile = inventory.get("profile") == "synthetic"
    mode = st.radio("Forecast mode", list(MODE_NAMES), format_func=MODE_NAMES.__getitem__, horizontal=True,
                    index=1 if fixture_profile else 0, label_visibility="collapsed", key="forecast-mode")
    final = inventory.get("profile") == "final"
    delay = next((m["artifact"]["station_delay_hours"] for m in models.values()
                  if m.get("status") == "loaded"), None) if final else None
    mode_notice(mode, fixture_profile, delay)
    if mode == "live" and inventory.get("live_available") is not True:
        st.warning("Live forecasting is unavailable. The API has no verified live feature feed.")
        provenance(models, {product: (None, None) for product in PRODUCT_NAMES})
        return
    if mode == "historical_replay" and fixture_profile:
        st.info("Historical replay requires a trusted model release and matching archive. Switch to Synthetic demo to explore this stack.")
        return
    if final:
        if mode == "demonstration":
            st.info("Start the synthetic profile to use the demonstration.")
            return
        st.warning("Experimental warnings · 2025 daily precision was 41.67% at 3 h and 27.27% at 6 h, "
                   "below the 50% requirement. Unsuitable for public-health guidance.")
        st.caption("Hourly flags use PM₂.₅ above 250 µg/m³. The daily warning uses AQI above 400. "
                   "A separate model generates each warning, so flags may differ from the plotted estimate.")
    windows = [window for item in models.values() if (window := replay_window(item))]
    if not windows and mode != "live":
        st.error("No artifact reports an available forecast window. Check Phase 6A’s model configuration.")
        return

    catalog = station_directory()
    station_ids = models.get(HOURLY, {}).get("artifact", {}).get("station_ids", [])
    stations = sorted((catalog.get(key, {"id": key, "name": key}) for key in station_ids), key=lambda row: row["name"])
    choices = {item["id"]: item for item in stations}
    active_models = [item for item in models.values() if item.get("status") == "loaded"]
    policies = [
        policy for policy in POLICY_NAMES if active_models
        and all(policy in model.get("warning_policies", {}) for model in active_models)
    ] or ["point_threshold"]

    with st.container(border=True, key="surface_filters"):
        date_col, station_col, warning_col = st.columns((1, 1.5, 1))
        if mode == "live":
            now = datetime.now(IST)
            day = now.date() + timedelta(days=int(now.hour >= 22))
            date_col.markdown("**Live target**")
            date_col.caption(date_text(day))
        else:
            first = max(window[0] for window in windows)
            last = min(window[1] for window in windows)
            if first > last:
                first, last = min(window[0] for window in windows), max(window[1] for window in windows)
            default = min(max(date(2024, 10, 15), first), last)
            day = date_col.date_input("Target date (IST)", value=default, min_value=first, max_value=last,
                                      format="DD/MM/YYYY", key=f"target-{first}-{last}")
        selected = station_col.selectbox(
            "Monitoring station", options=list(choices),
            index=list(choices).index("site_301") if "site_301" in choices else (0 if choices else None),
            format_func=lambda key: f"{choices[key]['name']} · {choices[key]['agency']}" if choices[key].get("agency")
            else choices[key]["name"],
            disabled=not choices, key="monitoring-station",
        )
        policy = warning_col.selectbox("Warning policy", policies, format_func=POLICY_NAMES.__getitem__,
                                       key="warning-policy")
        level = st.slider("Synthetic PM₂.₅ cutoff level (µg/m³)", 25, 450, 160, 5) if mode == "demonstration" else 0
    if day is None:
        st.info("Choose a target date in the displayed window.")
        return
    station = choices.get(selected)
    with st.spinner("Requesting the daily and hourly forecasts…"):
        results = {
            DAILY: product_forecast(models, DAILY, mode, day, policy, None, level),
            HOURLY: product_forecast(models, HOURLY, mode, day, policy, station, level),
        }

    left, center, right = st.columns((1, 2.25, 1.15), gap="medium")
    with left, st.container(border=True, key="surface_daily"):
        daily_card(*results[DAILY])
    with center, st.container(border=True, key="surface_hourly"):
        hourly_card(*results[HOURLY], station)
    with right, st.container(border=True, key="surface_stations"):
        station_card(stations, selected)
    provenance(models, results)


def metrics_table(rows, label, formats):
    headers = "".join(f'<th scope="col">{escape(key)}</th>' for key in rows[0])
    table_rows = []
    for row in rows:
        name, *details = row.items()
        cells = []
        for column, value in details:
            display = "—" if value is None else format(value, formats[column]) if column in formats else str(value)
            cells.append(f"<td>{escape(display)}</td>")
        table_rows.append(f'<tr><th scope="row">{escape(name[1])}</th>{"".join(cells)}</tr>')
    st.html(
        f'<div class="metrics-scroll" role="region" aria-label="{escape(label)}" tabindex="0">'
        f'<table><thead><tr>{headers}</tr></thead><tbody>{"".join(table_rows)}</tbody></table></div>'
    )


def evaluation_page():
    st.header("Model comparison")
    st.caption("Historical scores assume observation delays. Development comparisons use matched 2024 targets.")
    with st.container(border=True, key="surface_evaluation_filters"):
        scope, latency = st.columns(2)
        product = scope.selectbox("Forecast product", list(PRODUCT_NAMES), format_func=PRODUCT_NAMES.__getitem__)
        delay = latency.selectbox("Assumed station observation delay", [3, 6], format_func=lambda hours: f"{hours} hours")
    try:
        points, warnings, common, severe = comparison(product, delay)
    except (FileNotFoundError, KeyError, ValueError) as error:
        st.error(f"Published evaluation tables are missing or incompatible. {error}")
        return
    unit = "AQI points" if product == DAILY else "µg/m³"
    st.subheader("2025 historical replay")
    try:
        point, warning = historical(product, delay)
        st.write(f"Mean absolute error **{float(point['mae']):.2f} {unit}** on {int(point['labeled']):,} labeled "
                 f"targets out of {int(point['scheduled']):,} scheduled.")
        st.write(f"Experimental warnings · precision **{float(warning['precision']):.1%}** · "
                 f"recall **{float(warning['recall']):.1%}** · onset recall **{float(warning['onset_recall']):.1%}** "
                 f"· {int(warning['fp']):,} false alarms")
        if product == DAILY:
            st.warning("Daily warnings fell below the 50% precision requirement. Only eight severe days "
                       "across four episodes were observed. Unsuitable for public-health guidance.")
        else:
            st.caption("Experimental hourly threshold >250 µg/m³. Nearby station-hours are correlated.")
    except (OSError, KeyError, ValueError):
        st.error("Historical metrics unavailable or unverifiable.")
    with st.expander("2024 SHAP explanations · primary 3 h delay"):
        left, right = st.columns(2)
        role = left.radio("Model role", ["point", "warning"], horizontal=True)
        figures = {"importance_bar": "Feature importance", "beeswarm": "Beeswarm",
                   "waterfall": "Severe case waterfall"}
        kind = right.radio("SHAP figure", list(figures), format_func=figures.__getitem__, horizontal=True)
        try:
            image = importance_png(os.environ["AQI_EXPLANATIONS"], os.environ["AQI_EXPLANATIONS_SHA256"],
                                   product.split("_")[0] + "_" + role, kind)
            st.image(image, width=900, caption=f"{figures[kind]} · 2024 development forecasts at 3 h delay")
        except (OSError, ValueError, KeyError, TypeError):
            st.info("Verified SHAP results are unavailable.")
    st.subheader("2024 development comparison")
    st.caption(f"{common:,} paired validation targets · {severe:,} observed severe targets · 2024 only")
    left, right = st.columns((1, 1.25), gap="medium")
    with left, st.container(border=True, key="surface_point_metrics"):
        st.subheader("Point forecast error")
        st.caption("Lower mean absolute error means a closer forecast on average.")
        st.plotly_chart(point_comparison(points, unit), theme=None, width="stretch",
                        config=CHART_CONFIG, key="mae-chart")
        with st.expander("MAE, RMSE and R² details"):
            metrics_table(points, "Point forecast metrics", {"MAE": ".2f", "RMSE": ".2f", "R²": ".3f"})
    with right, st.container(border=True, key="surface_warning_metrics"):
        st.subheader("Severe warning trade-offs")
        st.caption("Recall counts detected severe targets. Precision is the share of warnings that were correct.")
        metrics_table(warnings, "Severe warning metrics", dict.fromkeys(
            ("Recall", "Precision", "F1", "False alarm rate"), ".1%",
        ))
        st.caption("Classifier cutoffs are included in the candidate names. Phase 5B supplies the warning metrics.")
    with st.expander("Evaluation sources"):
        st.markdown(
            "- Phase 4 baselines · `phase4/results/development_metrics.csv`\n"
            "- Phase 5 fitted regressors · `phase5/results/development_metrics.csv`\n"
            "- Phase 5B weighted regression and warnings · `phase5b/results/development_metrics.csv`"
        )


def main():
    st.set_page_config(page_title="Delhi Air Quality", page_icon="🌫️", layout="wide")
    st.html(HERE / "dashboard.css")
    st.html(
        '<header class="dashboard-hero"><div><h1>Delhi air quality</h1>'
        '<p>Next-day Delhi AQI and hourly station PM₂.₅ forecasts</p></div>'
        '<span class="hero-badge">22:00 IST issue cycle</span></header>'
    )
    view = st.segmented_control("Dashboard view", ["Forecasts", "Model comparison"], default="Forecasts",
                                label_visibility="collapsed", key="dashboard-view")
    if view == "Model comparison":
        evaluation_page()
    else:
        forecasts_page()


if __name__ == "__main__":
    main()
