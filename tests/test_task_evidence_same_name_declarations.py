"""Same-name declarations are source alternatives, never dispatch or ownership proof."""

import json
from pathlib import Path

import pytest
from contract_assertions import assert_array, assert_object, assert_records

from hashmarks.codemap import CodeMap
from hashmarks.codemap.task_evidence_contract import decode_initial_collection
from hashmarks.codemap.task_evidence_initial import decode_initial_packet
from hashmarks.digest import FILE_DOMAIN, hash_file
from hashmarks.evidence_inspection import task_first_look
from hashmarks.evidence_presentation import FORMATS
from hashmarks.evidence_presentation_response import presentation_response

_TASK = "Inspect RecordCompiler.aggregate_records in backend.py"


@pytest.mark.parametrize("count", [2, 8])
def test_unresolved_first_look_names_the_same_file_choices_without_selecting_one(
    tmp_path: Path, count: int
) -> None:
    (tmp_path / "formatting.py").write_text(
        "".join(
            f"class Format{i}:\n    def normalize_value(self, text): return text.strip()\n"
            for i in range(count)
        )
    )
    task = "Inspect normalize_value behavior"
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        full = cm.tasks.evidence(task)
        initial = cm.tasks.evidence(task, result_mode="initial")
        focused = task_first_look(full)
        assert focused == task_first_look(initial)
        ownership = assert_object(focused["ownership"])
        assert ownership["owner"] is None
        assert ownership["display_qualified"] is False
        candidates = assert_records(assert_object(focused["candidates"])["shown"])
        assert candidates[0]["symbol"] == "Format0.normalize_value"
        declarations = assert_object(focused["same_name_declarations"])
        assert declarations["authority"] == "indexed-lexical-declarations-only"
        assert declarations["ownership_authority"] is False
        assert declarations["producer_omitted"] == max(0, count - 5)
        assert declarations["omitted"] == (1 if count == 8 else 0)
        alternatives = assert_records(declarations["shown"])
        assert len(alternatives) == min(count - 1, 3)
        for index, row in enumerate(alternatives, 1):
            assert row["symbol"] == f"Format{index}.normalize_value"
            exact = cm.source.read(f"{row['path']}::{row['symbol']}")
            assert exact["lines"] == row["lines"]
        explicit = cm.tasks.evidence("Inspect Format1.normalize_value in formatting.py")
        selected = task_first_look(explicit)
        assert "same_name_declarations" not in selected
        assert (
            assert_object(assert_object(selected["ownership"])["owner"])["symbol"]
            == "Format1.normalize_value"
        )


def _repository(root: Path) -> Path:
    source = root / "backend.py"
    source.write_text(
        "class RecordCompiler:\n"
        "    def aggregate_records(self, records, *, function_name):\n"
        "        return records\n"
        "class StringCompiler:\n"
        "    def aggregate_records(self, records):\n"
        "        return records\n"
    )
    (root / "other.py").write_text("def aggregate_records(records): return records\n")
    return source


def _results(packet: object) -> list[dict[str, object]]:
    value = assert_object(packet)
    if "encoding" in value:
        value = decode_initial_packet(value)
    return assert_records(assert_object(value["retrieval"])["results"])


def _context(packet: object) -> dict[str, object]:
    row = next(
        row
        for row in _results(packet)
        if row.get("symbol") == "RecordCompiler.aggregate_records"
    )
    context = dict(assert_object(row["same_name_declarations"]))
    if "declarations_encoding" in context:
        encoding = assert_object(context.pop("declarations_encoding"))
        context["declarations"] = decode_initial_collection(
            context["declarations"], encoding
        )
    return context


def test_same_name_context_preserves_source_and_unknown_runtime_in_every_format(
    tmp_path: Path,
) -> None:
    source = _repository(tmp_path)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        action = codemap.tasks.action_map(_TASK)
        packets = [
            codemap.tasks.evidence(_TASK),
            codemap.tasks.evidence(_TASK, result_mode="initial"),
        ]
    expected = [
        {
            "path": "backend.py",
            "symbol": "StringCompiler.aggregate_records",
            "start_line": 5,
            "end_line": 6,
        }
    ]
    for packet, mode in zip(packets, ("default", "initial"), strict=True):
        context = _context(packet)
        assert context["declarations"] == expected
        assert context["scope"] == "same-file-same-name-declarations"
        assert context["source_revision"] == hash_file(source, domain=FILE_DOMAIN).hash
        assert context["authority"] == "indexed-lexical-declarations-only"
        assert context["ownership_authority"] is False
        assert context["runtime_members"] == "not-established"
        assert context["negative_evidence_admissible"] is False
        decoded = assert_object(
            decode_initial_packet(packet) if mode == "initial" else packet
        )
        owner = assert_object(assert_object(decoded["ownership"])["owner"])
        admitted = assert_object(action["admitted_edit"])
        for field in (
            "path",
            "qualname",
            "start_line",
            "end_line",
            "roles",
            "evidence_visibility",
        ):
            assert owner.get(field) == admitted.get(field)
        assert assert_object(decoded["verification"])["selected"] == action["verify"]
        for format in FORMATS:
            response = presentation_response(
                "task_evidence", packet, format=format, result_mode=mode
            )
            native = response.get("result", response)
            assert _context(native) == context
            if format != "none":
                visible = json.dumps(response["presentation"])
                assert "StringCompiler" in visible
                assert "aggregate_records" in visible
                assert "same-file-same-name-declarations" in visible


def test_same_name_context_accounts_for_bounded_alternatives(tmp_path: Path) -> None:
    source = _repository(tmp_path)
    source.write_text(
        source.read_text()
        + "".join(
            f"class Other{i}:\n    def aggregate_records(self, records): return records\n"
            for i in range(6)
        )
    )
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.tasks.evidence(_TASK)
    context = _context(packet)
    assert (
        context["observed"],
        context["returned"],
        context["omitted"],
        context["bound"],
    ) == (7, 4, 3, 4)
    assert len(assert_array(context["declarations"])) == 4
    assert context["negative_evidence_admissible"] is False
    assert context["runtime_members"] == "not-established"


@pytest.mark.parametrize("invalidity", ["hidden", "changed", "deleted"])
def test_stale_or_denied_source_cannot_supply_same_name_declarations(
    tmp_path: Path, invalidity: str
) -> None:
    source = _repository(tmp_path)
    if invalidity == "hidden":
        (tmp_path / ".hashmarks-context.toml").write_text(
            '[[rule]]\npattern = "backend.py"\nvisibility = "deny"\n'
        )
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        codemap.tasks.evidence(_TASK)
        if invalidity == "changed":
            source.write_text(
                "class RecordCompiler:\n    def aggregate_records(self, records): return records\n"
            )
        elif invalidity == "deleted":
            source.unlink()
        packet = codemap.tasks.evidence(_TASK)
    assert not any("same_name_declarations" in row for row in _results(packet))
