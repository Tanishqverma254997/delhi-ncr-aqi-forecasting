"""Train the frozen final models with verified 2023–24 sources only."""
import argparse
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import numpy as np
from threadpoolctl import threadpool_limits

from phase4.design import DAILY, HOURLY, TARGET
from phase5.models import constrain, encode_categories
from phase9.config import load_frozen_models
from phase9.fitting import fit_frozen_estimator
from phase9.integrity import FREEZE, ROOT, digest
from phase9.validation import preflight, validated_training
from .artifacts import load_release, ridge_state, runtime, write_json


def save_model(stage, name, spec, train, delay):
    inputs = train[list(spec.features)]
    target = train[TARGET[spec.product]].to_numpy(dtype=float)
    ridge = spec.family == "ridge"
    if not ridge:
        inputs, _ = encode_categories(inputs, inputs.iloc[:0])
    fitted = fit_frozen_estimator(spec, inputs, target)
    if ridge:
        path = stage / (name + ".json")
        state = ridge_state(fitted)
        write_json(path, state)
        categories = dict(zip(state["categorical"], state["levels"], strict=True))
    else:
        path = stage / (name + ".ubj")
        fitted.save_model(path)
        categories = {c: inputs[c].cat.categories.tolist() for c in inputs.select_dtypes("category")}
    sample = inputs.iloc[np.linspace(0, len(inputs) - 1, min(256, len(inputs)), dtype=int)].copy()
    expected = constrain(spec.product, fitted.predict(sample).astype(float))
    dtypes = {} if ridge else {c: str(inputs[c].cat.categories.dtype) for c in categories}
    entry = dict(category_dtypes=dtypes, features=list(spec.features), categories=categories, delay=delay, family=spec.family,
                 weight=spec.severe_weight, threshold=spec.threshold, sha256=digest(path))
    return entry, sample, expected


def publish(destination, *, synthetic_frames=None):
    test = synthetic_frames is not None
    if test and not destination.name.startswith("synthetic-test-"):
        raise ValueError("Synthetic fixtures require a synthetic-test- destination")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", destination.name):
        raise ValueError("Invalid version")
    if destination.exists():
        raise FileExistsError(destination)
    frozen = None if test else preflight()
    specs = load_frozen_models()
    manifest = dict(format=1, version=destination.name, freeze=FREEZE, runtime=runtime(),
                    origin="synthetic_test" if test else "frozen_development", models={})
    if not test:
        manifest.update(training_software=frozen["software"], cutoff=frozen["first_issue"],
                        evidence=frozen["evidence_sha256"])
    destination.parent.mkdir(parents=True, exist_ok=True)
    checks = {}
    with TemporaryDirectory(dir=destination.parent) as scratch, threadpool_limits(limits=2):
        stage = Path(scratch) / "release"
        stage.mkdir()
        for product in (DAILY, HOURLY):
            for delay in (3, 6):
                train = synthetic_frames[product] if test else validated_training(product, delay, frozen)
                for key, spec in specs.items():
                    if product != spec.product:
                        continue
                    name = f"{key}_{delay}h"
                    entry, sample, expected = save_model(stage, name, spec, train, delay)
                    if not test:
                        config = frozen["products"][product]
                        entry.update(training=config["training"][str(delay)], sources=config["sources"][str(delay)])
                    manifest["models"][name] = entry
                    checks[key, delay] = sample, expected
                del train
        path = stage / "manifest.json"
        write_json(path, manifest)
        receipt = digest(path)
        _, loaded = load_release(stage, receipt, synthetic_test=test)
        for key, (sample, expected) in checks.items():
            got = loaded[key].predict(sample)
            np.testing.assert_allclose(got, expected, atol=1e-6, rtol=0)
            threshold = loaded[key].spec.threshold
            np.testing.assert_array_equal(got > threshold, expected > threshold)
        stage.rename(destination)
    return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    args = parser.parse_args()
    if Path(args.version).name != args.version:
        parser.error("Version must be one directory name")
    print(publish(ROOT / "data/serving/phase10" / args.version))
