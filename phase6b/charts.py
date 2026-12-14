"""Plotly views for forecast hours, monitoring sites and published metrics."""

from math import cos, radians

import plotly.graph_objects as go

ACCENT = "#6246d9"
INK = "#17233c"
MUTED = "#53617a"
GRID = "#e8edf5"
WARNING = "#b72f51"
PHASE_COLORS = {"Phase 4": "#b0bfd6", "Phase 5": "#8b72ed", "Phase 5B": ACCENT}

AQI_BANDS = [
    (50, "Good", "#197354"), (100, "Satisfactory", "#4e7026"), (200, "Moderate", "#866008"),
    (300, "Poor", "#a74d1b"), (400, "Very poor", "#a5365d"), (500, "Severe", "#97344b"),
]


def aqi_category(value):
    return next((band for band in AQI_BANDS if value <= band[0]), AQI_BANDS[-1])


def appearance(figure, *, height, margin=None):
    figure.update_layout(
        template="plotly_white", height=height, margin=margin or dict(l=6, r=16, t=18, b=8),
        font=dict(family="Arial, sans-serif", size=12, color=MUTED),
        paper_bgcolor="#ffffff", plot_bgcolor="#ffffff", hoverlabel=dict(bgcolor=INK, font_color="white"),
    )
    figure.update_xaxes(gridcolor=GRID, automargin=True, zeroline=False)
    figure.update_yaxes(gridcolor=GRID, automargin=True, zeroline=False)
    return figure


def hourly_chart(forecast):
    rows = forecast.rows
    hours = [row.start.strftime("%H:%M") for row in rows]
    values = [row.value for row in rows]
    figure = go.Figure(go.Scatter(
        x=hours, y=values, mode="lines+markers", fill="tozeroy",
        fillcolor="rgba(98,70,217,0.10)", line=dict(color=ACCENT, width=3),
        marker=dict(color=ACCENT, size=5), name="PM₂.₅ forecast",
        customdata=[[row.lead, "Severe warning" if row.severe else "No severe warning"] for row in rows],
        hovertemplate="%{x} IST · %{y:.1f} µg/m³<br>Lead %{customdata[0]} h<br>%{customdata[1]}<extra></extra>",
    ))
    severe = [row for row in rows if row.severe]
    if severe:
        figure.add_scatter(
            x=[row.start.strftime("%H:%M") for row in severe], y=[row.value for row in severe],
            mode="markers", marker=dict(color=WARNING, size=10, symbol="diamond"), name="Severe warning",
            hoverinfo="skip",
        )
    ceiling = max(values)
    if forecast.policy == "point_threshold":
        threshold = rows[0].threshold
        ceiling = max(ceiling, threshold)
        figure.add_hline(
            y=threshold, line_color=WARNING, line_dash="dot", opacity=0.7,
            annotation_text=f"Severe cutoff · {threshold:g}", annotation_position="top left",
            annotation_font_color=WARNING,
        )
    appearance(figure, height=300)
    figure.update_layout(showlegend=False, hovermode="closest", dragmode="zoom")
    figure.update_xaxes(title="Hour starting in IST", tickmode="array", tickvals=hours[::4], ticklabelstandoff=5,
                        categoryorder="array", categoryarray=hours, showgrid=False)
    figure.update_yaxes(title="PM₂.₅ (µg/m³)", range=[0, max(1, ceiling * 1.18)], ticklabelstandoff=5)
    return figure


def station_map(stations, selected, boundary):
    """A geographic plot in longitude and latitude using a local Delhi outline."""
    figure = go.Figure()
    for feature in boundary.get("features", []) if boundary else []:
        geometry = feature["geometry"]
        polygons = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
        for outer, *_ in polygons:
            longitudes, latitudes = zip(*outer, strict=True)
            figure.add_scatter(
                x=longitudes, y=latitudes, mode="lines", fill="toself",
                fillcolor="#edf0fa", line=dict(color="#acb9d3", width=1.5),
                hoverinfo="skip", showlegend=False,
            )
    markers = [row for row in stations if row.get("latitude") is not None and row.get("longitude") is not None]
    for active in (False, True):
        points = [row for row in markers if (row["id"] == selected) == active]
        if points:
            figure.add_scatter(
                x=[row["longitude"] for row in points], y=[row["latitude"] for row in points],
                mode="markers", marker=dict(
                    color=ACCENT if active else "#6685af", size=14 if active else 8,
                    line=dict(color="white", width=2 if active else 1),
                ), text=[row["name"] for row in points],
                customdata=[row.get("agency", "") for row in points],
                hovertemplate="%{text} · %{customdata}<extra></extra>", showlegend=False,
            )
    appearance(figure, height=252, margin=dict(l=6, r=6, t=3, b=3))
    figure.update_layout(plot_bgcolor="#f7f9fd", dragmode="pan")
    figure.update_xaxes(visible=False)
    figure.update_yaxes(visible=False, scaleanchor="x", scaleratio=1 / cos(radians(28.65)))
    return figure


def point_comparison(rows, unit):
    ordered = sorted(rows, key=lambda row: row["MAE"], reverse=True)
    figure = go.Figure(go.Bar(
        x=[row["MAE"] for row in ordered], y=[row["Candidate"] for row in ordered],
        text=[f"{row['MAE']:.2f}" for row in ordered], textposition="outside", cliponaxis=False,
        customdata=[row["Phase"] for row in ordered], orientation="h",
        marker_color=[PHASE_COLORS[row["Phase"]] for row in ordered],
        hovertemplate="%{y} · %{customdata}<br>MAE %{x:.2f}<extra></extra>",
    ))
    appearance(figure, height=300)
    figure.update_xaxes(title=f"Mean absolute error ({unit})", range=[0, max(row["MAE"] for row in rows) * 1.22])
    figure.update_yaxes(showgrid=False, ticklabelstandoff=6)
    return figure
