"""A bounded context request can reach the next method-candidate files."""

from pathlib import Path

from contract_assertions import assert_object, assert_records

from hashmarks import CodeMap

_TARGET = "core.py::Engine.render"


def _fixture(root: Path, count: int) -> None:
    (root / "core.py").write_text("class Engine:\n    def render(self, x): return x\n")
    for idx in range(16):
        (root / f"a_note{idx:02d}.md").write_text("render\n")
    for idx in reversed(range(count)):
        (root / f"z_entry{idx:02d}.py").write_text(
            "def apply(engine, x): return engine.render(x), engine.render(x)\n"
        )


def _locations(packet: dict[str, object]) -> set[object]:
    assert packet["negative_evidence_admissible"] is False
    assert not assert_records(assert_object(packet["exact_callers"])["shown"])
    group = assert_object(packet["possible_references"])
    shown = assert_records(group["shown"])
    assert len(shown) <= 4
    rows = [
        row
        for row in shown
        if row.get("location_relation") == "shares-indexed-call-candidate-line"
    ]
    rows.extend(assert_records(group.get("unshown_call_candidate_locations", [])))
    paths = {row["path"] for row in rows}
    assert len(paths) == len(rows)
    assert all(row["line"] == 1 for row in rows)
    return paths


def test_followup_keeps_the_first_four_and_reaches_the_fifth_method_path(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path, 5)
    with CodeMap(tmp_path) as cm:
        preview = cm.structure.locality(_TARGET, result_mode="dependents")
        detail = cm.structure.locality(_TARGET, result_mode="dependents-context")
        first = _locations(preview)
        assert len(first) == 4
        group = assert_object(preview["possible_references"])
        assert group["additional_indexed_call_candidate_paths"] == 1
        assert group["expanded_result_mode"] == "dependents-context"
        assert group["candidate_path_count"] == 12
        assert _locations(detail) == first | {"z_entry04.py"}
        assert "additional_indexed_call_candidate_paths" not in assert_object(
            detail["possible_references"]
        )
        (tmp_path / "z_entry04.py").write_text("def apply(engine, x): return x\n")
        changed = cm.structure.locality(_TARGET, result_mode="dependents-context")
        assert _locations(changed) == first
        assert changed["evidence_identity"] != detail["evidence_identity"]


def test_method_tail_separates_seen_paths_from_unexamined_references(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path, 17)
    (tmp_path / ".hashmarks-context.toml").write_text(
        '[[rule]]\npattern="z_entry00.py"\nvisibility="outline"\n'
        '[[rule]]\npattern="z_entry01.py"\nvisibility="deny"\n'
    )
    with CodeMap(tmp_path) as cm:
        detail = cm.structure.locality(_TARGET, result_mode="dependents-context")
        limited = cm.structure.locality(
            _TARGET, result_mode="dependents", ref_limit_per_symbol=3
        )
    assert len(_locations(detail)) == 8
    group = assert_object(detail["possible_references"])
    assert group["candidate_path_count"] == 12
    assert group["indexed_call_candidate_path_count"] == 8
    assert group["additional_indexed_call_candidate_paths"] == 7
    assert "expanded_result_mode" not in group
    assert "z_entry00.py" not in str(detail) and "z_entry01.py" not in str(detail)
    short = assert_object(limited["possible_references"])
    assert short["indexed_call_candidate_tail_unknown"] is True
    assert "additional_indexed_call_candidate_paths" not in short
    assert limited["negative_evidence_admissible"] is False


def test_unknown_source_coverage_retains_read_limits_without_disclosing_paths(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path, 0)
    (tmp_path / "a_large.md").write_text("render\n" + "x" * 140_000)
    (tmp_path / "a_private.md").write_text("render\n" + "x" * 140_000)
    (tmp_path / ".hashmarks-context.toml").write_text(
        '[[rule]]\npattern="a_private.md"\nvisibility="deny"\n'
    )
    with CodeMap(tmp_path) as cm:
        for mode in ("dependents", "dependents-context"):
            packet = cm.structure.locality(_TARGET, result_mode=mode)
            group = assert_object(packet["possible_references"])
            assert group["source_coverage"] == "unknown"
            assert group["source_coverage_reasons"] == ["source-size-bound"]
            assert group["source_occurrences_not_examined"] == 0
            assert packet["negative_evidence_admissible"] is False
            assert "a_private.md" not in str(packet)
        (tmp_path / "a_large.md").write_text("render\n")
        complete = cm.structure.locality(_TARGET, result_mode="dependents")
        group = assert_object(complete["possible_references"])
        assert group["source_coverage"] == "complete"
        assert "source_coverage_reasons" not in group
