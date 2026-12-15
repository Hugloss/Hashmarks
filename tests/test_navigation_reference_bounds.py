"""Reverse callers preserve why an indexed query could not cover its scope."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records
from test_structural_locality import _codemap, _write

from hashmarks import CodeMap
from hashmarks.codemap import python_binding_scope

_OWNER = "owner.py::publish"


def _check_bound(row: dict[str, object], *reasons: str) -> None:
    assert row["caller_reference_bound_complete"] is (not reasons)
    assert row.get("caller_reference_incomplete_reasons", []) == list(reasons)


def _locality_root(cm: CodeMap, limit: int, target: str = _OWNER) -> dict[str, object]:
    detail = cm.structure.locality(target, max_depth=0, ref_limit_per_symbol=limit)
    (node,) = assert_records(detail["nodes"])
    return node


@pytest.mark.parametrize("limit", [256, 1024])
@pytest.mark.parametrize("offset", [-1, 0, 1])
def test_reference_lookahead_qualifies_the_prefix_but_never_supplies_a_caller(
    tmp_path: Path, limit: int, offset: int
) -> None:
    # Fill the index with same-name references, then one real call at the end.
    _write(tmp_path, "noise.py", "import package.publish\n" * (limit + offset - 1))
    _write(tmp_path, "owner.py", "def publish(): pass\ndef run(): publish()\n")
    expected = ["reference-limit"] if offset > 0 else []
    with _codemap(tmp_path) as cm:
        node = _locality_root(cm, limit)
        _check_bound(node, *expected)
        assert node["exact_caller_count"] == (0 if offset > 0 else 1)
        if limit == 256:
            packet = cm.structure.navigation_profile([_OWNER])
            (row,) = assert_records(packet["targets"])
            _check_bound(assert_object(row["coverage"]), *expected)
            assert packet["negative_evidence_admissible"] is False


def test_reference_budget_counts_unvisited_aliases_once(tmp_path: Path) -> None:
    _write(tmp_path, "owner.py", "def publish(): pass\n")
    for path in ("a.py", "b.py"):
        _write(tmp_path, path, "from owner import publish as send\ndef run(): send()\n")
    with _codemap(tmp_path) as cm:
        # Exactly two import rows still leave a new spelling to check.
        bounded = _locality_root(cm, 2)
        _check_bound(bounded, "reference-limit")
        assert bounded["exact_callers"] == []
        complete = _locality_root(cm, 4)
        _check_bound(complete)
        assert complete["exact_caller_count"] == 2


def test_competing_aliases_are_unresolved_even_with_a_large_reference_budget(
    tmp_path: Path,
) -> None:
    for path in ("owner.py", "other.py"):
        _write(tmp_path, path, "def publish(): pass\n")
    original = "from owner import publish as send\n"
    call = "def run(): send()\n"
    _write(tmp_path, "api.py", original + "from other import publish as send\n" + call)
    with _codemap(tmp_path) as cm:
        for target in (_OWNER, "other.py::publish"):
            ambiguous = _locality_root(cm, 1024, target)
            _check_bound(ambiguous, "alias-unresolved")
            assert ambiguous["exact_callers"] == []
        _write(tmp_path, "api.py", original + call)
        restored = _locality_root(cm, 1024)
        _check_bound(restored)
        assert restored["exact_caller_count"] == 1


@pytest.mark.parametrize("language", ["go", "py"])
@pytest.mark.parametrize("visibility", ["outline", "deny"])
def test_unavailable_callers_are_charged_without_disclosing_their_location(
    tmp_path: Path, language: str, visibility: str
) -> None:
    owner = (
        "def publish(): pass\n"
        if language == "py"
        else "package api\nfunc publish() {}\n"
    )
    _write(tmp_path, f"owner.{language}", owner)
    _write(tmp_path, "hidden.py", "publish = 1\ndef secret(): publish()\n")
    _write(tmp_path, "later.py", "def visible(): publish()\n")
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        f'[[rule]]\npattern="hidden.py"\nvisibility="{visibility}"\n',
    )
    target = f"owner.{language}::publish"
    with _codemap(tmp_path) as cm:
        limited = _locality_root(cm, 1, target)
        _check_bound(limited, "reference-limit", "source-unavailable")
        assert limited["unresolved_caller_candidates"] == []
        detailed = _locality_root(cm, 1024, target)
        _check_bound(detailed, "source-unavailable")
        packet = cm.structure.navigation_profile([target])
        (row,) = assert_records(packet["targets"])
        _check_bound(assert_object(row["coverage"]), "source-unavailable")
        disclosed = json.dumps([limited, detailed, packet])
        assert "hidden.py" not in disclosed and "secret" not in disclosed


@pytest.mark.parametrize("count", [16, 17])
def test_alias_occurrence_limit_is_independent_of_row_budget(
    tmp_path: Path, count: int
) -> None:
    _write(tmp_path, "owner.py", "def publish(): pass\n")
    _write(
        tmp_path,
        "api.py",
        "".join(
            f"def call_{n}():\n    from owner import publish as send\n    send()\n"
            for n in range(count)
        ),
    )
    with _codemap(tmp_path) as cm:
        node = _locality_root(cm, 1024)
    expected = ["alias-occurrence-limit"] if count > 16 else []
    _check_bound(node, *expected)
    assert node["exact_caller_count"] == count


@pytest.mark.parametrize("hops", [8, 9])
def test_alias_depth_limit_survives_a_larger_row_budget(
    tmp_path: Path, hops: int
) -> None:
    _write(tmp_path, "owner.py", "def publish(): pass\n")
    module, name = "owner", "publish"
    for n in range(hops):
        _write(tmp_path, f"layer{n}.py", f"from {module} import {name} as alias{n}\n")
        module, name = f"layer{n}", f"alias{n}"
    _write(tmp_path, "api.py", f"from {module} import {name}\ndef run(): {name}()\n")
    with _codemap(tmp_path) as cm:
        node = _locality_root(cm, 1024)
    expected = ["alias-depth-limit"] if hops > 8 else []
    _check_bound(node, *expected)
    assert node["exact_caller_count"] == (0 if hops > 8 else 1)


def test_unavailable_bindings_are_distinct_from_clipped_references(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write(tmp_path, "owner.py", "def publish(): pass\n")
    _write(
        tmp_path,
        "api.py",
        "def invoke():\n    from owner import publish as send\n"
        + "    value = 42\n" * 10
        + "    send()\n",
    )
    with _codemap(tmp_path) as cm:
        with monkeypatch.context() as bounds:
            bounds.setattr(python_binding_scope, "MAX_BINDING_NODES", 20)
            node = _locality_root(cm, 1024)
        _check_bound(node, "binding-unavailable")
        assert node["exact_callers"] == []
        restored = _locality_root(cm, 1024)
        _check_bound(restored)
        assert restored["exact_caller_count"] == 1
