"""Exception aliases belong to their direct conditional entry in lexical order."""

from __future__ import annotations

import ast
import json
from unittest.mock import patch

import pytest

from hashmarks.codemap import python_binding_scope as lexical
from hashmarks.codemap.python_exports import _binding_writes
from hashmarks.codemap.source_binding_contract import BindingObservationBound
from hashmarks.python_ast_cache import parse_python_ast


@pytest.mark.parametrize("clause", ["except", "except*"])
def test_alias_precedes_type_and_body_without_losing_competing_sites(
    clause: str,
) -> None:
    tree = parse_python_ast(
        "from pkg import err\n"
        "try:\n    before = 1\n"
        f"{clause} (kind := ValueError) as err:\n    err = (other := err)\n"
        f"{clause} TypeError as err:\n    del err\n"
        "else:\n    ok = 1\n"
        "finally:\n    cleanup = 1\n"
        "err = replacement\n"
    )
    first, statement, last = tree.body
    expected = ["before", "err", "kind", "err", "other", "err", "err", "ok", "cleanup"]
    assert list(_binding_writes(statement)) == expected
    with (
        lexical.observe_scope_costs() as costs,
        patch.object(lexical, "_scope_bindings", wraps=lexical._scope_bindings) as bind,
        patch.object(lexical, "_binding_writes", wraps=_binding_writes) as walk,
    ):
        result = lexical.PythonScopes(tree)
    assert bind.call_args.args[1][1] == (statement, expected)
    assert all(c.args[0] is not statement for c in walk.call_args_list)
    assert costs.rescanned_entries == 0
    handlers = costs.exception_handlers
    assert handlers.visits == handlers.named == 2
    assert handlers.visitor_entries == 1 and handlers.visitor_writes == len(expected)
    competing = result.root.bindings["err"]
    assert competing.kind == "unknown" and competing.reason == "competing-bindings"
    assert [s for s, _ in competing.writes] == [first, *([statement] * 4), last]
    assert [b.kind if b else None for _, b in competing.writes] == [
        "import",
        None,
        None,
        None,
        None,
        "alias",
    ]
    for name in set(expected) - {"err"}:
        assert result.root.bindings[name].reason == "conditional-or-unsupported-binding"


def test_named_and_bare_handlers_keep_outer_entry_and_nested_scope_distinct() -> None:
    tree = parse_python_ast(
        "if enabled:\n"
        "    try: pass\n"
        "    except LookupError as outer:\n"
        "        def nested():\n"
        "            try: pass\n"
        "            except KeyError as inner: return inner\n"
        "    except: pass\n"
        "try: pass\n"
        "except OSError: pass\n"
    )
    with lexical.observe_scope_costs() as costs:
        result = lexical.PythonScopes(tree)
    assert list(result.root.bindings) == ["outer", "nested"]
    assert result.root.bindings["outer"].reason == "conditional-or-unsupported-binding"
    assert list(result.scopes[1].bindings) == ["inner"]
    assert (
        result.scopes[1].bindings["inner"].reason
        == "conditional-or-unsupported-binding"
    )
    assert costs.exception_handlers.record() == {
        "visits": 4,
        "named": 2,
        "visitor_entries": 3,
        "visitor_writes": 3,
        "visitor_empty": 1,
        "supplied_entries": 0,
        "rescans_by_reason": {},
    }
    assert "outer" not in json.dumps(costs.record())


def test_later_pattern_discards_handler_prefix_once_and_restores_collection() -> None:
    tree = parse_python_ast(
        "from lib import err\n"
        "try: pass\n"
        "except ValueError as err:\n"
        "    before = err\n"
        "    match before:\n"
        "        case [head, *tail]: after = head\n"
        "next_item = other\n"
    )
    with lexical.observe_scope_costs() as costs:
        result = lexical.PythonScopes(tree)
    assert costs.exception_handlers.rescans == {"pattern_match": 1}
    assert costs.exception_handlers.visitor_entries == 0
    assert costs.rescanned_entries == 1 and costs.reused_entries == 2
    assert [s for s, _ in result.root.bindings["err"].writes] == tree.body[:2]
    assert list(result.root.bindings) == [
        "err",
        "before",
        "head",
        "tail",
        "after",
        "next_item",
    ]
    assert result.root.bindings["next_item"].kind == "alias"


def test_nonstandard_handler_fields_keep_ordered_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tree = parse_python_ast("try: pass\nexcept (kind := ValueError) as err: body=err\n")
    handler = next(n for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler))
    monkeypatch.setattr(handler, "_fields", ("body", "name", "type"))
    with lexical.observe_scope_costs() as costs:
        result = lexical.PythonScopes(tree)
    assert costs.exception_handlers.rescans == {"exception_handler": 1}
    assert costs.rescans["exception_handler"].by_entry_type == {"Try": 1}
    assert list(result.root.bindings) == ["err", "body", "kind"]


def test_node_limit_before_handler_completion_leaves_no_writes_or_diagnostic_sites(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tree = parse_python_ast("try: pass\nexcept TypeError as err: result = err\n")
    full = lexical.PythonScopes(tree)
    start = next(
        i for i, n in enumerate(full.nodes) if isinstance(n, ast.ExceptHandler)
    )
    for bound in range(start, len(full.nodes)):
        monkeypatch.setattr(lexical, "MAX_BINDING_NODES", bound)
        partial = lexical.PythonScopes.__new__(lexical.PythonScopes)
        with (
            lexical.observe_scope_costs() as costs,
            pytest.raises(BindingObservationBound),
        ):
            partial.__init__(tree)
        assert partial.nodes == full.nodes[:bound]
        assert not partial.root.bindings and not partial._handler_sites
        assert costs.reused_entries == costs.rescanned_entries == 0
        assert "exception_handlers" not in costs.record()
