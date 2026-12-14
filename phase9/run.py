"""CLI runner for Phase 9 explainability analysis, tables, and reproducible plots."""

import argparse
import json
from pathlib import Path
import time
from tempfile import TemporaryDirectory
from importlib.metadata import version
from .integrity import FREEZE, digest
from .validation import check_explained_predictions, check_parity, preflight, require_aligned, validated_training

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from threadpoolctl import threadpool_limits

from phase4.design import DAILY, HOURLY
from phase7.data import prepare_context

from .config import (
    DEFAULT_SAMPLE_LIMITS,
    N_THREADS,
    PRIMARY_DELAY_HOURS,
    RESULTS_DIR,
    SEED,
    SENSITIVITY_DELAY_HOURS,
    SMOKE_SAMPLE_LIMITS,
    feature_group_map,
    load_frozen_models,
    verify_phase8_freeze,
)
from .explainers import (
    compare_fold_vs_year_boundary,
    compute_additivity_and_clipping_audit,
    compute_global_importance,
    compute_group_importance,
    explain_model_development_folds,
    explain_selected_cases,
    select_representative_cases,
)
from .plots import (
    plot_beeswarm,
    plot_daily_ridge_vs_xgb_tail,
    plot_dependence_grid,
    plot_feature_importance_bar,
    plot_group_comparison,
    plot_ridge_coefficients,
    plot_waterfall,
)


def _case_contributions_df(case_bundle, spec) -> pd.DataFrame:
    """Build a long-form tidy table of feature contributions for each selected individual case."""
    gmap = feature_group_map(case_bundle.feature_names)
    rows = []
    for i in range(len(case_bundle.actual)):
        meta = case_bundle.meta.iloc[i]
        raw_p = float(case_bundle.raw_predictions[i])
        clip_p = float(case_bundle.clipped_predictions[i])
        base_v = float(case_bundle.base_values[i])
        act = float(case_bundle.actual[i])
        for j, feat in enumerate(case_bundle.feature_names):
            phi = float(case_bundle.shap_values[i, j])
            rows.append({
                "model_key": spec.model_key,
                "product": spec.product,
                "case_label": str(meta.get("case_label", f"case_{i}")),
                "target_date_ist": meta["target_date_ist"],
                "target_start_ist": str(meta["target_start_ist"]),
                "station_id": str(meta["station_id"]),
                "actual": act,
                "base_value": base_v,
                "raw_prediction": raw_p,
                "clipped_prediction": clip_p,
                "clipping_delta": clip_p - raw_p,
                "feature": feat,
                "feature_group": gmap[feat],
                "feature_display_value": str(case_bundle.display_data[i, j]),
                "shap_value": phi,
                "abs_shap_value": abs(phi),
            })
    df = pd.DataFrame(rows)
    return df.sort_values(["model_key", "case_label", "abs_shap_value"], ascending=[True, True, False]).reset_index(drop=True)


def _generate(
    *,
    output_dir: Path = RESULTS_DIR,
    smoke: bool = False,
    include_delay_sensitivity: bool = True,
    include_boundary_check: bool = True,
    n_jobs: int = N_THREADS,
    seed: int = SEED,
) -> dict:
    """Execute the complete Phase 9 explainability workflow on 2024 development data."""
    t_start = time.perf_counter()
    frozen = verify_phase8_freeze()
    specs = load_frozen_models(verify_freeze=True)
    limits = SMOKE_SAMPLE_LIMITS if smoke else DEFAULT_SAMPLE_LIMITS

    tables_dir = output_dir / "tables"
    figures_dir = output_dir / "figures"
    tables_dir.mkdir(parents=True, exist_ok=True)
    figures_dir.mkdir(parents=True, exist_ok=True)

    bundles = {}
    fitted_models = {}
    full_preds = {}
    contexts = {}
    importance_tables = {}
    group_tables = []
    audit_rows = []
    parity_rows = []
    stability_rows = []

    with threadpool_limits(limits=n_jobs):
        for product in (DAILY, HOURLY):
            print(f"[phase9] Loading development context: {product} delay={PRIMARY_DELAY_HOURS}h", flush=True)
            validated_training(product, 3, frozen)
            ctx = prepare_context(product, PRIMARY_DELAY_HOURS)
            if ctx.source_digests != frozen["products"][product]["sources"]["3"]:
                raise ValueError("Primary source mismatch")
            contexts[product] = ctx

            prefix = "daily" if product == DAILY else "hourly"
            for slot in ("point", "warning"):
                model_key = f"{prefix}_{slot}"
                spec = specs[model_key]
                print(f"[phase9] Explaining {model_key} (n_limit={limits[product]})...", flush=True)
                bundle, fitted_by_q, full_df = explain_model_development_folds(
                    spec, ctx, limits[product], seed=seed, n_jobs=n_jobs
                )
                parity_rows.append(check_parity(spec, 3, full_df))
                check_explained_predictions(bundle, full_df)
                if slot == "warning":
                    require_aligned(bundles[f"{prefix}_point"].meta, bundle.meta)
                bundles[model_key] = bundle
                fitted_models[model_key] = fitted_by_q
                full_preds[model_key] = full_df

                imp_df = compute_global_importance(bundle)
                imp_df.to_csv(tables_dir / f"global_importance_{model_key}.csv", index=False, float_format="%.6f")
                importance_tables[model_key] = imp_df

                grp_df = compute_group_importance(bundle)
                grp_df["short_name"] = spec.short_name
                grp_df.to_csv(tables_dir / f"group_importance_{model_key}.csv", index=False, float_format="%.6f")
                group_tables.append(grp_df)

                audit = compute_additivity_and_clipping_audit(bundle, full_df, spec)
                audit_rows.append(audit)

                if bundle.ridge_encoded is not None:
                    bundle.ridge_encoded.to_csv(
                        tables_dir / f"ridge_encoded_coefficients_{model_key}.csv",
                        index=False,
                        float_format="%.6f",
                    )
                    plot_ridge_coefficients(
                        bundle.ridge_encoded,
                        spec,
                        figures_dir / f"ridge_coefficients_{model_key}.png",
                    )

                # Core plots per model
                plot_feature_importance_bar(imp_df, spec, figures_dir / f"importance_bar_{model_key}.png")
                plot_beeswarm(bundle, spec, figures_dir / f"beeswarm_{model_key}.png")
                plot_dependence_grid(bundle, imp_df, spec, figures_dir / f"dependence_{model_key}.png")

                if include_boundary_check and not smoke:
                    print(f"[phase9] Checking year-boundary stability for {model_key}...", flush=True)
                    stab = compare_fold_vs_year_boundary(
                        spec,
                        bundle,
                        delay=PRIMARY_DELAY_HOURS,
                        ref_sample_size=1000,
                        seed=seed,
                        n_jobs=n_jobs,
                    )
                    stability_rows.append(stab)

        # Group comparison summary across all 4 frozen models
        group_summary = pd.concat(group_tables, ignore_index=True)
        group_summary.to_csv(tables_dir / "group_comparison_summary.csv", index=False, float_format="%.6f")
        plot_group_comparison(group_summary, figures_dir / "group_comparison.png")

        # Additivity & clipping audit table
        audit_df = pd.DataFrame(audit_rows)
        audit_df.to_csv(tables_dir / "additivity_and_clipping_audit.csv", index=False, float_format="%.12g")

        # Daily Ridge vs XGBoost upper-tail diagnostic plot
        plot_daily_ridge_vs_xgb_tail(
            full_preds["daily_point"],
            full_preds["daily_warning"],
            figures_dir / "daily_ridge_vs_xgb_tail.png",
        )

        # Individual case studies (shared dates/station-hours per product for fair side-by-side comparison)
        case_summary_frames = []
        case_contrib_frames = []
        for product in (DAILY, HOURLY):
            prefix = "daily" if product == DAILY else "hourly"
            cases = select_representative_cases(
                product,
                full_preds[f"{prefix}_point"],
                full_preds[f"{prefix}_warning"],
                specs[f"{prefix}_point"].threshold,
            )
            for slot in ("point", "warning"):
                model_key = f"{prefix}_{slot}"
                spec = specs[model_key]
                case_bundle, case_summary = explain_selected_cases(
                    spec, contexts[product], fitted_models[model_key], cases
                )
                check_explained_predictions(case_bundle, full_preds[model_key])
                case_summary_frames.append(case_summary)
                case_contrib_frames.append(_case_contributions_df(case_bundle, spec))
                for idx in range(len(case_bundle.actual)):
                    lbl = str(case_bundle.meta.iloc[idx]["case_label"])
                    plot_waterfall(
                        case_bundle,
                        idx,
                        spec,
                        figures_dir / f"waterfall_{model_key}_{lbl}.png",
                    )

        case_summaries_df = pd.concat(case_summary_frames, ignore_index=True)
        case_summaries_df.to_csv(tables_dir / "case_studies_summary.csv", index=False, float_format="%.6f")
        case_contribs_df = pd.concat(case_contrib_frames, ignore_index=True)
        case_contribs_df.to_csv(tables_dir / "case_study_contributions.csv", index=False, float_format="%.6f")

        if stability_rows:
            pd.DataFrame(stability_rows).to_csv(
                tables_dir / "fold_vs_boundary_stability.csv", index=False, float_format="%.6f"
            )

        del contexts, ctx, full_preds, full_df, fitted_models, fitted_by_q
        # Optional 3h vs 6h delay sensitivity comparison
        delay_rows = []
        if include_delay_sensitivity and not smoke:
            for product in (DAILY, HOURLY):
                print(f"[phase9] Running 6h delay attribution sensitivity: {product}", flush=True)
                validated_training(product, 6, frozen)
                ctx6 = prepare_context(product, SENSITIVITY_DELAY_HOURS)
                if ctx6.source_digests != frozen["products"][product]["sources"]["6"]:
                    raise ValueError("Sensitivity source mismatch")
                prefix = "daily" if product == DAILY else "hourly"
                for slot in ("point", "warning"):
                    model_key = f"{prefix}_{slot}"
                    spec = specs[model_key]
                    b6, fitted6, full6 = explain_model_development_folds(
                        spec, ctx6, limits[product], seed=seed, n_jobs=n_jobs
                    )
                    parity_rows.append(check_parity(spec, 6, full6))
                    check_explained_predictions(b6, full6)
                    require_aligned(bundles[model_key].meta, b6.meta)
                    imp3 = importance_tables[model_key].set_index("feature")["mean_abs_shap"]
                    imp6 = compute_global_importance(b6).set_index("feature")["mean_abs_shap"]
                    aligned = pd.concat([imp3.rename("d3"), imp6.rename("d6")], axis=1)
                    grp6 = compute_group_importance(b6).set_index("feature_group")["pct_total_importance"]
                    grp3 = group_summary.loc[group_summary["model_key"].eq(model_key)].set_index("feature_group")[
                        "pct_total_importance"
                    ]
                    delay_rows.append({
                        "model_key": model_key,
                        "product": product,
                        "spearman_3h_vs_6h_importance": float(spearmanr(aligned["d3"], aligned["d6"]).statistic),
                        "matched_rows": len(b6.actual),
                        "max_abs_additivity_error_6h": b6.max_additivity_error,
                        "pm25_at_cutoff_3h_shap": float(imp3.get("pm25_at_cutoff", np.nan)),
                        "pm25_at_cutoff_6h_shap": float(imp6.get("pm25_at_cutoff", np.nan)),
                        "pm25_mean_24h_3h_shap": float(imp3.get("pm25_mean_24h", np.nan)),
                        "pm25_mean_24h_6h_shap": float(imp6.get("pm25_mean_24h", np.nan)),
                        "pollution_group_pct_3h": float(grp3.get("pollution_history", 0.0)),
                        "pollution_group_pct_6h": float(grp6.get("pollution_history", 0.0)),
                        "meteo_group_pct_3h": float(grp3.get("meteorological", 0.0)),
                        "meteo_group_pct_6h": float(grp6.get("meteorological", 0.0)),
                        "full_6h_clipped_count": int((full6["clipping_delta"].abs() > 1e-12).sum()),
                    })
                    del b6, fitted6, full6
                del ctx6
            pd.DataFrame(delay_rows).to_csv(
                tables_dir / "delay_sensitivity_comparison.csv", index=False, float_format="%.10g"
            )
        pd.DataFrame(parity_rows).to_csv(tables_dir / "prediction_parity.csv", index=False)

    elapsed = time.perf_counter() - t_start
    summary = {
        "smoke": smoke,
        "seed": seed,
        "n_jobs": n_jobs,
        "primary_delay_hours": PRIMARY_DELAY_HOURS,
        "sample_limits": limits,
        "sampling": "Seeded within quarter, feature and group means weighted by inverse inclusion probability",
        "runtime_seconds": round(elapsed, 2),
        "models_explained": list(specs.keys()),
        "additivity_max_error": {
            row["model_key"]: row["max_abs_additivity_error"] for row in audit_rows
        },
        "figures_generated": sorted(p.name for p in figures_dir.glob("*.png")),
        "tables_generated": sorted(p.name for p in tables_dir.glob("*.csv")),
    }
    (tables_dir / "run_summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(f"[phase9] Generated draft in {elapsed:.2f}s", flush=True)
    return summary


def run_phase9(*, output_dir=None, smoke=False, include_delay_sensitivity=True,
               include_boundary_check=True, n_jobs=N_THREADS, seed=SEED):
    full = not smoke and include_delay_sensitivity and include_boundary_check
    kind = "full" if full else ("smoke" if smoke else "partial")
    default = RESULTS_DIR if full else RESULTS_DIR.with_name("results_" + kind)
    requested = Path(output_dir or default)
    if requested.is_symlink() or RESULTS_DIR.is_symlink():
        raise ValueError("Refusing a linked publication directory")
    destination = requested.resolve()
    canonical = RESULTS_DIR.resolve()
    if destination.is_relative_to(canonical) and (not full or destination != canonical):
        raise ValueError("Reserved canonical results directory")
    if destination.exists():
        raise FileExistsError(f"Preserve existing results, choose a new output directory: {destination}")
    if (n_jobs, seed) != (N_THREADS, SEED):
        raise ValueError("Use the frozen thread count and seed")
    frozen = preflight()
    dependencies = {name: version(name) for name in ("shap", "matplotlib")}
    if dependencies != {"shap": "0.54.1", "matplotlib": "3.11.2"}:
        raise ValueError("Install pinned Phase 9 dependencies")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent, prefix=".phase9-") as scratch:
        stage = Path(scratch) / "run"
        summary = _generate(output_dir=stage, smoke=smoke,
                            include_delay_sensitivity=include_delay_sensitivity,
                            include_boundary_check=include_boundary_check, n_jobs=n_jobs, seed=seed)
        required = {"tables/run_summary.json", "tables/additivity_and_clipping_audit.csv", "tables/prediction_parity.csv",
                    "tables/case_studies_summary.csv", "tables/case_study_contributions.csv",
                    "figures/group_comparison.png", "tables/group_comparison_summary.csv"}
        required.update({"figures/daily_ridge_vs_xgb_tail.png", "figures/ridge_coefficients_daily_warning.png",
                         "tables/ridge_encoded_coefficients_daily_warning.csv"})
        published = set(load_frozen_models())
        for key in published:
            required.update({f"figures/importance_bar_{key}.png", f"tables/global_importance_{key}.csv",
                             f"tables/group_importance_{key}.csv", f"figures/beeswarm_{key}.png",
                             f"figures/dependence_{key}.png"})
        if include_delay_sensitivity and not smoke:
            required.add("tables/delay_sensitivity_comparison.csv")
        if include_boundary_check and not smoke:
            required.add("tables/fold_vs_boundary_stability.csv")
        inventory = {p.relative_to(stage).as_posix(): digest(p) for p in stage.rglob("*")
                     if p.is_file() and p.stat().st_size}
        if not required <= inventory.keys():
            raise ValueError("Incomplete Phase 9 run")
        cases = pd.read_csv(stage / "tables/case_studies_summary.csv")
        if (set(cases.model_key) != published or set(summary["models_explained"]) != published
                or any(f"figures/waterfall_{r.model_key}_{r.case_label}.png" not in inventory
                       for r in cases.itertuples())):
            raise ValueError("Incomplete Phase 9 case studies")
        receipt = {"kind": kind, "complete": full, "freeze": FREEZE, "files": inventory,
                   "versions": frozen["software"] | dependencies, "models": summary["models_explained"],
                   "delay_sensitivity": include_delay_sensitivity and not smoke,
                   "boundary_check": include_boundary_check and not smoke}
        (stage / "manifest.json").write_text(json.dumps(receipt, indent=2), encoding="utf8")
        stage.rename(destination)
    print(f"Published {kind} results to {destination}")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--smoke", action="store_true", help="Run a bounded smoke test without modifying main results.")
    parser.add_argument("--skip-delay-sensitivity", action="store_true")
    parser.add_argument("--skip-boundary-check", action="store_true")
    parser.add_argument("--n-jobs", type=int, default=N_THREADS)
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args()
    if args.n_jobs < 1 or args.n_jobs > 4:
        parser.error("--n-jobs must be between 1 and 4")

    summary = run_phase9(
        output_dir=args.output_dir,
        smoke=args.smoke,
        include_delay_sensitivity=not args.skip_delay_sensitivity,
        include_boundary_check=not args.skip_boundary_check,
        n_jobs=args.n_jobs,
        seed=args.seed,
    )
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
