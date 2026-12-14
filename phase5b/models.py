"""A fixed weighting experiment and a small binary classifier."""

import numpy as np
from xgboost import XGBClassifier

from phase4.design import DAILY
from phase5.models import constrain, encode_categories, regression_estimator

SEVERE_WEIGHT = 2.0


def point_forecasts(name, training, actual, validation, severe):
    training, validation = encode_categories(training, validation)
    baseline = regression_estimator(name).fit(training, actual)
    weighted = regression_estimator(name).fit(
        training, actual, sample_weight=np.where(severe, SEVERE_WEIGHT, 1.0),
    )
    return baseline.predict(validation).astype(float), constrain(
        name, weighted.predict(validation).astype(float),
    )


def severe_estimator(name):
    return XGBClassifier(
        objective="binary:logistic", tree_method="hist", device="cpu", n_jobs=2,
        enable_categorical=True, max_bin=128, random_state=42,
        n_estimators=80, learning_rate=0.05, reg_lambda=5,
        max_depth=2 if name == DAILY else 3,
        min_child_weight=2 if name == DAILY else 16,
    )


def severe_probabilities(name, training, severe, validation):
    if not severe.any() or severe.all():
        raise ValueError("Classifier training requires severe and non-severe labels")
    training, validation = encode_categories(training, validation)
    classifier = severe_estimator(name)
    classifier.fit(training, severe.astype(int))
    return classifier.predict_proba(validation)[:, 1].astype(float)
