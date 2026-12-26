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


def test_noncode_preview_filters_by_role_before_the_limit(tmp_path: Path) -> None:
    _write(tmp_path, "src/guide.md", "doc\n")
    _write(tmp_path, "src/test_production.py", "def run(): pass\n")
    for number in range(34):
        _write(tmp_path, f"tests/aux_{number}.py", "pass\n")
        _write(tmp_path, f"tests/test_{number:02d}.py", "def test_entry(): pass\n")
    _write(tmp_path, "tests/test_broken.py", "def broken(:\n")
    _write(tmp_path, "test_root.py", "def test_root(): pass\n")
    with _codemap(tmp_path) as cm:
        preview = cm.structure.noncode_verifiers("src/guide.md")
    assert len(preview) == 32
    assert preview[0]["path"] == "test_root.py"
    assert preview[-1]["path"] == "tests/test_30.py"
    assert all(row["omitted_count"] == 3 for row in preview)
    assert all(row["negative_evidence_admissible"] is False for row in preview)


def test_verifiers_require_visible_text_and_visible_test(tmp_path: Path) -> None:
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern="hidden.md"\nvisibility="deny"\n[[rule]]\npattern="tests/test_hidden.py"\nvisibility="outline"\n',
    )
    _write(tmp_path, "tests/test_hidden.py", "def test_hidden(): pass\n")
    _write(tmp_path, "tests/test_visible.py", "def test_visible(): pass\n")
    for path in ("guide.md", "hidden.md", "file.ts", "file.pyi", "file.go", "file.sh"):
        _write(tmp_path, path, "hello\n")
    with _codemap(tmp_path) as cm:
        for path in (
            "hidden.md",
            "missing.md",
            "file.ts",
            "file.pyi",
            "file.go",
            "file.sh",
        ):
            assert cm.structure.noncode_verifiers(path) == []
        preview = cm.structure.noncode_verifiers("guide.md")
    assert [row["path"] for row in preview] == ["tests/test_visible.py"]
