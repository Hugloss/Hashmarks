"""Call-site import identity survives aliases but never competing local bindings."""

from pathlib import Path
from textwrap import indent

import pytest
from contract_assertions import assert_object, assert_records
from test_structural_locality import _codemap, _write


def test_local_from_imports_match_module_imports_in_both_directions(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "pkg/__init__.py", "")
    _write(tmp_path, "pkg/callee.py", "def helper():\n    return 42\n")
    _write(tmp_path, "pkg/facade.py", "from .callee import helper as public\n")
    _write(tmp_path, "other.py", "def helper(): return 0\n")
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
        profile = cm.structure.navigation_profile(targets)
        for target, row in zip(
            targets, assert_records(profile["targets"]), strict=True
        ):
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
        "from .callee import helper; return helper()",
        "if choice: from .callee import helper\nreturn helper()",
        "from .callee import helper\nhelper = choice\nreturn helper()",
        "from .callee import helper\nfrom other import helper\nreturn helper()",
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
    ],
)
def test_function_import_cannot_authorize_an_uncertain_call(
    tmp_path: Path, body: str
) -> None:
    _write(tmp_path, "pkg/__init__.py", "")
    _write(tmp_path, "pkg/callee.py", "def helper(): return 1\n")
    _write(tmp_path, "other.py", "def helper(): return 2\n")
    _write(tmp_path, "pkg/cycle.py", "from .cycle import helper\n")
    _write(tmp_path, "pkg/facade.py", "from .callee import helper as public\n")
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
