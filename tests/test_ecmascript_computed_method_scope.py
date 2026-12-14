"""Computed method keys use enclosing lexical evidence, not method parameters."""

from __future__ import annotations

from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records
from test_structural_locality import _write

from hashmarks.codemap import CodeMap
from hashmarks.codemap.providers import TreeSitterRangeProvider


@pytest.fixture
def native() -> TreeSitterRangeProvider:
    pytest.importorskip("tree_sitter_language_pack")
    provider = TreeSitterRangeProvider.auto()
    assert provider.available
    return provider


def _method(kind: str, key: str, parameter: str, body: str = "") -> str:
    method = f"[{key}]({parameter}) {{ {body} }}"
    return (
        f"class Example {{ {method} }}"
        if kind == "class"
        else f"const example = {{ {method} }};"
    )


def _assert_relationship(
    root: Path,
    native: TreeSitterRangeProvider,
    suffix: str,
    source: str,
    *,
    related: bool,
) -> None:
    owner = "src/owner.cjs"
    importer = f"tests/owner.test.{suffix}"
    _write(root, owner, "function owner() {}\nmodule.exports='owner';\n")
    _write(root, importer, source + "\n")
    with CodeMap(
        root,
        state_dir=root / ".state",
        artifact_db=root / ".artifacts.sqlite3",
        range_provider=native,
    ) as cm:
        cm.index.sync()
        member = cm.store.file_row(importer)
        assert member is not None and member["parse_error"] is None
        modules = [
            row
            for row in assert_records(cm.source.bindings(importer)["facts"])
            if row["kind"] == "module-declaration"
        ]
        assert len(modules) == 1
        assert modules[0]["qualification"] == ("qualified" if related else "unknown")
        edges = assert_records(cm.relationships.deps(importer)["edges"])
        assert [row["resolved_paths"] for row in edges] == (
            [[owner]] if related else []
        )
        paths = [importer] if related else []
        assert cm.relationships.affected(owner)["affected_files"] == paths
        assert cm.relationships.tests(owner)["tests"] == paths
        packet = cm.structure.navigation_profile([f"{owner}::owner"])
        target = assert_records(packet["targets"])[0]
        assert target["verification_paths"] == paths
        assert target["verification_path_reasons"] == [["file-impact"] for _ in paths]
        assert assert_object(target["coverage"])["call_analysis"] == "unavailable"
        assert packet["negative_evidence_admissible"] is False


@pytest.mark.parametrize("suffix", ["cjs", "ts", "tsx"])
@pytest.mark.parametrize("kind", ["class", "object"])
@pytest.mark.parametrize("body", ["", "eval(text);"])
def test_method_parameter_and_body_do_not_shadow_computed_key(
    tmp_path: Path,
    native: TreeSitterRangeProvider,
    suffix: str,
    kind: str,
    body: str,
) -> None:
    source = _method(kind, "require('../src/owner.cjs')", "require", body)
    _assert_relationship(tmp_path, native, suffix, source, related=True)


@pytest.mark.parametrize("suffix", ["cjs", "ts", "tsx"])
@pytest.mark.parametrize("kind", ["class", "object"])
def test_computed_key_write_qualifies_enclosing_loader(
    tmp_path: Path, native: TreeSitterRangeProvider, suffix: str, kind: str
) -> None:
    source = (
        "const other=()=>'owner'; "
        + _method(kind, "require=other", "require")
        + " require('../src/owner.cjs');"
    )
    _assert_relationship(tmp_path, native, suffix, source, related=False)


@pytest.mark.parametrize("suffix", ["cjs", "ts", "tsx"])
@pytest.mark.parametrize(
    ("kind", "parameter"),
    [("class", "require"), ("object", "require"), ("object", "eval")],
)
def test_computed_key_eval_qualifies_enclosing_scope(
    tmp_path: Path,
    native: TreeSitterRangeProvider,
    suffix: str,
    kind: str,
    parameter: str,
) -> None:
    source = _method(kind, "eval(text)", parameter) + " require('../src/owner.cjs');"
    _assert_relationship(tmp_path, native, suffix, source, related=False)


@pytest.mark.parametrize("suffix", ["cjs", "ts", "tsx"])
@pytest.mark.parametrize("kind", ["class", "object"])
def test_computed_key_keeps_enclosing_shadow(
    tmp_path: Path, native: TreeSitterRangeProvider, suffix: str, kind: str
) -> None:
    source = (
        "function outer(require) { "
        + _method(kind, "require('../src/owner.cjs')", "other")
        + " }"
    )
    _assert_relationship(tmp_path, native, suffix, source, related=False)


@pytest.mark.parametrize("suffix", ["cjs", "ts", "tsx"])
@pytest.mark.parametrize("kind", ["class", "object"])
def test_method_body_keeps_parameter_shadow(
    tmp_path: Path, native: TreeSitterRangeProvider, suffix: str, kind: str
) -> None:
    source = _method(kind, "'owner'", "require", "require('../src/owner.cjs');")
    _assert_relationship(tmp_path, native, suffix, source, related=False)
