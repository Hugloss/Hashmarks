"""Interpreter-ceiling diagnosis binds parse failures to a declared floor."""

from __future__ import annotations

from pathlib import Path

import pytest
from contract_assertions import assert_object
from packaging.version import Version
from test_structural_locality import _codemap, _write

from hashmarks.codemap.python_interpreter_ceiling import _declared_minimum


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        (">=3.12,<3.15", Version("3.12")),
        (">=3.11,>=3.12", Version("3.12")),
        (">3.11", Version("3.11.1")),
        ("~=3.12.0", Version("3.12.0")),
        ("==3.12", Version("3.12")),
        ("<3.15", None),
        ("garbage!!", None),
        (">=3.12,<3.11", None),
        (">=3.12,!=3.12", None),
        (">3.12rc1", None),
        ("==3.14+private", None),
        (">=3.12,!=3.14+private", None),
        (">=3.12" + " " * 256, None),
    ],
)
def test_declared_minimum_reads_lower_bounds_only(
    expression: str, expected: Version | None
) -> None:
    assert _declared_minimum(expression) == expected


@pytest.mark.parametrize(
    "inner", [None, "[project]\n", "bad TOML", '[project]\nrequires-python = ">=3.11"']
)
def test_project_floor_is_scoped_to_native_parse_failures(
    tmp_path: Path, inner: str | None
) -> None:
    _write(tmp_path, "pyproject.toml", '[project]\nrequires-python = ">=99"\n')
    _write(tmp_path, "pkg/src/valid.py", "def valid(): pass\n")
    if inner is not None:
        _write(tmp_path, "pkg/pyproject.toml", inner)
    with _codemap(tmp_path) as cm:

        def coverage() -> dict[str, object]:
            return assert_object(
                cm.structure.navigation_profile(path="pkg/src")["coverage"]
            )

        assert "python_interpreter_ceiling" not in coverage()
        _write(tmp_path, "pkg/src/invalid.py", "def invalid(:\n")
        assert ("python_interpreter_ceiling" in coverage()) == (inner is None)
