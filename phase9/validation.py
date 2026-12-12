"""Checks shared by development explanations and final fitting."""
import numpy as np
import pandas as pd

from phase4.design import DAILY, END
from phase7.data import load_development_weather_frame
from phase8.evaluate import BOUNDARY, training_rows, versions
from .integrity import EVIDENCE, ROOT, require_evidence, verify


def preflight():
    frozen = verify()
    require_evidence(frozen)
    if versions() != frozen["software"]:
        raise ValueError(f"Frozen software required: {frozen['software']}")
    return frozen


def validated_training(product, delay, frozen):
    frame, _, sources = load_development_weather_frame(product, delay)
    config = frozen["products"][product]
    if sources != config["sources"][str(delay)]:
        raise ValueError("Training release provenance mismatch")
    rows = training_rows(frame, product, delay)
    last_issue = rows.issue_time_utc.max()
    last_end = frame.loc[frame.issue_time_utc.eq(last_issue), END[product]].max()
    available = last_end + pd.Timedelta(hours=24 if product == DAILY else delay)
    expected = config["training"][str(delay)]
    if (len(rows) != expected["rows"] or last_end != pd.Timestamp(expected["last_group_end"])
            or available != pd.Timestamp(expected["last_group_available"]) or available > BOUNDARY):
        raise ValueError("Frozen training population or availability mismatch")
    return rows


def check_parity(spec, delay, predictions):
    # The shortlist contains the tuned daily point candidate. The other three
    # have frozen, fixed-candidate scores in the warning study.
    name = "warning_baseline_comparison.csv"
    candidate = {"daily_point": "optuna_best_trial_11", "daily_warning": "weather_ridge",
                 "hourly_point": "weather_xgboost",
                 "hourly_warning": "without_mixing_weighted_xgboost"}[spec.model_key]
    if spec.model_key == "daily_point":
        name = "shortlist_metrics.csv"
    path = EVIDENCE / name
    if not path.exists():
        path = ROOT / "phase7/results" / name
    table = pd.read_csv(path)
    match = table.loc[(table["product"] == spec.product) & (table.delay_hours == delay)
                      & (table.candidate_id == candidate) & (table.breakdown == "overall")
                      & (table["group"] == "all")]
    if len(match) != 1:
        raise ValueError(f"Missing or ambiguous development reference: {candidate}")
    expected = match.iloc[0]
    actual = predictions.actual.to_numpy(dtype=float)
    pred = predictions.clipped_prediction.to_numpy(dtype=float)
    if not np.isfinite(pred).all() or np.isinf(actual).any():
        raise ValueError("Invalid development predictions or outcomes")
    mask = np.isfinite(actual)
    error = pred[mask] - actual[mask]
    positive = actual[mask] > spec.threshold
    alert = pred[mask] > spec.threshold
    counts = dict(scheduled=len(pred), scored=len(error), tp=sum(alert & positive),
                  fp=sum(alert & ~positive), tn=sum(~alert & ~positive), fn=sum(~alert & positive))
    if any(expected[k] != v for k, v in counts.items()) or not np.allclose(
        [np.mean(abs(error)), np.sqrt(np.mean(error**2))],
        [expected.mae, expected.rmse], rtol=0, atol=1e-6
    ):
        raise ValueError(f"Phase 7 prediction parity failed: {candidate}, delay {delay}")


def require_aligned(left, right):
    keys = ["issue_utc", "station_id", "target_start_ist"]
    columns = [*keys, "horizon", "quarter", "actual"]
    if (left.duplicated(keys).any() or left[keys].isna().any().any()
            or not left[columns].reset_index(drop=True).equals(right[columns].reset_index(drop=True))):
        raise ValueError("Forecast identity, order or outcome mismatch")
