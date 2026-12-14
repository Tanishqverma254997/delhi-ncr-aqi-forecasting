"""Reproducible matplotlib and SHAP visualization utilities for Phase 9."""

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import shap

from phase4.design import DAILY
from phase5.models import CATEGORICAL
from .validation import require_aligned

from .config import GROUP_LABELS, GROUP_ORDER, PRODUCT_UNITS, SEED, FrozenModelSpec, classify_feature
from .explainers import AttributionBundle, make_shap_explanation

GROUP_COLORS = {
    "pollution_history": "#1f77b4",
    "meteorological": "#2ca02c",
    "calendar": "#ff7f0e",
    "station_related": "#9467bd",
}


def _configure_style() -> None:
    plt.rcParams.update({
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "axes.edgecolor": "#cbd5e1",
        "axes.grid": True,
        "grid.color": "#e2e8f0",
        "grid.linestyle": "--",
        "grid.linewidth": 0.6,
        "font.size": 10,
        "axes.titlesize": 11,
        "axes.labelsize": 10,
    })


def plot_feature_importance_bar(
    importance_df: pd.DataFrame,
    spec: FrozenModelSpec,
    out_path: Path,
    *,
    top_n: int = 15,
) -> None:
    """Plot top-N global mean |SHAP| feature importances color-coded by feature group."""
    _configure_style()
    top = importance_df.head(top_n).iloc[::-1]
    colors = [GROUP_COLORS[g] for g in top["feature_group"]]

    fig, ax = plt.subplots(figsize=(9.5, max(5.2, 0.36 * len(top) + 1.4)))
    bars = ax.barh(top["feature"], top["mean_abs_shap"], color=colors, edgecolor="none", alpha=0.92)
    unit = PRODUCT_UNITS[spec.product]
    ax.set_xlabel(f"Mean |SHAP| ({unit})")
    ax.set_title(
        f"{spec.display_name}\nGlobal Feature Importance (Top {len(top)}, n={int(top['n_explained'].iloc[0])} dev samples)",
        pad=10,
    )
    max_val = float(top["mean_abs_shap"].max()) if len(top) else 1.0
    ax.set_xlim(0, max_val * 1.24 if max_val > 0 else 1.0)

    for bar, (_, row) in zip(bars, top.iterrows()):
        w = bar.get_width()
        ax.text(
            w + max_val * 0.015,
            bar.get_y() + bar.get_height() / 2,
            f"{w:.2f} ({row['pct_total_importance']:.1f}%)",
            va="center",
            ha="left",
            fontsize=8.5,
            color="#1e293b",
        )

    handles = [
        plt.Rectangle((0, 0), 1, 1, color=GROUP_COLORS[g], label=GROUP_LABELS[g])
        for g in GROUP_ORDER
        if g in set(top["feature_group"])
    ]
    if handles:
        ax.legend(handles=handles, loc="lower right", frameon=True, facecolor="white", edgecolor="#cbd5e1")
    ax.set_axisbelow(True)
    ax.grid(axis="y", visible=False)
    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=160, bbox_inches="tight")
    plt.close(fig)


def plot_beeswarm(
    bundle: AttributionBundle,
    spec: FrozenModelSpec,
    out_path: Path,
    *,
    max_display: int = 15,
) -> None:
    """Plot SHAP beeswarm summary using out-of-sample 2024 explanations."""
    _configure_style()
    exp = make_shap_explanation(bundle)
    plt.figure(figsize=(10.0, 6.8))
    # SHAP 0.54.1 uses NumPy's global RNG for point placement. Avoid leaking
    # this seed to callers or coloring a sum of features by one feature's value.
    state = np.random.get_state()
    try:
        np.random.seed(SEED)
        shap.plots.beeswarm(exp, max_display=max_display, show=False, plot_size=None,
                            group_remaining_features=False)
    finally:
        np.random.set_state(state)
    ax = plt.gca()
    unit = PRODUCT_UNITS[spec.product]
    ax.set_xlabel(f"SHAP attribution ({unit})")
    ax.set_title(
        f"{spec.display_name}\nSHAP Summary Beeswarm (2024 out-of-sample, n={len(bundle.actual)})",
        pad=12,
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(out_path, dpi=160, bbox_inches="tight")
    plt.close("all")


def _select_dependence_features(importance_df: pd.DataFrame) -> list[str]:
    """Select up to 4 informative features spanning pollution history, weather, and calendar/station."""
    ordered = importance_df["feature"].tolist()
    chosen: list[str] = []

    def _add_first(group_name: str):
        for f in ordered:
            if f not in chosen and classify_feature(f) == group_name:
                chosen.append(f)
                return

    _add_first("pollution_history")
    _add_first("meteorological")
    _add_first("pollution_history")
    _add_first("calendar")
    if len(chosen) < 4:
        _add_first("station_related")
    for f in ordered:
        if len(chosen) >= 4:
            break
        if f not in chosen:
            chosen.append(f)
    return chosen[:4]


def plot_dependence_grid(
    bundle: AttributionBundle,
    importance_df: pd.DataFrame,
    spec: FrozenModelSpec,
    out_path: Path,
) -> None:
    """Plot a 2x2 dependence grid for top pollution, meteorological, and calendar/station drivers."""
    _configure_style()
    selected = _select_dependence_features(importance_df)
    feat_to_idx = {f: i for i, f in enumerate(bundle.feature_names)}
    color_driver = importance_df.iloc[0]["feature"]
    secondary_driver = importance_df.iloc[1]["feature"] if len(importance_df) > 1 else color_driver

    fig, axes = plt.subplots(2, 2, figsize=(11.5, 8.2))
    unit = PRODUCT_UNITS[spec.product]

    for ax, feat in zip(axes.ravel(), selected):
        idx = feat_to_idx[feat]
        x = bundle.numeric_data[:, idx]
        y = bundle.shap_values[:, idx]
        c_feat = secondary_driver if feat == color_driver else color_driver
        c_vals = bundle.numeric_data[:, feat_to_idx[c_feat]]

        if feat in CATEGORICAL:
            labels = bundle.display_data[:, idx].astype(str)
            levels, positions = np.unique(labels, return_inverse=True)
            ax.scatter(positions, y, s=12, alpha=0.55)
            ax.set_xticks(range(len(levels)), levels, rotation=90, fontsize=7)
            ax.set_ylabel(f"SHAP ({unit})")
            ax.set_title(feat)
            continue
        valid_x = np.isfinite(x)
        if valid_x.any():
            # Add tiny horizontal jitter for discrete numeric values so overlapping points stay visible.
            uniq = np.unique(x[valid_x])
            x_plot = x[valid_x].copy()
            if len(uniq) <= 25 and np.allclose(x_plot, np.round(x_plot)):
                rng = np.random.default_rng(42 + idx)
                x_plot = x_plot + rng.uniform(-0.18, 0.18, size=len(x_plot))

            c_sub = c_vals[valid_x]
            c_finite = np.isfinite(c_sub)
            if c_finite.any():
                vmin, vmax = np.nanpercentile(c_sub[c_finite], [2, 98])
                if vmin == vmax:
                    vmin, vmax = float(np.nanmin(c_sub[c_finite])), float(np.nanmax(c_sub[c_finite])) + 1e-6
                sc = ax.scatter(
                    x_plot[c_finite],
                    y[valid_x][c_finite],
                    c=c_sub[c_finite],
                    cmap="coolwarm",
                    vmin=vmin,
                    vmax=vmax,
                    s=16,
                    alpha=0.72,
                    edgecolors="none",
                )
                cbar = fig.colorbar(sc, ax=ax, pad=0.02)
                cbar.set_label(c_feat, fontsize=8)
                cbar.ax.tick_params(labelsize=8)
            if (~c_finite).any():
                ax.scatter(
                    x_plot[~c_finite],
                    y[valid_x][~c_finite],
                    color="#94a3b8",
                    s=14,
                    alpha=0.6,
                    label="color missing",
                )

        if (~valid_x).any():
            x_anchor = float(np.nanmin(x[valid_x]) - 0.08 * (np.nanmax(x[valid_x]) - np.nanmin(x[valid_x]) + 1.0)) if valid_x.any() else 0.0
            rng = np.random.default_rng(99 + idx)
            ax.scatter(
                np.full(int((~valid_x).sum()), x_anchor) + rng.uniform(-0.02, 0.02, size=int((~valid_x).sum())),
                y[~valid_x],
                color="#475569",
                marker="x",
                s=22,
                alpha=0.75,
                label="feature missing",
            )
            ax.legend(loc="best", fontsize=8)

        ax.axhline(0.0, color="#334155", linestyle="--", linewidth=0.9)
        ax.set_xlabel(feat)
        ax.set_ylabel(f"SHAP ({unit})")
        ax.set_title(f"{feat} ({GROUP_LABELS[classify_feature(feat)]})", fontsize=10)

    fig.suptitle(
        f"{spec.display_name} — SHAP Dependence Plots (2024 out-of-sample, n={len(bundle.actual)})",
        fontsize=12,
        y=1.01,
    )
    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=160, bbox_inches="tight")
    plt.close(fig)


def plot_waterfall(
    case_bundle: AttributionBundle,
    row_idx: int,
    spec: FrozenModelSpec,
    out_path: Path,
    *,
    max_display: int = 12,
) -> None:
    """Plot an individual prediction SHAP waterfall diagram with prediction and clipping context."""
    _configure_style()
    exp = make_shap_explanation(case_bundle, row_idx)
    meta = case_bundle.meta.iloc[row_idx]
    raw_p = float(case_bundle.raw_predictions[row_idx])
    clip_p = float(case_bundle.clipped_predictions[row_idx])
    clip_d = float(case_bundle.clipping_deltas[row_idx])
    actual = float(case_bundle.actual[row_idx])

    plt.figure(figsize=(10.8, 6.4))
    shap.plots.waterfall(exp, max_display=max_display, show=False)
    unit = "AQI" if spec.product == DAILY else "ug/m3"
    where = "Delhi" if spec.product == DAILY else f"{meta['station_id']} ({meta['station_label']})"
    clip_note = f" | clipped={clip_p:.1f} (delta={clip_d:+.1f})" if abs(clip_d) > 1e-6 else ""
    alert_txt = "ALERT" if clip_p > spec.threshold else "No alert"
    obs_txt = "Severe" if actual > spec.threshold else "Non-severe"
    if spec.product != DAILY:
        obs_txt = "Above 250" if actual > spec.threshold else "At or below 250"
        alert_txt = "Experimental PM2.5 flag" if clip_p > spec.threshold else "No experimental PM2.5 flag"
    clock = (f"bulletin {meta['target_date_ist']} 16:00" if spec.product == DAILY
             else meta["target_start_ist"][:16])
    title = (
        f"{spec.short_name} — {meta.get('case_label', 'case')} ({clock} IST, {where})\n"
        f"Actual={actual:.1f} {unit} [{obs_txt}] | Raw f(x)={raw_p:.1f} {unit}{clip_note} | {alert_txt}"
    )
    fig = plt.gcf()
    fig.set_size_inches(12, 4 + 0.56 * max_display)
    fig.subplots_adjust(top=0.87, left=0.36, right=0.91)
    # SHAP places some negative contributions outside their arrows.
    fig.axes[0].tick_params(axis="y", pad=60)
    for axis in fig.axes:
        axis.grid(False)
    fig.suptitle(title, fontsize=10, y=0.98)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(out_path, dpi=160, bbox_inches="tight")
    plt.close("all")


def plot_group_comparison(group_summary_df: pd.DataFrame, out_path: Path) -> None:
    """Compare feature-group attribution share across all four frozen models."""
    _configure_style()
    models = list(dict.fromkeys(group_summary_df["model_key"]))
    pivot = group_summary_df.pivot(index="model_key", columns="feature_group", values="pct_total_importance").loc[models]

    fig, ax = plt.subplots(figsize=(10.0, 4.8))
    left = np.zeros(len(models))
    y_pos = np.arange(len(models))
    labels = [group_summary_df.loc[group_summary_df["model_key"].eq(m), "short_name"].iloc[0] for m in models]

    for group in GROUP_ORDER:
        vals = pivot[group].to_numpy(dtype=float) if group in pivot.columns else np.zeros(len(models))
        ax.barh(y_pos, vals, left=left, color=GROUP_COLORS[group], label=GROUP_LABELS[group], height=0.56)
        for i, v in enumerate(vals):
            if v >= 5.5:
                ax.text(
                    left[i] + v / 2,
                    y_pos[i],
                    f"{v:.1f}%",
                    ha="center",
                    va="center",
                    color="white",
                    fontsize=9,
                    fontweight="bold",
                )
        left += vals

    ax.set_yticks(y_pos)
    ax.set_yticklabels(labels)
    ax.invert_yaxis()
    ax.set_xlim(0, 100)
    ax.set_xlabel("Share of Total Mean |SHAP| Importance (%)")
    ax.set_title("Feature-Group Importance Comparison Across All Four Frozen Models (2024 Out-of-Sample)")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.16), ncol=4, frameon=True)
    ax.grid(axis="y", visible=False)
    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=160, bbox_inches="tight")
    plt.close(fig)


def plot_ridge_coefficients(
    ridge_encoded_df: pd.DataFrame,
    spec: FrozenModelSpec,
    out_path: Path,
    *,
    top_n: int = 20,
) -> None:
    """Plot top positive and negative Ridge coefficients accounting for scaling and one-hot encoding."""
    _configure_style()
    df = ridge_encoded_df.copy()
    df["abs_coef"] = df["coef_transformed"].abs()
    top = df.sort_values("abs_coef", ascending=False).head(top_n).iloc[::-1]

    colors = ["#dc2626" if c > 0 else "#2563eb" for c in top["coef_transformed"]]
    labels = [
        f"{row['encoded_feature']}  [OHE]" if row["kind"] == "one_hot" else f"{row['encoded_feature']}  [+1 SD]"
        for _, row in top.iterrows()
    ]

    fig, ax = plt.subplots(figsize=(9.8, max(5.6, 0.34 * len(top) + 1.4)))
    bars = ax.barh(labels, top["coef_transformed"], color=colors, alpha=0.9)
    ax.axvline(0.0, color="#1e293b", linewidth=1.0)
    ax.set_xlabel("Ridge Coefficient (AQI points per +1 SD for numeric; category shift for one-hot)")
    ax.set_title(
        f"{spec.display_name}\nTop {len(top)} Fitted Coefficients (Q4 Training Fold, alpha=10, intercept={top['intercept'].iloc[0]:.1f})",
        pad=10,
    )
    lim = float(top["abs_coef"].max()) if len(top) else 1.0
    ax.set_xlim(-lim * 1.22, lim * 1.22)
    for bar in bars:
        w = bar.get_width()
        offset = lim * 0.02 if w >= 0 else -lim * 0.02
        ax.text(
            w + offset,
            bar.get_y() + bar.get_height() / 2,
            f"{w:+.2f}",
            va="center",
            ha="left" if w >= 0 else "right",
            fontsize=8.5,
            color="#1e293b",
        )
    ax.grid(axis="y", visible=False)
    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=160, bbox_inches="tight")
    plt.close(fig)


def plot_daily_ridge_vs_xgb_tail(
    point_preds: pd.DataFrame,
    warning_preds: pd.DataFrame,
    out_path: Path,
    *,
    threshold: float = 400.0,
) -> None:
    """Compare Daily Point XGBoost vs Daily Warning Ridge behavior near and above the 400 AQI threshold."""
    _configure_style()
    require_aligned(point_preds, warning_preds)
    actual = point_preds["actual"].to_numpy(dtype=float)
    xgb_clip = point_preds["clipped_prediction"].to_numpy(dtype=float)
    ridge_raw = warning_preds["raw_prediction"].to_numpy(dtype=float)
    ridge_clip = warning_preds["clipped_prediction"].to_numpy(dtype=float)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 5.2))

    # Left: Actual vs Predicted in elevated/severe regime (>= 200 AQI)
    mask = actual >= 200
    ax1.plot([180, 520], [180, 520], color="#475569", linestyle="--", linewidth=1.0, label="Perfect y=x")
    ax1.axvline(threshold, color="#991b1b", linestyle=":", linewidth=1.1, label="Severe threshold (400)")
    ax1.axhline(threshold, color="#991b1b", linestyle=":", linewidth=1.1)
    ax1.axhline(500.0, color="#64748b", linestyle="-.", linewidth=0.9, label="Physical cap (500)")

    ax1.scatter(actual[mask], xgb_clip[mask], color="#1f77b4", alpha=0.68, s=28, label="Daily Point XGBoost")
    ax1.scatter(actual[mask], ridge_raw[mask], color="#dc2626", alpha=0.58, s=28, marker="^", label="Daily Warning Ridge (raw)")
    clipped_hi = mask & (ridge_raw > 500.0)
    if clipped_hi.any():
        ax1.scatter(actual[clipped_hi], ridge_clip[clipped_hi], color="#7f1d1d", s=45, marker="s", label="Ridge clipped to 500")

    ax1.set_xlabel("Observed Daily National AQI")
    ax1.set_ylabel("Predicted Daily National AQI")
    ax1.set_title("Upper-Tail Behavior (Observed AQI >= 200, 2024)")
    ax1.set_xlim(190, 515)
    shown = np.concatenate((xgb_clip[mask], ridge_raw[mask]))
    ax1.set_ylim(shown.min(initial=165) - 15, shown.max(initial=510) + 15)
    ax1.legend(loc="upper left", fontsize=8)

    # Right: Mean signed bias by observed AQI regime
    bins = [(0, 200, "≤200"), (200, 300, "201-300\n(Poor)"), (300, 400, "301-400\n(Very Poor)"), (400, 1000, ">400\n(Severe)")]
    labels_b, xgb_bias, ridge_bias = [], [], []
    for lo, hi, lbl in bins:
        in_bin = (actual > lo) & (actual <= hi) if lo > 0 else (actual <= hi)
        if in_bin.any():
            labels_b.append(f"{lbl}\n(n={int(in_bin.sum())})")
            xgb_bias.append(float(np.mean(xgb_clip[in_bin] - actual[in_bin])))
            ridge_bias.append(float(np.mean(ridge_clip[in_bin] - actual[in_bin])))

    x_pos = np.arange(len(labels_b))
    width = 0.36
    ax2.bar(x_pos - width / 2, xgb_bias, width, color="#1f77b4", label="Daily Point XGBoost")
    ax2.bar(x_pos + width / 2, ridge_bias, width, color="#dc2626", label="Daily Warning Ridge")
    ax2.axhline(0.0, color="#1e293b", linewidth=1.0)
    ax2.set_xticks(x_pos)
    ax2.set_xticklabels(labels_b, fontsize=9)
    ax2.set_ylabel("Mean Bias (Predicted - Actual, AQI)")
    ax2.set_title("Mean signed error by observed AQI")
    ax2.margins(y=0.15)
    ax2.legend(loc="lower left", fontsize=8.5)
    for i, (xb, rb) in enumerate(zip(xgb_bias, ridge_bias)):
        ax2.text(i - width / 2, xb + (-3.0 if xb < 0 else 1.5), f"{xb:+.1f}", ha="center", va="top" if xb < 0 else "bottom", fontsize=8)
        ax2.text(i + width / 2, rb + (-3.0 if rb < 0 else 1.5), f"{rb:+.1f}", ha="center", va="top" if rb < 0 else "bottom", fontsize=8)

    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=160, bbox_inches="tight")
    plt.close(fig)
