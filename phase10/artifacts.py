"""Portable, non-executable model bundles. Trust the externally pinned manifest digest."""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from xgboost import XGBRegressor

from phase5.models import CATEGORICAL, constrain
from phase6a.artifacts import runtime_versions
from phase9.config import load_frozen_models
from phase9.integrity import FREEZE, verify


def runtime():
    versions = runtime_versions()
    return {name: versions[name] for name in
            ("python", "numpy", "pandas", "scipy", "scikit-learn", "xgboost", "pyarrow")}


def write_json(path, obj):
    path.write_bytes(json.dumps(obj, indent=2, allow_nan=False, sort_keys=True).encode())


def ridge_state(estimator):
    encoder, ridge = estimator
    (_, numeric, names), (_, onehot, categorical) = encoder.transformers_[:2]
    imputer, scaler = numeric
    return dict(numeric=names, categorical=categorical, median=imputer.statistics_.tolist(),
                mean=scaler.mean_.tolist(), scale=scaler.scale_.tolist(),
                levels=[v.tolist() for v in onehot.categories_],
                coefficients=ridge.coef_.tolist(), intercept=float(ridge.intercept_))


def ridge_predict(state, frame):
    numeric = frame[state["numeric"]].to_numpy(dtype=float, na_value=np.nan)
    filled = np.where(np.isnan(numeric), state["median"], numeric)
    parts = [(filled - state["mean"]) / state["scale"]]
    for col, levels in zip(state["categorical"], state["levels"], strict=True):
        parts.append(np.column_stack([frame[col].eq(v).fillna(False) for v in levels]).astype(float))
    return np.hstack(parts) @ state["coefficients"] + state["intercept"]


@dataclass
class Predictor:
    spec: object
    estimator: object
    categories: dict
    category_dtypes: dict

    def predict(self, frame):
        if list(frame.columns) != list(self.spec.features) or frame.empty:
            raise ValueError("Wrong feature order or empty batch")
        inputs = frame.copy(deep=False)
        for name, levels in self.categories.items():
            inputs[name] = pd.Categorical(frame[name], categories=pd.Index(
                levels, dtype=self.category_dtypes.get(name)))
        numeric = inputs.drop(columns=list(self.categories))
        if any(not pd.api.types.is_numeric_dtype(t) for t in numeric.dtypes) or np.isinf(
                numeric.to_numpy(dtype=float, na_value=np.nan)).any():
            raise ValueError("Invalid numeric input")
        if self.spec.family == "ridge":
            raw = ridge_predict(self.estimator, inputs)
        else:
            raw = self.estimator.predict(inputs).astype(float)
        if raw.shape != (len(inputs),) or not np.isfinite(raw).all():
            raise ValueError("Invalid prediction")
        return constrain(self.spec.product, raw)


def read_pinned(path, expected):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Invalid artifact path {path.name}")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"Checksum mismatch for {path.name}")
    return data


def load_release(directory: Path, expected_sha: str, *, synthetic_test=False):
    frozen = verify()
    manifest = json.loads(read_pinned(directory / "manifest.json", expected_sha))
    if (manifest["format"] != 1 or manifest["freeze"] != FREEZE
            or manifest["origin"] != ("synthetic_test" if synthetic_test else "frozen_development")
            or manifest["runtime"] != runtime()):
        raise ValueError("Incompatible model release")
    if not synthetic_test and any(frozen["software"][k] != v for k, v in runtime().items()):
        raise ValueError("Serving runtime differs from frozen training")
    if not synthetic_test and (manifest["training_software"] != frozen["software"]
                               or manifest["cutoff"] != frozen["first_issue"]
                               or manifest["evidence"] != frozen["evidence_sha256"]):
        raise ValueError("Invalid training provenance")
    models = {}
    for key, spec in load_frozen_models().items():
        for delay in (3, 6):
            name = f"{key}_{delay}h"
            entry = manifest["models"][name]
            product = frozen["products"][spec.product]
            if (entry["features"] != list(spec.features) or entry["family"] != spec.family
                    or entry["delay"] != delay or entry["threshold"] != spec.threshold
                    or entry["weight"] != spec.severe_weight):
                raise ValueError("Incompatible frozen model schema")
            if not synthetic_test and (entry["training"] != product["training"][str(delay)]
                                       or entry["sources"] != product["sources"][str(delay)]):
                raise ValueError("Training provenance mismatch")
            ridge = spec.family == "ridge"
            payload = read_pinned(directory / (name + (".json" if ridge else ".ubj")), entry["sha256"])
            categories = entry["categories"]
            if set(categories) != set(spec.features) & CATEGORICAL:
                raise ValueError("Incorrect categorical schema")
            dtypes = entry["category_dtypes"]
            if set(dtypes) != (set() if ridge else set(categories)):
                raise ValueError("Missing categorical types")
            for column, levels in categories.items():
                index = pd.Index(levels, dtype=dtypes.get(column))
                if index.empty or not index.is_unique or index.hasnans or index.tolist() != levels:
                    raise ValueError("Invalid category levels")
            if ridge:
                estimator = json.loads(payload)
                width = len(estimator["numeric"])
                for field in ("median", "mean", "scale", "coefficients"):
                    count = width + (sum(map(len, categories.values())) if field == "coefficients" else 0)
                    values = np.asarray(estimator[field], dtype=float)
                    if (values.shape != (count,) or not np.isfinite(values).all()
                            or (field == "scale" and (values <= 0).any())):
                        raise ValueError("Invalid Ridge state")
                if not np.isfinite(float(estimator["intercept"])):
                    raise ValueError("Invalid Ridge intercept")
                if (estimator["numeric"] != [c for c in spec.features if c not in categories]
                        or estimator["categorical"] != [c for c in spec.features if c in categories]
                        or estimator["levels"] != [categories[c] for c in estimator["categorical"]]):
                    raise ValueError("Ridge schema mismatch")
            else:
                estimator = XGBRegressor(n_jobs=2)
                estimator.load_model(bytearray(payload))
                if estimator.get_booster().feature_names != list(spec.features):
                    raise ValueError("XGBoost schema mismatch")
            models[key, delay] = Predictor(spec, estimator, categories, dtypes)
    if len(manifest["models"]) != len(models):
        raise ValueError("Unexpected model inventory")
    return manifest, models
