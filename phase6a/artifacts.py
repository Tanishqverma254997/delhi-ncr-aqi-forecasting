"""Publish and load versioned bundles of trusted local estimators."""

from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from platform import python_version
from tempfile import TemporaryDirectory

import joblib

from phase2.common import ROOT, digest
from .contracts import DemoManifest, Manifest, Product

ARTIFACT_ROOT = ROOT / "data/serving/phase6a"
ESTIMATORS = "estimators.joblib"
METADATA = "manifest.json"


def runtime_versions():
    packages = ("joblib", "numpy", "pandas", "scipy", "scikit-learn", "pyarrow", "tzdata")
    try:
        xgboost_version = version("xgboost")
    except PackageNotFoundError:
        xgboost_version = version("xgboost-cpu")
    return {"python": python_version(), "xgboost": xgboost_version,
            **{name: version(name) for name in packages}}


@dataclass(frozen=True)
class Bundle:
    manifest: Manifest | DemoManifest
    regressor: object
    classifier: object | None = None


def publish_bundle(destination: Path, metadata: dict, regressor, classifier=None):
    """Stage every file before publishing the directory on the same filesystem."""
    if destination.exists():
        raise FileExistsError(f"Artifact version already exists: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".build-", dir=destination.parent) as scratch:
        stage = Path(scratch) / "artifact"
        stage.mkdir()
        payload = stage / ESTIMATORS
        joblib.dump({"regressor": regressor, "classifier": classifier}, payload, compress=3)
        manifest = Manifest.model_validate(metadata | {"estimator_sha256": digest(payload)})
        (stage / METADATA).write_text(manifest.model_dump_json(indent=2) + "\n", encoding="utf-8")
        stage.rename(destination)


def load_bundle(directory: Path, product: Product) -> Bundle:
    manifest = Manifest.model_validate_json((directory / METADATA).read_bytes())
    if manifest.product != product:
        raise ValueError("Artifact does not match the endpoint product")
    if manifest.versions != runtime_versions():
        raise ValueError("Artifact requires the pinned training runtime")
    payload = directory / ESTIMATORS
    if digest(payload) != manifest.estimator_sha256:
        raise ValueError("Estimator checksum mismatch")
    # Joblib is pickle-based. This path must point to an operator-owned bundle.
    models = joblib.load(payload)
    regressor, classifier = models["regressor"], models["classifier"]
    if not callable(getattr(regressor, "predict", None)):
        raise ValueError("Artifact has no point regressor")
    if ((classifier is None) != (manifest.classifier_config is None)
            or (classifier is not None and not callable(getattr(classifier, "predict_proba", None)))):
        raise ValueError("Artifact classifier and metadata disagree")
    return Bundle(manifest, regressor, classifier)
