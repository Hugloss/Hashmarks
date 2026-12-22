"""Interpreter-ceiling diagnosis binds parse failures to a declared floor."""

from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest
from packaging.version import Version

from hashmarks.codemap.python_interpreter_ceiling import (
    _declared_minimum,
    python_interpreter_ceiling,
)


class _FakeSource:
    def __init__(self, manifests: dict[str, bytes | None]) -> None:
        self._manifests = manifests

    def member(
        self, relpath: str, *, include_bytes: bool = False, max_bytes: int | None = None
    ) -> tuple[dict[str, object], bytes | None]:
        raw = self._manifests.get(relpath)
        if raw is None:
            return {"index_state": "unindexed"}, None
        return {"index_state": "indexed"}, raw


def _coverage(parse_failed: int) -> dict[str, object]:
    return {
        "languages": [
            {
                "language": "python",
                "excluded": {"parse-failed": parse_failed} if parse_failed else {},
            }
        ]
    }


def _structure(manifests: dict[str, bytes | None]) -> SimpleNamespace:
    return SimpleNamespace(source=_FakeSource(manifests))


def _manifest(expression: str) -> bytes:
    return (
        f'[project]\nname = "demo"\nversion = "0.1.0"\nrequires-python = "{expression}"\n'
    ).encode()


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
    ],
)
def test_declared_minimum_reads_lower_bounds_only(
    expression: str, expected: Version | None
) -> None:
    assert _declared_minimum(expression) == expected


def test_ceiling_reported_when_runtime_below_declared_floor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "version_info", (3, 11, 15, "final", 0))
    structure = _structure({"backend/pyproject.toml": _manifest(">=3.12,<3.15")})
    ceiling = python_interpreter_ceiling(structure, "backend/src", _coverage(23))  # type: ignore[arg-type]
    assert ceiling == {
        "interpreter": "3.11.15",
        "declared_requires_python": ">=3.12,<3.15",
        "declared_minimum": "3.12",
        "manifest_path": "backend/pyproject.toml",
        "parse_failed_files": 23,
    }


def test_ceiling_absent_when_runtime_satisfies_floor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "version_info", (3, 12, 0, "final", 0))
    structure = _structure({"backend/pyproject.toml": _manifest(">=3.12,<3.15")})
    assert python_interpreter_ceiling(structure, "backend/src", _coverage(1)) is None  # type: ignore[arg-type]


def test_ceiling_absent_without_parse_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "version_info", (3, 11, 15, "final", 0))
    structure = _structure({"backend/pyproject.toml": _manifest(">=3.12")})
    assert python_interpreter_ceiling(structure, "backend/src", _coverage(0)) is None  # type: ignore[arg-type]


def test_nearest_manifest_without_floor_stops_the_search(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "version_info", (3, 11, 15, "final", 0))
    structure = _structure(
        {
            "a/b/pyproject.toml": b'[project]\nname = "inner"\nversion = "0.1.0"\n',
            "a/pyproject.toml": _manifest(">=3.12"),
        }
    )
    assert python_interpreter_ceiling(structure, "a/b/src", _coverage(1)) is None  # type: ignore[arg-type]


def test_ceiling_absent_without_any_manifest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "version_info", (3, 11, 15, "final", 0))
    assert python_interpreter_ceiling(_structure({}), "src", _coverage(1)) is None  # type: ignore[arg-type]
