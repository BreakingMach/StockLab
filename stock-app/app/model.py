"""XGBoost pooled equity model loader and inference wrapper."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from threading import Lock

from app.config import FEATURE_COLUMNS
from app.errors import ModelLoadError


class DirectionModel:
    """Loads pooled_equity_model.json and validates feature schema on load and predict."""

    def __init__(self, classifier: XGBClassifier, model_path: Path) -> None:
        self._classifier = classifier
        self.model_path = model_path
        self.feature_names = tuple(FEATURE_COLUMNS)

    @classmethod
    def load_from_path(cls, model_path: Path) -> "DirectionModel":
        """Load and strictly verify the serialized XGBoost classifier JSON."""
        if not model_path.exists() or not model_path.is_file():
            raise ModelLoadError(
                f"Model artifact not found at {model_path}."
            )

        try:
            raw = json.loads(model_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise ModelLoadError(
                f"Model file at {model_path} is not valid UTF-8 JSON."
            ) from exc

        learner = raw.get("learner") if isinstance(raw, dict) else None
        json_features = learner.get("feature_names") if isinstance(learner, dict) else None
        if json_features != list(FEATURE_COLUMNS):
            raise ModelLoadError(
                "Model feature schema mismatch in JSON header: "
                f"expected {list(FEATURE_COLUMNS)}, found {json_features}."
            )

        objective = learner.get("objective") if isinstance(learner, dict) else None
        obj_name = objective.get("name") if isinstance(objective, dict) else None
        if obj_name != "binary:logistic":
            raise ModelLoadError(
                f"Unexpected model objective: expected 'binary:logistic', found {obj_name!r}."
            )

        model_param = (
            learner.get("learner_model_param") if isinstance(learner, dict) else None
        )
        num_feature = (
            model_param.get("num_feature") if isinstance(model_param, dict) else None
        )
        if str(num_feature) != str(len(FEATURE_COLUMNS)):
            raise ModelLoadError(
                f"Model num_feature mismatch: expected {len(FEATURE_COLUMNS)}, found {num_feature!r}."
            )

        try:
            from xgboost import XGBClassifier
            classifier = XGBClassifier()
            classifier.load_model(str(model_path))
        except Exception as exc:
            raise ModelLoadError(
                f"XGBoost failed to load model artifact from {model_path}."
            ) from exc

        loaded_features = list(getattr(classifier, "feature_names_in_", []))
        if loaded_features != list(FEATURE_COLUMNS):
            raise ModelLoadError(
                "Loaded classifier feature_names_in_ mismatch: "
                f"expected {list(FEATURE_COLUMNS)}, found {loaded_features}."
            )

        loaded_classes = list(getattr(classifier, "classes_", []))
        if loaded_classes != [0, 1]:
            raise ModelLoadError(
                f"Loaded classifier classes_ mismatch: expected [0, 1], found {loaded_classes}."
            )

        return cls(classifier=classifier, model_path=model_path)

    def predict_up_down_scores(self, feature_row: pd.DataFrame) -> tuple[float, float]:
        """Return raw uncalibrated (up_score, unchanged_or_down_score) for 1 feature row."""
        if list(feature_row.columns) != list(FEATURE_COLUMNS):
            raise ModelLoadError(
                f"Feature order mismatch at inference: expected {list(FEATURE_COLUMNS)}, "
                f"got {list(feature_row.columns)}."
            )
        if len(feature_row) != 1:
            raise ValueError(f"Expected exactly 1 row for scoring, got {len(feature_row)}.")

        proba = self._classifier.predict_proba(feature_row)
        up_score = float(proba[0, 1])
        down_score = float(proba[0, 0])
        if not (np.isfinite(up_score) and np.isfinite(down_score)):
            raise ModelLoadError("Model returned non-finite score output.")

        return up_score, down_score


class LazyDirection:
    def __init__(self, path):
        if not path.is_file():
            raise ModelLoadError("Missing legacy model")
        self.model_path = path
        self.lock = Lock()
        self.model = None

    def predict_up_down_scores(self, feature_row):
        with self.lock:
            if self.model is None:
                self.model = DirectionModel.load_from_path(self.model_path)
        return self.model.predict_up_down_scores(feature_row)
