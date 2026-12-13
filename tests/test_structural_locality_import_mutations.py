"""Imported call authority includes namespace writes across source spellings."""

from __future__ import annotations

from pathlib import Path

import pytest
from contract_assertions import assert_records

from hashmarks.codemap import CodeMap


def _package(root: Path) -> None:
    package = root / "pkg"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "impl.py").write_text("def build():\n    return 'original'\n")
    (package / "exports.py").write_text("from .impl import build as exported\n")


def _caller(statement: str, *, local: bool) -> str:
    if local:
        return f"def invoke():\n    {statement}\n    return build()\n"
    return f"{statement}\ndef invoke():\n    return build()\n"


def _assert_call_identity(cm: CodeMap, *, changed: bool) -> None:
    forward = cm.structure.locality("pkg/consumer.py::invoke", max_depth=1)
    reverse = cm.structure.locality("pkg/impl.py::build", max_depth=0)
    assert [
        row["resolved_symbol_id"]
        for row in assert_records(forward["edges"])
        if row["target_text"] == "build"
    ] == [None if changed else "pkg/impl.py::build"]
    assert [
        row["source"]
        for row in assert_records(assert_records(reverse["nodes"])[0]["exact_callers"])
    ] == ([] if changed else ["invoke"])


@pytest.mark.parametrize("local", [False, True])
@pytest.mark.parametrize(
    "module_import", ["from . import impl", "import pkg.impl as impl"]
)
@pytest.mark.parametrize(
    "from_import",
    [
        "from .impl import build",
        "from pkg.impl import build",
        "from .exports import exported as build",
    ],
)
def test_from_import_call_preserves_caller_member_writes_across_spellings(
    tmp_path: Path, local: bool, module_import: str, from_import: str
) -> None:
    _package(tmp_path)
    consumer = tmp_path / "pkg/consumer.py"
    with CodeMap(tmp_path) as cm:
        for member in ("build", "other"):
            consumer.write_text(
                f"{module_import}\nimpl.{member} = lambda: 'replacement'\n"
                + _caller(from_import, local=local)
            )
            _assert_call_identity(cm, changed=member == "build")


@pytest.mark.parametrize("local", [False, True])
@pytest.mark.parametrize(
    "module_import", ["from . import impl", "import pkg.impl as impl"]
)
@pytest.mark.parametrize(
    "from_import",
    ["from .impl import build as exported", "from pkg.impl import build as exported"],
)
def test_reexport_witness_preserves_its_member_writes_across_spellings(
    tmp_path: Path, local: bool, module_import: str, from_import: str
) -> None:
    _package(tmp_path)
    (tmp_path / "pkg/consumer.py").write_text(
        _caller("from .exports import exported as build", local=local)
    )
    facade = tmp_path / "pkg/exports.py"
    with CodeMap(tmp_path) as cm:
        for member in ("build", "other"):
            facade.write_text(
                f"{module_import}\nimpl.{member} = lambda: 'replacement'\n"
                f"{from_import}\n"
            )
            _assert_call_identity(cm, changed=member == "build")


@pytest.mark.parametrize("local", [False, True])
def test_reexport_witness_cannot_mutate_a_leaf_hidden_behind_another_facade(
    tmp_path: Path, local: bool
) -> None:
    _package(tmp_path)
    (tmp_path / "pkg/bridge.py").write_text("from .impl import build as exported\n")
    (tmp_path / "pkg/consumer.py").write_text(
        _caller("from .exports import exported as build", local=local)
    )
    facade = tmp_path / "pkg/exports.py"
    with CodeMap(tmp_path) as cm:
        for member in ("build", "other"):
            facade.write_text(
                "from . import impl\n"
                f"impl.{member} = lambda: 'replacement'\n"
                "from .bridge import exported\n"
            )
            _assert_call_identity(cm, changed=member == "build")


@pytest.mark.parametrize("path", ["pkg/impl.py", "pkg/exports.py"])
def test_dynamic_namespace_witness_stays_unavailable(tmp_path: Path, path: str) -> None:
    _package(tmp_path)
    member = "build" if path == "pkg/impl.py" else "exported"
    target = tmp_path / path
    target.write_text(
        target.read_text() + f"globals()['{member}'] = lambda: 'replacement'\n"
    )
    (tmp_path / "pkg/consumer.py").write_text(
        _caller("from .exports import exported as build", local=True)
    )
    with CodeMap(tmp_path) as cm:
        _assert_call_identity(cm, changed=True)


@pytest.mark.parametrize("local", [False, True])
def test_same_spelled_parameter_write_does_not_invent_import_mutation(
    tmp_path: Path, local: bool
) -> None:
    _package(tmp_path)
    source = "import pkg.impl as impl\n"
    if local:
        source += (
            "def invoke(impl):\n"
            "    impl.build = lambda: 'replacement'\n"
            "    from .impl import build\n"
            "    return build()\n"
        )
    else:
        source += (
            "def mutate(impl):\n    impl.build = lambda: 'replacement'\n"
            + _caller("from .impl import build", local=False)
        )
    (tmp_path / "pkg/consumer.py").write_text(source)
    with CodeMap(tmp_path) as cm:
        _assert_call_identity(cm, changed=False)
