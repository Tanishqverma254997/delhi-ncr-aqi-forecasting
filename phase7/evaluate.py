"""Chronological fold evaluation, warning scoring, retention gating, and shortlist evaluation."""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import time

import numpy as np
import optuna
import pandas as pd
from sklearn.metrics import auc, average_precision_score, precision_recall_curve
from threadpoolctl import threadpool_limits

from phase4.baselines import ridge_pipeline
from phase4.design import DAILY, HOURLY
from phase4.evaluate import metrics, severe_threshold
from phase5.models import constrain
from phase5b.models import SEVERE_WEIGHT
from phase5b.scoring import alert_scores, episode_scores, ratio
from xgboost import XGBRegressor

from .config import (
    CHALLENGER_FEATURE_SET,
    EVALUATION_DELAYS,
    FIXED_XGBOOST_PARAMS,
    MAX_TRIALS_PER_PRODUCT,
    N_THREADS,
    OPTIMIZATION_DELAY_HOURS,
    PHASE3B_REFERENCE_PARAMS,
    PUBLISHED_PHASE3B_OVERALL,
    RESULTS_DIR,
    RETENTION_RULE,
    SCORING_POPULATION_ID,
    SEED,
    STUDIES_DIR,
    WARNING_CRITERIA,
    reference_trial_params,
    split_trial_params,
    study_config_payload,
    study_db_path,
    study_name_for,
)
from .data import PreparedContext, feature_columns_for, prepare_context, verify_matched_population
from .study import open_storage, study_lock, verify_study

OBJECTIVE_ATOL = 1e-6


@dataclass(frozen=True)
class EvaluationResult:
    """Outputs of evaluating one candidate configuration across all 4 chronological folds."""

    candidate_id: str
    model_family: str
    feature_set: str
    delay_hours: int
    predictions: np.ndarray
    overall: dict
    summary_rows: list[dict]
    fold_rows: list[dict]
    runtime_seconds: float


def _warning_gate_status(row: dict) -> bool:
    fpr = row.get("false_positive_rate")
    precision = row.get("precision")
    if fpr is None or precision is None or not np.isfinite([fpr, precision]).all():
        return False
    return bool(
        fpr <= WARNING_CRITERIA["max_false_positive_rate"]
        and precision >= WARNING_CRITERIA["min_precision"]
    )


def summarize_predictions(
    ctx: PreparedContext,
    predicted_rows: np.ndarray,
    *,
    candidate_id: str,
    model_family: str,
    feature_set: str,
    include_seasons: bool = True,
    include_pr_auc: bool = True,
) -> tuple[dict, list[dict]]:
    """Compute matched point and severe-warning metrics on the Phase 3B labeled population."""
    if len(predicted_rows) != len(ctx.rows) or not np.isfinite(predicted_rows).all():
        raise ValueError("Missing, nonfinite, or misaligned scheduled prediction")

    threshold = severe_threshold(ctx.product)
    groups: list[tuple[str, str, np.ndarray]] = [
        ("overall", "all", np.ones(len(ctx.rows), dtype=bool)),
    ]
    for q in range(1, 5):
        groups.append(("quarter", str(q), (ctx.dates.quarter == q)))
    if include_seasons:
        season_values = ctx.rows["season"].to_numpy()
        for season_name in sorted(pd.unique(season_values)):
            groups.append(("season", str(season_name), season_values == season_name))

    summary_rows: list[dict] = []
    overall_row: dict | None = None
    actual_all = ctx.rows["actual"].to_numpy(dtype=float)

    for breakdown, group, group_mask in groups:
        scored_mask = group_mask & ctx.labeled_mask
        actual = actual_all[scored_mask]
        estimated = predicted_rows[scored_mask]
        labels = ctx.severe[scored_mask]
        ids = ctx.episode_ids.to_numpy()[scored_mask]
        starts = ctx.onsets[scored_mask]
        observed = int(ctx.episode_ids.iloc[group_mask].nunique())

        point = metrics(actual, estimated)
        alerted = estimated > threshold
        alerts = alert_scores(labels, alerted)
        episodes = episode_scores(labels, alerted, ids, starts, observed)

        pr_auc = np.nan
        avg_precision = np.nan
        if include_pr_auc and labels.any() and not labels.all():
            prec_curve, rec_curve, _ = precision_recall_curve(labels, estimated)
            pr_auc = float(auc(rec_curve, prec_curve))
            avg_precision = float(average_precision_score(labels, estimated))

        severe_bias = float(np.mean(estimated[labels] - actual[labels])) if labels.any() else np.nan
        scheduled_n = int(group_mask.sum())
        scored_n = int(scored_mask.sum())
        row = {
            "product": ctx.product,
            "delay_hours": ctx.delay_hours,
            "scoring_population": SCORING_POPULATION_ID,
            "candidate_id": candidate_id,
            "model_family": model_family,
            "feature_set": feature_set,
            "breakdown": breakdown,
            "group": group,
            "scheduled": scheduled_n,
            "predicted": scheduled_n,
            "scored": scored_n,
            "severe_count": int(labels.sum()),
            "prediction_coverage": ratio(scheduled_n, scheduled_n),
            "label_coverage": ratio(scored_n, scheduled_n),
            "threshold": float(threshold),
            **point,
            "severe_bias": severe_bias,
            "pr_auc": pr_auc,
            "average_precision": avg_precision,
            **alerts,
            **episodes,
            "passes_warning_gate": _warning_gate_status(alerts),
        }
        summary_rows.append(row)
        if breakdown == "overall":
            overall_row = row

    if overall_row is None:
        raise RuntimeError("Overall summary row missing")
    return overall_row, summary_rows


def _collect_predictions(ctx: PreparedContext, fold_outputs: list[tuple[np.ndarray, np.ndarray]]) -> np.ndarray:
    series = pd.Series(np.nan, index=ctx.frame_index, dtype=float)
    for valid_idx, valid_pred in fold_outputs:
        series.iloc[valid_idx] = valid_pred
    row_preds = series.loc[ctx.rows.index].to_numpy(dtype=float)
    if len(row_preds) != len(ctx.rows) or not np.isfinite(row_preds).all():
        raise ValueError("Missing or nonfinite scheduled predictions after fold assembly")
    return row_preds


def _predict(estimator, features: pd.DataFrame, product: str) -> np.ndarray:
    prediction = estimator.predict(features).astype(float)
    if not np.isfinite(prediction).all():
        raise ValueError("Non-finite model prediction")
    return constrain(product, prediction)


def evaluate_xgb_candidate(
    ctx: PreparedContext,
    feature_set: str,
    xgb_params: dict,
    *,
    candidate_id: str,
    sample_weight_severe: float = 1.0,
    include_seasons: bool = True,
    include_pr_auc: bool = True,
) -> EvaluationResult:
    """Fit and score one XGBoost configuration across all expanding 2024 folds."""
    start_time = time.perf_counter()
    features = feature_columns_for(ctx.product, feature_set, ctx.base_features)
    threshold = severe_threshold(ctx.product)
    model_family = "weighted_xgboost" if sample_weight_severe != 1.0 else "xgboost"
    full_params = {**FIXED_XGBOOST_PARAMS, **xgb_params}

    fold_outputs: list[tuple[np.ndarray, np.ndarray]] = []
    fold_rows: list[dict] = []

    for fold in ctx.folds:
        fold_t0 = time.perf_counter()
        x_tr = fold.x_train[features]
        x_va = fold.x_valid[features]
        weights = (
            np.where(fold.y_train > threshold, float(sample_weight_severe), 1.0)
            if sample_weight_severe != 1.0
            else None
        )
        estimator = XGBRegressor(**full_params)
        estimator.fit(x_tr, fold.y_train, sample_weight=weights)

        train_pred = _predict(estimator, x_tr, ctx.product)
        valid_pred = _predict(estimator, x_va, ctx.product)
        fold_elapsed = time.perf_counter() - fold_t0
        fold_outputs.append((fold.valid_idx, valid_pred))

        train_metrics = metrics(fold.y_train, train_pred)
        fold_rows.append(
            {
                "product": ctx.product,
                "delay_hours": ctx.delay_hours,
                "candidate_id": candidate_id,
                "model_family": model_family,
                "feature_set": feature_set,
                "quarter": fold.quarter,
                "train_scored": len(fold.y_train),
                "train_mae": train_metrics["mae"],
                "train_rmse": train_metrics["rmse"],
                "train_r2": train_metrics["r2"],
                "train_bias": train_metrics["bias"],
                "fold_runtime_seconds": fold_elapsed,
            }
        )

    row_preds = _collect_predictions(ctx, fold_outputs)
    overall, summary_rows = summarize_predictions(
        ctx,
        row_preds,
        candidate_id=candidate_id,
        model_family=model_family,
        feature_set=feature_set,
        include_seasons=include_seasons,
        include_pr_auc=include_pr_auc,
    )

    _add_fold_validation(fold_rows, summary_rows)

    total_elapsed = time.perf_counter() - start_time
    return EvaluationResult(
        candidate_id=candidate_id,
        model_family=model_family,
        feature_set=feature_set,
        delay_hours=ctx.delay_hours,
        predictions=row_preds,
        overall=overall,
        summary_rows=summary_rows,
        fold_rows=fold_rows,
        runtime_seconds=total_elapsed,
    )


def evaluate_ridge_candidate(
    ctx: PreparedContext,
    feature_set: str,
    *,
    candidate_id: str = "weather_ridge",
    include_seasons: bool = True,
    include_pr_auc: bool = True,
) -> EvaluationResult:
    """Fit and score bounded Ridge across all expanding 2024 folds."""
    start_time = time.perf_counter()
    features = feature_columns_for(ctx.product, feature_set, ctx.base_features)

    fold_outputs: list[tuple[np.ndarray, np.ndarray]] = []
    fold_rows: list[dict] = []

    for fold in ctx.folds:
        fold_t0 = time.perf_counter()
        x_tr = ctx.raw_inputs[features].iloc[fold.train_idx]
        x_va = ctx.raw_inputs[features].iloc[fold.valid_idx]
        estimator = ridge_pipeline(features).fit(x_tr, fold.y_train)
        train_pred = _predict(estimator, x_tr, ctx.product)
        valid_pred = _predict(estimator, x_va, ctx.product)
        fold_elapsed = time.perf_counter() - fold_t0
        fold_outputs.append((fold.valid_idx, valid_pred))

        train_metrics = metrics(fold.y_train, train_pred)
        fold_rows.append(
            {
                "product": ctx.product,
                "delay_hours": ctx.delay_hours,
                "candidate_id": candidate_id,
                "model_family": "ridge",
                "feature_set": feature_set,
                "quarter": fold.quarter,
                "train_scored": len(fold.y_train),
                "train_mae": train_metrics["mae"],
                "train_rmse": train_metrics["rmse"],
                "train_r2": train_metrics["r2"],
                "train_bias": train_metrics["bias"],
                "fold_runtime_seconds": fold_elapsed,
            }
        )

    row_preds = _collect_predictions(ctx, fold_outputs)
    overall, summary_rows = summarize_predictions(
        ctx,
        row_preds,
        candidate_id=candidate_id,
        model_family="ridge",
        feature_set=feature_set,
        include_seasons=include_seasons,
        include_pr_auc=include_pr_auc,
    )
    _add_fold_validation(fold_rows, summary_rows)
    total_elapsed = time.perf_counter() - start_time
    return EvaluationResult(
        candidate_id=candidate_id,
        model_family="ridge",
        feature_set=feature_set,
        delay_hours=ctx.delay_hours,
        predictions=row_preds,
        overall=overall,
        summary_rows=summary_rows,
        fold_rows=fold_rows,
        runtime_seconds=total_elapsed,
    )


def _add_fold_validation(fold_rows: list[dict], summaries: list[dict]) -> None:
    quarters = {int(row["group"]): row for row in summaries if row["breakdown"] == "quarter"}
    for fold in fold_rows:
        row = quarters[fold["quarter"]]
        fold.update({f"validation_{key}": row[key] for key in ("scheduled", "scored", "mae", "rmse", "r2", "bias")})
        fold.update({key: row[key] for key in (
            "tp", "fp", "fn", "tn", "precision", "recall", "f1", "false_positive_rate",
            "episodes_detected", "onset_recall",
        )})
        fold.update(mae_gap=row["mae"] - fold["train_mae"], rmse_gap=row["rmse"] - fold["train_rmse"])


FIXED_REFERENCE_IDS = {
    "fixed_weather_ridge",
    "fixed_weather_xgboost",
    "fixed_weather_weighted_xgboost",
    "fixed_without_wind_xgboost",
    "fixed_without_mixing_xgboost",
    "weather_ridge",
    "weather_xgboost",
    "weather_weighted_xgboost",
    "without_wind_xgboost",
    "without_mixing_xgboost",
}


def verify_against_published_phase3b(results: list[EvaluationResult], *, atol: float = 1e-6) -> None:
    """Assert that 3h fixed Phase 3B references match published Phase 3B CSV metrics."""
    for res in results:
        if res.delay_hours != 3 or res.candidate_id not in FIXED_REFERENCE_IDS:
            continue
        key = (res.overall["product"], res.feature_set, res.model_family)
        if key not in PUBLISHED_PHASE3B_OVERALL:
            continue
        expected = PUBLISHED_PHASE3B_OVERALL[key]
        np.testing.assert_allclose(res.overall["mae"], expected["mae"], atol=atol, rtol=0)
        np.testing.assert_allclose(res.overall["recall"], expected["recall"], atol=atol, rtol=0)
        assert res.overall["fp"] == expected["fp"], (
            f"FP mismatch for {key}: got {res.overall['fp']}, expected {expected['fp']}"
        )


def evaluate_retention_gate(
    product: str,
    fixed_result: EvaluationResult,
    candidate_result: EvaluationResult,
    *,
    candidate_trial_number: int | None = None,
    candidate_params: dict | None = None,
) -> dict:
    """Decide whether a tuned Optuna candidate passes the pre-declared retention gate."""
    fixed_mae = float(fixed_result.overall["mae"])
    cand_mae = float(candidate_result.overall["mae"])
    fixed_rmse = float(fixed_result.overall["rmse"])
    cand_rmse = float(candidate_result.overall["rmse"])
    if not np.isfinite([fixed_mae, cand_mae, fixed_rmse, cand_rmse]).all():
        raise ValueError("Retention requires finite development MAE and RMSE")

    rel_mae_imp = (fixed_mae - cand_mae) / fixed_mae if fixed_mae > 0 else 0.0
    rel_rmse_deg = (cand_rmse - fixed_rmse) / fixed_rmse if fixed_rmse > 0 else 0.0

    fixed_q = {r["group"]: float(r["mae"]) for r in fixed_result.summary_rows if r["breakdown"] == "quarter"}
    cand_q = {r["group"]: float(r["mae"]) for r in candidate_result.summary_rows if r["breakdown"] == "quarter"}
    quarters_improved = sum(1 for q in ("1", "2", "3", "4") if cand_q[q] < fixed_q[q])

    passes_mae = rel_mae_imp >= RETENTION_RULE["min_relative_mae_improvement"]
    passes_rmse = rel_rmse_deg <= RETENTION_RULE["max_relative_rmse_degradation"]
    passes_quarters = quarters_improved >= RETENTION_RULE["min_quarters_improved"]
    promote_tuned = bool(passes_mae and passes_rmse and passes_quarters)

    return {
        "product": product,
        "decision": "adopt_tuned" if promote_tuned else "retain_fixed_phase3b",
        "retained_fixed_model": not promote_tuned,
        "fixed_reference_mae": fixed_mae,
        "fixed_reference_rmse": fixed_rmse,
        "candidate_id": candidate_result.candidate_id,
        "candidate_trial_number": candidate_trial_number,
        "candidate_feature_set": candidate_result.feature_set,
        "candidate_params": candidate_params,
        "candidate_mae": cand_mae,
        "candidate_rmse": cand_rmse,
        "mae_delta": cand_mae - fixed_mae,
        "relative_mae_improvement": rel_mae_imp,
        "relative_rmse_degradation": rel_rmse_deg,
        "quarters_improved": quarters_improved,
        "gates": {
            "min_relative_mae_improvement_passed": passes_mae,
            "max_relative_rmse_degradation_passed": passes_rmse,
            "min_quarters_improved_passed": passes_quarters,
        },
        "retention_rule": RETENTION_RULE,
    }


def _load_study_snapshot(
    product: str, db_path: Path, cfg: dict,
) -> tuple[list[optuna.trial.FrozenTrial], optuna.trial.FrozenTrial | None]:
    if not db_path.exists():
        return [], None
    with open_storage(db_path) as storage:
        study = optuna.load_study(study_name=study_name_for(product), storage=storage)
        trials = verify_study(study, cfg)
        completed = [trial for trial in trials if trial.state == optuna.trial.TrialState.COMPLETE]
        best = min(completed, key=lambda trial: (trial.value, trial.number), default=None)
        return trials, best


def verify_objective_parity(trial: optuna.trial.FrozenTrial, evaluated: EvaluationResult) -> dict:
    recorded = float(trial.value)
    recalculated = float(evaluated.overall["mae"])
    if not np.isfinite([recorded, recalculated]).all() or abs(recalculated - recorded) > OBJECTIVE_ATOL:
        raise ValueError(
            f"Objective mismatch for {evaluated.overall['product']} trial {trial.number}: "
            f"recorded MAE {recorded}, recalculated MAE {recalculated}"
        )
    return {"recorded_mae": recorded, "recalculated_mae": recalculated, "absolute_tolerance": OBJECTIVE_ATOL}


def evaluate_fixed_candidates(
    ctx: PreparedContext, n_jobs: int, *, prefix: str = "", include_seasons: bool = True,
) -> list[EvaluationResult]:
    product = ctx.product
    challenger = CHALLENGER_FEATURE_SET[product]
    params = {**PHASE3B_REFERENCE_PARAMS[product], "n_jobs": n_jobs}
    candidates = [("weather", 1.0), ("weather", SEVERE_WEIGHT), (challenger, 1.0)]
    if product == HOURLY:
        candidates.append((challenger, SEVERE_WEIGHT))
    return [
        evaluate_ridge_candidate(ctx, "weather", candidate_id=f"{prefix}weather_ridge", include_seasons=include_seasons),
        *[
            evaluate_xgb_candidate(
                ctx, feature_set, params,
                candidate_id=f"{prefix}{feature_set}_{'weighted_' if weight != 1 else ''}xgboost",
                sample_weight_severe=weight, include_seasons=include_seasons,
            )
            for feature_set, weight in candidates
        ],
    ]


def evaluate_shortlist(
    products: tuple[str, ...] = (DAILY, HOURLY),
    *,
    studies_dir: Path = STUDIES_DIR,
    results_dir: Path = RESULTS_DIR,
    delays: tuple[int, ...] = EVALUATION_DELAYS,
    n_jobs: int = N_THREADS,
    seed: int = SEED,
    verify_published_benchmarks: bool = True,
) -> dict:
    """Compare fixed and shortlisted models under the two observation-delay assumptions."""
    if not products or OPTIMIZATION_DELAY_HOURS not in delays or not set(delays).issubset(EVALUATION_DELAYS):
        raise ValueError("Shortlist requires the 3h optimization delay and supports 6h sensitivity")
    delays = tuple(sorted(set(delays)))
    all_summary_rows: list[dict] = []
    all_fold_rows: list[dict] = []
    all_fold_receipts: list[pd.DataFrame] = []
    decisions: dict[str, dict] = {}

    for product in products:
        db_path = study_db_path(product, studies_dir)
        with study_lock(db_path):
            ctx = prepare_context(product, OPTIMIZATION_DELAY_HOURS)
            paired_rows = ctx.rows
            cfg = study_config_payload(product, seed=seed, source_digests=ctx.source_digests)
            trials, best_trial = _load_study_snapshot(product, db_path, cfg)
            finished = sum(trial.state.is_finished() for trial in trials)
            complete = sum(trial.state == optuna.trial.TrialState.COMPLETE for trial in trials)
            final_ready = (
                best_trial is not None and finished == MAX_TRIALS_PER_PRODUCT and delays == EVALUATION_DELAYS
            )
            status = "final" if final_ready else "preliminary"
            fixed_id = "fixed_weather_xgboost"
            candidate_id = None
            refit = False
            if best_trial is not None:
                feature_set, params = split_trial_params(best_trial.params)
                params["n_jobs"] = n_jobs
                is_reference = best_trial.params == reference_trial_params(product, feature_set)
                candidate_id = f"fixed_{feature_set}_xgboost" if is_reference else f"optuna_best_trial_{best_trial.number}"
                refit = not is_reference

            decision = {
                "product": product,
                "status": status,
                "final_selection_authorized": final_ready,
                "decision": "preliminary",
                "study": {
                    "trial_budget": MAX_TRIALS_PER_PRODUCT,
                    "total_trials": len(trials),
                    "finished_trials": finished,
                    "completed_trials": complete,
                    "failed_or_pruned_trials": finished - complete,
                },
                "delay_metrics": {},
            }
            for delay in delays:
                print(f"Evaluating Phase 7 shortlist: {product} delay={delay}h", flush=True)
                if delay != OPTIMIZATION_DELAY_HOURS:
                    del ctx
                    ctx = prepare_context(product, delay)
                    verify_matched_population(paired_rows, ctx.rows, product)
                all_fold_receipts.append(ctx.receipts)
                candidates = evaluate_fixed_candidates(ctx, n_jobs, prefix="fixed_")
                if refit:
                    candidates.extend([
                        evaluate_xgb_candidate(ctx, feature_set, params, candidate_id=candidate_id),
                        evaluate_xgb_candidate(
                            ctx, feature_set, params, candidate_id=f"{candidate_id}_weighted",
                            sample_weight_severe=SEVERE_WEIGHT,
                        ),
                    ])
                if verify_published_benchmarks:
                    verify_against_published_phase3b(candidates)

                by_id = {result.candidate_id: result for result in candidates}
                fixed = by_id[fixed_id]
                candidate = by_id.get(candidate_id)
                comparison = {"fixed_mae": float(fixed.overall["mae"]), "fixed_rmse": float(fixed.overall["rmse"])}
                if candidate is not None:
                    comparison.update(
                        candidate_mae=float(candidate.overall["mae"]),
                        candidate_rmse=float(candidate.overall["rmse"]),
                        candidate_minus_fixed_mae=float(candidate.overall["mae"] - fixed.overall["mae"]),
                        candidate_minus_fixed_rmse=float(candidate.overall["rmse"] - fixed.overall["rmse"]),
                    )
                decision["delay_metrics"][f"{delay}h"] = comparison
                if delay == OPTIMIZATION_DELAY_HOURS and candidate is not None:
                    decision["objective_parity"] = verify_objective_parity(best_trial, candidate)
                    gate = evaluate_retention_gate(
                        product, fixed, candidate, candidate_trial_number=best_trial.number,
                        candidate_params=best_trial.params,
                    )
                    gate_decision = gate.pop("decision")
                    retained_fixed = gate.pop("retained_fixed_model")
                    decision["retention_diagnostics_3h"] = gate
                    if final_ready:
                        decision.update(decision=gate_decision, retained_fixed_model=retained_fixed)

                for result in candidates:
                    all_summary_rows.extend(dict(row, selection_status=status) for row in result.summary_rows)
                    all_fold_rows.extend(dict(row, selection_status=status) for row in result.fold_rows)

            if delays == EVALUATION_DELAYS:
                primary = decision["delay_metrics"]["3h"]
                sensitivity = decision["delay_metrics"]["6h"]
                decision["six_hour_sensitivity"] = {
                    f"{name}_6h_minus_3h": sensitivity[name] - primary[name] for name in primary
                }
            decisions[product] = decision
            del ctx

    results_dir.mkdir(parents=True, exist_ok=True)
    summary_df = pd.DataFrame(all_summary_rows)
    summary_df.to_csv(results_dir / "shortlist_metrics.csv", index=False, float_format="%.8f", lineterminator="\n")
    summary_df[summary_df["breakdown"].isin(["overall", "quarter"])].to_csv(
        results_dir / "warning_comparison.csv", index=False, float_format="%.8f", lineterminator="\n",
    )
    pd.DataFrame(all_fold_rows).to_csv(
        results_dir / "shortlist_fold_metrics.csv", index=False, float_format="%.8f", lineterminator="\n",
    )
    pd.concat(all_fold_receipts, ignore_index=True).drop_duplicates().to_csv(
        results_dir / "folds.csv", index=False, lineterminator="\n",
    )
    (results_dir / "selection_decision.json").write_text(
        json.dumps(decisions, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8",
    )
    return decisions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--products", nargs="+", choices=(DAILY, HOURLY), default=[DAILY, HOURLY])
    parser.add_argument("--studies-dir", type=Path, default=STUDIES_DIR)
    parser.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    parser.add_argument("--n-jobs", type=int, default=N_THREADS)
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args()
    if args.n_jobs < 1 or args.n_jobs > 4:
        parser.error("--n-jobs must be between 1 and 4 for bounded CPU execution")

    with threadpool_limits(limits=args.n_jobs):
        decisions = evaluate_shortlist(
            tuple(args.products),
            studies_dir=args.studies_dir,
            results_dir=args.results_dir,
            n_jobs=args.n_jobs,
            seed=args.seed,
        )
    print(json.dumps(decisions, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
