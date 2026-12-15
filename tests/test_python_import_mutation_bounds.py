"""Exhausted mutation aliases cannot establish that an imported member is unchanged."""

from __future__ import annotations

from pathlib import Path

import pytest
from contract_assertions import assert_records

from hashmarks import CodeMap


def _consumer(kind: str, depth: int, member: str = "build") -> str:
    origins = {
        "receiver": "original",
        "writer": "setattr",
        "namespace_builtin": "vars",
        "namespace_value": "vars(original)",
    }
    source = f"import pkg.impl as original\nalias_0 = {origins[kind]}\n"
    source += "".join(
        f"alias_{number} = alias_{number - 1}\n" for number in range(1, depth)
    )
    alias = f"alias_{depth - 1}"
    mutations = {
        "receiver": f"{alias}.{member} = lambda: 'replacement'",
        "writer": f"{alias}(original, '{member}', lambda: 'replacement')",
        "namespace_builtin": f"{alias}(original)['{member}'] = lambda: 'replacement'",
        "namespace_value": f"{alias}['{member}'] = lambda: 'replacement'",
    }
    return (
        source
        + mutations[kind]
        + "\ndef invoke():\n    from .impl import build\n    return build()\n"
    )


def _package(root: Path, source: str) -> Path:
    package = root / "pkg"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "impl.py").write_text("def build(): return 'original'\n")
    consumer = package / "consumer.py"
    consumer.write_text(source)
    return consumer


@pytest.mark.parametrize(
    "kind", ["receiver", "writer", "namespace_builtin", "namespace_value"]
)
@pytest.mark.parametrize("depth", [8, 9])
@pytest.mark.parametrize("member", ["build", "other"])
@pytest.mark.parametrize("cleanup", [False, True])
def test_mutation_alias_bound_preserves_forward_and_reverse_authority(
    tmp_path: Path, kind: str, depth: int, member: str, cleanup: bool
) -> None:
    source = _consumer(kind, depth, member)
    if cleanup:
        source = source.replace("def invoke()", f"del alias_{depth - 1}\ndef invoke()")
    _package(tmp_path, source)
    with CodeMap(tmp_path) as cm:
        forward = cm.structure.locality("pkg/consumer.py::invoke", max_depth=1)
        reverse = cm.structure.locality("pkg/impl.py::build", max_depth=0)
    exact = depth == 8 and member == "other"
    assert [
        row["resolved_symbol_id"]
        for row in assert_records(forward["edges"])
        if row["target_text"] == "build"
    ] == ["pkg/impl.py::build" if exact else None]
    owner = assert_records(reverse["nodes"])[0]
    assert [row["source"] for row in assert_records(owner["exact_callers"])] == (
        ["invoke"] if exact else []
    )
    assert owner["caller_reference_bound_complete"] is (depth == 8)


@pytest.mark.parametrize(
    "kind", ["receiver", "writer", "namespace_builtin", "namespace_value"]
)
def test_bounded_mutation_alias_facts_are_unavailable(
    tmp_path: Path, kind: str
) -> None:
    _package(tmp_path, _consumer(kind, 9))
    with CodeMap(tmp_path) as cm:
        observed = cm.source.bindings("pkg/consumer.py", limit=1)
    assert observed["availability"] == "unavailable"
    assert observed["reason"] == "source-binding-observation-bound"
    assert observed["completeness"] == "unknown"
    assert observed["facts"] == []
    assert observed["observed_fact_count"] is None
    assert observed["negative_evidence"] == "not-admissible"


def test_mutation_bound_recovers_when_current_source_returns_inside_limit(
    tmp_path: Path,
) -> None:
    consumer = _package(tmp_path, _consumer("receiver", 9, "other"))
    with CodeMap(tmp_path) as cm:
        limited = cm.structure.locality("pkg/impl.py::build", max_depth=0)
        consumer.write_text(_consumer("receiver", 8, "other"))
        restored = cm.structure.locality("pkg/impl.py::build", max_depth=0)
    limited_owner = assert_records(limited["nodes"])[0]
    restored_owner = assert_records(restored["nodes"])[0]
    assert limited_owner["exact_callers"] == []
    assert limited_owner["caller_reference_bound_complete"] is False
    assert restored_owner["exact_caller_count"] == 1
    assert restored_owner["caller_reference_bound_complete"] is True


def _namespace_aliases(origin: str, depth: int) -> str:
    return f"alias_0 = {origin}\n" + "".join(
        f"alias_{number} = alias_{number - 1}\n" for number in range(1, depth)
    )


@pytest.mark.parametrize("builtin", ["globals", "locals"])
@pytest.mark.parametrize("value_alias", [False, True])
@pytest.mark.parametrize("depth", [7, 8, 9])
def test_module_namespace_alias_bounds_cannot_hide_declaration_replacement(
    tmp_path: Path, builtin: str, value_alias: bool, depth: int
) -> None:
    _package(
        tmp_path, "def invoke():\n    from .impl import build\n    return build()\n"
    )
    origin = f"{builtin}()" if value_alias else builtin
    receiver = f"alias_{depth - 1}" + ("" if value_alias else "()")
    (tmp_path / "pkg/impl.py").write_text(
        "def build(): return 'original'\n"
        + _namespace_aliases(origin, depth)
        + f"{receiver}['build'] = lambda: 'replacement'\n"
    )
    with CodeMap(tmp_path) as cm:
        observed = cm.source.bindings("pkg/impl.py", limit=1)
        forward = cm.structure.locality("pkg/consumer.py::invoke", max_depth=1)
        reverse = cm.structure.locality("pkg/impl.py::build", max_depth=0)
    assert [
        row["resolved_symbol_id"]
        for row in assert_records(forward["edges"])
        if row["target_text"] == "build"
    ] == [None]
    assert assert_records(reverse["nodes"])[0]["exact_callers"] == []
    assert observed["availability"] == ("unavailable" if depth == 9 else "observed")
    if depth == 9:
        assert observed["completeness"] == "unknown"
        assert observed["negative_evidence"] == "not-admissible"


@pytest.mark.parametrize(
    ("origin", "key"), [("{}", "'other'"), ("[0]", "0"), ("factory()", "'other'")]
)
def test_exact_bound_terminal_containers_do_not_become_namespace_writes(
    tmp_path: Path, origin: str, key: str
) -> None:
    _package(
        tmp_path, "def invoke():\n    from .impl import build\n    return build()\n"
    )
    (tmp_path / "pkg/impl.py").write_text(
        "def build(): return 'original'\ndef factory(): return {}\n"
        + _namespace_aliases(origin, 8)
        + f"alias_7[{key}] = 'replacement'\n"
    )
    with CodeMap(tmp_path) as cm:
        observed = cm.source.bindings("pkg/impl.py", limit=1)
        forward = cm.structure.locality("pkg/consumer.py::invoke", max_depth=1)
        reverse = cm.structure.locality("pkg/impl.py::build", max_depth=0)
    assert observed["availability"] == "observed"
    assert [
        row["resolved_symbol_id"]
        for row in assert_records(forward["edges"])
        if row["target_text"] == "build"
    ] == ["pkg/impl.py::build"]
    owner = assert_records(reverse["nodes"])[0]
    assert owner["exact_caller_count"] == 1
    assert owner["caller_reference_bound_complete"] is True
