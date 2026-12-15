"""Package members and submodules can share a spelling without sharing a callable."""

from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records
from test_structural_locality import _codemap, _write

from hashmarks import CodeMap

_PACKAGE = "pkg/__init__.py"
_PUBLISH = f"{_PACKAGE}::publish"
_CHILD = "pkg/publish/__init__.py"
_RUN = "pkg/caller.py::run"


def _package(root: Path) -> None:
    _write(root, _PACKAGE, "def publish(): return 1\ndef keep(): return 2\n")
    _write(root, _CHILD, "def publish(): return 3\ndef sibling(): return 4\n")
    _write(root, "pkg/publish/extra.py", "def more(): return 5\n")
    _write(root, "pkg/publisher.py", "def publish(): return 6\n")


def _calls(cm: CodeMap) -> dict[str, object]:
    result = cm.structure.locality(_RUN, max_depth=1)
    return {
        str(row["target_text"]): row["resolved_symbol_id"]
        for row in assert_records(result["edges"])
    }


def _exact_callers(cm: CodeMap, target: str) -> set[object]:
    detail = cm.structure.locality(target, max_depth=0, refresh=False)
    (node,) = assert_records(detail["nodes"])
    return {r["source"] for r in assert_records(node["exact_callers"])}


@pytest.mark.parametrize("local", [False, True])
@pytest.mark.parametrize("suffix", ["", ".extra"])
def test_dotted_import_cannot_prove_a_call_to_the_loaded_module(
    tmp_path: Path, local: bool, suffix: str
) -> None:
    _package(tmp_path)
    statement = f"import pkg.publish{suffix}"
    prefix = f"def run():\n    {statement}\n" if local else f"{statement}\ndef run():\n"
    _write(
        tmp_path,
        "pkg/caller.py",
        prefix + "    return pkg.publish(), pkg.keep(), pkg.publish.publish()\n",
    )
    with _codemap(tmp_path) as cm:
        assert _calls(cm) == {
            "pkg.publish": None,
            "pkg.keep": f"{_PACKAGE}::keep",
            "pkg.publish.publish": f"{_CHILD}::publish",
        }
        assert _exact_callers(cm, _PUBLISH) == set()
        assert _exact_callers(cm, f"{_CHILD}::publish") == {"run"}
        packet = cm.structure.navigation_profile([_RUN, _PUBLISH])
        call, owner = assert_records(packet["targets"])
        assert assert_object(call["dimensions"])["unresolved_call_count"] == 1
        assert assert_object(owner["dimensions"])["target_exact_caller_count"] == 0


@pytest.mark.parametrize(
    "load",
    [
        "import pkg.publish as loaded",
        "import pkg.publish.extra as loaded",
        "from pkg.publish import sibling",
        "from .publish import sibling",
        "if condition: import pkg.publish as loaded",
    ],
)
def test_explicit_module_load_competes_with_the_same_package_member(
    tmp_path: Path, load: str
) -> None:
    _package(tmp_path)
    _write(
        tmp_path,
        "pkg/caller.py",
        f"{load}\nimport pkg as api\nfrom pkg import publish as send\ndef run(): return api.publish(), send(), api.keep()\n",
    )
    with _codemap(tmp_path) as cm:
        assert _calls(cm) == {
            "api.publish": None,
            "send": None,
            "api.keep": f"{_PACKAGE}::keep",
        }
        assert _exact_callers(cm, _PUBLISH) == set()


def test_same_named_package_reexport_does_not_prove_a_module_receiver(
    tmp_path: Path,
) -> None:
    _package(tmp_path)
    _write(
        tmp_path,
        "pkg/caller.py",
        "import pkg.publish as mod\nimport pkg.publish\ndef run(): return mod.sibling(), pkg.publish.sibling()\n",
    )
    _write(
        tmp_path,
        "pkg/reader.py",
        "from pkg import publish\ndef read(): return publish()\n",
    )
    target = f"{_CHILD}::sibling"
    with _codemap(tmp_path) as cm:
        for conflict in (False, True, False):
            _write(
                tmp_path, _PACKAGE, "from .publish import publish\n" if conflict else ""
            )
            expected = None if conflict else target
            assert _calls(cm) == {
                "mod.sibling": expected,
                "pkg.publish.sibling": expected,
            }
            assert _exact_callers(cm, target) == (set() if conflict else {"run"})
            if conflict:
                detail = cm.structure.locality("pkg/reader.py::read", max_depth=1)
                assert (
                    assert_records(detail["edges"])[0]["resolved_symbol_id"]
                    == f"{_CHILD}::publish"
                )


def test_existence_alone_and_sibling_loads_do_not_hide_a_package_callable(
    tmp_path: Path,
) -> None:
    _package(tmp_path)
    _write(
        tmp_path,
        "pkg/caller.py",
        "import pkg.publisher as neighbor\nfrom pkg import publish\ndef run(): return publish(), neighbor.publish()\n",
    )
    with _codemap(tmp_path) as cm:
        assert _calls(cm) == {
            "publish": _PUBLISH,
            "neighbor.publish": "pkg/publisher.py::publish",
        }
        assert _exact_callers(cm, _PUBLISH) == {"run"}


@pytest.mark.parametrize(
    ("published", "exact"),
    [
        ("import pkg.publish as publish", True),
        ("from . import publish", True),
        ("from .publish import sibling\nfrom . import publish", True),
        ("from . import publish\nfrom .publish import sibling", True),
        ("if flag: from . import publish\npublish = replacement", False),
        (
            "from .publish import sibling\npublish = replacement\nfrom . import publish",
            False,
        ),
        (
            "from .publish import sibling\npublish = replacement\nimport pkg.publish as publish",
            False,
        ),
        ("from . import publish\npublish = replacement", False),
        ("from pkg import publish\npublish = replacement", False),
        ("from .publish import sibling\ndef publish(): return sibling()", False),
    ],
)
def test_parent_publication_of_the_same_child_or_a_competing_value(
    tmp_path: Path, published: str, exact: bool
) -> None:
    _package(tmp_path)
    _write(tmp_path, _PACKAGE, published + "\n")
    _write(
        tmp_path,
        "pkg/caller.py",
        "import pkg.publish as mod\nimport pkg.publish\ndef run(): return mod.sibling(), pkg.publish.sibling()\n",
    )
    with _codemap(tmp_path) as cm:
        expected = f"{_CHILD}::sibling" if exact else None
        assert _calls(cm) == {"mod.sibling": expected, "pkg.publish.sibling": expected}


def test_package_collision_reconciles_through_aliases_and_reopen(
    tmp_path: Path,
) -> None:
    _package(tmp_path)
    _write(tmp_path, "bridge.py", "from pkg import publish as exported\n")
    _write(
        tmp_path,
        "pkg/caller.py",
        "from bridge import exported as launch\ndef run(): return launch()\n",
    )
    with _codemap(tmp_path) as cm:
        assert _calls(cm) == {"launch": _PUBLISH}
        _write(
            tmp_path,
            "bridge.py",
            "import pkg.publish as child\nfrom pkg import publish as exported\n",
        )
        assert _calls(cm) == {"launch": None}
        assert _exact_callers(cm, _PUBLISH) == set()
    with _codemap(tmp_path) as cm:
        assert _calls(cm) == {"launch": None}
        _write(tmp_path, "bridge.py", "from pkg import publish as exported\n")
        assert _calls(cm) == {"launch": _PUBLISH}
        assert _exact_callers(cm, _PUBLISH) == {"run"}


@pytest.mark.parametrize("load", ["import pkg.publish", "from .publish import sibling"])
@pytest.mark.parametrize("after", [False, True])
def test_package_definition_and_child_load_respect_publication_order(
    tmp_path: Path, load: str, after: bool
) -> None:
    _package(tmp_path)
    declaration = "def publish(): return 1"
    statements = [declaration, load] if after else [load, declaration]
    _write(
        tmp_path,
        _PACKAGE,
        "\n".join([*statements, "def own(): return publish()"]) + "\n",
    )
    _write(tmp_path, "pkg/caller.py", "import pkg\ndef run(): return pkg.publish()\n")
    with _codemap(tmp_path) as cm:
        expected = None if after else _PUBLISH
        assert _calls(cm) == {"pkg.publish": expected}
        own = cm.structure.locality(f"{_PACKAGE}::own", max_depth=1)
        assert assert_records(own["edges"])[0]["resolved_symbol_id"] == expected
        assert _exact_callers(cm, _PUBLISH) == (set() if after else {"run", "own"})


@pytest.mark.parametrize("separator", ["; ", "\n"])
def test_child_load_after_a_package_reexport_does_not_restore_a_caller(
    tmp_path: Path, separator: str
) -> None:
    _package(tmp_path)
    _write(tmp_path, "pkg/owner.py", "def publish(): return 1\n")
    _write(
        tmp_path, _PACKAGE, f"from .owner import publish{separator}import pkg.publish\n"
    )
    _write(tmp_path, "pkg/caller.py", "import pkg\ndef run(): return pkg.publish()\n")
    with _codemap(tmp_path) as cm:
        assert _calls(cm) == {"pkg.publish": None}
        assert _exact_callers(cm, "pkg/owner.py::publish") == set()


@pytest.mark.parametrize("visibility", ["deny", "outline"])
def test_hidden_parent_cannot_qualify_a_module_receiver(
    tmp_path: Path, visibility: str
) -> None:
    _package(tmp_path)
    _write(
        tmp_path,
        "pkg/caller.py",
        "import pkg.publish as mod\ndef run(): return mod.sibling()\n",
    )
    policy = tmp_path / ".hashmarks-context.toml"
    with _codemap(tmp_path) as cm:
        assert _calls(cm) == {"mod.sibling": f"{_CHILD}::sibling"}
        policy.write_text(
            f'[[rule]]\npattern="{_PACKAGE}"\nvisibility="{visibility}"\n'
        )
        assert _calls(cm) == {"mod.sibling": None}
        assert _exact_callers(cm, f"{_CHILD}::sibling") == set()
        policy.unlink()
        assert _calls(cm) == {"mod.sibling": f"{_CHILD}::sibling"}


def test_deferred_load_can_run_after_a_later_declaration(tmp_path: Path) -> None:
    _package(tmp_path)
    _write(
        tmp_path,
        _PACKAGE,
        "def load():\n    import pkg.publish as module\ndef publish(): return 1\n",
    )
    _write(
        tmp_path,
        "pkg/caller.py",
        "from pkg import publish\ndef run(): return publish()\n",
    )
    with _codemap(tmp_path) as cm:
        assert _calls(cm) == {"publish": None}
        assert _exact_callers(cm, _PUBLISH) == set()


def test_missing_dotted_module_cannot_fall_back_to_a_function_in_a_plain_file(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "pkg.py", "def publish(): return 1\n")
    _write(
        tmp_path, "caller.py", "import pkg.publish\ndef run(): return pkg.publish()\n"
    )
    with _codemap(tmp_path) as cm:
        detail = cm.structure.locality("caller.py::run", max_depth=1)
        (edge,) = assert_records(detail["unresolved_calls"])
        assert edge["resolved_symbol_id"] is None
        assert _exact_callers(cm, "pkg.py::publish") == set()
