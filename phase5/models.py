"""Fixed, fold-local XGBoost fit and physical bounds for point forecasts."""

import numpy as np
import pandas as pd
from xgboost import XGBRegressor

from phase4.design import DAILY

CATEGORICAL = {"station_id", "season", "bulletin_season", "day_of_week", "bulletin_day_of_week"}


def encode_categories(training, validation):
    training, validation = training.copy(deep=False), validation.copy(deep=False)
    for column in training.columns:
        if column in CATEGORICAL:
            training[column] = training[column].astype("category").cat.remove_unused_categories()
            validation[column] = pd.Categorical(validation[column], dtype=training[column].dtype)
    return training, validation


def regression_estimator(name):
    return XGBRegressor(
        objective="reg:squarederror", tree_method="hist", device="cpu", n_jobs=2,
        enable_categorical=True, max_bin=128, random_state=42,
        n_estimators=160, learning_rate=0.05, reg_lambda=5,
        max_depth=2 if name == DAILY else 4,
        min_child_weight=8 if name == DAILY else 64,
    )


def xgboost_predictions(name, training, actual, validation):
    training, validation = encode_categories(training, validation)
    estimator = regression_estimator(name)
    estimator.fit(training, actual)
    return estimator.predict(training).astype(float), estimator.predict(validation).astype(float)


def constrain(name, predictions):
    return np.clip(predictions, 0, 500 if name == DAILY else None)
