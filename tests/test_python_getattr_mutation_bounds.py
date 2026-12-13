"""Computed receivers must retain the bounds of their attribute-name proof."""

from __future__ import annotations

from pathlib import Path

import pytest
from contract_assertions import assert_array, assert_records

from hashmarks import CodeMap


def _balanced(parts: list[str]) -> str:
    if len(parts) == 1:
        return parts[0]
    middle = len(parts) // 2
    return f"({_balanced(parts[:middle])} + {_balanced(parts[middle:])})"


def _attribute_name(kind: str, exhausted: bool) -> tuple[str, str]:
    if kind == "alias":
        depth = 9 if exhausted else 8
        aliases = "name_0 = 'impl'\n" + "".join(
            f"name_{number} = name_{number - 1}\n" for number in range(1, depth)
        )
        return aliases, f"name_{depth - 1}"
    if kind == "expression":
        depth = 40 if exhausted else 16
        return "", "'impl'" + "+(''" * depth + ")" * depth
    count = 41 if exhausted else 15
    return "", _balanced(["'impl'", *(["''"] * (count - 1))])


def _consumer(kind: str, exhausted: bool, writer: str, member: str) -> str:
    aliases, attribute = _attribute_name(kind, exhausted)
    receiver = f"getattr(pkg, {attribute})"
    writes = {
        "attribute": f"{receiver}.{member} = lambda: 'replacement'",
        "setattr": f"setattr({receiver}, '{member}', lambda: 'replacement')",
        "namespace": f"vars({receiver})['{member}'] = lambda: 'replacement'",
    }
    return (
        f"import pkg.impl\n{aliases}{writes[writer]}\n"
        "def invoke():\n    from .impl import build\n    return build()\n"
    )


def _package(root: Path, source: str) -> Path:
    package = root / "pkg"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "impl.py").write_text("def build(): return 'original'\n")
    consumer = package / "consumer.py"
    consumer.write_text(source)
    return consumer


@pytest.mark.parametrize("kind", ["alias", "expression", "supporting_ranges"])
@pytest.mark.parametrize("writer", ["attribute", "setattr", "namespace"])
@pytest.mark.parametrize("exhausted", [False, True])
@pytest.mark.parametrize("member", ["build", "other"])
def test_computed_mutation_receiver_cannot_hide_an_exhausted_attribute_name(
    tmp_path: Path, kind: str, writer: str, exhausted: bool, member: str
) -> None:
    _package(tmp_path, _consumer(kind, exhausted, writer, member))
    with CodeMap(tmp_path) as cm:
        bindings = cm.source.bindings("pkg/consumer.py", limit=1)
        forward = cm.structure.locality("pkg/consumer.py::invoke", max_depth=1)
        reverse = cm.structure.locality("pkg/impl.py::build", max_depth=0)
    exact = not exhausted and member == "other"
    assert [
        row["resolved_symbol_id"]
        for row in assert_records(forward["edges"])
        if row["target_text"] == "build"
    ] == ["pkg/impl.py::build" if exact else None]
    owner = assert_records(reverse["nodes"])[0]
    assert [row["source"] for row in assert_records(owner["exact_callers"])] == (
        ["invoke"] if exact else []
    )
    assert owner["caller_reference_bound_complete"] is (not exhausted)
    assert bindings["availability"] == ("unavailable" if exhausted else "observed")
    if exhausted:
        assert bindings["reason"] == "source-binding-observation-bound"
        assert bindings["observed_fact_count"] is None
        assert bindings["completeness"] == "unknown"
        assert bindings["negative_evidence"] == "not-admissible"


@pytest.mark.parametrize("kind", ["alias", "expression", "supporting_ranges"])
def test_unknown_computed_value_without_mutation_remains_an_observed_fact(
    tmp_path: Path, kind: str
) -> None:
    aliases, attribute = _attribute_name(kind, True)
    _package(
        tmp_path, f"import pkg.impl\n{aliases}selected = getattr(pkg, {attribute})\n"
    )
    with CodeMap(tmp_path) as cm:
        bindings = cm.source.bindings("pkg/consumer.py", limit=200)
    assert bindings["availability"] == "observed"
    selected = next(
        row
        for row in assert_records(bindings["facts"])
        if row["kind"] == "alias-binding" and row["name"] == "selected"
    )
    assert selected["qualification"] == "unknown" and selected["target"] is None
    assert "nonliteral-getattr-attribute" in assert_array(selected["reasons"])


@pytest.mark.parametrize(
    "attribute", ["dynamic_name", "factory()", "'not-an-identifier'"]
)
def test_nonbounded_unknown_attribute_name_does_not_invent_a_bound_failure(
    tmp_path: Path, attribute: str
) -> None:
    _package(
        tmp_path,
        f"import pkg.impl\ngetattr(pkg, {attribute}).build = replacement\n",
    )
    with CodeMap(tmp_path) as cm:
        bindings = cm.source.bindings("pkg/consumer.py", limit=200)
    assert bindings["availability"] == "observed"
    writes = [
        row
        for row in assert_records(bindings["facts"])
        if row["kind"] == "property-write"
    ]
    assert len(writes) == 1
    assert writes[0]["qualification"] == "unknown" and writes[0]["target"] is None


def test_computed_receiver_mutation_recovers_after_current_source_is_repaired(
    tmp_path: Path,
) -> None:
    consumer = _package(tmp_path, _consumer("alias", True, "attribute", "other"))
    with CodeMap(tmp_path) as cm:
        bounded = cm.source.bindings("pkg/consumer.py")
        before = cm.structure.locality("pkg/impl.py::build", max_depth=0)
        consumer.write_text(_consumer("alias", False, "attribute", "other"))
        stale = cm.source.bindings("pkg/consumer.py")
        assert stale["availability"] == "unavailable"
        assert stale["reason"] == "member-revision-mismatch"
        cm.index.sync()
        restored = cm.source.bindings("pkg/consumer.py")
        after = cm.structure.locality("pkg/impl.py::build", max_depth=0)
    assert bounded["availability"] == "unavailable"
    assert (
        assert_records(before["nodes"])[0]["caller_reference_bound_complete"] is False
    )
    assert restored["availability"] == "observed"
    assert assert_records(after["nodes"])[0]["exact_caller_count"] == 1
    assert assert_records(after["nodes"])[0]["caller_reference_bound_complete"] is True
