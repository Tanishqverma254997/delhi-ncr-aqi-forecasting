"""Bounded, persistent SQLite-backed Optuna optimization for Phase 7."""

import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import time

import numpy as np
import optuna
import pandas as pd
from threadpoolctl import threadpool_limits

from phase4.design import DAILY, HOURLY

from .config import (
    CHALLENGER_FEATURE_SET,
    MAX_TRIALS_PER_PRODUCT,
    N_STARTUP_TRIALS,
    N_THREADS,
    OPTIMIZATION_DELAY_HOURS,
    RESULTS_DIR,
    SEARCH_SPACES,
    SEED,
    STUDIES_DIR,
    config_digest,
    reference_trial_params,
    split_trial_params,
    study_config_payload,
    study_db_path,
    study_name_for,
)
from .data import PreparedContext, prepare_context
from .evaluate import evaluate_xgb_candidate
from .study import open_storage, study_lock, verify_study

TRIAL_COLUMNS = [
    "product",
    "study_name",
    "trial_number",
    "state",
    "is_reference",
    "reference_key",
    "sampler_seed",
    "feature_set",
    "overall_mae",
    "overall_rmse",
    "overall_r2",
    "overall_bias",
    "scored",
    "scheduled",
    "tp",
    "fp",
    "fn",
    "tn",
    "precision",
    "recall",
    "f1",
    "false_positive_rate",
    "episodes_detected",
    "episodes_scored",
    "onset_recall",
    "runtime_seconds",
    "failure_reason",
    "params_json",
]

FOLD_COLUMNS = [
    "product",
    "study_name",
    "trial_number",
    "delay_hours",
    "feature_set",
    "quarter",
    "train_scored",
    "validation_scored",
    "train_mae",
    "train_rmse",
    "validation_mae",
    "validation_rmse",
    "validation_r2",
    "validation_bias",
    "mae_gap",
    "rmse_gap",
    "tp",
    "fp",
    "fn",
    "tn",
    "precision",
    "recall",
    "f1",
    "false_positive_rate",
    "episodes_detected",
    "onset_recall",
    "fold_runtime_seconds",
]

FAILURE_COLUMNS = [
    "product",
    "study_name",
    "trial_number",
    "state",
    "interrupted_recovery",
    "failure_reason",
    "params_json",
]


def _recover_stale_running_trials(study: optuna.Study, storage: optuna.storages.RDBStorage) -> int:
    recovered = 0
    for trial in study.trials:
        if trial.state == optuna.trial.TrialState.RUNNING:
            storage.set_trial_user_attr(
                trial._trial_id, "failure_reason", "Interrupted prior run recovered on resume"
            )
            storage.set_trial_user_attr(trial._trial_id, "interrupted_recovery", True)
            study.tell(trial.number, state=optuna.trial.TrialState.FAIL)
            recovered += 1
    return recovered


def _export_study_artifacts(
    study: optuna.Study,
    product: str,
    cfg: dict,
    cfg_sha: str,
    results_dir: Path,
) -> dict:
    results_dir.mkdir(parents=True, exist_ok=True)
    study_name = study.study_name

    trial_rows: list[dict] = []
    fold_rows: list[dict] = []
    failure_rows: list[dict] = []

    for trial in study.trials:
        attrs = trial.user_attrs
        overall = attrs.get("overall_metrics", {})
        params = dict(trial.params)
        trial_rows.append(
            {
                "product": product,
                "study_name": study_name,
                "trial_number": trial.number,
                "state": trial.state.name,
                "is_reference": bool(attrs.get("is_reference", False)),
                "reference_key": attrs.get("reference_key", ""),
                "sampler_seed": attrs.get("sampler_seed"),
                "feature_set": params.get("feature_set", attrs.get("feature_set", "")),
                "overall_mae": trial.value if trial.state == optuna.trial.TrialState.COMPLETE else np.nan,
                "overall_rmse": overall.get("rmse", np.nan),
                "overall_r2": overall.get("r2", np.nan),
                "overall_bias": overall.get("bias", np.nan),
                "scored": overall.get("scored"),
                "scheduled": overall.get("scheduled"),
                "tp": overall.get("tp"),
                "fp": overall.get("fp"),
                "fn": overall.get("fn"),
                "tn": overall.get("tn"),
                "precision": overall.get("precision", np.nan),
                "recall": overall.get("recall", np.nan),
                "f1": overall.get("f1", np.nan),
                "false_positive_rate": overall.get("false_positive_rate", np.nan),
                "episodes_detected": overall.get("episodes_detected"),
                "episodes_scored": overall.get("episodes_scored"),
                "onset_recall": overall.get("onset_recall", np.nan),
                "runtime_seconds": attrs.get("runtime_seconds", np.nan),
                "failure_reason": attrs.get("failure_reason", ""),
                "params_json": json.dumps(params, sort_keys=True),
            }
        )

        for f_row in attrs.get("fold_metrics", []):
            fold_rows.append(
                {
                    "product": product,
                    "study_name": study_name,
                    "trial_number": trial.number,
                    **{k: f_row.get(k) for k in FOLD_COLUMNS if k not in {"product", "study_name", "trial_number"}},
                }
            )

        if trial.state in (optuna.trial.TrialState.FAIL, optuna.trial.TrialState.PRUNED):
            failure_rows.append(
                {
                    "product": product,
                    "study_name": study_name,
                    "trial_number": trial.number,
                    "state": trial.state.name,
                    "interrupted_recovery": bool(attrs.get("interrupted_recovery", False)),
                    "failure_reason": attrs.get("failure_reason", "Unknown failure"),
                    "params_json": json.dumps(params, sort_keys=True),
                }
            )

    pd.DataFrame(trial_rows, columns=TRIAL_COLUMNS).to_csv(
        results_dir / f"{product}_trials.csv", index=False, float_format="%.8f", lineterminator="\n"
    )
    pd.DataFrame(fold_rows, columns=FOLD_COLUMNS).to_csv(
        results_dir / f"{product}_fold_metrics.csv", index=False, float_format="%.8f", lineterminator="\n"
    )
    pd.DataFrame(failure_rows, columns=FAILURE_COLUMNS).to_csv(
        results_dir / f"{product}_failures.csv", index=False, lineterminator="\n"
    )

    completed = [t for t in study.trials if t.state == optuna.trial.TrialState.COMPLETE]
    best = min(completed, key=lambda t: float(t.value)) if completed else None
    config_export = {
        "config_sha256": cfg_sha,
        "config": cfg,
        "status": {
            "total_trials": len(study.trials),
            "waiting_trials": sum(t.state == optuna.trial.TrialState.WAITING for t in study.trials),
            "completed_trials": len(completed),
            "failed_trials": len(failure_rows),
            "best_trial_number": best.number if best is not None else None,
            "best_overall_mae": float(best.value) if best is not None else None,
            "best_params": dict(best.params) if best is not None else None,
        },
    }
    (results_dir / f"{product}_study_config.json").write_text(
        json.dumps(config_export, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return config_export["status"]


def _pending_reference_queue(product: str, trials: list[optuna.trial.FrozenTrial]) -> list[tuple[str, dict]]:
    seen_keys = {t.user_attrs.get("reference_key") for t in trials}
    challenger = CHALLENGER_FEATURE_SET[product]
    queue = [
        ("fixed_weather_phase3b", reference_trial_params(product, "weather")),
        (f"fixed_{challenger}_phase3b", reference_trial_params(product, challenger)),
    ]
    return [(key, params) for key, params in queue if key not in seen_keys]


def optimize_product(
    product: str,
    *,
    max_trials: int = MAX_TRIALS_PER_PRODUCT,
    delay_hours: int = OPTIMIZATION_DELAY_HOURS,
    studies_dir: Path = STUDIES_DIR,
    results_dir: Path = RESULTS_DIR,
    n_jobs: int = N_THREADS,
    seed: int = SEED,
    enqueue_references: bool = True,
    context: PreparedContext | None = None,
    objective_fn=None,
) -> dict:
    """Run or resume a persistent SQLite Optuna study up to max_trials (capped at 12)."""
    if product not in SEARCH_SPACES:
        raise ValueError(f"Unsupported product: {product}")
    if max_trials < 1 or max_trials > MAX_TRIALS_PER_PRODUCT:
        raise ValueError(
            f"max_trials must be between 1 and {MAX_TRIALS_PER_PRODUCT}, got {max_trials}"
        )
    if n_jobs < 1 or n_jobs > 4:
        raise ValueError(f"n_jobs must be between 1 and 4, got {n_jobs}")

    optuna.logging.set_verbosity(optuna.logging.WARNING)
    db_path = study_db_path(product, studies_dir)
    with study_lock(db_path), ExitStack() as stack:
        ctx = context if context is not None else prepare_context(product, delay_hours)
        if (ctx.product, ctx.delay_hours) != (product, delay_hours):
            raise ValueError("Optimization context product or delay does not match the study")
        cfg = study_config_payload(product, delay_hours=delay_hours, seed=seed, source_digests=ctx.source_digests)
        cfg_sha = config_digest(cfg)
        storage = stack.enter_context(open_storage(db_path))
        study_name = study_name_for(product)
        names = {summary.study_name for summary in optuna.get_all_study_summaries(storage=storage)}
        if names and names != {study_name}:
            raise ValueError(f"Unexpected study names in checkpoint for {study_name}: {sorted(names)}")
        study = optuna.create_study(
            storage=storage, study_name=study_name, direction="minimize", load_if_exists=True,
        )
        verify_study(study, cfg, initialize_empty=True)
        recovered = _recover_stale_running_trials(study, storage)
        if recovered:
            print(f"Recovered {recovered} interrupted trial(s) in {study_name}", flush=True)

        existing_trials = [t for t in study.trials if t.state != optuna.trial.TrialState.WAITING]
        remaining = max_trials - len(existing_trials)
        if remaining <= 0:
            print(
                f"Study {study_name} already has {len(existing_trials)}/{max_trials} trials; nothing to run.",
                flush=True,
            )
            return _export_study_artifacts(study, product, cfg, cfg_sha, results_dir)

        sampler_seed = int(seed + len(existing_trials))
        study.sampler = optuna.samplers.TPESampler(
            seed=sampler_seed, n_startup_trials=N_STARTUP_TRIALS
        )

        trials = study.get_trials(deepcopy=False)
        ref_queue = _pending_reference_queue(product, trials) if enqueue_references else []
        for ref_key, ref_params in ref_queue:
            if len(study.get_trials(deepcopy=False)) >= max_trials:
                break
            study.enqueue_trial(ref_params, user_attrs={"is_reference": True, "reference_key": ref_key},
                                skip_if_exists=True)

        space = SEARCH_SPACES[product]

        def default_objective(trial: optuna.Trial) -> float:
            t0 = time.perf_counter()
            try:
                trial.set_user_attr("sampler_seed", sampler_seed)
                trial.set_user_attr("n_threads", n_jobs)
                params = {name: spec.suggest(trial, name) for name, spec in space.items()}
                trial.set_user_attr("feature_set", params["feature_set"])
                feature_set, xgb_params = split_trial_params(params)
                xgb_params["n_jobs"] = n_jobs
                if objective_fn is not None:
                    mae = float(objective_fn(trial, ctx, feature_set, xgb_params))
                    if not np.isfinite(mae):
                        raise ValueError("Non-finite validation MAE")
                    trial.set_user_attr("runtime_seconds", time.perf_counter() - t0)
                    return mae

                res = evaluate_xgb_candidate(
                    ctx,
                    feature_set,
                    xgb_params,
                    candidate_id=f"trial_{trial.number}",
                    include_seasons=False,
                    include_pr_auc=False,
                )
                mae = float(res.overall["mae"])
                if not np.isfinite(mae):
                    raise ValueError("Non-finite validation MAE")
                overall_clean = {
                    k: (None if pd.isna(v) else (bool(v) if isinstance(v, (bool, np.bool_)) else float(v) if isinstance(v, (float, np.floating)) else int(v) if isinstance(v, (int, np.integer)) else v))
                    for k, v in res.overall.items()
                }
                fold_clean = [
                    {
                        k: (None if pd.isna(v) else (float(v) if isinstance(v, (float, np.floating)) else int(v) if isinstance(v, (int, np.integer)) else v))
                        for k, v in row.items()
                    }
                    for row in res.fold_rows
                ]
                trial.set_user_attr("overall_metrics", overall_clean)
                trial.set_user_attr("fold_metrics", fold_clean)
                trial.set_user_attr("runtime_seconds", res.runtime_seconds)
                print(
                    f"[{product}] trial {trial.number}: feature_set={feature_set} "
                    f"mae={mae:.4f} rmse={res.overall['rmse']:.4f} time={res.runtime_seconds:.2f}s",
                    flush=True,
                )
                return mae
            except (Exception, KeyboardInterrupt) as exc:
                reason = f"{type(exc).__name__}: {exc}"
                if isinstance(exc, KeyboardInterrupt):
                    reason = "KeyboardInterrupt: optimization interrupted"
                trial.set_user_attr("failure_reason", reason)
                trial.set_user_attr("runtime_seconds", time.perf_counter() - t0)
                raise

        try:
            study.optimize(default_objective, n_trials=remaining, catch=(Exception,))
        finally:
            status = _export_study_artifacts(study, product, cfg, cfg_sha, results_dir)
        return status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", required=True, choices=(DAILY, HOURLY))
    parser.add_argument("--max-trials", type=int, default=MAX_TRIALS_PER_PRODUCT)
    parser.add_argument("--delay", type=int, default=OPTIMIZATION_DELAY_HOURS, choices=(3, 6))
    parser.add_argument("--studies-dir", type=Path, default=STUDIES_DIR)
    parser.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    parser.add_argument("--n-jobs", type=int, default=N_THREADS)
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args()

    if args.max_trials < 1 or args.max_trials > MAX_TRIALS_PER_PRODUCT:
        parser.error(f"--max-trials must be between 1 and {MAX_TRIALS_PER_PRODUCT}")
    if args.n_jobs < 1 or args.n_jobs > 4:
        parser.error("--n-jobs must be between 1 and 4")

    with threadpool_limits(limits=args.n_jobs):
        status = optimize_product(
            args.product,
            max_trials=args.max_trials,
            delay_hours=args.delay,
            studies_dir=args.studies_dir,
            results_dir=args.results_dir,
            n_jobs=args.n_jobs,
            seed=args.seed,
        )
    print(json.dumps(status, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
