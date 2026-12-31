"""The ER diagram in the docs matches the tables in the code."""

from __future__ import annotations

import runpy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_er_diagram_is_up_to_date() -> None:
    script = runpy.run_path(str(ROOT / "Other_Files" / "scripts" / "generate_er_diagram.py"))
    written = script["TARGET"].read_text(encoding="utf-8")
    assert written == script["render"](), "Run Other_Files/scripts/generate_er_diagram.py"
