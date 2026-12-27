import ast
from pathlib import Path
from unittest.mock import patch

import pytest

from hashmarks.codemap import python_exports
from hashmarks.codemap.python_exports import (
    python_export_binding,
    python_export_bindings,
    python_export_is_declaration,
    python_function_scope_binds,
    static_string_names,
)
from hashmarks.python_ast_cache import read_python_ast


def _value(source: str) -> ast.expr:
    node = ast.parse(source).body[0]
    assert isinstance(node, ast.Assign)
    return node.value


def test_static_string_names_accepts_literal_collections() -> None:
    assert static_string_names(_value("names = ['Public', 'Other']")) == [
        "Public",
        "Other",
    ]
    assert static_string_names(_value("names = ('Public',)")) == ["Public"]
    assert static_string_names(_value("names = {'Public'}")) == ["Public"]


def test_static_string_names_rejects_runtime_or_mixed_values() -> None:
    assert static_string_names(_value("names = exported_names")) is None
    assert static_string_names(_value("names = ['Public', dynamic_name]")) is None
    assert static_string_names(None) is None


@pytest.mark.parametrize(
    ("source", "kind", "targets", "declared"),
    [
        ("def Public(): pass", "local", [], True),
        ("class Public: pass", "local", [], True),
        ("def other():\n    Public = 1", "unknown", [], False),
        ("def other(value=(Public := 1)): pass", "ambiguous", [], False),
        ("other = lambda: (Public := 1)", "unknown", [], False),
        ("other = lambda value=(Public := 1): value", "ambiguous", [], False),
        ("other = [Public for Public in items]", "unknown", [], False),
        (
            "other = [item for item in items if (Public := item)]",
            "ambiguous",
            [],
            False,
        ),
        (
            "class Outer:\n    try:\n        pass\n    except ValueError:\n"
            "        class Inner:\n            match key:\n                case 1:\n"
            "                    global Public\n                    Public = value",
            "ambiguous",
            [],
            False,
        ),
        (
            "class Outer:\n    def later(self):\n        global Public\n        Public = value",
            "unknown",
            [],
            False,
        ),
        ("class Other(metaclass=(Public := factory)): pass", "ambiguous", [], False),
        (
            "from .first import Public\nfrom .second import Public",
            "ambiguous",
            [".first.Public", ".second.Public"],
            False,
        ),
        ("if TYPE_CHECKING:\n    from .first import Public", "ambiguous", [], False),
        (
            "try:\n    from .first import *\nexcept ImportError:\n    pass",
            "ambiguous",
            [],
            False,
        ),
        (
            "if condition:\n    from .first import *\nclass Public: pass",
            "local",
            [],
            True,
        ),
        ("try:\n    call()\nexcept Error as Public:\n    pass", "ambiguous", [], False),
        (
            "match value:\n    case {'key': item, **Public}: pass",
            "ambiguous",
            [],
            False,
        ),
        ("def Public(): pass\nPublic: object", "local", [], True),
        ("def Public(): pass\nPublic: object = 1", "local", [], False),
        (
            "class Public: pass\nfrom .impl import Internal as Public",
            "reexport",
            [".impl.Internal"],
            False,
        ),
        ("from .impl import *", "star", [".impl.Public"], False),
    ],
)
def test_snapshot_binding_artifact_preserves_scope_and_order(
    source: str,
    kind: str,
    targets: list[str],
    declared: bool,
) -> None:
    tree = ast.parse(source)
    indexed = python_export_bindings("/repo/module.py", (1, 2, 3, 4, 5), tree)
    observed = indexed.binding("Public")
    assert (observed.kind, list(observed.targets)) == (kind, targets)
    assert (observed.declaration is not None) is declared
    assert python_export_binding(tree, "Public") == (kind, targets)
    assert python_export_is_declaration(tree, "Public") is declared


def test_source_only_binding_observes_mutated_input_and_new_snapshot() -> None:
    tree = ast.parse("class Public: pass")
    assert python_export_is_declaration(tree, "Public") is True
    declaration = tree.body[0]
    assert isinstance(declaration, ast.ClassDef)
    declaration.name = "Other"
    assert python_export_binding(tree, "Public") == ("unknown", [])
    first = python_export_bindings(
        "/repo/module.py", (1, 2, 3, 4, 5), ast.parse("from .left import Public")
    )
    second = python_export_bindings(
        "/repo/module.py", (1, 2, 3, 4, 5), ast.parse("from .right import Public")
    )
    assert first.binding("Public").targets == (".left.Public",)
    assert second.binding("Public").targets == (".right.Public",)


def test_function_scope_reuses_only_complete_writes_from_the_same_tree(
    tmp_path: Path,
) -> None:
    path = tmp_path / "module.py"
    text = (
        "def outer(param):\n"
        "    early = 0\n"
        "    if flag: late = 1\n"
        "    async def inner(value=(header := 1)):\n"
        "        typed: int\n"
        "        return [item for item in values if (seen := item)]\n"
    )
    path.write_text(text)
    snapshot = read_python_ast(path)

    def binds(name: str) -> bool:
        return python_function_scope_binds(
            snapshot, "outer.inner", name, absolute_path=str(path)
        )

    assert binds("early")
    assert binds("late")  # The earlier hit did not observe the entire closure.
    assert not binds("item")  # The comprehension target is local.
    with patch.object(python_exports, "_binding_writes", side_effect=AssertionError):
        assert not binds("external")
        for name in ("early", "late", "param", "value", "header", "typed", "seen"):
            assert binds(name)

    path.write_text(text.replace("late", "next"))
    snapshot = read_python_ast(path)
    assert not binds("late")
    assert binds("next")


def test_repeated_functions_keep_separate_body_writes(tmp_path: Path) -> None:
    path = tmp_path / "module.py"
    path.write_text("def run(): a = 1\ndef run(): b = 2\n")
    snapshot = read_python_ast(path)

    def binds(source: str, name: str) -> bool:
        return python_function_scope_binds(
            snapshot, source, name, absolute_path=str(path)
        )

    assert binds("run", "unknown")
    assert binds("run@L3", "unknown")
    assert not binds("run@L1", "b")
    assert not binds("run@L2", "a")
    assert binds("run@L1", "a")
    assert binds("run@L2", "b")


def test_local_probe_does_not_inspect_unrelated_module_writes(tmp_path: Path) -> None:
    path = tmp_path / "module.py"
    path.write_text("OTHER = build()\ndef run():\n    local = 1\n    return local\n")
    snapshot = read_python_ast(path)
    module_statement = snapshot.tree.body[0]
    with patch.object(
        python_exports, "_binding_writes", wraps=python_exports._binding_writes
    ) as probe:
        assert python_function_scope_binds(
            snapshot, "run", "local", absolute_path=str(path)
        )
        assert not python_function_scope_binds(
            snapshot, "run", "outer", absolute_path=str(path)
        )
        assert all(
            call.args[0] is not module_statement for call in probe.call_args_list
        )

    exports = python_export_bindings(str(path), snapshot.identity, snapshot.tree)
    assert exports.binding("OTHER").kind == "local"
    with patch.object(python_exports, "_binding_writes", side_effect=AssertionError):
        assert exports.binding("OTHER").kind == "local"


@pytest.mark.parametrize(
    "source",
    [
        "from a import value as alias\nfrom b import value as alias\n",
        "from a import *\nfrom b import value as alias\n",
        "from a import value as alias\nif flag:\n    from b import *\n",
        "from a import value as alias\nalias: int\n",
        "def first(arg=(alias := 2)): pass\n",
        "class Holder:\n    global alias\n    alias = 3\n",
        "def alias(): pass\nalias = None\ndef alias(): pass\n",
        "from a import value as alias\nif flag:\n    del alias\n",
        "import package.member as alias\nimport other.member\n",
    ],
)
def test_export_index_preserves_complete_ordered_walk(source: str) -> None:
    tree = ast.parse(source)
    exports = python_export_bindings("/repo/mod.py", (1, 2, 3, 4, 5), tree)
    for query in ("alias", "other", "value", "missing"):
        for line in (None, 1, 2, 4):
            assert exports.binding(
                query, before_line=line
            ) == python_exports._export_binding(tree.body, query, before_line=line)


def test_ordered_name_index_skips_unrelated_statements_without_caching_misses() -> None:
    tree = ast.parse("import a\nfrom b import value as public\nimport c\n")
    exports = python_export_bindings("/repo/mod.py", (1, 2, 3, 4, 5), tree)
    with patch.object(
        python_exports,
        "_statement_export_binding",
        wraps=python_exports._statement_export_binding,
    ) as observe:
        assert exports.binding("public").targets == ("b.value",)
        assert exports.binding("public", before_line=2).kind == "ambiguous"
        for n in range(100):
            assert exports.binding(f"missing{n}").kind == "unknown"
    assert [call.args[0] for call in observe.call_args_list] == [tree.body[1]] * 2
    assert set(exports._by_name) == {"a", "public", "c"}


def test_class_lookups_reuse_only_the_selected_tree_and_namespace() -> None:
    source = (
        "class Outer:\n"
        "    def member(self): pass\n"
        "    class Inner:\n"
        "        global escaped\n"
        "        escaped = 1\n"
        "        def member(self): pass\n"
    )
    tree = ast.parse(source)
    origin = (1, 2, 3, 4, 5)
    exports = python_export_bindings("/repo/mod.py", origin, tree)
    outer = python_exports.python_class_node(exports, "Outer")
    inner = python_exports.python_class_node(exports, "Outer.Inner")
    assert outer is not None and inner is not None
    assert exports.class_scope(inner).binding("escaped").kind == "ambiguous"
    assert exports.class_scope(outer).binding("escaped").kind == "unknown"
    assert exports.binding("escaped").kind == "ambiguous"
    assert exports.class_scope(inner).binding("member").declaration is inner.body[-1]
    with patch.object(python_exports, "_binding_writes", side_effect=AssertionError):
        assert python_exports.python_class_node(exports, "Outer.Inner") is inner
        assert exports.class_scope(outer).binding("member").declaration is outer.body[0]
        assert (
            exports.class_scope(inner).binding("member", before_line=6).kind
            == "ambiguous"
        )
    other = ast.parse(source.replace("member", "renamed"))
    updated = python_export_bindings("/repo/mod.py", origin, other)
    current = python_exports.python_class_node(updated, "Outer.Inner")
    assert current is not None and current is not inner
    assert updated.class_scope(current).binding("member").kind == "unknown"
    assert (
        updated.class_scope(current).binding("renamed").declaration is current.body[-1]
    )


def test_complete_export_reuse_keeps_line_order_and_ambiguity() -> None:
    tree = ast.parse(
        "from left import public\nfrom right import public\ndef local(): pass\n"
    )
    exports = python_export_bindings("/repo/mod.py", (1, 2, 3, 4, 5), tree)
    costs = python_exports.ExportCosts()
    first = exports.binding("public", costs=costs)
    assert first.kind == "ambiguous"
    assert first.targets == ("left.public", "right.public")
    assert exports.binding("public", before_line=1, costs=costs).targets == (
        "left.public",
    )
    assert exports.binding("public", costs=costs) is first
    assert exports.binding("local", before_line=3, costs=costs).kind == "ambiguous"
    assert exports.binding("local", costs=costs).declaration is tree.body[2]
    assert (costs.walks, costs.reuses) == (4, 1)


def test_export_results_are_bounded_and_do_not_retain_wildcard_or_absent_queries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(python_exports, "_MAX_EXPORT_RESULTS", 1)
    origin = (1, 2, 3, 4, 5)
    tree = ast.parse("import a\nimport b")
    exports = python_export_bindings("/repo/mod.py", origin, tree)
    for name in ("missing", "a", "b", "b"):
        assert exports.binding(name) == python_exports._export_binding(tree.body, name)
    assert list(exports._resolved) == ["a"]
    wildcard = ast.parse("from a import *\nfrom b import public\n")
    competing = python_export_bindings("/repo/mod.py", origin, wildcard)
    for name in ("public", "missing", "public"):
        assert competing.binding(name) == python_exports._export_binding(
            wildcard.body, name
        )
    assert not competing._resolved


def test_write_costs_distinguish_lexical_repeats_from_cutoff_queries() -> None:
    from hashmarks.codemap.python_binding_scope import PythonScopes

    source = "from left import public\nfrom right import public\nvalue = (value := 1)\n"
    tree = ast.parse(source)
    exports = python_export_bindings("/repo/mod.py", (1, 2, 3, 4, 5), tree)
    with python_exports.observe_export_costs() as costs:
        syntax = PythonScopes(tree)
        assert syntax.root.bindings["value"].reason == "competing-bindings"
        for line in (1, 1, 3, None, None):
            assert exports.binding(
                "public", before_line=line
            ) == python_exports._export_binding(tree.body, "public", before_line=line)
        # The same bytes parsed into a different snapshot cannot be a repeat.
        other = ast.parse(source)
        python_export_bindings("/repo/mod.py", (1, 2, 3, 4, 5), other).binding(
            "public", before_line=1
        )
    report = costs.writes.record()
    assert report["by_first_and_current"] == {"visitor_to_export": 3}
    assert report["repeated_writes"] == 4
    assert report["ordered_queries"] == 4
    assert report["repeated_queries"] == 0
    assert report["ordered_reuses"] == 2
    assert report["by_query"] == {
        "module": {"walks": 1, "repeated": 0, "reuses": 1},
        "module_before_line": {"walks": 3, "repeated": 0, "reuses": 1},
    }
    assert "public" not in repr(report)


def test_partial_local_writes_and_class_global_rules_stay_separate() -> None:
    from hashmarks.codemap.python_binding_scope import PythonScopes

    tree = ast.parse("class C:\n    x = 1\ndef run():\n    a = (b := 1)\n")
    cls, function = tree.body
    assert isinstance(cls, ast.ClassDef) and isinstance(function, ast.FunctionDef)
    exports = python_export_bindings("/repo/m.py", (1, 2, 3, 4, 5), tree)
    with python_exports.observe_export_costs() as costs:
        PythonScopes(tree)
        assert exports.class_scope(cls).binding("x").kind == "local"
        assert exports.function_body_binds(function, "a")
        assert not costs.writes.repeats
        assert not exports.function_body_binds(function, "missing")
        assert exports.function_body_binds(function, "b")
    report = costs.writes.record()
    assert report["function"] == 1
    assert report["by_first_and_current"] == {"visitor_to_function": 1}
    assert report["repeated_writes"] == 2


def test_write_costs_bound_identity_tracking_and_release_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from hashmarks.codemap import python_write_costs

    monkeypatch.setattr(python_write_costs, "_MAX_ENTRIES", 1)
    monkeypatch.setattr(python_write_costs, "_MAX_QUERIES", 1)
    # Force all three walks so this still exercises the observer at capacity.
    monkeypatch.setattr(python_exports, "_MAX_EXPORT_RESULTS", 0)
    tree = ast.parse("a = 1\nb = 2")
    exports = python_export_bindings("/repo/m.py", (1, 2, 3, 4, 5), tree)
    with python_exports.observe_export_costs() as costs:
        for name in ("a", "b", "a"):
            assert exports.binding(name, before_line=3).kind == "local"
    report = costs.writes.record()
    assert report["unclassified"] == report["unclassified_queries"] == 1
    assert report["repeated_queries"] == 1
    assert not costs.writes._queries and not costs.writes._entries


def test_ordered_reuse_distinguishes_class_identity_and_exact_cutoff() -> None:
    tree = ast.parse(
        "from root import item\n"
        "class Same:\n"
        "    from one import item\n"
        "    from two import item\n"
        "class Same:\n"
        "    item = None\n"
        "    def item(self): pass\n"
    )
    exports = python_export_bindings("/repo/mod.py", (1, 2, 3, 4, 5), tree)
    first, second = tree.body[1:]
    assert isinstance(first, ast.ClassDef) and isinstance(second, ast.ClassDef)
    scopes = (exports, exports.class_scope(first), exports.class_scope(second))
    for scope in scopes:
        for line in (None, 3, 4, 7, 8):
            assert scope.binding(
                "item", before_line=line
            ) == python_exports._export_binding(scope.body, "item", before_line=line)
    with patch.object(python_exports, "_export_binding", side_effect=AssertionError):
        assert exports.binding("item").targets == ("root.item",)
        left, right = scopes[1:]
        assert left.binding("item", before_line=3).targets == ("one.item",)
        assert left.binding("item", before_line=4).targets == ("two.item",)
        assert left.binding("item").targets == ("one.item", "two.item")
        assert right.binding("item", before_line=7).kind == "ambiguous"
        assert right.binding("item", before_line=8).declaration is second.body[-1]
        assert right.binding("item").replaces_assignment


def test_one_budget_for_module_classes_and_cutoffs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(python_exports, "_MAX_EXPORT_RESULTS", 2)
    tree = ast.parse("item=1\nclass C:\n    def item(self): pass\n")
    cls = tree.body[1]
    assert isinstance(cls, ast.ClassDef)
    exports = python_export_bindings("/repo/mod.py", (1, 2, 3, 4, 5), tree)
    child = exports.class_scope(cls)
    with python_exports.observe_export_costs() as costs:
        for _ in range(2):
            assert exports.binding("item").kind == "local"
            assert child.binding("item", before_line=3).kind == "ambiguous"
            assert child.binding("item").declaration is cls.body[0]
    assert len(exports._resolved) == 2
    assert costs.writes.record()["by_query"] == {
        "module": {"walks": 1, "reuses": 1, "repeated": 0},
        "class_before_line": {"walks": 1, "reuses": 1, "repeated": 0},
        "class": {"walks": 2, "reuses": 0, "repeated": 1},
    }


def test_cached_cutoff_does_not_cross_snapshot_or_retain_unknowns() -> None:
    origin = (1, 2, 3, 4, 5)
    tree = ast.parse("from old import item")
    first = python_export_bindings("/repo/a.py", origin, tree)
    assert first.binding("item", before_line=2).targets == ("old.item",)
    for path, identity in (("/repo/b.py", origin), ("/repo/b.py", (1, 2, 3, 4, 6))):
        with python_exports.observe_export_costs() as costs:
            current = python_export_bindings(path, identity, tree)
            assert current.binding("item", before_line=2).targets == ("old.item",)
        assert costs.writes.record()["ordered_reuses"] == 0
    other = ast.parse("from new import item")
    updated = python_export_bindings("/repo/a.py", origin, other)
    assert updated.binding("item", before_line=2).targets == ("new.item",)
    for source in ("from old import *", "unrelated = 1"):
        unknown = python_export_bindings("/repo/a.py", origin, ast.parse(source))
        for line in range(100):
            unknown.binding("item", before_line=line)
        assert not unknown._resolved


def test_indexed_receiver_preserves_occurrences_and_shadowing() -> None:
    from hashmarks.codemap.python_call_bindings import PythonMethodCall

    tree = ast.parse(
        "class Service:\n"
        "    def run(self): pass\n"
        "    marker = 1\n"
        "    async def run(self): pass\n"
        "    def stop(self): pass\n"
        "    stop = None\n"
    )
    cls = tree.body[0]
    assert isinstance(cls, ast.ClassDef)
    exports = python_export_bindings("/repo/mod.py", (1, 2, 3, 4, 5), tree)

    def receiver(source: str) -> ast.AST | None:
        call = PythonMethodCall("self", "send", "Service", source)
        return call.receiver_method(cls, exports=exports)

    assert receiver("run") is None
    assert not exports._classes
    assert receiver("run@L4") is cls.body[2]
    with python_exports.observe_export_costs() as costs:
        assert receiver("run") is None
        assert receiver("run@L2") is None
        assert receiver("run@L4") is cls.body[2]
        assert receiver("stop") is None
    report = costs.writes.record()
    assert report["receiver_index_hits"] == report["receiver_lookups"] == 4
    assert report["receiver_statements"] == 8 and report["receiver_skipped"] == 12
