"""Non-code nomination is proximity-only and never claims impact."""

from __future__ import annotations

from pathlib import Path

from test_structural_locality import _codemap, _write


def test_noncode_verifiers_nominate_co_located_tests(tmp_path: Path) -> None:
    _write(tmp_path, "templates/plans/demo/plan.yml", "name: demo\n")
    _write(tmp_path, "templates/plans/test_demo.py", "def test_demo():\n    pass\n")
    _write(tmp_path, "templates/test_shared.py", "def test_shared():\n    pass\n")
    with _codemap(tmp_path) as cm:
        nominated = cm.structure.noncode_verifiers("templates/plans/demo/plan.yml")
    assert [(row["path"], row["directory_depth"]) for row in nominated] == [
        ("templates/plans/test_demo.py", 1),
        ("templates/test_shared.py", 2),
    ]
    assert all(row["qualification"] == "proximity-only" for row in nominated)


def test_noncode_verifiers_reach_sibling_tests_directory(tmp_path: Path) -> None:
    _write(tmp_path, "docs/guide.md", "# Guide\n")
    _write(tmp_path, "tests/test_app.py", "def test_app():\n    pass\n")
    with _codemap(tmp_path) as cm:
        nominated = cm.structure.noncode_verifiers("docs/guide.md")
    assert [(row["path"], row["directory_depth"]) for row in nominated] == [
        ("tests/test_app.py", 1)
    ]


def test_noncode_verifiers_empty_without_co_located_tests(tmp_path: Path) -> None:
    _write(tmp_path, "docs/guide.md", "# Guide\n")
    _write(tmp_path, "src/app.py", "def app():\n    return 1\n")
    with _codemap(tmp_path) as cm:
        assert cm.structure.noncode_verifiers("docs/guide.md") == []
        assert cm.structure.noncode_verifiers("src/app.py") == []
