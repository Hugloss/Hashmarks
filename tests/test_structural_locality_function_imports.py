"""Call-site import identity survives aliases but never competing local bindings."""

from pathlib import Path
from textwrap import indent

import pytest
from contract_assertions import assert_object, assert_records
from test_structural_locality import _codemap, _write

from hashmarks.codemap import python_binding_scope


def _package(root: Path) -> None:
    _write(root, "pkg/__init__.py", "")
    _write(root, "pkg/callee.py", "def helper():\n    return 42\n")
    _write(root, "pkg/facade.py", "from .callee import helper as public\n")
    _write(root, "other.py", "def helper(): return 0\ndef chosen(): return 0\n")


@pytest.mark.parametrize(
    ("statement", "name"),
    [
        ("from .callee import helper", "helper"),
        ("from pkg.callee import helper", "helper"),
        ("from .callee import helper as chosen", "chosen"),
        ("from .facade import public as chosen", "chosen"),
        ("from .callee import (\n    helper as chosen,\n)", "chosen"),
    ],
)
@pytest.mark.parametrize("prefix", ["def", "async def"])
def test_local_from_imports_resolve_without_a_module_binding(
    tmp_path: Path, statement: str, name: str, prefix: str
) -> None:
    _package(tmp_path)
    _write(
        tmp_path,
        "pkg/api.py",
        f"{prefix} invoke():\n"
        + indent(statement, "    ")
        + f"\n    return {name}()\n",
    )
    with _codemap(tmp_path) as cm:
        detail = cm.structure.locality("pkg/api.py::invoke", max_depth=1)
        (edge,) = assert_records(detail["edges"])
        assert edge["resolved_symbol_id"] == "pkg/callee.py::helper"
        reverse = cm.structure.locality(
            "pkg/callee.py::helper", max_depth=0, refresh=False
        )
        (node,) = assert_records(reverse["nodes"])
        (caller,) = assert_records(node["exact_callers"])
        assert (caller["path"], caller["source"]) == ("pkg/api.py", "invoke")


def test_local_from_imports_match_module_imports_in_both_directions(
    tmp_path: Path,
) -> None:
    _package(tmp_path)
    _write(
        tmp_path,
        "pkg/api.py",
        "from .callee import helper\n"
        "from other import helper as chosen\n"
        "def module(): return helper()\n"
        "def local():\n    from .callee import helper\n    return helper()\n"
        "async def aliased():\n    from pkg.facade import public as chosen\n    return chosen()\n"
        "class Facade:\n    def helper(self):\n"
        "        from .callee import helper\n        return helper()\n"
        "def outside(): return chosen()\n"
        "def rebound(other):\n    from .callee import helper\n"
        "    helper = other\n    return helper()\n",
    )
    callers = ["module", "local", "aliased", "Facade.helper"]
    targets = [f"pkg/api.py::{source}" for source in callers]
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile([*targets, "pkg/api.py::rebound"])
        *rows, rebound = assert_records(profile["targets"])
        assert assert_object(rebound["dimensions"])["symbol_count"] == 1
        for target, row in zip(targets, rows, strict=True):
            detail = cm.structure.locality(target, max_depth=1, refresh=False)
            (edge,) = assert_records(detail["edges"])
            assert edge["resolved_symbol_id"] == "pkg/callee.py::helper"
            dims = assert_object(row["dimensions"])
            assert dims == detail["dimensions"]
            assert dims["file_count"] == dims["symbol_count"] == 2
            assert dims["external_or_unindexed_call_count"] == 0
        for path, sources in (("pkg/callee.py", callers), ("other.py", ["outside"])):
            reverse = cm.structure.locality(f"{path}::helper", max_depth=0)
            (node,) = assert_records(reverse["nodes"])
            assert {r["source"] for r in assert_records(node["exact_callers"])} == set(
                sources
            )
        limited = cm.structure.locality(
            "pkg/callee.py::helper", max_depth=0, ref_limit_per_symbol=1
        )
        assert (
            assert_records(limited["nodes"])[0]["caller_reference_bound_complete"]
            is False
        )


@pytest.mark.parametrize(
    "body",
    [
        "return helper()\nfrom .callee import helper",
        "result = helper()\nfrom .callee import helper\nreturn result",
        "from .callee import helper; return helper()",
        "if choice: from .callee import helper\nreturn helper()",
        "try:\n    from .callee import helper\nexcept ImportError:\n    pass\nreturn helper()",
        "from .callee import helper\nhelper = choice\nreturn helper()",
        "from .callee import helper\nreturn helper()\nhelper = choice",
        "from .callee import helper\nfrom other import helper\nreturn helper()",
        "global helper\nfrom .callee import helper\nreturn helper()",
        "from .callee import helper\ndel helper\nreturn helper()",
        "from .callee import helper\nreturn [helper() for helper in choice]",
        "from .callee import helper\nreturn lambda helper: helper()",
        "from .callee import helper\nreturn helper(), [helper() for helper in choice]",
        "from .callee import helper\ndef change():\n    nonlocal helper\n    helper = choice\nreturn helper()",
        "from .callee import helper\nlocals()['helper'] = choice\nreturn helper()",
        "import pkg.callee as mod\nmod.helper = choice\nfrom .callee import helper\nreturn helper()",
        "from . import callee as mod\nmod.helper = choice\nfrom pkg.callee import helper\nreturn helper()",
        "import pkg.callee as mod\nmod.helper = choice\nfrom .facade import public as helper\nreturn helper()",
        "from .cycle import helper\nreturn helper()",
        "from .missing import helper\nreturn helper()",
        "from .conflict import helper\nreturn helper()",
    ],
)
def test_function_import_cannot_authorize_an_uncertain_call(
    tmp_path: Path, body: str
) -> None:
    _package(tmp_path)
    _write(tmp_path, "pkg/cycle.py", "from .back import helper\n")
    _write(tmp_path, "pkg/back.py", "from .cycle import helper\n")
    _write(
        tmp_path,
        "pkg/conflict.py",
        "from .callee import helper\nfrom other import helper\n",
    )
    _write(
        tmp_path,
        "pkg/api.py",
        "from other import helper\ndef run(choice):\n" + indent(body, "    ") + "\n",
    )
    with _codemap(tmp_path) as cm:
        detail = cm.structure.locality("pkg/api.py::run", max_depth=1)
        edges = [
            row
            for row in assert_records(detail["edges"])
            if row["target_text"] == "helper"
        ]
        assert edges and all(edge["resolved_symbol_id"] is None for edge in edges)
        for target in ("pkg/callee.py::helper", "other.py::helper"):
            reverse = cm.structure.locality(target, max_depth=0, refresh=False)
            assert assert_records(reverse["nodes"])[0]["exact_callers"] == []


@pytest.mark.parametrize("hops", [8, 9])
def test_local_from_imports_preserve_the_reexport_bound(
    tmp_path: Path, hops: int
) -> None:
    _write(tmp_path, "leaf.py", "def helper(): return 1\n")
    module, name = "leaf", "helper"
    for level in range(hops):
        _write(
            tmp_path,
            f"layer{level}.py",
            f"from {module} import {name} as alias{level}\n",
        )
        module, name = f"layer{level}", f"alias{level}"
    _write(
        tmp_path,
        "api.py",
        f"def call():\n    from {module} import {name}\n    return {name}()\n",
    )
    with _codemap(tmp_path) as cm:
        detail = cm.structure.locality("api.py::call", max_depth=1)
        (edge,) = assert_records(detail["edges"])
        assert edge["resolved_symbol_id"] == ("leaf.py::helper" if hops == 8 else None)
        reverse = cm.structure.locality("leaf.py::helper", max_depth=0, refresh=False)
        (node,) = assert_records(reverse["nodes"])
        assert node["caller_reference_bound_complete"] is (hops == 8)
        assert node["exact_caller_count"] == (1 if hops == 8 else 0)


def test_local_class_import_preserves_qualified_member_writes(tmp_path: Path) -> None:
    _write(tmp_path, "pkg/__init__.py", "")
    _write(
        tmp_path,
        "pkg/impl.py",
        "class Factory:\n    @classmethod\n    def build(cls): return cls()\n",
    )
    _write(tmp_path, "pkg/api.py", "from .impl import Factory as Public\n")
    target = "pkg/impl.py::Factory.build"
    with _codemap(tmp_path) as cm:
        for field in ("other", "build"):
            _write(
                tmp_path,
                "pkg/consumer.py",
                "def call(replacement):\n"
                "    from .impl import Factory as Alias\n"
                f"    Alias.{field} = replacement\n"
                "    from .api import Public\n"
                "    return Public.build()\n",
            )
            detail = cm.structure.locality("pkg/consumer.py::call", max_depth=1)
            (edge,) = assert_records(detail["edges"])
            assert edge["resolved_symbol_id"] == (target if field == "other" else None)
            reverse = cm.structure.locality(target, max_depth=0, refresh=False)
            (node,) = assert_records(reverse["nodes"])
            assert node["exact_caller_count"] == (1 if field == "other" else 0)


def test_local_imports_refresh_and_obey_repository_visibility(tmp_path: Path) -> None:
    _write(tmp_path, "left.py", "def run(): pass\n")
    _write(tmp_path, "next.py", "def run(): pass\n")
    _write(tmp_path, "hidden.py", "def run(): pass\n")
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern="hidden.py"\nvisibility="outline"\n',
    )
    with _codemap(tmp_path) as cm:
        for module, expected in (
            ("left", "left.py::run"),
            ("next", "next.py::run"),
            ("hidden", None),
        ):
            _write(
                tmp_path,
                "api.py",
                f"def call():\n    from {module} import run as invoke\n    return invoke()\n",
            )
            detail = cm.structure.locality("api.py::call", max_depth=1)
            (edge,) = assert_records(detail["edges"])
            assert edge["resolved_symbol_id"] == expected


@pytest.mark.parametrize(
    ("source", "target"),
    [
        (
            "def invoke(helper):\n    from .callee import helper\n    return helper()\n",
            "invoke",
        ),
        (
            "def outer():\n    from .callee import helper\n    def invoke():\n        return helper()\n    return invoke\n",
            "outer.invoke",
        ),
        (
            "def outer(helper):\n    def invoke():\n        return helper()\n    return invoke\n",
            "outer.invoke",
        ),
        (
            "def outer():\n    helper = None\n    def invoke():\n        nonlocal helper\n        from .callee import helper\n        return helper()\n    return invoke\n",
            "outer.invoke",
        ),
    ],
)
def test_parameters_and_closures_do_not_borrow_local_imports(
    tmp_path: Path, source: str, target: str
) -> None:
    _package(tmp_path)
    _write(tmp_path, "pkg/api.py", source)
    with _codemap(tmp_path) as cm:
        detail = cm.structure.locality(f"pkg/api.py::{target}", max_depth=1)
        (edge,) = assert_records(detail["edges"])
        assert edge["resolved_symbol_id"] is None
        reverse = cm.structure.locality(
            "pkg/callee.py::helper", max_depth=0, refresh=False
        )
        assert assert_records(reverse["nodes"])[0]["exact_callers"] == []


@pytest.mark.parametrize(
    "module_import", ["from . import callee", "import pkg.callee as callee"]
)
@pytest.mark.parametrize(
    ("statement", "name"),
    [
        ("from .callee import helper", "helper"),
        ("from pkg.callee import helper", "helper"),
        ("from .facade import public as chosen", "chosen"),
    ],
)
@pytest.mark.parametrize(
    "write",
    [
        "callee.helper = replacement",
        "del callee.helper",
        "setattr(callee, 'helper', replacement)",
    ],
)
def test_local_from_imports_respect_module_writes_and_preserve_sibling_calls(
    tmp_path: Path, module_import: str, statement: str, name: str, write: str
) -> None:
    _package(tmp_path)
    with _codemap(tmp_path) as cm:
        for changed in (True, False):
            mutation = write if changed else write.replace("helper", "other")
            _write(
                tmp_path,
                "pkg/api.py",
                f"{module_import}\ndef invoke(replacement):\n"
                f"    {mutation}\n    {statement}\n    return {name}()\n",
            )
            detail = cm.structure.locality("pkg/api.py::invoke", max_depth=1)
            (edge,) = [
                row
                for row in assert_records(detail["edges"])
                if row["target_text"] == name
            ]
            assert edge["resolved_symbol_id"] == (
                None if changed else "pkg/callee.py::helper"
            )
            reverse = cm.structure.locality(
                "pkg/callee.py::helper", max_depth=0, refresh=False
            )
            (node,) = assert_records(reverse["nodes"])
            assert [r["source"] for r in assert_records(node["exact_callers"])] == (
                [] if changed else ["invoke"]
            )


@pytest.mark.parametrize("module_import", [False, True])
def test_reverse_alias_bound_counts_occurrences_before_deduplication(
    tmp_path: Path, module_import: bool
) -> None:
    _package(tmp_path)
    prefix = "from .callee import helper as module_alias\n" if module_import else ""
    with _codemap(tmp_path) as cm:
        for count in (16, 17):
            _write(
                tmp_path,
                "pkg/api.py",
                prefix
                + "".join(
                    f"def caller_{number}():\n    from .callee import helper as repeated\n    return repeated()\n"
                    for number in range(count - 1 - int(module_import))
                )
                + "def later():\n    from .callee import helper as another\n    return another()\n",
            )
            result = cm.structure.locality("pkg/callee.py::helper", max_depth=0)
            (node,) = assert_records(result["nodes"])
            assert node["caller_reference_bound_complete"] is (count == 16)
            callers = {row["source"] for row in assert_records(node["exact_callers"])}
            assert "caller_0" in callers
            assert ("later" in callers) is (count == 16)


@pytest.mark.parametrize("node_limit", [2, 20])
def test_unavailable_function_bindings_keep_alias_search_incomplete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, node_limit: int
) -> None:
    _package(tmp_path)
    # At 20 nodes only the caller exceeds the budget. The provider still fits.
    _write(
        tmp_path,
        "pkg/api.py",
        "def invoke():\n    from .callee import helper as chosen\n"
        + "    value = 42\n" * 10
        + "    return chosen()\n",
    )
    target = "pkg/callee.py::helper"
    with _codemap(tmp_path) as cm:
        before = cm.structure.locality(target, max_depth=0)
        with monkeypatch.context() as bound:
            bound.setattr(python_binding_scope, "MAX_BINDING_NODES", node_limit)
            limited = cm.structure.locality(target, max_depth=0, refresh=False)
        after = cm.structure.locality(target, max_depth=0, refresh=False)
    assert assert_records(before["nodes"])[0]["exact_caller_count"] == 1
    assert assert_records(after["nodes"])[0]["exact_caller_count"] == 1
    (node,) = assert_records(limited["nodes"])
    assert node["exact_callers"] == []
    assert node["caller_reference_bound_complete"] is False
