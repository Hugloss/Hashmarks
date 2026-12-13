"""Function-local from-imports retain qualified call identity and uncertainty."""

from __future__ import annotations

from pathlib import Path
from textwrap import indent

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks.codemap import CodeMap, python_binding_scope


def _package(root: Path) -> None:
    package = root / "pkg"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "impl.py").write_text("def build():\n    value = 2\n    return value\n")
    (package / "exports.py").write_text("from .impl import build as exported\n")
    (root / "decoy.py").write_text("def build(): return 0\ndef create(): return 0\n")


def _calls(packet: dict[str, object], name: str) -> list[dict[str, object]]:
    return [
        row for row in assert_records(packet["edges"]) if row["target_text"] == name
    ]


@pytest.mark.parametrize(
    ("statement", "name"),
    [
        ("from .impl import build", "build"),
        ("from pkg.impl import build", "build"),
        ("from .impl import build as create", "create"),
        ("from .exports import exported as create", "create"),
        ("from .impl import (\n    build as create,\n)", "create"),
    ],
)
@pytest.mark.parametrize("asynchronous", [False, True])
def test_local_from_import_resolves_qualified_forward_and_reverse_calls(
    tmp_path: Path, statement: str, name: str, asynchronous: bool
) -> None:
    _package(tmp_path)
    prefix = "async " if asynchronous else ""
    (tmp_path / "pkg/consumer.py").write_text(
        f"{prefix}def invoke():\n"
        + indent(statement, "    ")
        + f"\n    return {name}()\n"
    )
    with CodeMap(tmp_path) as cm:
        forward = cm.structure.locality("pkg/consumer.py::invoke", max_depth=1)
        reverse = cm.structure.locality("pkg/impl.py::build", max_depth=0)
    assert [row["resolved_symbol_id"] for row in _calls(forward, name)] == [
        "pkg/impl.py::build"
    ]
    owner = assert_records(reverse["nodes"])[0]
    assert {
        (row["path"], row["source"]) for row in assert_records(owner["exact_callers"])
    } == {("pkg/consumer.py", "invoke")}


def test_navigation_profile_follows_its_local_import_facade_shape(
    tmp_path: Path,
) -> None:
    _package(tmp_path)
    (tmp_path / "pkg/consumer.py").write_text(
        "from .impl import build\n"
        "def module_call(): return build()\n"
        "class Facade:\n"
        "    def build(self):\n"
        "        from .impl import build\n"
        "        return build()\n"
        "def rebound(replacement):\n"
        "    from .impl import build\n"
        "    build = replacement\n"
        "    return build()\n"
    )
    targets = [
        "pkg/consumer.py::" + name
        for name in ("module_call", "Facade.build", "rebound")
    ]
    with CodeMap(tmp_path) as cm:
        profile = cm.structure.navigation_profile(targets)
        detail = cm.structure.locality(targets[1], max_depth=1)
    rows = assert_records(profile["targets"])
    for row in rows[:2]:
        dimensions = assert_object(row["dimensions"])
        assert dimensions["symbol_count"] == dimensions["file_count"] == 2
        assert dimensions["external_or_unindexed_call_count"] == 0
    assert rows[1]["dimensions"] == detail["dimensions"]
    assert assert_object(rows[2]["dimensions"])["symbol_count"] == 1
    assert [row["resolved_symbol_id"] for row in _calls(detail, "build")] == [
        "pkg/impl.py::build"
    ]


@pytest.mark.parametrize(
    ("parameters", "body"),
    [
        ("replacement", "from .impl import build\nbuild = replacement\nreturn build()"),
        ("", "from .impl import build\ndel build\nreturn build()"),
        ("build", "from .impl import build\nreturn build()"),
        ("condition", "if condition:\n    from .impl import build\nreturn build()"),
        (
            "",
            "try:\n    from .impl import build\nexcept ImportError:\n    pass\nreturn build()",
        ),
        ("", "from .impl import build\nfrom decoy import build\nreturn build()"),
        ("", "value = build()\nfrom .impl import build\nreturn value"),
        ("", "from .impl import build; return build()"),
        ("", "global build\nfrom .impl import build\nreturn build()"),
        (
            "replacement",
            "from .impl import build\nlocals()['build'] = replacement\nreturn build()",
        ),
        ("values", "from .impl import build\nreturn [build() for build in values]"),
        ("values", "from .impl import build\nreturn (lambda build: build())(values)"),
        ("replacement", "from .impl import build\nreturn build()\nbuild = replacement"),
    ],
)
def test_local_from_import_uncertainty_never_becomes_an_exact_call(
    tmp_path: Path, parameters: str, body: str
) -> None:
    _package(tmp_path)
    (tmp_path / "pkg/consumer.py").write_text(
        f"def invoke({parameters}):\n" + indent(body, "    ") + "\n"
    )
    with CodeMap(tmp_path) as cm:
        forward = cm.structure.locality("pkg/consumer.py::invoke", max_depth=1)
        reverse = cm.structure.locality("pkg/impl.py::build", max_depth=0)
    assert [row["resolved_symbol_id"] for row in _calls(forward, "build")] == [None]
    assert assert_records(reverse["nodes"])[0]["exact_callers"] == []


@pytest.mark.parametrize(
    "source",
    [
        "def outer():\n    from .impl import build\n    def invoke():\n        return build()\n    return invoke\n",
        "def outer(build):\n    def invoke():\n        return build()\n    return invoke\n",
        "def outer():\n    build = None\n    def invoke():\n        nonlocal build\n        from .impl import build\n        return build()\n    return invoke\n",
    ],
)
def test_closure_bindings_do_not_borrow_a_function_local_import(
    tmp_path: Path, source: str
) -> None:
    _package(tmp_path)
    (tmp_path / "pkg/consumer.py").write_text(source)
    with CodeMap(tmp_path) as cm:
        result = cm.structure.locality("pkg/consumer.py::outer.invoke", max_depth=1)
    assert [row["resolved_symbol_id"] for row in _calls(result, "build")] == [None]


@pytest.mark.parametrize("module", ["missing", "cycle_a", "conflict"])
def test_unqualified_import_target_cannot_resolve_to_a_same_named_declaration(
    tmp_path: Path, module: str
) -> None:
    _package(tmp_path)
    (tmp_path / "pkg/cycle_a.py").write_text("from .cycle_b import build\n")
    (tmp_path / "pkg/cycle_b.py").write_text("from .cycle_a import build\n")
    (tmp_path / "pkg/conflict.py").write_text(
        "from .impl import build\nfrom decoy import build\n"
    )
    (tmp_path / "pkg/consumer.py").write_text(
        f"def invoke():\n    from .{module} import build\n    return build()\n"
    )
    with CodeMap(tmp_path) as cm:
        result = cm.structure.locality("pkg/consumer.py::invoke", max_depth=1)
    assert [row["resolved_symbol_id"] for row in _calls(result, "build")] == [None]


@pytest.mark.parametrize(
    "module_import", ["from . import impl", "import pkg.impl as impl"]
)
@pytest.mark.parametrize(
    "from_import", ["from .impl import build", "from pkg.impl import build"]
)
@pytest.mark.parametrize(
    "write",
    [
        "impl.build = replacement",
        "del impl.build",
        "setattr(impl, 'build', replacement)",
    ],
)
def test_source_import_member_writes_preserve_uncertainty_and_sibling_calls(
    tmp_path: Path, module_import: str, from_import: str, write: str
) -> None:
    _package(tmp_path)
    consumer = tmp_path / "pkg/consumer.py"
    with CodeMap(tmp_path) as cm:
        for changed in (True, False):
            mutation = write if changed else write.replace("build", "other")
            consumer.write_text(
                f"{module_import}\ndef invoke(replacement):\n"
                f"    {mutation}\n    {from_import}\n    return build()\n"
            )
            forward = cm.structure.locality("pkg/consumer.py::invoke", max_depth=1)
            reverse = cm.structure.locality("pkg/impl.py::build", max_depth=0)
            assert [row["resolved_symbol_id"] for row in _calls(forward, "build")] == [
                None if changed else "pkg/impl.py::build"
            ]
            assert [
                row["source"]
                for row in assert_records(
                    assert_records(reverse["nodes"])[0]["exact_callers"]
                )
            ] == ([] if changed else ["invoke"])


def test_repeated_local_aliases_cannot_hide_a_truncated_reverse_search(
    tmp_path: Path,
) -> None:
    _package(tmp_path)
    (tmp_path / "pkg/consumer.py").write_text(
        "".join(
            f"def caller_{number}():\n    from .impl import build as repeated\n    return repeated()\n"
            for number in range(17)
        )
        + "def later():\n    from .impl import build as another\n    return another()\n"
    )
    with CodeMap(tmp_path) as cm:
        reverse = cm.structure.locality("pkg/impl.py::build", max_depth=0)
    assert (
        assert_records(reverse["nodes"])[0]["caller_reference_bound_complete"] is False
    )


def test_unavailable_local_binding_facts_keep_reverse_search_incomplete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _package(tmp_path)
    (tmp_path / "pkg/exports.py").write_text("")
    (tmp_path / "pkg/consumer.py").write_text(
        "def invoke():\n    from .impl import build as create\n    return create()\n"
    )
    with CodeMap(tmp_path) as cm:
        before = cm.structure.locality("pkg/impl.py::build", max_depth=0)
        with monkeypatch.context() as bound:
            bound.setattr(python_binding_scope, "MAX_BINDING_NODES", 2)
            limited = cm.structure.locality(
                "pkg/impl.py::build", max_depth=0, refresh=False
            )
        after = cm.structure.locality("pkg/impl.py::build", max_depth=0, refresh=False)
    assert assert_records(before["nodes"])[0]["exact_caller_count"] == 1
    assert assert_records(after["nodes"])[0]["exact_caller_count"] == 1
    assert assert_records(limited["nodes"])[0]["exact_callers"] == []
    assert (
        assert_records(limited["nodes"])[0]["caller_reference_bound_complete"] is False
    )


def test_source_write_to_a_reexported_leaf_cannot_gain_call_authority(
    tmp_path: Path,
) -> None:
    _package(tmp_path)
    consumer = tmp_path / "pkg/consumer.py"
    with CodeMap(tmp_path) as cm:
        for member in ("build", "other"):
            consumer.write_text(
                "from . import impl\ndef invoke(replacement):\n"
                f"    impl.{member} = replacement\n"
                "    from .exports import exported as create\n"
                "    return create()\n"
            )
            forward = cm.structure.locality("pkg/consumer.py::invoke", max_depth=1)
            reverse = cm.structure.locality("pkg/impl.py::build", max_depth=0)
            assert [row["resolved_symbol_id"] for row in _calls(forward, "create")] == [
                None if member == "build" else "pkg/impl.py::build"
            ]
            assert [
                row["source"]
                for row in assert_records(
                    assert_records(reverse["nodes"])[0]["exact_callers"]
                )
            ] == ([] if member == "build" else ["invoke"])
