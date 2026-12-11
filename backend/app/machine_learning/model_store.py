"""Trusted local Joblib artifact with checked metadata and atomic replacement."""

import hashlib
import os
import tempfile
from pathlib import Path

import joblib
import numpy as np
import sklearn
from pydantic import ValidationError
from sklearn.ensemble import IsolationForest

from app.core.config import Settings
from app.schemas.machine_learning import ModelMetadata, ModelState, ModelStatus
from app.schemas.processing import FEATURE_SCHEMA_VERSION, ML_FEATURE_COLUMNS

MODEL_FILE = "isolation_forest.joblib"
METADATA_FILE = "isolation_forest.metadata.json"


def _hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def save_model(model: IsolationForest, metadata: ModelMetadata, directory: Path) -> ModelMetadata:
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=directory, suffix=".joblib", delete=False) as stream:
        temp_model = Path(stream.name)
    with tempfile.NamedTemporaryFile(dir=directory, suffix=".json", delete=False) as stream:
        temp_meta = Path(stream.name)
    try:
        joblib.dump(model, temp_model)
        saved = metadata.model_copy(update={"artifact_sha256": _hash(temp_model)})
        temp_meta.write_text(saved.model_dump_json(indent=2), encoding="utf-8")
        os.replace(temp_model, directory / MODEL_FILE)
        os.replace(temp_meta, directory / METADATA_FILE)
        return saved
    finally:
        temp_model.unlink(missing_ok=True)
        temp_meta.unlink(missing_ok=True)


class ModelStore:
    def __init__(self, config: Settings):
        self.directory = config.model_directory
        self.model: IsolationForest | None = None
        self.metadata: ModelMetadata | None = None
        self.state = ModelState.NOT_TRAINED
        self.reason: str | None = "Run the documented demonstration training command"

    def load(self) -> None:
        self.model = None
        self.metadata = None
        model_path = self.directory / MODEL_FILE
        metadata_path = self.directory / METADATA_FILE
        if not model_path.exists() and not metadata_path.exists():
            self.state, self.reason = ModelState.NOT_TRAINED, "Run the documented demonstration training command"
            return
        if not model_path.exists() or not metadata_path.exists():
            self.state, self.reason = ModelState.LOAD_ERROR, "Model artifact or metadata is missing"
            return
        try:
            metadata = ModelMetadata.model_validate_json(metadata_path.read_text(encoding="utf-8"))
        except (ValidationError, OSError, ValueError) as exc:
            self.state, self.reason = ModelState.LOAD_ERROR, f"Invalid model metadata: {type(exc).__name__}"
            return
        if (metadata.feature_schema_version != FEATURE_SCHEMA_VERSION or
            tuple(metadata.feature_names) != ML_FEATURE_COLUMNS or metadata.feature_count != 10 or
            set(metadata.reference) != set(ML_FEATURE_COLUMNS) or
            metadata.applicability != "SIMULATED" or metadata.training_provenance != "SYNTHETIC_DEMONSTRATION" or
            metadata.library_versions.get("scikit_learn", "").split(".")[:2] != sklearn.__version__.split(".")[:2] or
            metadata.library_versions.get("numpy", "").split(".")[:2] != np.__version__.split(".")[:2]):
            self.state, self.reason = ModelState.INCOMPATIBLE, "Feature contract, source, or library version is incompatible"
            return
        try:
            if _hash(model_path) != metadata.artifact_sha256:
                self.state, self.reason = ModelState.INCOMPATIBLE, "Model artifact does not match metadata checksum"
                return
        except OSError as exc:
            self.state, self.reason = ModelState.LOAD_ERROR, f"Could not read model artifact: {type(exc).__name__}"
            return
        try:
            # Only this fixed application-owned path is loaded; never accept an upload or URL.
            model = joblib.load(model_path)
            if not isinstance(model, IsolationForest) or model.n_features_in_ != 10:
                raise ValueError("Unexpected model type or feature count")
        except Exception as exc:
            self.state, self.reason = ModelState.LOAD_ERROR, f"Could not load trusted model artifact: {type(exc).__name__}"
            return
        self.model, self.metadata = model, metadata
        self.state, self.reason = ModelState.READY, None

    def status(self) -> ModelStatus:
        meta = self.metadata
        return ModelStatus(state=self.state, available=self.state == ModelState.READY, reason=self.reason,
            model_id=meta.model_id if meta else None, model_version=meta.model_version if meta else None,
            algorithm=meta.algorithm if meta else None, trained_at=meta.trained_at if meta else None,
            training_provenance=meta.training_provenance if meta else None,
            applicability=meta.applicability if meta else None, feature_count=meta.feature_count if meta else None,
            feature_schema_version=meta.feature_schema_version if meta else None,
            training_window_count=meta.training_window_count if meta else None)
