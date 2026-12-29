"""Reusing the syntax visit must preserve every ordered lexical write."""

from __future__ import annotations

import ast
from unittest.mock import patch

import pytest

from hashmarks.codemap import python_binding_scope as lexical
from hashmarks.codemap.python_exports import _binding_writes
from hashmarks.codemap.source_binding_contract import BindingObservationBound
from hashmarks.python_ast_cache import parse_python_ast


@pytest.mark.parametrize(
    "source",
    [
        """import first as name, second as name
from module import member as other
if ready:
    name = other = make((name := obj))
    del other
else:
    a, (b, *tail) = seq
""",
        """@decorate((setting := 2))
async def outer(arg=(default := 1)) -> (result := int):
    typed: float
    def inner(x=(header := 3)):
        nonlocal typed
        typed = x
    same = lambda y=(fallback := 4): (local := y)
    return same(arg)
""",
        """module_hint: int
class Outer:
    field: int
    class Inner:
        global escaped
        escaped = 1
    def method(self):
        self.x = (x := 1)
        return x
""",
        """def run(items):
    result = {(key := k): (value := v) for k, values in items
              if (first := k) for v in values if (keep := v)}
    return [(last := item) for item in result]
""",
        """def run(data):
    try:
        match data:
            case {"name": captured, **rest} if (valid := captured):
                label = captured
            case [head, *tail]:
                label = head
    except ValueError as exc:
        label = exc
    return label
""",
        """for i in items:
    with manager(i) as resource:
        resource.value += 1
    if i:
        from pkg import impl as handler
    else:
        def handler(): return i
""",
    ],
)
def test_visitor_writes_match_complete_walk_in_each_scope(source: str) -> None:
    tree = parse_python_ast(source)
    original = lexical._scope_bindings
    checked = 0

    def compare(
        scope: lexical.PythonScope,
        entries: list[lexical._BodyEntry],
        collector: lexical.BodyWrites | None,
    ) -> None:
        nonlocal checked
        assert [node for node, _ in entries] == lexical._scope_body(scope)
        for node, names in entries:
            if not isinstance(names, lexical._Missing):
                assert names == list(
                    _binding_writes(
                        node,
                        annotation_targets_bind=scope.kind not in {"module", "class"},
                    )
                )
                checked += 1
        original(scope, entries, collector)

    with (
        patch.object(lexical, "_scope_bindings", compare),
        lexical.observe_scope_costs() as costs,
    ):
        syntax = lexical.PythonScopes(tree)
    assert costs.reused_entries == checked > 0
    assert costs.scopes == len(syntax.scopes)
    assert not syntax._entries


def test_repeated_and_conditional_writes_keep_their_direct_statements() -> None:
    tree = parse_python_ast(
        "from pkg import item as api\n"
        "if flag:\n    api = (api := replacement)\n"
        "del api\n"
        "api = replacement\n"
    )
    with patch.object(lexical, "_binding_writes", wraps=_binding_writes) as walk:
        syntax = lexical.PythonScopes(tree)
    # A store or delete is a leaf. No statement subtree needs a second walk.
    assert all(isinstance(call.args[0], ast.Name) for call in walk.call_args_list)
    binding = syntax.root.bindings["api"]
    assert binding.reason == "competing-bindings"
    first, conditional, deletion, last = tree.body
    assert [node for node, _ in binding.writes] == [
        first,
        conditional,
        conditional,
        deletion,
        last,
    ]
    assert [item.kind if item else None for _, item in binding.writes] == [
        "import",
        None,
        None,
        None,
        "alias",
    ]


def test_special_suites_discard_partial_writes_and_restore_outer_collection() -> None:
    tree = parse_python_ast(
        "def f(arg=(outer := 1)):\n"
        "    if arg:\n        before = 1\n        values = [(seen := x) for x in arg]\n        after = 2\n"
        "    return (done := values)\n"
        "later = 3\n"
    )
    with lexical.observe_scope_costs() as costs:
        syntax = lexical.PythonScopes(tree)
    assert costs.rescanned_entries == 1
    assert set(syntax.root.bindings) == {"outer", "f", "later"}
    body = syntax.scopes[1]
    assert set(body.bindings) == {"arg", "before", "values", "seen", "after", "done"}
    assert body.bindings["before"].reason == "conditional-or-unsupported-binding"
    assert syntax.scopes[2].bindings["x"].kind == "parameter"


def test_scope_accounting_respects_node_bound_and_context_lifetime(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tree = ast.parse(
        "a = 1  # type: ignore\nimport one, two, three\n", type_comments=True
    )
    total = sum(1 for _ in ast.walk(tree))
    with lexical.observe_scope_costs() as successful:
        with lexical.observe_scope_costs() as limited, monkeypatch.context() as cap:
            cap.setattr(lexical, "MAX_BINDING_NODES", total - 1)
            with pytest.raises(BindingObservationBound):
                lexical.PythonScopes(tree)
        lexical.PythonScopes(tree)
    lexical.PythonScopes(tree)
    assert limited.builds == limited.bounded == 1
    assert limited.nodes == total - 1
    assert limited.reused_entries == limited.rescanned_entries == 0
    assert successful.builds == 1 and successful.bounded == 0
    assert successful.nodes == total and successful.scopes == 1
    assert successful.reused_entries == 2 and successful.rescanned_entries == 0
