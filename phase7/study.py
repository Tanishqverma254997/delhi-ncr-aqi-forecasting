"""Process locking and compatibility checks shared by Phase 7 study clients."""

from contextlib import contextmanager
import json
import math
import os
from pathlib import Path

import optuna

from .config import MAX_TRIALS_PER_PRODUCT, canonical_config_json, config_digest, diff_configs


@contextmanager
def study_lock(db_path: Path):
    """Hold a nonblocking OS lock for the lifetime of a study operation."""
    path = db_path.resolve().with_suffix(db_path.suffix + ".lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError(f"Phase 7 study is already in use or cannot be locked: {db_path}") from exc
        yield
    # Closing the handle releases the lock even after process termination. Keep the lock file.


@contextmanager
def open_storage(db_path: Path):
    # Optuna formats storage URLs internally, so escape literal braces in paths.
    path = db_path.resolve().as_posix().replace("{", "{{").replace("}", "}}")
    storage = optuna.storages.RDBStorage(url=f"sqlite:///{path}")
    try:
        yield storage
    finally:
        storage.remove_session()
        storage.engine.dispose()


def verify_study(study: optuna.Study, cfg: dict, *, initialize_empty: bool = False) -> list[optuna.trial.FrozenTrial]:
    """Validate both forms of the fingerprint before any checkpoint is reused."""
    if list(study.directions) != [optuna.study.StudyDirection.MINIMIZE]:
        raise ValueError(f"Incompatible optimization direction for {study.study_name}: {study.directions}")

    trials = study.get_trials(deepcopy=False)
    attrs = study.user_attrs
    expected_sha = config_digest(cfg)
    stored_sha = attrs.get("phase7_config_sha256")
    stored_json = attrs.get("phase7_config_json")
    if stored_json is not None:
        try:
            stored_cfg = json.loads(stored_json)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid stored Phase 7 configuration JSON for {study.study_name}") from exc
        if not isinstance(stored_cfg, dict) or config_digest(stored_cfg) != expected_sha:
            differing = diff_configs(cfg, stored_cfg) if isinstance(stored_cfg, dict) else ["config"]
            raise ValueError(f"Incompatible study configuration for {study.study_name}: {differing}")
    if stored_sha is not None and stored_sha != expected_sha:
        raise ValueError(f"Incompatible study configuration fingerprint for {study.study_name}")
    if stored_sha is None or stored_json is None:
        if trials or not initialize_empty:
            raise ValueError(f"Checkpoint {study.study_name} is missing configuration fingerprint metadata")
        if stored_json is None:
            study.set_user_attr("phase7_config_json", canonical_config_json(cfg))
        if stored_sha is None:
            study.set_user_attr("phase7_config_sha256", expected_sha)

    if len(trials) > MAX_TRIALS_PER_PRODUCT:
        raise ValueError(f"Checkpoint {study.study_name} exceeds the {MAX_TRIALS_PER_PRODUCT}-trial cap")
    for trial in trials:
        if trial.state == optuna.trial.TrialState.COMPLETE and (
            trial.value is None or not math.isfinite(trial.value)
        ):
            raise ValueError(f"Non-finite stored objective for {study.study_name} trial {trial.number}")
    return trials
