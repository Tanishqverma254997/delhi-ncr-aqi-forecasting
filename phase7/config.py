"""Pre-declared search spaces, selection rules, and checkpoint configuration for Phase 7."""

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

from phase4.design import DAILY, HOURLY

ROOT = Path(__file__).resolve().parent
RESULTS_DIR = ROOT / "results_multi_tier"
STUDIES_DIR = RESULTS_DIR / "studies"

SCHEMA_VERSION = "phase7-v1"
SEED = 42
MAX_TRIALS_PER_PRODUCT = 12
N_STARTUP_TRIALS = 4
N_THREADS = 2
OPTIMIZATION_DELAY_HOURS = 3
EVALUATION_DELAYS = (3, 6)
VALIDATION_YEAR = 2024
QUARTERS = (1, 2, 3, 4)

SCORING_POPULATION_ID = "phase3b_labeled_2024"
EXPECTED_SCHEDULED = {DAILY: 366, HOURLY: 298_656}
EXPECTED_LABELED = {DAILY: 366, HOURLY: 281_788}

FEATURE_SETS = {
    DAILY: ("weather", "without_wind"),
    HOURLY: ("weather", "without_mixing"),
}
CHALLENGER_FEATURE_SET = {
    DAILY: "without_wind",
    HOURLY: "without_mixing",
}

FIXED_XGBOOST_PARAMS = {
    "objective": "reg:squarederror",
    "tree_method": "hist",
    "device": "cpu",
    "n_jobs": N_THREADS,
    "enable_categorical": True,
    "max_bin": 128,
    "random_state": SEED,
}

PHASE3B_REFERENCE_PARAMS = {
    DAILY: {
        "n_estimators": 160,
        "learning_rate": 0.05,
        "max_depth": 2,
        "min_child_weight": 8,
        "subsample": 1.0,
        "colsample_bytree": 1.0,
        "reg_lambda": 5.0,
    },
    HOURLY: {
        "n_estimators": 160,
        "learning_rate": 0.05,
        "max_depth": 4,
        "min_child_weight": 64,
        "subsample": 1.0,
        "colsample_bytree": 1.0,
        "reg_lambda": 5.0,
    },
}


@dataclass(frozen=True)
class ParamSpec:
    """Declarative specification for one Optuna hyperparameter."""

    kind: str  # "categorical", "int", or "float"
    choices: tuple = ()
    low: float | int | None = None
    high: float | int | None = None
    step: float | int | None = None
    log: bool = False
    rationale: str = ""

    def to_dict(self) -> dict:
        data = {"kind": self.kind, "rationale": self.rationale}
        if self.kind == "categorical":
            data["choices"] = list(self.choices)
        else:
            data["low"] = self.low
            data["high"] = self.high
            if self.step is not None:
                data["step"] = self.step
            if self.log:
                data["log"] = True
        return data

    def suggest(self, trial, name: str):
        if self.kind == "categorical":
            return trial.suggest_categorical(name, list(self.choices))
        if self.kind == "int":
            return trial.suggest_int(name, int(self.low), int(self.high), step=int(self.step or 1), log=self.log)
        if self.kind == "float":
            return trial.suggest_float(
                name,
                float(self.low),
                float(self.high),
                step=float(self.step) if self.step is not None else None,
                log=self.log,
            )
        raise ValueError(f"Unsupported parameter kind: {self.kind}")


SEARCH_SPACES: dict[str, dict[str, ParamSpec]] = {
    DAILY: {
        "feature_set": ParamSpec(
            kind="categorical",
            choices=FEATURE_SETS[DAILY],
            rationale="Compare full weather against Phase 3B wind-removal challenger (lower RMSE and 0 FP).",
        ),
        "max_depth": ParamSpec(
            kind="int",
            low=2,
            high=4,
            step=1,
            rationale="Keep trees shallow on 364-638 daily training rows to avoid memorizing individual days.",
        ),
        "min_child_weight": ParamSpec(
            kind="int",
            low=4,
            high=24,
            step=4,
            rationale="Prevent tiny day clusters from driving splits around the Phase 3B anchor of 8.",
        ),
        "learning_rate": ParamSpec(
            kind="float",
            low=0.02,
            high=0.10,
            log=True,
            rationale="Smooth boosting step sizes around 0.05 for small-sample stability.",
        ),
        "n_estimators": ParamSpec(
            kind="int",
            low=80,
            high=280,
            step=40,
            rationale="Bound tree count and CPU runtime around the Phase 3B baseline of 160 trees.",
        ),
        "subsample": ParamSpec(
            kind="float",
            low=0.7,
            high=1.0,
            step=0.1,
            rationale="Mild row subsampling to reduce variance across small daily folds.",
        ),
        "colsample_bytree": ParamSpec(
            kind="float",
            low=0.7,
            high=1.0,
            step=0.1,
            rationale="Feature subsampling to decorrelate overlapping pollution lags and weather summaries.",
        ),
        "reg_lambda": ParamSpec(
            kind="float",
            low=1.0,
            high=20.0,
            log=True,
            rationale="L2 leaf weight regularization around the Phase 3B anchor of 5.0.",
        ),
    },
    HOURLY: {
        "feature_set": ParamSpec(
            kind="categorical",
            choices=FEATURE_SETS[HOURLY],
            rationale="Compare full weather against Phase 3B mixing-removal challenger (MAE 36.19, fewer FPs).",
        ),
        "max_depth": ParamSpec(
            kind="int",
            low=3,
            high=6,
            step=1,
            rationale="Allow station x lead x weather interactions around depth 4 while bounding CPU cost.",
        ),
        "min_child_weight": ParamSpec(
            kind="int",
            low=32,
            high=192,
            step=32,
            rationale="Account for strong hourly/spatial autocorrelation around the Phase 3B anchor of 64.",
        ),
        "learning_rate": ParamSpec(
            kind="float",
            low=0.03,
            high=0.12,
            log=True,
            rationale="Shrinkage range around 0.05 suited to 303k-513k training rows.",
        ),
        "n_estimators": ParamSpec(
            kind="int",
            low=80,
            high=240,
            step=40,
            rationale="Cap histogram tree count around 160 to keep 4-fold trials CPU-efficient.",
        ),
        "subsample": ParamSpec(
            kind="float",
            low=0.7,
            high=1.0,
            step=0.1,
            rationale="Row subsampling to limit overfitting to single high-pollution multi-hour runs.",
        ),
        "colsample_bytree": ParamSpec(
            kind="float",
            low=0.7,
            high=1.0,
            step=0.1,
            rationale="Column subsampling across correlated 24h pollutant means and meteorological predictors.",
        ),
        "reg_lambda": ParamSpec(
            kind="float",
            low=1.0,
            high=20.0,
            log=True,
            rationale="L2 leaf penalty around 5.0 to stabilize leaf estimates in sparse tail bins.",
        ),
    },
}

# Pre-declared model retention gate: avoid trading verified stability for noisy <1% development gains.
RETENTION_RULE = {
    "min_relative_mae_improvement": 0.01,  # >= 1.0% reduction vs fixed Phase 3B full-weather XGBoost
    "max_relative_rmse_degradation": 0.02,  # do not inflate overall RMSE by > 2.0%
    "min_quarters_improved": 2,  # must improve MAE in at least 2 of 4 validation quarters
}

# Pre-declared warning selection criteria: fixed physical thresholds, no 2024 cutoff tuning.
WARNING_CRITERIA = {
    "thresholds": {DAILY: 400.0, HOURLY: 250.0},
    "max_false_positive_rate": 0.05,
    "min_precision": 0.50,
    "primary_rank_metric": "f1",
    "secondary_rank_metrics": ("episode_recall", "onset_recall", "recall"),
    "allow_2024_threshold_tuning": False,
}

# Published Phase 3B overall metrics (delay=3h, phase3b_labeled_2024 population) for regression checks.
PUBLISHED_PHASE3B_OVERALL = {
    (DAILY, "weather", "ridge"): {"mae": 27.04596149, "recall": 0.76470588, "fp": 5},
    (DAILY, "weather", "xgboost"): {"mae": 25.23878562, "recall": 0.29411765, "fp": 1},
    (DAILY, "weather", "weighted_xgboost"): {"mae": 25.63059875, "recall": 0.41176471, "fp": 2},
    (DAILY, "without_wind", "xgboost"): {"mae": 25.31486240, "recall": 0.41176471, "fp": 0},
    (HOURLY, "weather", "ridge"): {"mae": 39.88906019, "recall": 0.43931366, "fp": 7713},
    (HOURLY, "weather", "xgboost"): {"mae": 36.28713523, "recall": 0.48210792, "fp": 7884},
    (HOURLY, "weather", "weighted_xgboost"): {"mae": 37.36560489, "recall": 0.60315455, "fp": 12635},
    (HOURLY, "without_mixing", "xgboost"): {"mae": 36.18805512, "recall": 0.46768014, "fp": 6884},
}


def study_name_for(product: str) -> str:
    if product not in SEARCH_SPACES:
        raise ValueError(f"Unsupported product: {product}")
    return f"phase7_{product}_v1"


def study_db_path(product: str, studies_dir: Path = STUDIES_DIR) -> Path:
    if product not in SEARCH_SPACES:
        raise ValueError(f"Unsupported product: {product}")
    return studies_dir / f"{product}.sqlite3"


def reference_trial_params(product: str, feature_set: str) -> dict:
    if feature_set not in FEATURE_SETS[product]:
        raise ValueError(f"Unsupported feature_set {feature_set!r} for {product}")
    return {"feature_set": feature_set, **PHASE3B_REFERENCE_PARAMS[product]}


def split_trial_params(params: dict) -> tuple[str, dict]:
    feature_set = params["feature_set"]
    xgb_params = {k: v for k, v in params.items() if k != "feature_set"}
    return feature_set, {**FIXED_XGBOOST_PARAMS, **xgb_params}


def study_config_payload(
    product: str,
    *,
    delay_hours: int = OPTIMIZATION_DELAY_HOURS,
    seed: int = SEED,
    source_digests: dict | None = None,
    n_startup_trials: int = N_STARTUP_TRIALS,
) -> dict:
    """Build the canonical study compatibility configuration payload."""
    if product not in SEARCH_SPACES:
        raise ValueError(f"Unsupported product: {product}")
    return {
        "schema_version": SCHEMA_VERSION,
        "study_name": study_name_for(product),
        "product": product,
        "delay_hours": int(delay_hours),
        "validation_year": VALIDATION_YEAR,
        "quarters": list(QUARTERS),
        "objective_metric": "overall_mae",
        "direction": "minimize",
        "scoring_population_id": SCORING_POPULATION_ID,
        "expected_scheduled": EXPECTED_SCHEDULED[product],
        "expected_labeled": EXPECTED_LABELED[product],
        "seed": int(seed),
        "sampler": {
            "name": "TPESampler",
            "n_startup_trials": int(n_startup_trials),
            "multivariate": False,
        },
        "max_trials_cap": MAX_TRIALS_PER_PRODUCT,
        "fixed_xgboost_params": FIXED_XGBOOST_PARAMS,
        "search_space": {k: spec.to_dict() for k, spec in SEARCH_SPACES[product].items()},
        "retention_rule": RETENTION_RULE,
        "source_digests": dict(sorted((source_digests or {}).items())),
    }


def canonical_config_json(payload: dict) -> str:
    return json.dumps(payload, indent=2, sort_keys=True)


def config_digest(payload: dict) -> str:
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def diff_configs(expected: dict, actual: dict) -> list[str]:
    """Return top-level field differences between two canonical study configs."""
    keys = sorted(set(expected) | set(actual))
    return [k for k in keys if expected.get(k) != actual.get(k)]
