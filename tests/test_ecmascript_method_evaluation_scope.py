"""Method definition expressions retain their enclosing source-binding scope."""

from __future__ import annotations

from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records
from test_relationship_visibility import _codemap, _policy

from hashmarks.codemap.ecmascript_bindings import ecmascript_bindings
from hashmarks.codemap.providers import TreeSitterRangeProvider


@pytest.fixture(scope="module")
def native() -> TreeSitterRangeProvider:
    pytest.importorskip("tree_sitter_language_pack")
    provider = TreeSitterRangeProvider.auto()
    assert provider.available
    return provider


def _modules(
    native: TreeSitterRangeProvider, source: str, grammar: str
) -> list[dict[str, object]]:
    raw = source.encode()
    tree = native.syntax_tree(raw, grammar)
    assert tree is not None
    rows, total = ecmascript_bindings(tree, raw, 1000)
    assert total == len(rows)
    return [row for row in rows if row["kind"] == "module-declaration"]


def _assert_request(row: dict[str, object], *, qualified: bool) -> None:
    assert row["qualification"] == ("qualified" if qualified else "unknown")
    assert row["module_specifier"] == ("./owner.cjs" if qualified else None)
    assert row["conditions"] == []
    assert row["reasons"] == ([] if qualified else ["module-loader-callee-unqualified"])
    assert row["module_resolution"] == "not-performed"
    assert row["runtime_target"] == "not-established"
    assert row["type_only"] is False


@pytest.mark.parametrize("grammar", ["javascript", "typescript", "tsx"])
@pytest.mark.parametrize(
    "definition",
    [
        "const obj = { [require = other](require) {} };",
        "class Example { [require = other](require) {} }",
        "class Example { static [require = other](require) {} }",
        "const obj = { [require++](require) {} };",
        "class Example { [require++](require) {} }",
        "const obj = { [eval(text)](eval) {} };",
        "const obj = { [eval(text)](arg) {} };",
        "class Example { [eval(text)](eval) {} }",
    ],
    ids=[
        "object-write",
        "class-write",
        "static-write",
        "object-update",
        "class-update",
        "object-eval-parameter",
        "object-eval",
        "class-eval-parameter",
    ],
)
def test_computed_method_keys_preserve_enclosing_writes_and_direct_eval(
    native: TreeSitterRangeProvider, grammar: str, definition: str
) -> None:
    (request,) = _modules(native, definition + " require('./owner.cjs');", grammar)
    _assert_request(request, qualified=False)


@pytest.mark.parametrize("grammar", ["javascript", "typescript", "tsx"])
@pytest.mark.parametrize(
    "source",
    [
        "const obj = { [require('./owner.cjs')](require) {} };",
        "class Example { [require('./owner.cjs')](require) {} }",
        "class Example { static [require('./owner.cjs')](require) {} }",
        "const load=require; const obj = { [load('./owner.cjs')](load) {} };",
        "const source='./owner.cjs'; const obj = { [require(source)](source) {} };",
    ],
    ids=["object", "class", "static", "loader-alias", "literal-alias"],
)
def test_computed_method_requests_are_not_shadowed_by_method_parameters(
    native: TreeSitterRangeProvider, grammar: str, source: str
) -> None:
    (request,) = _modules(native, source, grammar)
    _assert_request(request, qualified=True)


@pytest.mark.parametrize("grammar", ["javascript", "typescript", "tsx"])
@pytest.mark.parametrize(
    "definition",
    [
        "const obj = { method(require) { require = other; } };",
        "class Example { method(require) { require = other; } }",
        "class Example { static method(require) { require = other; } }",
        "const obj = { method(value = (require = other), require) {} };",
        "const obj = { method(arg) { eval(text); } };",
        "const obj = { method(value = eval(text)) {} };",
    ],
    ids=[
        "object-body-write",
        "class-body-write",
        "static-body-write",
        "default-parameter-write",
        "body-eval",
        "default-parameter-eval",
    ],
)
def test_method_parameters_defaults_and_bodies_keep_their_callable_scope(
    native: TreeSitterRangeProvider, grammar: str, definition: str
) -> None:
    (request,) = _modules(native, definition + " require('./owner.cjs');", grammar)
    _assert_request(request, qualified=True)


@pytest.mark.parametrize("grammar", ["javascript", "typescript", "tsx"])
@pytest.mark.parametrize(
    "source",
    [
        "const obj = { method(require) { require('./owner.cjs'); } };",
        "const obj = { method(require, value = require('./owner.cjs')) {} };",
        "const obj = { [((require) => require('./owner.cjs'))(other)](arg) {} };",
    ],
    ids=["body-request", "default-parameter-request", "nested-key-function"],
)
def test_nested_callable_requests_still_use_their_own_parameters(
    native: TreeSitterRangeProvider, grammar: str, source: str
) -> None:
    (request,) = _modules(native, source, grammar)
    _assert_request(request, qualified=False)


@pytest.mark.parametrize("grammar", ["javascript", "typescript", "tsx"])
@pytest.mark.parametrize(
    ("source", "qualified"),
    [
        (
            "class Example { @decorate(require=other) method(require) {} } "
            "require('./owner.cjs');",
            False,
        ),
        (
            "class Example { @decorate(eval(text)) method(eval) {} } "
            "require('./owner.cjs');",
            False,
        ),
        (
            "class Example { @decorate(require('./owner.cjs')) method(require) {} }",
            True,
        ),
    ],
    ids=["outer-write", "outer-eval", "outer-request"],
)
def test_admitted_method_decorators_keep_the_enclosing_scope(
    native: TreeSitterRangeProvider, grammar: str, source: str, qualified: bool
) -> None:
    # JavaScript nests these decorators under method_definition. TypeScript
    # places them beside the method, which already retains its enclosing scope.
    (request,) = _modules(native, source, grammar)
    _assert_request(request, qualified=qualified)


@pytest.mark.parametrize("grammar", ["typescript", "tsx"])
@pytest.mark.parametrize(
    ("source", "qualified"),
    [
        (
            "class Example { method(@decorate(require=other) require: unknown) {} } "
            "require('./owner.cjs');",
            False,
        ),
        (
            "class Example { method(@decorate(require=other) require?: unknown) {} } "
            "require('./owner.cjs');",
            False,
        ),
        (
            "class Example { constructor(@decorate(require=other) require: unknown) {} } "
            "require('./owner.cjs');",
            False,
        ),
        (
            "class Example { method(@decorate(eval(text)) eval: unknown) {} } "
            "require('./owner.cjs');",
            False,
        ),
        (
            "class Example { method(@decorate(require('./owner.cjs')) require: unknown) {} }",
            True,
        ),
        (
            "const load=require; class Example { "
            "method(@decorate(load('./owner.cjs')) load: unknown) {} }",
            True,
        ),
        (
            "class Example { method(@decorate(other) require: unknown, "
            "value = require('./owner.cjs')) {} }",
            False,
        ),
        (
            "class Example { method(@decorate(((require) => "
            "require('./owner.cjs'))(other)) arg: unknown) {} }",
            False,
        ),
    ],
    ids=[
        "required-parameter-write",
        "optional-parameter-write",
        "constructor-parameter-write",
        "parameter-eval",
        "parameter-request",
        "parameter-loader-alias",
        "default-parameter-control",
        "nested-decorator-function-control",
    ],
)
def test_admitted_method_parameter_decorators_keep_the_enclosing_scope(
    native: TreeSitterRangeProvider, grammar: str, source: str, qualified: bool
) -> None:
    (request,) = _modules(native, source, grammar)
    _assert_request(request, qualified=qualified)


@pytest.mark.parametrize("suffix", ["cjs", "ts", "tsx"])
@pytest.mark.parametrize("visibility", ["source", "outline"])
@pytest.mark.parametrize(
    ("source", "related"),
    [
        (
            "const obj = { [require=other](require) {} }; require('./owner.cjs');",
            False,
        ),
        (
            "const obj = { [eval(text)](eval) {} }; require('./owner.cjs');",
            False,
        ),
        ("class Example { [require('./owner.cjs')](require) {} }", True),
        (
            "const load=require; const obj = { [load('./owner.cjs')](load) {} };",
            True,
        ),
    ],
    ids=["outer-write", "outer-eval", "outer-request", "outer-loader-alias"],
)
def test_method_definition_scope_reaches_only_qualified_file_relationships(
    tmp_path: Path,
    native: TreeSitterRangeProvider,
    suffix: str,
    visibility: str,
    source: str,
    related: bool,
) -> None:
    _assert_file_relationships(tmp_path, native, suffix, visibility, source, related)


@pytest.mark.parametrize("suffix", ["ts", "tsx"])
@pytest.mark.parametrize("visibility", ["source", "outline"])
@pytest.mark.parametrize(
    ("source", "related"),
    [
        (
            "class Example { method(@decorate(require=other) require: unknown) {} } "
            "require('./owner.cjs');",
            False,
        ),
        (
            "class Example { method(@decorate(eval(text)) eval: unknown) {} } "
            "require('./owner.cjs');",
            False,
        ),
        (
            "class Example { method(@decorate(require('./owner.cjs')) require: unknown) {} }",
            True,
        ),
        (
            "const load=require; class Example { "
            "method(@decorate(load('./owner.cjs')) load: unknown) {} }",
            True,
        ),
    ],
    ids=["outer-write", "outer-eval", "outer-request", "outer-loader-alias"],
)
def test_parameter_decorator_scope_reaches_only_qualified_file_relationships(
    tmp_path: Path,
    native: TreeSitterRangeProvider,
    suffix: str,
    visibility: str,
    source: str,
    related: bool,
) -> None:
    _assert_file_relationships(tmp_path, native, suffix, visibility, source, related)


def _assert_file_relationships(
    tmp_path: Path,
    native: TreeSitterRangeProvider,
    suffix: str,
    visibility: str,
    source: str,
    related: bool,
) -> None:
    consumer = f"consumer.test.{suffix}"
    files = {
        consumer: source + "\n",
        "owner.cjs": "function owner() { return 1; }\nexports.owner=owner;\n",
        ".hashmarks-context.toml": _policy(
            denied=(), outlined=(consumer,) if visibility == "outline" else ()
        ),
    }
    expected = [consumer] if related else []
    with _codemap(tmp_path, files, provider=native) as cm:
        cm.index.sync()
        member = cm.store.file_row(consumer)
        assert member is not None and member["parse_error"] is None
        if visibility == "source":
            (request,) = [
                row
                for row in assert_records(cm.source.bindings(consumer)["facts"])
                if row["kind"] == "module-declaration"
            ]
            _assert_request(request, qualified=related)
        edges = assert_records(cm.relationships.deps(consumer)["edges"])
        if related:
            (edge,) = edges
            assert edge["target"] == "./owner.cjs"
            assert edge["confidence"] == "source-binding"
            assert edge["resolved_paths"] == ["owner.cjs"]
            assert edge["resolved_symbols"] == []
            assert edge["symbol_resolution"] == "unresolved"
        else:
            assert edges == []
        assert cm.relationships.affected("owner.cjs")["affected_files"] == expected
        assert cm.relationships.tests("owner.cjs")["tests"] == expected
        packet = cm.structure.navigation_profile(["owner.cjs::owner"])
    (target,) = assert_records(packet["targets"])
    assert target["verification_paths"] == expected
    assert target["verification_path_reasons"] == [["file-impact"] for _ in expected]
    dimensions = assert_object(target["dimensions"])
    assert dimensions["verifier_file_count"] == len(expected)
    assert dimensions["target_exact_caller_count"] == 0
    assert dimensions["cross_file_symbol_count"] == 0
    assert assert_object(target["coverage"])["call_analysis"] == "unavailable"
    assert packet["negative_evidence_admissible"] is False
