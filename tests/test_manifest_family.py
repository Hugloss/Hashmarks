"""Manifest-family observation reports declared families without policy."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_structural_locality import _write

from hashmarks.codemap import observe_manifest_family


def test_uv_and_pep621_families(tmp_path: Path) -> None:
    _write(tmp_path, "uv.lock", "version = 1\n")
    _write(
        tmp_path,
        "pyproject.toml",
        '[project]\nname = "demo"\nversion = "0.1.0"\nrequires-python = ">=3.12"\n',
    )
    result = observe_manifest_family(tmp_path)
    assert result["manifests"] == ["uv.lock", "pyproject.toml"]
    assert result["families"] == ["uv", "pep621"]
    assert result["pep621_project"] is True
    assert result["pyproject_unparsed"] is False


def test_tool_tables_and_requirements(tmp_path: Path) -> None:
    _write(tmp_path, "pyproject.toml", '[tool.poetry]\nname = "demo"\n')
    _write(tmp_path, "requirements.in", "example\n")
    _write(tmp_path, "requirements.txt", "example==1.0\n")
    result = observe_manifest_family(tmp_path)
    assert result["families"] == ["poetry", "requirements-in", "requirements-txt"]
    assert result["tool_tables"] == ["poetry"]
    assert result["pep621_project"] is False


def test_unparsed_pyproject_is_reported_not_guessed(tmp_path: Path) -> None:
    _write(tmp_path, "pyproject.toml", "[project\n")
    result = observe_manifest_family(tmp_path)
    assert result["pyproject_unparsed"] is True
    assert result["families"] == []
    assert result["manifests"] == ["pyproject.toml"]


def test_empty_root_reports_no_families(tmp_path: Path) -> None:
    assert observe_manifest_family(tmp_path) == {
        "manifests": [],
        "families": [],
        "pep621_project": None,
        "tool_tables": [],
        "pyproject_unparsed": None,
        "pyproject_revision": None,
        "requirements_omitted": 0,
        "negative_evidence_admissible": False,
    }


def test_manifest_policy_and_root_selection(tmp_path: Path) -> None:
    root = tmp_path / "project"
    _write(root, "requirements-hidden.txt", "example")
    _write(root, "pyproject.toml", "[project]\n")
    _write(root, "nested/requirements.txt", "example")
    _write(
        root,
        ".hashmarks-context.toml",
        '[[rule]]\npattern="requirements-hidden.txt"\nvisibility="outline"\n[[rule]]\npattern="pyproject.toml"\nindex=false\n',
    )
    assert observe_manifest_family(root)["manifests"] == []
    with pytest.raises(ValueError):
        observe_manifest_family(root / "missing")


def test_manifest_symlinks_are_excluded(tmp_path: Path) -> None:
    _write(tmp_path, "external.toml", "[project]\n")
    root = tmp_path / "project"
    root.mkdir()
    try:
        (root / "pyproject.toml").symlink_to(tmp_path / "external.toml")
    except OSError:
        pytest.skip("symlinks unavailable")
    result = observe_manifest_family(root)
    assert result["manifests"] == []
    assert result["pep621_project"] is None


def test_manifest_bound_and_revision(tmp_path: Path) -> None:
    _write(tmp_path, "pyproject.toml", "[project]\n" + "#" * 262144)
    bounded = observe_manifest_family(tmp_path)
    assert bounded["pyproject_unparsed"] is True
    assert bounded["pep621_project"] is None
    _write(tmp_path, "pyproject.toml", "[project]\n")
    first = observe_manifest_family(tmp_path)
    _write(tmp_path, "pyproject.toml", "[tool.rye]\n")
    second = observe_manifest_family(tmp_path)
    assert first["pyproject_revision"] != second["pyproject_revision"]
    assert second["families"] == ["rye"]


def test_requirements_preview_counts_only_observed_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from hashmarks.codemap import manifest_family

    monkeypatch.setattr(manifest_family, "_MAX_REQUIREMENT_FILES", 1)
    for name in ("b", "a", "ignored"):
        _write(tmp_path, f"requirements-{name}.txt", "example")
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern="requirements-ignored.txt"\nindex=false\n',
    )
    observed = observe_manifest_family(tmp_path)
    assert observed["manifests"] == ["requirements-a.txt"]
    assert observed["requirements_omitted"] == 1
    assert observed["negative_evidence_admissible"] is False
