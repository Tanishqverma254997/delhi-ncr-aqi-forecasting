"""Frozen estimator fitting shared with the final trainer."""
import numpy as np
import pandas as pd
from xgboost import XGBRegressor
from phase4.baselines import ridge_pipeline
from .config import FrozenModelSpec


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
