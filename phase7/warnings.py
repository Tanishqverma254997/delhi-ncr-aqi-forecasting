"""Bounded severe-warning benchmark comparison at 3h and 6h observation delays."""

import argparse
import json
import math
from pathlib import Path

import pandas as pd
from threadpoolctl import threadpool_limits

from phase4.design import DAILY, HOURLY

from .config import EVALUATION_DELAYS, N_THREADS, RESULTS_DIR, WARNING_CRITERIA
from .data import prepare_context, verify_matched_population
from .evaluate import evaluate_fixed_candidates, verify_against_published_phase3b

RANK_METRICS = (WARNING_CRITERIA["primary_rank_metric"], *WARNING_CRITERIA["secondary_rank_metrics"])
RANKING_FIELDS = ("precision", "recall", "f1", "false_positive_rate", "episode_recall", "onset_recall", "mae")
COUNT_FIELDS = ("tp", "fp", "fn", "tn", "episodes_detected", "episodes_scored", "onsets_scored")


def _finite_or_none(value):
    return float(value) if value is not None and math.isfinite(value) else None


def _rank_key(row: dict) -> tuple:
    scores = (_finite_or_none(row.get(metric)) for metric in RANK_METRICS)
    return (bool(row["passes_warning_gate"]), *(score if score is not None else -1.0 for score in scores))


def _warning_selection(overall_by_delay: dict[int, list[dict]]) -> dict:
    summary = {}
    by_candidate = {}
    for delay, rows in sorted(overall_by_delay.items()):
        ranked = sorted(sorted(rows, key=lambda row: row["candidate_id"]), key=_rank_key, reverse=True)
        eligible = [row for row in ranked if row["passes_warning_gate"]]
        summary[f"{delay}h"] = {
            "selected_warning_model": eligible[0]["candidate_id"] if eligible else None,
            "passes_warning_gate": bool(eligible),
            "ranking": [
                {
                    "candidate_id": row["candidate_id"],
                    "passes_warning_gate": bool(row["passes_warning_gate"]),
                    **{key: _finite_or_none(row[key]) for key in RANKING_FIELDS},
                    **{key: int(row[key]) for key in COUNT_FIELDS},
                }
                for row in ranked
            ],
        }
        for row in eligible:
            by_candidate.setdefault(row["candidate_id"], {})[delay] = row

    all_delays_evaluated = set(overall_by_delay) == set(EVALUATION_DELAYS)
    robust = []
    if all_delays_evaluated:
        for candidate_id, rows in sorted(by_candidate.items()):
            if set(rows) == set(EVALUATION_DELAYS):
                scores = list(zip(*(_rank_key(row)[1:] for row in rows.values())))
                robust.append((candidate_id, tuple(min(values) for values in scores)))
        robust.sort(key=lambda item: item[1], reverse=True)

    summary["cross_delay"] = {
        "status": "complete" if all_delays_evaluated else "preliminary",
        "selected_warning_model": robust[0][0] if robust else None,
        "passes_warning_gate": bool(robust),
        "ranking_rule": "Rank models passing at both delays by minimum F1, then minimum episode recall, "
                        "onset recall, recall, and candidate ID (ascending).",
        "ranking": [
            {"candidate_id": candidate_id, **{f"min_{key}": val if val >= 0 else None for key, val in zip(RANK_METRICS, scores)}}
            for candidate_id, scores in robust
        ],
    }
    return summary


def run_warning_comparison(
    products: tuple[str, ...] = (DAILY, HOURLY),
    *,
    delays: tuple[int, ...] = EVALUATION_DELAYS,
    results_dir: Path = RESULTS_DIR,
    n_jobs: int = N_THREADS,
) -> dict:
    """Compare fixed warning candidates at both delays using physical thresholds."""
    if not products or not delays or not set(delays).issubset(EVALUATION_DELAYS):
        raise ValueError("Warning evaluation supports the 3h and 6h observation delays")
    all_rows: list[dict] = []
    selection_summary: dict = {"warning_criteria": WARNING_CRITERIA, "products": {}}
    for product in products:
        paired_rows = None
        overall_by_delay = {}
        for delay in sorted(set(delays)):
            print(f"Running bounded warning evaluation: {product} delay={delay}h", flush=True)
            ctx = prepare_context(product, delay)
            if paired_rows is None:
                paired_rows = ctx.rows
            else:
                verify_matched_population(paired_rows, ctx.rows, product)
            results = evaluate_fixed_candidates(ctx, n_jobs, include_seasons=False)
            verify_against_published_phase3b(results)
            overall_by_delay[delay] = [result.overall for result in results]
            for result in results:
                all_rows.extend(result.summary_rows)
            del ctx
        selection_summary["products"][product] = _warning_selection(overall_by_delay)

    results_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(all_rows).to_csv(
        results_dir / "warning_baseline_comparison.csv", index=False, float_format="%.8f", lineterminator="\n",
    )
    (results_dir / "warning_selection_summary.json").write_text(
        json.dumps(selection_summary, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8",
    )
    return selection_summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--products", nargs="+", choices=(DAILY, HOURLY), default=[DAILY, HOURLY])
    parser.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    parser.add_argument("--n-jobs", type=int, default=N_THREADS)
    args = parser.parse_args()
    if args.n_jobs < 1 or args.n_jobs > 4:
        parser.error("--n-jobs must be between 1 and 4")

    with threadpool_limits(limits=args.n_jobs):
        summary = run_warning_comparison(
            tuple(args.products), results_dir=args.results_dir, n_jobs=args.n_jobs
        )
    print(json.dumps(summary, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
