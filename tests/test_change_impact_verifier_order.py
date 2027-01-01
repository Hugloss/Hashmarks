"""Verification-first display and positive changed-function reference ordering."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks.cli import main
from hashmarks.codemap import ChangeImpactOptions, CodeMap
from hashmarks.evidence_presentation import present_repository_evidence
from hashmarks.evidence_presentation_conformance import validate_evidence_presentation
from hashmarks.mcp_surface import HashmarksMcpSurface

if TYPE_CHECKING:
    from pathlib import Path


OWNER = "src/owner.py"
UNRELATED = "tests/test_a_file.py"
DIRECT = "tests/test_z_use.py"
TASK = "price"


def _repo(root: Path, *, decoy: bool = False) -> None:
    files = {
        OWNER: "def price():\n    return 17\n\ndef unrelated():\n    return 3\n",
        "src/consumer.py": "from src.owner import price\n\ndef consumer():\n    return price()\n",
        UNRELATED: "import src.owner\n\ndef test_other():\n    assert src.owner.unrelated() == 3\n",
        DIRECT: "from src.owner import price as selected\n\ndef test_price():\n    assert selected() == 17\n",
        "pyproject.toml": "[tool.pytest.ini_options]\npythonpath = ['.']\n",
    }
    if decoy:
        files[UNRELATED] = (
            "import src.owner\nfrom src.decoy import price\n\n"
            "def test_other():\n    assert price() == 31\n"
        )
        files["src/decoy.py"] = "def price():\n    return 31\n"
    for path, content in files.items():
        file = root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content, encoding="utf-8")


def _options(line: int | None, limit: int = 6) -> ChangeImpactOptions:
    return ChangeImpactOptions(
        impact_limit_per_surface=limit,
        changed_line_spans=None
        if line is None
        else [{"path": OWNER, "start_line": line, "end_line": line}],
    )


def _verification(packet: dict[str, object]) -> list[dict[str, object]]:
    assert packet["authority"] == "advisory"
    assert packet["owner"] == "external"
    assert packet["completeness"] == "not-claimed"
    return assert_records(assert_object(packet["surfaces"])["verification"])


@pytest.mark.parametrize("limit", [1, 6])
def test_qualified_changed_function_precedes_equal_distance_other_test(
    tmp_path: Path, limit: int
) -> None:
    _repo(tmp_path)
    with CodeMap(tmp_path) as cm:
        baseline = cm.changes.task_impact(TASK, [OWNER], options=_options(None, limit))
        revised = cm.changes.task_impact(TASK, [OWNER], options=_options(2, limit))
    before, after = _verification(baseline), _verification(revised)
    assert before[0]["path"] == UNRELATED
    assert after[0]["path"] == DIRECT
    assert len(before) == len(after) == min(2, limit)
    if limit == 6:
        assert after[1] == before[0]
        assert {
            k: v for k, v in after[0].items() if k != "changed_symbol_reference"
        } == before[1]
    witness = assert_object(after[0]["changed_symbol_reference"])
    assert after[0]["reverse_depth"] == 1
    assert witness["target"] == f"{OWNER}::price"
    assert witness["reference_strength"] == "reachable-symbol-use"
    assert witness["coverage"] == "not-asserted"
    assert witness["test_revision"]
    assert witness["source_ref"] == "/changed_line_evidence/observations/0/symbols/0"
    assert (
        assert_object(revised["changed_line_evidence"])["verification_coverage"]
        == "not-asserted"
    )


@pytest.mark.parametrize("line", [None, 5, 999])
def test_no_priority_without_corresponding_current_symbol(
    tmp_path: Path, line: int | None
) -> None:
    _repo(tmp_path)
    with CodeMap(tmp_path) as cm:
        packet = cm.changes.task_impact(TASK, [OWNER], options=_options(line))
    rows = _verification(packet)
    assert rows[0]["path"] == UNRELATED
    assert all("changed_symbol_reference" not in row for row in rows)


def test_same_name_decoy_does_not_gain_reference_priority(tmp_path: Path) -> None:
    _repo(tmp_path, decoy=True)
    with CodeMap(tmp_path) as cm:
        packet = cm.changes.task_impact(TASK, [OWNER], options=_options(2))
    rows = _verification(packet)
    for row in rows:
        if row["path"] == UNRELATED:
            assert "changed_symbol_reference" not in row


def test_duplicates_and_multiple_changed_members_do_not_supply_priority(
    tmp_path: Path,
) -> None:
    _repo(tmp_path)
    with CodeMap(tmp_path) as cm:
        multiple = cm.changes.task_impact(
            TASK, [OWNER, "src/consumer.py"], options=_options(2)
        )
        member = tmp_path / OWNER
        member.write_text(
            member.read_text() + "\ndef price():\n    return 19\n", encoding="utf-8"
        )
        duplicate = cm.changes.task_impact(TASK, [OWNER], options=_options(2))
    for packet in (multiple, duplicate):
        assert all(
            "changed_symbol_reference" not in row for row in _verification(packet)
        )


def test_verification_first_native_and_readable_projection(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _repo(tmp_path)
    with CodeMap(tmp_path) as cm:
        packet = cm.changes.task_impact(TASK, [OWNER])
    assert next(iter(assert_object(packet["surfaces"]))) == "verification"
    for format in ("structured", "compact", "text"):
        projection = present_repository_evidence(packet, format=format)
        groups = assert_records(projection["groups"])
        assert groups[0]["family"] == "verification"
        assert validate_evidence_presentation(packet, projection)["valid"] is True
        if format == "text":
            text = str(projection["text"])
            assert text.index("verification: ") < text.index("relationship: ")
    assert (
        main(
            [
                "--workspace",
                str(tmp_path),
                "change-impact",
                TASK,
                "--changed",
                OWNER,
            ]
        )
        == 0
    )
    cli = json.loads(capsys.readouterr().out)
    assert next(iter(cli["surfaces"])) == "verification"
    surface = HashmarksMcpSurface(str(tmp_path))
    try:
        mcp = surface.change_impact(TASK, [OWNER])
    finally:
        surface.close()
    assert next(iter(assert_object(mcp["surfaces"]))) == "verification"
    projection = present_repository_evidence(mcp, format="text")
    assert assert_records(projection["groups"])[0]["family"] == "verification"


def test_qualified_reexport_never_overtakes_nearer_observed_path(
    tmp_path: Path,
) -> None:
    _repo(tmp_path)
    (tmp_path / "src/facade.py").write_text(
        "from src.owner import price\n", encoding="utf-8"
    )
    (tmp_path / DIRECT).write_text(
        "from src.facade import price\n\ndef test_price():\n    assert price() == 17\n",
        encoding="utf-8",
    )
    bridge = "tests/test_b_bridge.py"
    (tmp_path / bridge).write_text(
        "import src.facade\n\ndef test_bridge(): pass\n", encoding="utf-8"
    )
    with CodeMap(tmp_path) as cm:
        full = cm.changes.task_impact(TASK, [OWNER], options=_options(2))
        bounded = cm.changes.task_impact(TASK, [OWNER], options=_options(2, 1))
        pair = cm.changes.task_impact(TASK, [OWNER], options=_options(2, 2))
    assert [row["path"] for row in _verification(full)] == [UNRELATED, DIRECT, bridge]
    assert [row["path"] for row in _verification(bounded)] == [UNRELATED]
    assert [row["path"] for row in _verification(pair)] == [UNRELATED, DIRECT]
    assert _verification(full)[1]["reverse_depth"] == 2
    assert "changed_symbol_reference" in _verification(full)[1]
    assert _verification(full)[0]["depth"] == 1
    assert _verification(full)[2]["depth"] == 2


def test_import_of_exact_symbol_without_use_is_not_reference_priority(
    tmp_path: Path,
) -> None:
    _repo(tmp_path)
    (tmp_path / UNRELATED).write_text(
        "from src.owner import price, unrelated\n\ndef test_other():\n    assert unrelated() == 3\n",
        encoding="utf-8",
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.changes.task_impact(TASK, [OWNER], options=_options(2))
    rows = _verification(packet)
    assert [row["path"] for row in rows] == [DIRECT, UNRELATED]
    assert "changed_symbol_reference" in rows[0]
    assert "changed_symbol_reference" not in rows[1]
