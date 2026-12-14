"""CommonJS associations reuse complete native binding evidence, never runtime calls."""

from __future__ import annotations

from pathlib import Path

import pytest
from contract_assertions import assert_integer, assert_object, assert_records
from test_structural_locality import _write

from hashmarks.codemap import CodeMap, ecmascript_binding_scope
from hashmarks.codemap.ecmascript_syntax import module_declarations
from hashmarks.codemap.model import EdgeRecord
from hashmarks.codemap.parsers import parse_source
from hashmarks.codemap.providers import (
    StructuralNode,
    StructuralTree,
    TreeSitterRangeProvider,
)
from hashmarks.codemap.source_binding_contract import BINDING_INTERPRETER_SIGNATURE


@pytest.fixture
def native() -> TreeSitterRangeProvider:
    pytest.importorskip("tree_sitter_language_pack")
    provider = TreeSitterRangeProvider.auto()
    assert provider.available
    return provider


def _codemap(root: Path, provider: TreeSitterRangeProvider) -> CodeMap:
    return CodeMap(
        root,
        state_dir=root / ".state",
        artifact_db=root / ".artifacts.sqlite3",
        range_provider=provider,
    )


def _owner(root: Path) -> None:
    _write(
        root,
        "src/owner.cjs",
        "function owner(){ return 1; }\nmodule.exports={owner};\n",
    )


def _assert_navigation(cm: CodeMap, paths: list[str]) -> None:
    packet = cm.structure.navigation_profile(["src/owner.cjs::owner"])
    target = assert_records(packet["targets"])[0]
    assert target["verification_paths"] == paths
    assert target["verification_path_reasons"] == [["file-impact"] for _ in paths]
    dimensions = assert_object(target["dimensions"])
    assert dimensions["verifier_file_count"] == len(paths)
    assert dimensions["target_exact_caller_count"] == 0
    assert dimensions["cross_file_symbol_count"] == 0
    assert assert_object(target["coverage"])["call_analysis"] == "unavailable"
    assert packet["negative_evidence_admissible"] is False


@pytest.mark.parametrize(
    ("source", "call"),
    [
        (
            "const {owner}=require('../src/owner.cjs'); owner();",
            "require('../src/owner.cjs')",
        ),
        (
            "const api=require('../src/owner.cjs'); api.owner();",
            "require('../src/owner.cjs')",
        ),
        ("require('../src/owner.cjs');", "require('../src/owner.cjs')"),
        (
            "const load=require; const api=load('../src/owner.cjs');",
            "load('../src/owner.cjs')",
        ),
        (
            "const source='../src/'+'owner.cjs'; const api=require(source);",
            "require(source)",
        ),
        (
            "if (enabled) { require('../src/owner.cjs'); }",
            "require('../src/owner.cjs')",
        ),
    ],
    ids=[
        "destructured",
        "namespace",
        "side-effect",
        "loader-alias",
        "literal-alias",
        "branch-reference",
    ],
)
def test_qualified_commonjs_references_agree_across_source_and_relationships(
    tmp_path: Path, native: TreeSitterRangeProvider, source: str, call: str
) -> None:
    _owner(tmp_path)
    raw = ("// café\r\n" + source + "\r\n").encode()
    path = "tests/owner.test.cjs"
    _write(tmp_path, path, "")
    (tmp_path / path).write_bytes(raw)
    with _codemap(tmp_path, native) as cm:
        cm.index.sync()
        binding_packet = cm.source.bindings(path)
        modules = [
            row
            for row in assert_records(binding_packet["facts"])
            if row["kind"] == "module-declaration"
        ]
        assert len(modules) == 1
        module = modules[0]
        assert module["declaration_kind"] == "require-call"
        assert module["qualification"] == "qualified"
        assert module["conditions"] == module["reasons"] == []
        assert module["module_specifier"] == "../src/owner.cjs"
        assert module["module_resolution"] == "not-performed"
        assert module["runtime_target"] == "not-established"
        span = assert_object(module["range"])
        assert (
            raw[assert_integer(span["start_byte"]) : assert_integer(span["end_byte"])]
            == call.encode()
        )

        edges = assert_records(cm.relationships.deps(path)["edges"])
        assert [
            (row["target"], row["line"], row["confidence"], row["resolved_paths"])
            for row in edges
        ] == [("../src/owner.cjs", 2, "source-binding", ["src/owner.cjs"])]
        assert cm.relationships.affected("src/owner.cjs")["affected_files"] == [path]
        assert cm.relationships.tests("src/owner.cjs")["tests"] == [path]
        _assert_navigation(cm, [path])
        syntax = cm.source.ecmascript(path)
        assert not any(
            row["kind"] == "module-declaration"
            for row in assert_records(syntax["facts"])
        )


@pytest.mark.parametrize(
    "source",
    [
        "function check(require){ require('../src/owner.cjs'); }",
        "function check(){ require('../src/owner.cjs'); const require=other; }",
        "import require from 'loader'; require('../src/owner.cjs');",
        "require=other; require('../src/owner.cjs');",
        "let load=require; load('../src/owner.cjs');",
        "const load=require; function check(){ load('../src/owner.cjs'); }",
        "require?.('../src/owner.cjs');",
        "const load=require; load?.('../src/owner.cjs');",
        "const source=process.env.MODULE; require(source);",
        "require('../src/own\\u0065r.cjs');",
        "require(...sources);",
        "import('../src/owner.cjs');",
        "new require('../src/owner.cjs');",
        "import api=require('../src/owner.cjs');",
        "type Owner=import('../src/owner.cjs').Owner;",
        "declare namespace ambient { const api=require('../src/owner.cjs'); }",
    ],
    ids=[
        "parameter-shadow",
        "later-shadow",
        "imported-loader",
        "global-write",
        "mutable-loader",
        "captured-loader",
        "optional-call",
        "optional-alias",
        "dynamic-specifier",
        "escaped-specifier",
        "spread",
        "dynamic-import",
        "constructor",
        "import-equals",
        "type-import",
        "ambient-call",
    ],
)
def test_unqualified_or_unsupported_calls_do_not_acquire_commonjs_associations(
    tmp_path: Path, native: TreeSitterRangeProvider, source: str
) -> None:
    _owner(tmp_path)
    path = "tests/owner.test.ts"
    _write(tmp_path, path, source)
    with _codemap(tmp_path, native) as cm:
        cm.index.sync()
        member = cm.store.file_row(path)
        assert member is not None
        assert member["parse_error"] is None
        edges = assert_records(cm.relationships.deps(path)["edges"])
        assert all(row["confidence"] != "source-binding" for row in edges)
        assert cm.relationships.tests("src/owner.cjs")["tests"] == []
        _assert_navigation(cm, [])


@pytest.mark.parametrize(
    ("suffix", "scope"),
    [
        ("cjs", "function check(t) { eval(t); CALL }"),
        ("cjs", "function check(t) { (eval)(t); CALL }"),
        ("cjs", "function check(t) { ((/* direct */ eval))(t); CALL }"),
        ("cjs", "function check(eval) { eval(text); CALL }"),
        ("cjs", "function check(eval) { (eval)(text); CALL }"),
        ("cjs", "function check(eval=globalThis.eval) { eval(text); CALL }"),
        ("cjs", "function check() { const eval=globalThis.eval; eval(text); CALL }"),
        ("cjs", "function check() { let eval=globalThis.eval; eval(text); CALL }"),
        (
            "cjs",
            "function outer(eval) { return function check() { eval(text); CALL }; }",
        ),
        ("ts", "function check(t: string) { (eval as Function)(t); CALL }"),
        ("ts", "function check(eval: Function) { (eval as Function)(text); CALL }"),
        ("ts", "namespace require { export const tag=1; } CALL"),
        ("ts", "module require { export const tag=1; } CALL"),
        ("tsx", "module require { export const tag=1; } CALL"),
        ("ts", "CALL module require { export const tag=1; }"),
    ],
)
def test_dynamic_scope_and_named_modules_withhold_commonjs_relationships(
    tmp_path: Path, native: TreeSitterRangeProvider, suffix: str, scope: str
) -> None:
    _owner(tmp_path)
    path = f"tests/owner.test.{suffix}"
    _write(tmp_path, path, scope.replace("CALL", "require('../src/owner.cjs');"))
    with _codemap(tmp_path, native) as cm:
        cm.index.sync()
        (request,) = [
            row
            for row in assert_records(cm.source.bindings(path)["facts"])
            if row["kind"] == "module-declaration"
        ]
        assert request["qualification"] == "unknown"
        assert request["reasons"] == ["module-loader-callee-unqualified"]
        assert cm.relationships.deps(path)["edges"] == []
        assert cm.relationships.affected("src/owner.cjs")["affected_files"] == []
        assert cm.relationships.tests("src/owner.cjs")["tests"] == []
        _assert_navigation(cm, [])


@pytest.mark.parametrize(
    ("suffix", "scope"),
    [
        ("cjs", "function other(t) { (eval)(t); } CALL"),
        ("cjs", "function other(eval) { (eval)(text); } CALL"),
        ("cjs", "(0, eval)(text); CALL"),
        ("cjs", "function check(eval) { (0, eval)(text); CALL }"),
        ("cjs", "eval?.(text); CALL"),
        ("cjs", "(eval)?.(text); CALL"),
        ("cjs", "function check(eval) { eval?.(text); CALL }"),
        ("cjs", "globalThis.eval(text); CALL"),
        ("ts", "module Other { export var require=other; } CALL"),
        ("ts", "declare module 'require' { export const tag: number; } CALL"),
    ],
)
def test_unrelated_scopes_do_not_hide_qualified_commonjs_relationships(
    tmp_path: Path, native: TreeSitterRangeProvider, suffix: str, scope: str
) -> None:
    _owner(tmp_path)
    path = f"tests/owner.test.{suffix}"
    _write(tmp_path, path, scope.replace("CALL", "require('../src/owner.cjs');"))
    with _codemap(tmp_path, native) as cm:
        cm.index.sync()
        (request,) = [
            row
            for row in assert_records(cm.source.bindings(path)["facts"])
            if row["kind"] == "module-declaration"
        ]
        assert request["qualification"] == "qualified"
        (edge,) = assert_records(cm.relationships.deps(path)["edges"])
        assert edge["confidence"] == "source-binding"
        assert edge["resolved_paths"] == ["src/owner.cjs"]
        assert cm.relationships.tests("src/owner.cjs")["tests"] == [path]
        _assert_navigation(cm, [path])


def test_recovered_syntax_cannot_restore_an_earlier_require_reference(
    tmp_path: Path, native: TreeSitterRangeProvider
) -> None:
    _owner(tmp_path)
    path = "tests/owner.test.cjs"
    _write(tmp_path, path, "require('../src/owner.cjs'); function broken( {\n")
    with _codemap(tmp_path, native) as cm:
        cm.index.sync()
        assert cm.relationships.deps(path)["edges"] == []
        bindings = cm.source.bindings(path)
        assert bindings["availability"] == "unavailable"
        assert bindings["reason"] == "native-syntax-parse-failed"
        assert cm.relationships.tests("src/owner.cjs")["tests"] == []
        _assert_navigation(cm, [])


def test_binding_bound_preserves_independent_esm_declarations_and_symbols(
    tmp_path: Path, native: TreeSitterRangeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    _owner(tmp_path)
    _write(tmp_path, "src/esm.js", "export function esm(){ return 2; }\n")
    path = "tests/owner.test.js"
    _write(
        tmp_path,
        path,
        "import '../src/esm.js';\nrequire('../src/owner.cjs');\nfunction check(){}\n",
    )
    monkeypatch.setattr(ecmascript_binding_scope, "MAX_BINDING_NODES", 4)
    with _codemap(tmp_path, native) as cm:
        result = cm.index.sync()
        assert result.parse_errors == 0
        assert [
            row["target"]
            for row in assert_records(cm.relationships.deps(path)["edges"])
        ] == ["../src/esm.js"]
        assert cm.relationships.tests("src/esm.js")["tests"] == [path]
        assert cm.relationships.tests("src/owner.cjs")["tests"] == []
        assert cm.source.bindings(path)["reason"] == "source-binding-observation-bound"
        assert [
            row["name"] for row in assert_records(cm.source.outline(path)["symbols"])
        ] == ["check"]


def test_commonjs_association_does_not_become_native_compiler_input(
    tmp_path: Path, native: TreeSitterRangeProvider
) -> None:
    _owner(tmp_path)
    _write(tmp_path, "src/esm.ts", "export function esm(){ return 2; }\n")
    path = "tests/owner.test.ts"
    _write(
        tmp_path,
        path,
        "import {esm} from '../src/esm.js';\nconst api=require('../src/owner.cjs');\n",
    )
    with _codemap(tmp_path, native) as cm:
        cm.index.sync()
        edges = assert_records(cm.relationships.deps(path)["edges"])
        assert [(row["confidence"], row["resolved_paths"]) for row in edges] == [
            ("native", ["src/esm.ts"]),
            ("source-binding", ["src/owner.cjs"]),
        ]
        assert cm.relationships.tests("src/esm.ts")["tests"] == [path]
        assert cm.relationships.tests("src/owner.cjs")["tests"] == [path]
        warnings: list[str] = []
        imports, members, _ = cm.native._typescript_inputs(warnings)
        assert warnings == []
        assert path in members
        assert imports[path] == ["../src/esm.js"]


def test_index_observes_late_require_without_public_binding_projection_clipping(
    tmp_path: Path, native: TreeSitterRangeProvider
) -> None:
    _owner(tmp_path)
    path = "tests/owner.test.cjs"
    _write(
        tmp_path,
        path,
        "\n".join(f"const label{i}='value';" for i in range(220))
        + "\nrequire('../src/owner.cjs');\n",
    )
    with _codemap(tmp_path, native) as cm:
        cm.index.sync()
        limited = cm.source.bindings(path, limit=1)
        assert limited["truncation"] == "truncated"
        assert not any(
            row["kind"] == "module-declaration"
            for row in assert_records(limited["facts"])
        )
        assert cm.relationships.tests("src/owner.cjs")["tests"] == [path]
        assert assert_records(cm.relationships.deps(path)["edges"])[0]["line"] == 221


def test_commonjs_projection_reuses_the_already_admitted_native_tree(
    native: TreeSitterRangeProvider,
) -> None:
    class CountingProvider(TreeSitterRangeProvider):
        parses = 0

        def _parse_syntax(self, source: bytes, language: str) -> StructuralTree:
            self.parses += 1
            return super()._parse_syntax(source, language)

    provider = CountingProvider(
        native._parser_factory,
        version=native.version,
        binding_version=native._binding_version,
    )
    artifact = parse_source(
        "const api=require('./owner'); function check(){ return api; }",
        file_digest="one-capture",
        language="javascript",
        range_provider=provider,
    )
    assert artifact.parse_error is None
    assert [row.target for row in artifact.edges] == ["./owner"]
    assert provider.parses == 1


def test_reopening_legacy_artifacts_requalifies_commonjs_without_source_changes(
    tmp_path: Path, native: TreeSitterRangeProvider
) -> None:
    class StaticDeclarationsProvider(TreeSitterRangeProvider):
        def signature(self, language: str) -> str | None:
            signature = super().signature(language)
            return (
                None
                if signature is None
                else signature.removesuffix(f":{BINDING_INTERPRETER_SIGNATURE}")
            )

        @staticmethod
        def _module_edges(tree: StructuralTree, raw: bytes) -> tuple[EdgeRecord, ...]:
            return tuple(
                EdgeRecord(
                    None,
                    "import",
                    str(row["module_specifier"]),
                    assert_integer(row["line"]),
                    "native",
                )
                for row in module_declarations(tree, raw)
                if isinstance(row["module_specifier"], str)
            )

    _owner(tmp_path)
    path = "tests/owner.test.cjs"
    _write(tmp_path, path, "require('../src/owner.cjs');\n")
    old = StaticDeclarationsProvider(
        native._parser_factory,
        version=native.version,
        binding_version=native._binding_version,
    )
    with _codemap(tmp_path, old) as cm:
        cm.index.sync()
        previous = cm.store.file_row(path)
        assert previous is not None
        before = dict(previous)
        assert cm.relationships.tests("src/owner.cjs")["tests"] == []
    with _codemap(tmp_path, native) as cm:
        result = cm.index.sync()
        current = cm.store.file_row(path)
        assert current is not None
        after = dict(current)
        assert result.parsed_artifacts == 2
        assert after["file_digest"] == before["file_digest"]
        assert after["artifact_key"] != before["artifact_key"]
        assert cm.relationships.tests("src/owner.cjs")["tests"] == [path]
        _assert_navigation(cm, [path])
    with _codemap(tmp_path, native) as cm:
        result = cm.index.sync()
        assert (result.parsed_artifacts, result.reused_artifacts) == (0, 2)
        assert cm.relationships.tests("src/owner.cjs")["tests"] == [path]


def test_reopening_v7_eval_artifacts_retires_relationships_without_source_changes(
    tmp_path: Path, native: TreeSitterRangeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    class V7BindingProvider(TreeSitterRangeProvider):
        def signature(self, language: str) -> str | None:
            signature = super().signature(language)
            return (
                None
                if signature is None
                else signature.replace(
                    BINDING_INTERPRETER_SIGNATURE,
                    "hashmarks.source-binding-interpreter.v7",
                )
            )

    potential_direct_eval = (
        ecmascript_binding_scope.BindingInventory._potential_direct_eval
    )

    def v7_direct_eval(
        inventory: ecmascript_binding_scope.BindingInventory, node: StructuralNode
    ) -> bool:
        return (
            potential_direct_eval(inventory, node)
            and not inventory.lookup("eval", inventory.scope(node))[0]
        )

    _owner(tmp_path)
    path = "tests/owner.test.cjs"
    _write(
        tmp_path,
        path,
        "function check(eval) {\n"
        "  eval(\"var require = () => 'shadow-loader'\");\n"
        "  return require('../src/owner.cjs');\n"
        "}\nmodule.exports = check(globalThis.eval);\n",
    )
    old = V7BindingProvider(
        native._parser_factory,
        version=native.version,
        binding_version=native._binding_version,
    )
    with monkeypatch.context() as legacy:
        legacy.setattr(
            ecmascript_binding_scope.BindingInventory,
            "_potential_direct_eval",
            v7_direct_eval,
        )
        with _codemap(tmp_path, old) as cm:
            cm.index.sync()
            previous = cm.store.file_row(path)
            assert previous is not None
            before = dict(previous)
            (edge,) = assert_records(cm.relationships.deps(path)["edges"])
            assert edge["confidence"] == "source-binding"
            assert edge["resolved_paths"] == ["src/owner.cjs"]
            assert cm.relationships.tests("src/owner.cjs")["tests"] == [path]
            packet = cm.structure.navigation_profile(["src/owner.cjs::owner"])
            assert assert_records(packet["targets"])[0]["verification_paths"] == [path]
    with _codemap(tmp_path, native) as cm:
        result = cm.index.sync()
        current = cm.store.file_row(path)
        assert current is not None
        after = dict(current)
        assert result.parsed_artifacts == 2
        assert after["file_digest"] == before["file_digest"]
        assert after["artifact_key"] != before["artifact_key"]
        (request,) = [
            row
            for row in assert_records(cm.source.bindings(path)["facts"])
            if row["kind"] == "module-declaration"
        ]
        assert request["qualification"] == "unknown"
        assert request["reasons"] == ["module-loader-callee-unqualified"]
        assert cm.relationships.deps(path)["edges"] == []
        assert cm.relationships.tests("src/owner.cjs")["tests"] == []
        _assert_navigation(cm, [])
    with _codemap(tmp_path, native) as cm:
        result = cm.index.sync()
        assert (result.parsed_artifacts, result.reused_artifacts) == (0, 2)
        assert cm.relationships.deps(path)["edges"] == []
        assert cm.relationships.tests("src/owner.cjs")["tests"] == []
        _assert_navigation(cm, [])


def test_reopen_v8_method_bindings_requalifies_unchanged_reverse_evidence(
    tmp_path: Path, native: TreeSitterRangeProvider, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The earlier v8 with byte-column support still used parameter scope in keys."""
    _owner(tmp_path)
    decorator = "tests/decorator.test.ts"
    computed = "tests/key.test.cjs"
    ordinary = "tests/ordinary.test.cjs"
    _write(
        tmp_path,
        decorator,
        "class Example { method(@decorate(require=other) require: unknown) {} }\n"
        "require('../src/owner.cjs');\n",
    )
    _write(
        tmp_path,
        computed,
        "const obj = { [require('../src/owner.cjs')](require) {} };\n",
    )
    _write(tmp_path, ordinary, "require('../src/owner.cjs');\n")
    with monkeypatch.context() as previous:
        previous.setattr(
            "hashmarks.codemap.providers.BINDING_INTERPRETER_SIGNATURE",
            "hashmarks.source-binding-interpreter.v8",
        )
        previous.setattr(
            ecmascript_binding_scope.BindingInventory,
            "_method_definition_expression",
            staticmethod(lambda _visit, _scope: False),
        )
        with _codemap(tmp_path, native) as cm:
            cm.index.sync()
            old_files = cm.store.file_digests()
            assert cm.relationships.tests("src/owner.cjs")["tests"] == [
                decorator,
                ordinary,
            ]

    expected = [computed, ordinary]
    with _codemap(tmp_path, native) as cm:
        # A partial sync must also requalify unchanged importers of the requested owner.
        sync = cm.index.sync(["src/owner.cjs"])
        assert cm.store.file_digests() == old_files
        assert cm.relationships.tests("src/owner.cjs")["tests"] == expected
        assert sync.parsed_artifacts == 4
        _assert_navigation(cm, expected)
    with _codemap(tmp_path, native) as cm:
        sync = cm.index.sync()
        assert (sync.parsed_artifacts, sync.reused_artifacts) == (0, 4)
        _assert_navigation(cm, expected)
