"""Inherited methods retain caller mutation evidence across reexport witnesses."""

from pathlib import Path
from textwrap import indent

import pytest
from contract_assertions import assert_records

from hashmarks.codemap import CodeMap


def _package(root: Path, receiver: str) -> None:
    package = root / "pkg"
    package.mkdir()
    (package / "__init__.py").write_text("")
    decorator = "    @classmethod\n" if receiver == "cls" else ""
    (package / "base.py").write_text(
        f"class Base:\n{decorator}    def helper({receiver}):\n"
        "        return 'original'\n"
    )
    (package / "bridge.py").write_text("from .base import Base as Published\n")
    (package / "facade.py").write_text("from .bridge import Published as Exported\n")


def _invocation(receiver: str, header: str, own_method: bool = False) -> str:
    decorator = "    @classmethod\n" if receiver == "cls" else ""
    own = (
        f"{decorator}    def helper({receiver}):\n        return 'own'\n"
        if own_method
        else ""
    )
    return (
        f"class Worker({header}):\n{own}{decorator}    def invoke({receiver}):\n"
        f"        return {receiver}.helper()\n"
    )


def _assert_call(cm: CodeMap, receiver: str, owner: str | None) -> None:
    target = f"{receiver}.helper"
    forward = cm.structure.locality("pkg/consumer.py::Worker.invoke", max_depth=1)
    assert [
        row["resolved_symbol_id"]
        for row in assert_records(forward["edges"])
        if row["target_text"] == target
    ] == [owner]
    assert [
        row["target_text"] for row in assert_records(forward["unresolved_calls"])
    ] == ([] if owner else [target])
    reverse = cm.structure.locality("pkg/base.py::Base.helper", max_depth=0)
    node = assert_records(reverse["nodes"])[0]
    assert [row["source"] for row in assert_records(node["exact_callers"])] == (
        ["Worker.invoke"] if owner == "pkg/base.py::Base.helper" else []
    )
    assert node["caller_reference_bound_complete"] is True
    source = cm.source.bindings("pkg/consumer.py", limit=500)
    assert source["availability"] == "observed"
    assert source["negative_evidence"] == "not-admissible"


@pytest.mark.parametrize("receiver", ["self", "cls"])
@pytest.mark.parametrize(
    ("base_import", "header"),
    [
        ("from .facade import Exported as Parent", "Parent"),
        ("from pkg.facade import Exported as Parent", "Parent"),
        ("import pkg.facade as facade", "facade.Exported"),
    ],
)
@pytest.mark.parametrize(
    ("patch_import", "published"),
    [
        ("import pkg.base as patch", "Base"),
        ("from . import base as patch", "Base"),
        ("import pkg.bridge as patch", "Published"),
        ("from . import bridge as patch", "Published"),
        ("import pkg.facade as patch", "Exported"),
        ("from . import facade as patch", "Exported"),
    ],
)
def test_inherited_method_qualifies_every_caller_import_witness(
    tmp_path: Path,
    receiver: str,
    base_import: str,
    header: str,
    patch_import: str,
    published: str,
) -> None:
    _package(tmp_path, receiver)
    consumer = tmp_path / "pkg/consumer.py"
    with CodeMap(tmp_path) as cm:
        for mutation in ("affected", "sibling", "shadowed", "unmodified", "affected"):
            member = "other" if mutation == "sibling" else "helper"
            write = f"patch.{published}.{member} = lambda *args: 'replacement'\n"
            if mutation == "shadowed":
                write = "def unrelated(patch):\n" + indent(write, "    ")
            elif mutation == "unmodified":
                write = ""
            consumer.write_text(
                f"{patch_import}\n{write}{base_import}\n"
                + _invocation(receiver, header)
            )
            _assert_call(
                cm,
                receiver,
                None if mutation == "affected" else "pkg/base.py::Base.helper",
            )


@pytest.mark.parametrize("receiver", ["self", "cls"])
def test_subclass_override_does_not_depend_on_the_mutated_imported_method(
    tmp_path: Path, receiver: str
) -> None:
    _package(tmp_path, receiver)
    (tmp_path / "pkg/consumer.py").write_text(
        "import pkg.base as patch\n"
        "patch.Base.helper = lambda *args: 'replacement'\n"
        "from .facade import Exported as Parent\n"
        + _invocation(receiver, "Parent", own_method=True)
    )
    with CodeMap(tmp_path) as cm:
        _assert_call(cm, receiver, "pkg/consumer.py::Worker.helper")
        reverse = cm.structure.locality("pkg/consumer.py::Worker.helper", max_depth=0)
        node = assert_records(reverse["nodes"])[0]
        assert [row["source"] for row in assert_records(node["exact_callers"])] == [
            "Worker.invoke"
        ]


@pytest.mark.parametrize("uncertainty", ["decorated", "competing"])
def test_unmodified_imports_do_not_strengthen_uncertain_inherited_owners(
    tmp_path: Path, uncertainty: str
) -> None:
    _package(tmp_path, "self")
    prefix = "from .facade import Exported as Parent\n"
    header = "Parent"
    if uncertainty == "decorated":
        base = tmp_path / "pkg/base.py"
        base.write_text(
            "def decorate(value): return value\n@decorate\n" + base.read_text()
        )
    else:
        prefix += "class Other:\n    def helper(self): return 'other'\n"
        header += ", Other"
    (tmp_path / "pkg/consumer.py").write_text(prefix + _invocation("self", header))
    with CodeMap(tmp_path) as cm:
        _assert_call(cm, "self", None)


@pytest.mark.parametrize("receiver", ["self", "cls"])
@pytest.mark.parametrize(
    "site, alias", [("bridge", "Published"), ("facade", "Exported")]
)
def test_reexporting_file_can_mutate_the_inherited_member(
    tmp_path: Path, receiver: str, site: str, alias: str
) -> None:
    _package(tmp_path, receiver)
    package = tmp_path / "pkg"
    (package / "consumer.py").write_text(
        "from .facade import Exported as Parent\n" + _invocation(receiver, "Parent")
    )
    witness = package / f"{site}.py"
    original = witness.read_text()
    with CodeMap(tmp_path) as cm:
        for write, exact in (
            (f"{alias}.helper = lambda *args: 7", False),
            (f"{alias}.other = lambda *args: 7", True),
            ("import pkg.base as patch\ndel patch.Base.helper", False),
            ("", True),
        ):
            witness.write_text(original + write + "\n")
            _assert_call(cm, receiver, "pkg/base.py::Base.helper" if exact else None)


@pytest.mark.parametrize("receiver", ["self", "cls"])
@pytest.mark.parametrize("target", ["base.Base", "bridge.Published", "facade.Exported"])
def test_recursive_inheritance_keeps_caller_writes_until_a_real_override(
    tmp_path: Path, receiver: str, target: str
) -> None:
    _package(tmp_path, receiver)
    package = tmp_path / "pkg"
    middle = package / "middle.py"
    header = "from .facade import Exported as Parent\nclass Middle(Parent):\n"
    middle.write_text(header + "    pass\n")
    module, name = target.split(".")
    consumer = package / "consumer.py"
    with CodeMap(tmp_path) as cm:
        for member in ("other", "helper"):
            consumer.write_text(
                f"import pkg.{module} as patch\npatch.{name}.{member} = lambda *args: 7\n"
                "from .middle import Middle\n" + _invocation(receiver, "Middle")
            )
            _assert_call(
                cm, receiver, "pkg/base.py::Base.helper" if member == "other" else None
            )
        decorator = "    @classmethod\n" if receiver == "cls" else ""
        middle.write_text(
            header + decorator + f"    def helper({receiver}): return 'own'\n"
        )
        _assert_call(cm, receiver, "pkg/middle.py::Middle.helper")


def test_inherited_mutation_crosses_a_reexport_of_the_intermediate_class(
    tmp_path: Path,
) -> None:
    _package(tmp_path, "self")
    package = tmp_path / "pkg"
    (package / "middle.py").write_text(
        "from .base import Base\nclass Middle(Base): pass\n"
    )
    (package / "wrapper.py").write_text(
        "from .middle import Middle\nfrom .base import Base\nBase.helper = lambda self: 7\n"
    )
    (package / "consumer.py").write_text(
        "from .wrapper import Middle\n" + _invocation("self", "Middle")
    )
    with CodeMap(tmp_path) as cm:
        _assert_call(cm, "self", None)
