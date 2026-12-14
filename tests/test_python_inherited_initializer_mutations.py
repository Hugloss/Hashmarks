"""Inherited initializer lookup retains canonical caller mutation witnesses."""

from pathlib import Path
from textwrap import indent

import pytest
from contract_assertions import assert_records

from hashmarks import CodeMap


def _package(root: Path, middle_initializer: bool = False) -> None:
    package = root / "pkg"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "base.py").write_text(
        "class Base:\n    def helper(self): return 'original'\n"
    )
    (package / "bridge.py").write_text("from .base import Base as Published\n")
    (package / "facade.py").write_text("from .bridge import Published as Exported\n")
    (package / "middle.py").write_text(
        "from .facade import Exported as Parent\nclass Middle(Parent):\n"
        + ("    def __init__(self): pass\n" if middle_initializer else "    pass\n")
    )


def _consumer(
    base_import: str,
    header: str,
    patch: str,
    *,
    initializer: str = "",
    receiver: str = "self",
) -> str:
    decorator = "    @classmethod\n" if receiver == "cls" else ""
    return (
        "import pkg.base as base\nimport pkg.bridge as bridge\n"
        "import pkg.facade as facade\nimport pkg.middle as middle\n"
        "def replacement(self): self.helper = lambda: 'replacement'\n"
        f"{patch}\n{base_import}\nclass Worker({header}):\n"
        + (f"    def __init__(self): {initializer}\n" if initializer else "")
        + f"{decorator}    def invoke({receiver}): return {receiver}.helper()\n"
    )


def _assert_call(cm: CodeMap, owner: str | None, receiver: str = "self") -> None:
    forward = cm.structure.locality("pkg/consumer.py::Worker.invoke", max_depth=1)
    assert [
        row["resolved_symbol_id"]
        for row in assert_records(forward["edges"])
        if row["target_text"] == f"{receiver}.helper"
    ] == [owner]
    reverse = cm.structure.locality("pkg/base.py::Base.helper", max_depth=0)
    node = assert_records(reverse["nodes"])[0]
    assert [row["source"] for row in assert_records(node["exact_callers"])] == (
        ["Worker.invoke"] if owner else []
    )
    assert node["caller_reference_bound_complete"] is True
    source = cm.source.bindings("pkg/consumer.py", limit=500)
    assert source["availability"] == "observed"
    assert source["negative_evidence"] == "not-admissible"


@pytest.mark.parametrize("operation", ["assign", "delete"])
@pytest.mark.parametrize(
    ("base_import", "header", "witness"),
    [
        ("from pkg.base import Base as Parent", "Parent", "base.Base"),
        ("from .base import Base as Parent", "Parent", "base.Base"),
        *[
            (statement, header, witness)
            for statement, header in (
                ("from pkg.facade import Exported as Parent", "Parent"),
                ("from .facade import Exported as Parent", "Parent"),
                ("import pkg.facade as public", "public.Exported"),
            )
            for witness in ("base.Base", "bridge.Published", "facade.Exported")
        ],
        *[
            (statement, "Middle", witness)
            for statement in (
                "from pkg.middle import Middle",
                "from .middle import Middle",
            )
            for witness in (
                "base.Base",
                "bridge.Published",
                "facade.Exported",
                "middle.Middle",
            )
        ],
    ],
)
def test_inherited_initializer_retains_import_witnesses(
    tmp_path: Path, operation: str, base_import: str, header: str, witness: str
) -> None:
    _package(tmp_path)
    patch = (
        f"{witness}.__init__ = replacement"
        if operation == "assign"
        else f"del {witness}.__init__"
    )
    (tmp_path / "pkg/consumer.py").write_text(_consumer(base_import, header, patch))
    with CodeMap(tmp_path) as cm:
        _assert_call(cm, None)


@pytest.mark.parametrize("own_initializer", ["worker", "middle"])
def test_non_delegating_initializer_stops_the_mutated_ancestor_chain(
    tmp_path: Path, own_initializer: str
) -> None:
    _package(tmp_path, middle_initializer=own_initializer == "middle")
    (tmp_path / "pkg/consumer.py").write_text(
        _consumer(
            "from .middle import Middle",
            "Middle",
            "base.Base.__init__ = replacement",
            initializer="pass" if own_initializer == "worker" else "",
        )
    )
    with CodeMap(tmp_path) as cm:
        _assert_call(cm, "pkg/base.py::Base.helper")


@pytest.mark.parametrize("control", ["cls", "sibling", "unmodified", "shadowed"])
def test_unaffected_initializer_controls_keep_their_call_target(
    tmp_path: Path, control: str
) -> None:
    _package(tmp_path)
    patch = "base.Base.__init__ = replacement"
    receiver = "cls" if control == "cls" else "self"
    if control == "sibling":
        patch = "base.Base.other = replacement"
    elif control == "unmodified":
        patch = ""
    elif control == "shadowed":
        patch = "def unrelated(base):\n" + indent(patch, "    ")
    (tmp_path / "pkg/consumer.py").write_text(
        _consumer("from .middle import Middle", "Middle", patch, receiver=receiver)
    )
    with CodeMap(tmp_path) as cm:
        _assert_call(cm, "pkg/base.py::Base.helper", receiver)


def test_delegated_initializer_retains_the_same_mutation_uncertainty(
    tmp_path: Path,
) -> None:
    _package(tmp_path)
    (tmp_path / "pkg/consumer.py").write_text(
        _consumer(
            "from .middle import Middle",
            "Middle",
            "base.Base.__init__ = replacement",
            initializer="super().__init__()",
        )
    )
    with CodeMap(tmp_path) as cm:
        _assert_call(cm, None)


def test_initializer_mutation_requalifies_after_source_refresh(tmp_path: Path) -> None:
    _package(tmp_path)
    path = tmp_path / "pkg/consumer.py"
    with CodeMap(tmp_path) as cm:
        for patch in (
            "base.Base.__init__ = replacement",
            "",
            "base.Base.__init__ = replacement",
        ):
            path.write_text(_consumer("from .middle import Middle", "Middle", patch))
            _assert_call(cm, None if patch else "pkg/base.py::Base.helper")


def test_unavailable_external_base_is_not_a_proven_instance_write(
    tmp_path: Path,
) -> None:
    (tmp_path / "worker.py").write_text(
        "from external_package import External\nclass Worker(External):\n"
        "    def helper(self): return 'local'\n"
        "    def invoke(self): return self.helper()\n"
    )
    with CodeMap(tmp_path) as cm:
        forward = cm.structure.locality("worker.py::Worker.invoke", max_depth=1)
        assert [
            row["resolved_symbol_id"] for row in assert_records(forward["edges"])
        ] == ["worker.py::Worker.helper"]
