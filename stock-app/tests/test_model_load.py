"""Model artifact integrity, schema, loading, and error-handling tests."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd
import pytest

from app.config import FEATURE_COLUMNS
from app.errors import ModelLoadError
from app.model import DirectionModel


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_packaged_model_matches_original_artifact_sha256() -> None:
    app_model = Path(__file__).resolve().parent.parent / "model" / "pooled_equity_model.json"
    orig_model = Path(__file__).resolve().parent.parent.parent / "pooled_equity_model.json"
    assert app_model.exists()
    if orig_model.exists():
        assert _sha256(app_model) == _sha256(orig_model)


def test_model_loads_with_exact_features_and_predicts_valid_scores() -> None:
    app_model = Path(__file__).resolve().parent.parent / "model" / "pooled_equity_model.json"
    model = DirectionModel.load_from_path(app_model)
    assert model.feature_names == FEATURE_COLUMNS

    row = pd.DataFrame(
        [[0.012, -0.021, 0.045, 0.004, -0.011, 0.016]],
        columns=list(FEATURE_COLUMNS),
    )
    up, down = model.predict_up_down_scores(row)
    assert 0.0 < up < 1.0
    assert 0.0 < down < 1.0
    assert up + down == pytest.approx(1.0, abs=1e-6)

    # Reordered columns must be rejected instead of silently mis-indexed.
    wrong_order = row[list(reversed(FEATURE_COLUMNS))]
    with pytest.raises(ModelLoadError):
        model.predict_up_down_scores(wrong_order)


def test_missing_and_corrupt_model_paths_raise_model_load_error(tmp_path: Path) -> None:
    missing = tmp_path / "does_not_exist.json"
    with pytest.raises(ModelLoadError):
        DirectionModel.load_from_path(missing)

    invalid_json = tmp_path / "broken.json"
    invalid_json.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(ModelLoadError):
        DirectionModel.load_from_path(invalid_json)

    wrong_schema = tmp_path / "wrong_features.json"
    wrong_schema.write_text(
        json.dumps({"learner": {"feature_names": ["return_1", "volume_vs_ma_20"]}}),
        encoding="utf-8",
    )
    with pytest.raises(ModelLoadError):
        DirectionModel.load_from_path(wrong_schema)

    wrong_objective = tmp_path / "wrong_objective.json"
    wrong_objective.write_text(
        json.dumps(
            {
                "learner": {
                    "feature_names": list(FEATURE_COLUMNS),
                    "objective": {"name": "reg:squarederror"},
                    "learner_model_param": {"num_feature": "6"},
                }
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ModelLoadError):
        DirectionModel.load_from_path(wrong_objective)


def test_model_header_metadata_matches_pooled_notebook() -> None:
    app_model = Path(__file__).resolve().parent.parent / "model" / "pooled_equity_model.json"
    raw = json.loads(app_model.read_text(encoding="utf-8"))
    learner = raw["learner"]
    assert raw["version"] == [3, 4, 1]
    assert learner["feature_names"] == list(FEATURE_COLUMNS)
    assert learner["objective"]["name"] == "binary:logistic"
    assert learner["learner_model_param"]["num_feature"] == "6"
    assert learner["gradient_booster"]["model"]["gbtree_model_param"]["num_trees"] == "300"
