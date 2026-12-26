"""Validation tests for the cleaned research notebook and original file preservation."""

from __future__ import annotations

import ast
import json
from pathlib import Path

from app.config import FEATURE_COLUMNS


def test_clean_research_notebook_structure_and_preserved_results() -> None:
    app_root = Path(__file__).resolve().parent.parent
    clean_path = app_root / "pooled-equity-research.ipynb"
    orig_path = app_root.parent / "pooled-equity-research-draft.ipynb"

    assert clean_path.exists(), "Clean notebook missing from stock-app/"
    clean_nb = json.loads(clean_path.read_text(encoding="utf-8"))
    assert clean_nb["nbformat"] == 4
    assert len(clean_nb["cells"]) == 4

    intro, env_cell, proto_cell, pooled_cell = clean_nb["cells"]
    assert intro["cell_type"] == "markdown"
    assert "50.0%" in intro["source"]
    assert "51.38%" in intro["source"]
    assert "49.8%" in intro["source"]
    assert "51.68%" in intro["source"]
    assert "XAGUSD" in intro["source"]

    for code_cell in (env_cell, proto_cell, pooled_cell):
        assert code_cell["cell_type"] == "code"
        assert "%%writefile" not in code_cell["source"]
        assert "render_template_string" not in code_cell["source"]
        ast.parse(code_cell["source"])

    pooled_out = "".join(o.get("text", "") for o in pooled_cell.get("outputs", []))
    assert "seen symbols, future dates rows 2968 accuracy 0.5" in pooled_out
    assert "0.5138140161725068" in pooled_out
    assert "unseen symbols, future dates rows 1484 accuracy 0.49797843665768193" in pooled_out
    assert "Refit rows: 10862 through 2026-12-23" in pooled_out

    # Ensure exact feature list in pooled training cell matches app FEATURE_COLUMNS.
    expected_cols_literal = (
        'cols = ["return_1", "return_5", "return_20", '
        '"close_vs_ma_5", "close_vs_ma_20", "volatility_20"]'
    )
    assert expected_cols_literal in pooled_cell["source"]
    assert list(FEATURE_COLUMNS) == [
        "return_1",
        "return_5",
        "return_20",
        "close_vs_ma_5",
        "close_vs_ma_20",
        "volatility_20",
    ]

    if orig_path.exists():
        orig_nb = json.loads(orig_path.read_text(encoding="utf-8"))
        assert len(orig_nb["cells"]) == 4
        assert "%%writefile" in orig_nb["cells"][3]["source"]
        assert orig_nb["cells"][3].get("execution_count") is None
        for idx, retained in enumerate((env_cell, proto_cell, pooled_cell)):
            assert retained["source"] == orig_nb["cells"][idx]["source"]
            assert retained["outputs"] == orig_nb["cells"][idx]["outputs"]
            assert retained["execution_count"] == orig_nb["cells"][idx]["execution_count"]
