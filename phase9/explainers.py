"""Core TreeSHAP and linear-model attribution engine for Phase 9."""

from dataclasses import dataclass
import numpy as np
import pandas as pd
import shap
from scipy.stats import spearmanr
from sklearn.linear_model import Ridge
import xgboost as xgb
from xgboost import XGBRegressor

from phase4.baselines import ridge_pipeline
from phase4.design import DAILY, HOURLY, START, TARGET
from phase5.models import CATEGORICAL, constrain, encode_categories
from phase7.data import PreparedContext
from .integrity import verify
from .validation import require_aligned, validated_training

from .config import (
    GROUP_LABELS,
    GROUP_ORDER,
    PRIMARY_DELAY_HOURS,
    SEED,
    FrozenModelSpec,
    classify_feature,
    feature_group_map,
    load_station_lookup,
)


@dataclass
class AttributionBundle:
    """Verified additive feature attributions for one evaluated sample set."""

    model_key: str
    product: str
    feature_names: tuple[str, ...]
    shap_values: np.ndarray
    base_values: np.ndarray
    raw_predictions: np.ndarray
    clipped_predictions: np.ndarray
    clipping_deltas: np.ndarray
    actual: np.ndarray
    eval_frame: pd.DataFrame
    numeric_data: np.ndarray
    display_data: np.ndarray
    max_additivity_error: float
    mean_additivity_error: float
    meta: pd.DataFrame
    ridge_encoded: pd.DataFrame | None = None


def _to_dense(matrix) -> np.ndarray:
    return matrix.toarray() if hasattr(matrix, "toarray") else np.asarray(matrix, dtype=float)


def fit_frozen_estimator(
    spec: FrozenModelSpec,
    x_train: pd.DataFrame,
    y_train: np.ndarray,
    *,
    n_jobs: int | None = None,
):
    """Fit one frozen model configuration using frozen training rules."""
    features = list(spec.features)
    params = dict(spec.params)
    if spec.family == "ridge":
        estimator = ridge_pipeline(features)
        estimator[-1].set_params(**params)
        estimator.fit(x_train[features], y_train)
        return estimator

    if n_jobs is not None:
        params["n_jobs"] = int(n_jobs)
    estimator = XGBRegressor(**params)
    weights = (
        np.where(y_train > spec.threshold, float(spec.severe_weight), 1.0)
        if spec.severe_weight != 1.0
        else None
    )
    estimator.fit(x_train[features], y_train, sample_weight=weights)
    return estimator


def _numeric_and_display_arrays(frame: pd.DataFrame, features: tuple[str, ...]) -> tuple[np.ndarray, np.ndarray]:
    """Convert feature DataFrame to float64 numeric matrix (for SHAP color) and string/float display matrix."""
    num_cols = []
    disp_cols = []
    for col in features:
        s = frame[col]
        if col in CATEGORICAL:
            s = s.astype("category")
            num_cols.append(np.full(len(s), np.nan))
            disp_cols.append(s.astype(object).where(s.notna(), "missing").to_numpy())
        else:
            vals = s.to_numpy(dtype=float)
            num_cols.append(vals)
            disp_cols.append(
                np.array(["missing" if np.isnan(v) else round(float(v), 3) for v in vals], dtype=object)
            )
    return np.column_stack(num_cols), np.column_stack(disp_cols)


def explain_xgboost_rows(
    estimator: XGBRegressor,
    x_eval: pd.DataFrame,
    spec: FrozenModelSpec,
    *,
    actual: np.ndarray | None = None,
    meta: pd.DataFrame | None = None,
    additivity_tol: float = 1e-2,
) -> AttributionBundle:
    """Compute exact native TreeSHAP attributions for XGBoost (supports categoricals & missing values)."""
    features = list(spec.features)
    x_sub = x_eval[features]
    dm = xgb.DMatrix(x_sub, enable_categorical=True)
    contribs = estimator.get_booster().predict(dm, pred_contribs=True)
    shap_values = contribs[:, :-1].astype(np.float64)
    base_values = contribs[:, -1].astype(np.float64)

    raw_pred = estimator.predict(x_sub).astype(np.float64)
    clipped_pred = constrain(spec.product, raw_pred).astype(np.float64)
    add_err = np.abs(base_values + shap_values.sum(axis=1) - raw_pred)
    max_err = float(np.max(add_err))
    if not np.isfinite(max_err) or max_err > additivity_tol:
        raise ValueError(
            f"TreeSHAP additivity error {max_err:.6g} exceeded tolerance {additivity_tol} for {spec.model_key}"
        )

    numeric_data, display_data = _numeric_and_display_arrays(x_sub, spec.features)
    return AttributionBundle(
        model_key=spec.model_key,
        product=spec.product,
        feature_names=spec.features,
        shap_values=shap_values,
        base_values=base_values,
        raw_predictions=raw_pred,
        clipped_predictions=clipped_pred,
        clipping_deltas=clipped_pred - raw_pred,
        actual=np.full(len(x_sub), np.nan) if actual is None else np.asarray(actual, dtype=float),
        eval_frame=x_sub.reset_index(drop=True),
        numeric_data=numeric_data,
        display_data=display_data,
        max_additivity_error=max_err,
        mean_additivity_error=float(np.mean(add_err)),
        meta=pd.DataFrame(index=range(len(x_sub))) if meta is None else meta.reset_index(drop=True),
    )


def _ridge_column_schema(preprocessor, x_train_raw: pd.DataFrame, x_eval_raw: pd.DataFrame):
    """Extract ordered transformed column metadata (imputation, scaling, OHE) for Ridge."""
    transformers = {name: (trans, cols) for name, trans, cols in preprocessor.transformers_}
    numeric_pipe, numeric_cols = transformers["numeric"]
    imputer = numeric_pipe.named_steps["simpleimputer"]
    scaler = numeric_pipe.named_steps["standardscaler"]

    rows = []
    encoded_to_original: list[str] = []
    for idx, col in enumerate(numeric_cols):
        med = float(imputer.statistics_[idx]) if np.isfinite(imputer.statistics_[idx]) else np.nan
        mu = float(scaler.mean_[idx]) if scaler.mean_ is not None else 0.0
        sd = float(scaler.scale_[idx]) if scaler.scale_ is not None else 1.0
        rows.append({
            "encoded_feature": col,
            "original_feature": col,
            "kind": "numeric",
            "category_level": "",
            "train_missing_count": int(x_train_raw[col].isna().sum()),
            "eval_missing_count": int(x_eval_raw[col].isna().sum()),
            "train_median": med,
            "train_mean_after_impute": mu,
            "train_std_after_impute": sd,
            "train_category_freq": np.nan,
        })
        encoded_to_original.append(col)

    ohe_trans, cat_cols = transformers["categories"]
    if cat_cols:
        for cat_col, categories in zip(cat_cols, ohe_trans.categories_, strict=True):
            train_series = x_train_raw[cat_col]
            for level in categories:
                freq = float((train_series == level).mean())
                rows.append({
                    "encoded_feature": f"{cat_col}={level}",
                    "original_feature": cat_col,
                    "kind": "one_hot",
                    "category_level": str(level),
                    "train_missing_count": int(x_train_raw[cat_col].isna().sum()),
                    "eval_missing_count": int(x_eval_raw[cat_col].isna().sum()),
                    "train_median": np.nan,
                    "train_mean_after_impute": np.nan,
                    "train_std_after_impute": np.nan,
                    "train_category_freq": freq,
                })
                encoded_to_original.append(cat_col)

    return pd.DataFrame(rows), encoded_to_original


def explain_ridge_rows(
    estimator,
    x_train_raw: pd.DataFrame,
    x_eval_raw: pd.DataFrame,
    spec: FrozenModelSpec,
    *,
    actual: np.ndarray | None = None,
    meta: pd.DataFrame | None = None,
    additivity_tol: float = 1e-8,
) -> AttributionBundle:
    """Explain Ridge pipeline predictions using training-reference linear SHAP, aggregated to raw features."""
    features = list(spec.features)
    x_tr = x_train_raw[features]
    x_ev = x_eval_raw[features]

    preprocessor = estimator.named_steps["columntransformer"]
    ridge: Ridge = estimator.named_steps["ridge"]

    schema_df, encoded_to_original = _ridge_column_schema(preprocessor, x_tr, x_ev)
    z_train = _to_dense(preprocessor.transform(x_tr))
    z_eval = _to_dense(preprocessor.transform(x_ev))
    if z_train.shape[1] != len(encoded_to_original):
        raise ValueError("Ridge ColumnTransformer output width mismatch")

    masker = shap.maskers.Independent(z_train, max_samples=len(z_train))
    explainer = shap.LinearExplainer(ridge, masker)
    phi_encoded = np.asarray(explainer.shap_values(z_eval), dtype=np.float64)
    base_value = float(np.asarray(explainer.expected_value).reshape(-1)[0])

    # Cross-check against exact closed-form centered linear decomposition.
    z_ref = z_train.mean(axis=0)
    expected_phi = ridge.coef_.astype(np.float64) * (z_eval - z_ref)
    if float(np.max(np.abs(phi_encoded - expected_phi))) > 1e-8:
        raise ValueError("LinearExplainer output deviated from closed-form linear SHAP")

    # Aggregate transformed columns (including one-hot groups) back to original predictor names.
    feat_to_idx = {name: i for i, name in enumerate(spec.features)}
    phi_original = np.zeros((len(x_ev), len(spec.features)), dtype=np.float64)
    for enc_idx, orig_name in enumerate(encoded_to_original):
        phi_original[:, feat_to_idx[orig_name]] += phi_encoded[:, enc_idx]

    base_values = np.full(len(x_ev), base_value, dtype=np.float64)
    raw_pred = estimator.predict(x_ev).astype(np.float64)
    clipped_pred = constrain(spec.product, raw_pred).astype(np.float64)

    add_err = np.abs(base_values + phi_original.sum(axis=1) - raw_pred)
    max_err = float(np.max(add_err))
    if not np.isfinite(max_err) or max_err > additivity_tol:
        raise ValueError(f"Ridge linear additivity error {max_err:.6g} exceeded tolerance {additivity_tol}")

    # Annotate encoded coefficients and raw-unit slopes.
    coefs = ridge.coef_.astype(np.float64)
    schema_df["coef_transformed"] = coefs
    schema_df["coef_per_raw_unit"] = np.where(
        schema_df["kind"].eq("numeric") & schema_df["train_std_after_impute"].gt(0),
        coefs / schema_df["train_std_after_impute"],
        coefs,
    )
    schema_df["mean_abs_shap_encoded"] = np.mean(np.abs(phi_encoded), axis=0)
    schema_df["mean_shap_encoded"] = np.mean(phi_encoded, axis=0)
    schema_df["intercept"] = float(ridge.intercept_)
    schema_df["expected_value_train_mean"] = base_value

    numeric_data, display_data = _numeric_and_display_arrays(x_ev, spec.features)

    return AttributionBundle(
        model_key=spec.model_key,
        product=spec.product,
        feature_names=spec.features,
        shap_values=phi_original,
        base_values=base_values,
        raw_predictions=raw_pred,
        clipped_predictions=clipped_pred,
        clipping_deltas=clipped_pred - raw_pred,
        actual=np.full(len(x_ev), np.nan) if actual is None else np.asarray(actual, dtype=float),
        eval_frame=x_ev.reset_index(drop=True),
        numeric_data=numeric_data,
        display_data=display_data,
        max_additivity_error=max_err,
        mean_additivity_error=float(np.mean(add_err)),
        meta=pd.DataFrame(index=range(len(x_ev))) if meta is None else meta.reset_index(drop=True),
        ridge_encoded=schema_df,
    )


def select_quarter_sample_positions(
    ctx: PreparedContext,
    sample_limit: int,
    *,
    seed: int = SEED,
) -> dict[int, np.ndarray]:
    """Deterministically select bounded labeled validation indices per 2024 quarter."""
    if sample_limit < 4:
        raise ValueError("sample_limit must be at least 4 to represent all four quarters")

    labeled_by_q: list[tuple[int, np.ndarray]] = []
    total_labeled = 0
    for fold in ctx.folds:
        valid_labeled = fold.valid_idx[np.isfinite(ctx.actual[fold.valid_idx])]
        keys = ctx.rows.loc[ctx.frame_index[valid_labeled], ["issue", "station", "start"]]
        if keys.duplicated().any() or keys.isna().any().any():
            raise ValueError("Invalid sampling identities")
        ordered = keys.assign(position=valid_labeled).sort_values(["issue", "station", "start"])
        labeled_by_q.append((fold.quarter, ordered.position.to_numpy()))
        total_labeled += len(valid_labeled)

    if total_labeled <= sample_limit:
        return {q: idx for q, idx in labeled_by_q}

    base_quota, rem = divmod(sample_limit, len(labeled_by_q))
    selected: dict[int, np.ndarray] = {}
    for pos, (q, idx) in enumerate(labeled_by_q):
        quota = min(len(idx), base_quota + (1 if pos < rem else 0))
        rng = np.random.default_rng(seed + q)
        chosen = rng.choice(len(idx), size=quota, replace=False)
        selected[q] = idx[np.sort(chosen)]
    return selected


def _build_meta_rows(ctx: PreparedContext, frame_positions: np.ndarray, quarter: int) -> pd.DataFrame:
    """Attach clean timestamp, season, and station metadata for evaluated frame positions."""
    frame_idx = ctx.frame_index[frame_positions]
    rows_sub = ctx.rows.loc[frame_idx]
    stations = load_station_lookup()
    station_ids = rows_sub["station"].astype(str)
    start = rows_sub["start"].dt.tz_convert("Asia/Kolkata")
    target = start + pd.Timedelta(days=1) if ctx.product == DAILY else start
    return pd.DataFrame({
        "target_date_ist": target.dt.strftime("%Y-%m-%d").to_numpy(),
        "frame_pos": frame_positions,
        "quarter": int(quarter),
        "issue_utc": rows_sub["issue"].astype(str).to_numpy(),
        "target_start_ist": rows_sub["start"].astype(str).to_numpy(),
        "season": rows_sub["season"].astype(str).to_numpy(),
        "station_id": station_ids.to_numpy(),
        "station_label": [stations.get(sid, sid) for sid in station_ids],
        "horizon": rows_sub["horizon"].to_numpy(),
        "actual": rows_sub["actual"].to_numpy(dtype=float),
    })


def _concat_bundles(bundles: list[AttributionBundle]) -> AttributionBundle:
    """Combine quarterly out-of-sample attribution bundles into one annual explanation bundle."""
    first = bundles[0]
    return AttributionBundle(
        model_key=first.model_key,
        product=first.product,
        feature_names=first.feature_names,
        shap_values=np.vstack([b.shap_values for b in bundles]),
        base_values=np.concatenate([b.base_values for b in bundles]),
        raw_predictions=np.concatenate([b.raw_predictions for b in bundles]),
        clipped_predictions=np.concatenate([b.clipped_predictions for b in bundles]),
        clipping_deltas=np.concatenate([b.clipping_deltas for b in bundles]),
        actual=np.concatenate([b.actual for b in bundles]),
        eval_frame=pd.concat([b.eval_frame for b in bundles], ignore_index=True),
        numeric_data=np.vstack([b.numeric_data for b in bundles]),
        display_data=np.vstack([b.display_data for b in bundles]),
        max_additivity_error=max(b.max_additivity_error for b in bundles),
        mean_additivity_error=float(np.average(
            [b.mean_additivity_error for b in bundles],
            weights=[len(b.actual) for b in bundles],
        )),
        meta=pd.concat([b.meta for b in bundles], ignore_index=True),
        ridge_encoded=bundles[-1].ridge_encoded,  # Q4 has longest training history for tabular summary
    )


def explain_model_development_folds(
    spec: FrozenModelSpec,
    ctx: PreparedContext,
    sample_limit: int,
    *,
    seed: int = SEED,
    n_jobs: int | None = None,
) -> tuple[AttributionBundle, dict[int, object], pd.DataFrame]:
    """Fit all 4 chronological 2024 folds, predict full 2024 validation rows, and explain bounded samples."""
    if spec.product != ctx.product:
        raise ValueError(f"Spec product {spec.product} != context product {ctx.product}")

    sample_by_q = select_quarter_sample_positions(ctx, sample_limit, seed=seed)
    features = list(spec.features)

    fitted_by_q: dict[int, object] = {}
    sample_bundles: list[AttributionBundle] = []
    full_pred_rows: list[pd.DataFrame] = []

    for fold in ctx.folds:
        q = fold.quarter
        if spec.family == "ridge":
            x_tr_fit = ctx.raw_inputs[features].iloc[fold.train_idx]
            x_va_full = ctx.raw_inputs[features].iloc[fold.valid_idx]
        else:
            x_tr_fit = fold.x_train[features]
            x_va_full = fold.x_valid[features]

        estimator = fit_frozen_estimator(spec, x_tr_fit, fold.y_train, n_jobs=n_jobs)
        fitted_by_q[q] = estimator

        raw_full = estimator.predict(x_va_full).astype(np.float64)
        clipped_full = constrain(spec.product, raw_full).astype(np.float64)
        meta_full = _build_meta_rows(ctx, fold.valid_idx, q)
        meta_full["raw_prediction"] = raw_full
        meta_full["clipped_prediction"] = clipped_full
        meta_full["clipping_delta"] = clipped_full - raw_full
        meta_full["predicted_severe"] = clipped_full > spec.threshold
        meta_full["actual_severe"] = meta_full["actual"] > spec.threshold
        full_pred_rows.append(meta_full)

        sample_pos = sample_by_q[q]
        if len(sample_pos) == 0:
            continue
        meta_sample = _build_meta_rows(ctx, sample_pos, q)
        meta_sample["population_weight"] = np.isfinite(ctx.actual[fold.valid_idx]).sum() / len(sample_pos)
        actual_sample = ctx.actual[sample_pos]
        if spec.family == "ridge":
            x_ev_sample = ctx.raw_inputs[features].iloc[sample_pos]
            bundle = explain_ridge_rows(
                estimator, x_tr_fit, x_ev_sample, spec, actual=actual_sample, meta=meta_sample
            )
        else:
            # Map sample frame positions into fold.x_valid (which aligns 1-to-1 with fold.valid_idx).
            valid_lookup = pd.Series(np.arange(len(fold.valid_idx)), index=fold.valid_idx)
            rel_idx = valid_lookup.loc[sample_pos].to_numpy()
            x_ev_sample = fold.x_valid[features].iloc[rel_idx]
            bundle = explain_xgboost_rows(
                estimator, x_ev_sample, spec, actual=actual_sample, meta=meta_sample
            )
        sample_bundles.append(bundle)

    combined_bundle = _concat_bundles(sample_bundles)
    full_predictions = pd.concat(full_pred_rows, ignore_index=True)
    return combined_bundle, fitted_by_q, full_predictions


def compute_global_importance(bundle: AttributionBundle) -> pd.DataFrame:
    """Aggregate global feature importance from out-of-sample attributions."""
    group_map = feature_group_map(bundle.feature_names)
    shap_vals = bundle.shap_values
    weights = bundle.meta.get("population_weight")
    mean_abs = np.average(np.abs(shap_vals), axis=0, weights=weights)
    total_abs = float(np.sum(mean_abs))

    rows = []
    for idx, feat in enumerate(bundle.feature_names):
        phi = shap_vals[:, idx]
        x_num = bundle.numeric_data[:, idx]
        valid = np.isfinite(x_num) & np.isfinite(phi)
        if valid.sum() >= 3 and np.std(x_num[valid]) > 0 and np.std(phi[valid]) > 0:
            corr = float(spearmanr(x_num[valid], phi[valid]).statistic)
        else:
            corr = np.nan
        group = group_map[feat]
        rows.append({
            "model_key": bundle.model_key,
            "product": bundle.product,
            "feature": feat,
            "feature_group": group,
            "feature_group_label": GROUP_LABELS[group],
            "mean_abs_shap": float(mean_abs[idx]),
            "pct_total_importance": (100.0 * float(mean_abs[idx]) / total_abs) if total_abs > 0 else 0.0,
            "mean_shap": float(np.average(phi, weights=weights)),
            "std_shap": float(np.std(phi)),
            "median_abs_shap": float(np.median(np.abs(phi))),
            "p95_abs_shap": float(np.percentile(np.abs(phi), 95)),
            "spearman_value_vs_shap": corr,
            "n_explained": len(phi),
            "n_missing_in_sample": int(bundle.eval_frame[feat].isna().sum()),
        })

    df = pd.DataFrame(rows).sort_values("mean_abs_shap", ascending=False).reset_index(drop=True)
    df["rank"] = np.arange(1, len(df) + 1)
    return df


def compute_group_importance(bundle: AttributionBundle) -> pd.DataFrame:
    """Compare pollution-history, meteorological, calendar, and station-related feature groups."""
    group_map = feature_group_map(bundle.feature_names)
    feature_idx_by_group: dict[str, list[int]] = {g: [] for g in GROUP_ORDER}
    for idx, feat in enumerate(bundle.feature_names):
        feature_idx_by_group[group_map[feat]].append(idx)

    weights = bundle.meta.get("population_weight")
    feature_mean_abs = np.average(np.abs(bundle.shap_values), axis=0, weights=weights)
    total_feature_mean_abs = float(np.sum(feature_mean_abs))

    rows = []
    for group in GROUP_ORDER:
        indices = feature_idx_by_group[group]
        if indices:
            sum_mean_abs = float(np.sum(feature_mean_abs[indices]))
            group_net_shap = np.sum(bundle.shap_values[:, indices], axis=1)
            mean_abs_net = float(np.average(np.abs(group_net_shap), weights=weights))
            mean_signed_net = float(np.average(group_net_shap, weights=weights))
        else:
            sum_mean_abs = 0.0
            mean_abs_net = 0.0
            mean_signed_net = 0.0
        rows.append({
            "model_key": bundle.model_key,
            "product": bundle.product,
            "feature_group": group,
            "feature_group_label": GROUP_LABELS[group],
            "n_features": len(indices),
            "sum_mean_abs_shap": sum_mean_abs,
            "pct_total_importance": (100.0 * sum_mean_abs / total_feature_mean_abs) if total_feature_mean_abs > 0 else 0.0,
            "mean_abs_net_group_shap": mean_abs_net,
            "mean_signed_net_group_shap": mean_signed_net,
            "n_explained": len(bundle.actual),
        })
    return pd.DataFrame(rows)


def compute_additivity_and_clipping_audit(
    bundle: AttributionBundle,
    full_predictions: pd.DataFrame,
    spec: FrozenModelSpec,
) -> dict:
    """Summarize SHAP additivity against raw outputs and prediction-clipping differences."""
    low, high = spec.prediction_bounds
    raw_full = full_predictions["raw_prediction"].to_numpy(dtype=float)
    clip_full = full_predictions["clipped_prediction"].to_numpy(dtype=float)
    delta_full = full_predictions["clipping_delta"].to_numpy(dtype=float)

    n_low_full = int((raw_full < low).sum()) if low is not None else 0
    n_high_full = int((raw_full > high).sum()) if high is not None else 0
    n_clipped_full = int(np.sum(np.abs(delta_full) > 1e-12))

    raw_s = bundle.raw_predictions
    delta_s = bundle.clipping_deltas
    n_clipped_sample = int(np.sum(np.abs(delta_s) > 1e-12))

    return {
        "model_key": spec.model_key,
        "product": spec.product,
        "family": spec.family,
        "bounds_low": low if low is not None else np.nan,
        "bounds_high": high if high is not None else np.nan,
        "sample_rows_explained": len(bundle.actual),
        "max_abs_additivity_error": bundle.max_additivity_error,
        "mean_abs_additivity_error": bundle.mean_additivity_error,
        "sample_rows_clipped": n_clipped_sample,
        "sample_max_abs_clipping_delta": float(np.max(np.abs(delta_s))) if len(delta_s) else 0.0,
        "full_2024_scheduled_rows": len(full_predictions),
        "full_2024_clipped_low_count": n_low_full,
        "full_2024_clipped_high_count": n_high_full,
        "full_2024_clipped_total": n_clipped_full,
        "full_2024_clipped_pct": 100.0 * n_clipped_full / len(full_predictions) if len(full_predictions) else 0.0,
        "full_2024_raw_min": float(np.min(raw_full)),
        "full_2024_raw_max": float(np.max(raw_full)),
        "full_2024_clipped_min": float(np.min(clip_full)),
        "full_2024_clipped_max": float(np.max(clip_full)),
        "full_2024_max_abs_clipping_delta": float(np.max(np.abs(delta_full))),
        "full_2024_mean_clipping_delta": float(np.mean(delta_full)),
    }


def make_shap_explanation(bundle: AttributionBundle, row_index: int | None = None) -> shap.Explanation:
    """Construct a shap.Explanation object for plotting beeswarm/bar/dependence/waterfall."""
    if row_index is None:
        return shap.Explanation(
            values=bundle.shap_values,
            base_values=bundle.base_values,
            data=bundle.numeric_data,
            display_data=bundle.display_data,
            feature_names=list(bundle.feature_names),
        )
    return shap.Explanation(
        values=bundle.shap_values[row_index],
        base_values=float(bundle.base_values[row_index]),
        data=bundle.numeric_data[row_index],
        display_data=bundle.display_data[row_index],
        feature_names=list(bundle.feature_names),
    )


def select_representative_cases(
    product: str,
    point_preds: pd.DataFrame,
    warning_preds: pd.DataFrame,
    threshold: float,
) -> list[dict]:
    """Deterministically pick representative normal, elevated, severe, and comparative 2024 cases."""
    require_aligned(point_preds, warning_preds)
    merged = point_preds.copy()
    merged = merged.rename(columns={
        "raw_prediction": "point_raw",
        "clipped_prediction": "point_clipped",
        "predicted_severe": "point_alert",
    })
    merged["warning_raw"] = warning_preds["raw_prediction"].to_numpy()
    merged["warning_clipped"] = warning_preds["clipped_prediction"].to_numpy()
    merged["warning_alert"] = warning_preds["predicted_severe"].to_numpy()

    labeled = merged.loc[np.isfinite(merged["actual"])].copy()
    labeled["_neg_gap"] = -(labeled["warning_clipped"] - labeled["point_clipped"])
    cases: list[dict] = []

    def _pick(mask: pd.Series, target_val: float, case_label: str, description: str, extra_sort_col: str | None = None):
        sub = labeled.loc[mask].copy()
        if sub.empty:
            return
        # Exclude rows already chosen so cases stay distinct.
        used = {c["frame_pos"] for c in cases}
        if not sub.loc[~sub["frame_pos"].isin(used)].empty:
            sub = sub.loc[~sub["frame_pos"].isin(used)].copy()
        sub["_dist"] = np.abs(sub["actual"] - target_val) + 0.25 * np.abs(sub["point_clipped"] - sub["actual"])
        sort_cols = ["_dist"] if extra_sort_col is None else [extra_sort_col, "_dist"]
        row = sub.sort_values(sort_cols + ["frame_pos"]).iloc[0]
        cases.append({
            "case_label": case_label,
            "description": description,
            "frame_pos": int(row["frame_pos"]),
            "quarter": int(row["quarter"]),
            "target_date_ist": row["target_date_ist"],
            "target_start_ist": str(row["target_start_ist"]),
            "station_id": str(row["station_id"]),
            "station_label": str(row["station_label"]),
            "season": str(row["season"]),
            "actual": float(row["actual"]),
        })

    if product == DAILY:
        _pick(labeled["actual"] <= 150, 95.0, "normal", "Normal day (Satisfactory/Moderate AQI)")
        _pick(labeled["actual"].between(250, 380), 320.0, "elevated", "Elevated day (Very Poor AQI below 400 threshold)")
        _pick(
            (labeled["actual"] > threshold) & (labeled["warning_alert"]),
            440.0,
            "severe",
            "Severe day (>400 AQI, post-monsoon/winter episode)",
        )
        # Comparative warning diagnostics on daily AQI
        xgb_miss = (labeled["actual"] > threshold) & (~labeled["point_alert"]) & (labeled["warning_alert"])
        if xgb_miss.any():
            _pick(xgb_miss, 430.0, "xgb_miss_ridge_hit", "Severe day missed by XGBoost but caught by Ridge", extra_sort_col="_neg_gap")
        ridge_fp = (labeled["actual"] <= threshold) & (labeled["warning_alert"]) & (~labeled["point_alert"])
        if ridge_fp.any():
            _pick(ridge_fp, 380.0, "ridge_false_positive", "Near-threshold false alarm by Ridge warning model")
    else:
        _pick(labeled["actual"] <= 60, 35.0, "normal", "Normal hour (Good/Satisfactory PM2.5)")
        _pick(labeled["actual"].between(140, 220), 180.0, "elevated", "Elevated hour (Very Poor PM2.5 below 250)")
        _pick(
            (labeled["actual"] > threshold) & (labeled["point_alert"]) & (labeled["warning_alert"]),
            320.0,
            "severe",
            "Severe hour (>250 ug/m3 caught by both point & warning)",
        )
        warn_only = (labeled["actual"] > threshold) & (~labeled["point_alert"]) & (labeled["warning_alert"])
        if warn_only.any():
            _pick(warn_only, 280.0, "warning_hit_point_miss", "Severe hour caught by weighted no-mixing model, missed by point")

    return cases


def explain_selected_cases(
    spec: FrozenModelSpec,
    ctx: PreparedContext,
    fitted_by_q: dict[int, object],
    cases: list[dict],
) -> tuple[AttributionBundle, pd.DataFrame]:
    """Compute exact attributions for selected individual case rows using their out-of-fold quarterly model."""
    features = list(spec.features)
    bundles: list[AttributionBundle] = []
    summary_rows: list[dict] = []

    for case in cases:
        pos = int(case["frame_pos"])
        q = int(case["quarter"])
        fold = ctx.folds[q - 1]
        estimator = fitted_by_q[q]
        meta_row = _build_meta_rows(ctx, np.array([pos]), q)
        meta_row["case_label"] = case["case_label"]
        meta_row["description"] = case["description"]
        actual_arr = np.array([ctx.actual[pos]], dtype=float)

        if spec.family == "ridge":
            x_tr = ctx.raw_inputs[features].iloc[fold.train_idx]
            x_ev = ctx.raw_inputs[features].iloc[[pos]]
            b = explain_ridge_rows(estimator, x_tr, x_ev, spec, actual=actual_arr, meta=meta_row)
        else:
            valid_lookup = pd.Series(np.arange(len(fold.valid_idx)), index=fold.valid_idx)
            rel_idx = int(valid_lookup.loc[pos])
            x_ev = fold.x_valid[features].iloc[[rel_idx]]
            b = explain_xgboost_rows(estimator, x_ev, spec, actual=actual_arr, meta=meta_row)
        bundles.append(b)
        raw_p = float(b.raw_predictions[0])
        clip_p = float(b.clipped_predictions[0])
        act = float(b.actual[0])
        summary_rows.append({
            "model_key": spec.model_key,
            "product": spec.product,
            "case_label": case["case_label"],
            "description": case["description"],
            "quarter": q,
            "target_date_ist": case["target_date_ist"],
            "target_start_ist": case["target_start_ist"],
            "station_id": case["station_id"],
            "station_label": case["station_label"],
            "season": case["season"],
            "actual": act,
            "base_value": float(b.base_values[0]),
            "raw_prediction": raw_p,
            "clipped_prediction": clip_p,
            "clipping_delta": clip_p - raw_p,
            "error_clipped_minus_actual": clip_p - act,
            "predicted_alert": clip_p > spec.threshold,
            "actual_severe": act > spec.threshold,
            "max_additivity_error": b.max_additivity_error,
        })

    return _concat_bundles(bundles), pd.DataFrame(summary_rows)


def compare_fold_vs_year_boundary(
    spec: FrozenModelSpec,
    dev_bundle: AttributionBundle,
    *,
    delay: int = PRIMARY_DELAY_HOURS,
    ref_sample_size: int = 1000,
    seed: int = SEED,
    n_jobs: int | None = None,
) -> dict:
    """Fit frozen year-boundary model (2023-2024 only) and compare importances against 2024 dev explanations."""
    train_df = validated_training(spec.product, delay, verify())
    features = list(spec.features)
    y_train = train_df[TARGET[spec.product]].to_numpy(dtype=float)

    if len(train_df) > ref_sample_size:
        rng = np.random.default_rng(seed + 99)
        sample_idx = np.sort(rng.choice(len(train_df), size=ref_sample_size, replace=False))
    else:
        sample_idx = np.arange(len(train_df))

    if spec.family == "ridge":
        x_tr = train_df[features]
        est = fit_frozen_estimator(spec, x_tr, y_train, n_jobs=n_jobs)
        boundary_bundle = explain_ridge_rows(
            est, x_tr, x_tr.iloc[sample_idx], spec, actual=y_train[sample_idx]
        )
    else:
        x_tr, x_ref = encode_categories(train_df[features], train_df[features].iloc[sample_idx])
        est = fit_frozen_estimator(spec, x_tr, y_train, n_jobs=n_jobs)
        boundary_bundle = explain_xgboost_rows(est, x_ref, spec, actual=y_train[sample_idx])

    dev_imp = compute_global_importance(dev_bundle).set_index("feature")["mean_abs_shap"]
    b_imp = compute_global_importance(boundary_bundle).set_index("feature")["mean_abs_shap"]
    aligned = pd.concat([dev_imp.rename("dev"), b_imp.rename("boundary")], axis=1)
    spearman_r = float(spearmanr(aligned["dev"], aligned["boundary"]).statistic)
    top5_dev = set(aligned.sort_values("dev", ascending=False).head(5).index)
    top5_b = set(aligned.sort_values("boundary", ascending=False).head(5).index)

    result = {
        "model_key": spec.model_key,
        "product": spec.product,
        "boundary_train_rows": len(train_df),
        "boundary_ref_explained_rows": len(sample_idx),
        "spearman_importance_corr_vs_dev": spearman_r,
        "top5_feature_overlap": len(top5_dev & top5_b),
        "top5_dev": sorted(top5_dev),
        "top5_boundary": sorted(top5_b),
    }
    if spec.family == "ridge" and dev_bundle.ridge_encoded is not None and boundary_bundle.ridge_encoded is not None:
        c_q4 = dev_bundle.ridge_encoded.set_index("encoded_feature")["coef_transformed"]
        c_b = boundary_bundle.ridge_encoded.set_index("encoded_feature")["coef_transformed"]
        common = c_q4.index.intersection(c_b.index)
        result["ridge_coef_pearson_q4_vs_boundary"] = float(np.corrcoef(c_q4.loc[common], c_b.loc[common])[0, 1])
    return result
