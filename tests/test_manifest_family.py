"""Manifest-family observation reports declared families without policy."""

from __future__ import annotations

from pathlib import Path

from test_structural_locality import _write

from hashmarks.codemap.manifest_family import observe_manifest_family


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
    _write(tmp_path, "requirements.in", "requests\n")
    _write(tmp_path, "requirements.txt", "requests==2.32.0\n")
    result = observe_manifest_family(tmp_path)
    assert result["families"] == ["poetry", "pip-tools", "pip-requirements"]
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
        "pep621_project": False,
        "tool_tables": [],
        "pyproject_unparsed": False,
    }
