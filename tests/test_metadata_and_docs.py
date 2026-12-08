# Version: 2026-12-08 - Kvalitetstester för hacs.json, README.md, LICENSE och svenska docstrings
"""Enhetstester som verifierar HACS-metadata, dokumentation, licens och kodkommentarer."""

from __future__ import annotations

import ast
import json
from pathlib import Path

from custom_components.nameday.const import INTEGRATION_VERSION

REPO_ROOT = Path(__file__).resolve().parents[1]
COMPONENT_DIR = REPO_ROOT / "custom_components" / "nameday"
TESTS_DIR = REPO_ROOT / "tests"


def test_hacs_json_readme_and_license() -> None:
    """Verifiera AC-1 och AC-15: hacs.json, svensk README.md med badge samt MIT-licens."""
    hacs_data = json.loads((REPO_ROOT / "hacs.json").read_text(encoding="utf-8"))
    assert hacs_data["name"] == "Namnsdag"
    assert hacs_data["render_readme"] is True
    assert hacs_data["homeassistant"] == "2026.10.0"

    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert f"version-{INTEGRATION_VERSION}-blue.svg" in readme
    assert "Dagens namnsdag" in readme
    assert "Morgondagens namnsdag" in readme
    assert "Svenska Dagar API" in readme
    assert "Abalin Nameday API" in readme

    license_text = (REPO_ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "MIT License" in license_text
    assert "Copyright (c) 2026 AlleHj" in license_text


def test_all_python_files_have_version_header_and_docstrings() -> None:
    """Verifiera AC-12: samtliga Python-filer har versionsstämpel och docstrings."""
    py_files = sorted(COMPONENT_DIR.glob("*.py")) + [
        p for p in sorted(TESTS_DIR.glob("*.py")) if p.name != "__init__.py"
    ]
    assert py_files

    for py_path in py_files:
        content = py_path.read_text(encoding="utf-8")
        first_line = content.splitlines()[0]
        assert first_line.startswith("# Version: 2026-"), (
            f"Filen {py_path} saknar giltig '# Version: YYYY-MM-DD - ...' på rad 1"
        )

        tree = ast.parse(content, filename=str(py_path))
        assert ast.get_docstring(tree), f"Modulen {py_path.name} saknar docstring"

        for node in ast.walk(tree):
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                assert ast.get_docstring(node), (
                    f"Klass/funktion '{node.name}' i {py_path.name} saknar docstring"
                )
