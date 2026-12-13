"""Module-qualified calls retain the mutation evidence of every export witness."""

from pathlib import Path
from textwrap import indent

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks.codemap import CodeMap


def _package(root: Path) -> None:
    package = root / "pkg"
    package.mkdir()
    (package / "__init__.py").write_text("from .exports import exported\n")
    (package / "impl.py").write_text("def build():\n    return 'original'\n")
    (package / "bridge.py").write_text("from .impl import build as published\n")
    (package / "exports.py").write_text("from .bridge import published as exported\n")


@pytest.mark.parametrize("local", [False, True])
@pytest.mark.parametrize(
    ("module_import", "call"),
    [
        ("import pkg.exports as facade", "facade.exported"),
        ("import pkg.exports", "pkg.exports.exported"),
        ("import pkg as facade", "facade.exported"),
    ],
)
@pytest.mark.parametrize(
    ("patch_import", "member"),
    [
        ("import pkg.impl as patch", "build"),
        ("from . import impl as patch", "build"),
        ("import pkg.bridge as patch", "published"),
        ("from . import exports as patch", "exported"),
    ],
)
def test_module_call_retains_caller_writes_to_every_export_witness(
    tmp_path: Path,
    local: bool,
    module_import: str,
    call: str,
    patch_import: str,
    member: str,
) -> None:
    _package(tmp_path)
    consumer = tmp_path / "pkg/consumer.py"
    invocation = f"{module_import}\ndef invoke():\n    return {call}()\n"
    if local:
        invocation = f"def invoke():\n    {module_import}\n    return {call}()\n"
    with CodeMap(tmp_path) as cm:
        # Refresh the same repository through affected, sibling and shadowed
        # writes; neither stale exactness nor stale uncertainty may survive.
        for mutation in ("affected", "sibling", "shadowed", "affected"):
            name = "other" if mutation == "sibling" else member
            write = f"patch.{name} = lambda: 'replacement'\n"
            if mutation == "shadowed":
                write = "def unrelated(patch):\n" + indent(write, "    ")
            consumer.write_text(f"{patch_import}\n{write}{invocation}")
            exact = mutation != "affected"
            forward = cm.structure.locality("pkg/consumer.py::invoke", max_depth=1)
            assert [
                row["resolved_symbol_id"]
                for row in assert_records(forward["edges"])
                if row["target_text"] == call
            ] == ["pkg/impl.py::build" if exact else None]
            reverse = cm.structure.locality("pkg/impl.py::build", max_depth=0)
            node = assert_records(reverse["nodes"])[0]
            assert [row["source"] for row in assert_records(node["exact_callers"])] == (
                ["invoke"] if exact else []
            )
            assert node["caller_reference_bound_complete"] is True
            assert [
                row["target_text"]
                for row in assert_records(forward["unresolved_calls"])
            ] == ([] if exact else [call])


@pytest.mark.parametrize(
    ("module_import", "selector"),
    [
        ("import pkg.exports as facade", "facade.Config.timeout"),
        ("import pkg.exports", "pkg.exports.Config.timeout"),
    ],
)
def test_module_field_origin_qualifies_the_requested_field_through_its_facade(
    tmp_path: Path, module_import: str, selector: str
) -> None:
    package = tmp_path / "pkg"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "impl.py").write_text(
        "class Client:\n    timeout: int = 42\n    attempts: int = 2\n"
    )
    (package / "exports.py").write_text("from .impl import Client as Config\n")
    consumer = tmp_path / "consumer.py"
    with CodeMap(tmp_path) as cm:
        for field in ("timeout", "attempts", "timeout"):
            consumer.write_text(
                f"import pkg.impl as impl\nimpl.Client.{field} = 9\n{module_import}\n"
            )
            packet = cm.tasks.evidence(f"Inspect {selector} in consumer.py", limit=1)
            (row,) = assert_records(assert_object(packet["retrieval"])["results"])
            context = assert_object(row["field_declarations"])
            assert context["negative_evidence_admissible"] is False
            assert context["ownership_authority"] is False
            if field == "timeout":
                assert context["state"] == "unavailable"
                assert "groups" not in context
            else:
                assert context["state"] == "observed"
                assert context["declaration_path"] == "pkg/impl.py"
                assert {
                    member["path"]
                    for member in assert_records(context["supporting_source_members"])
                } == {"consumer.py", "pkg/exports.py", "pkg/impl.py"}
