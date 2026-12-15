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
