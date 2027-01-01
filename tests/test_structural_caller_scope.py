"""Partial caller evidence must identify the remaining uncertainty."""

from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks import CodeMap
from hashmarks.cli import main

_MODES = ["dependents", "dependents-context", "member", "member-brief"]


@pytest.mark.parametrize("mode", _MODES)
def test_complete_selected_sources_do_not_hide_a_reexport_gap(
    tmp_path: Path, mode: str
) -> None:
    (tmp_path / "core.py").write_text("def render(x): return x\n")
    (tmp_path / "facade.py").write_text("from core import render as export\n")
    (tmp_path / "use.py").write_text(
        "from facade import export as draw\ndef callback(xs): return map(draw, xs)\n"
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("core.py::render", result_mode=mode)
        limited = cm.structure.locality(
            "core.py::render", result_mode=mode, ref_limit_per_symbol=1
        )
    group = assert_object(packet["possible_references"])
    assert group["source_coverage"] == "complete"
    if mode.startswith("member"):
        assert group["alias_gaps"] == ["reexport-spelling-not-searched"]
        assert group["expanded_result_mode"] == "dependents"
        assert group["unobserved_match_count"] == "unknown"
    else:
        assert "alias_gaps" not in group
        assert "unobserved_match_count" not in group
        assert any(
            row["path"] == "use.py" and row["line"] == 2
            for row in assert_records(group["shown"])
        )
    short = assert_object(limited["possible_references"])
    assert short["source_coverage"] == "complete"
    assert short["unobserved_match_count"] == "unknown"
    assert "reference-limit" in str(limited)
    assert limited["negative_evidence_admissible"] is False


@pytest.mark.parametrize("mode", _MODES)
def test_unsupported_and_incomplete_counts_stay_unknown(
    tmp_path: Path, mode: str
) -> None:
    (tmp_path / "core.py").write_text("def render(x): return x\ndef x(v): return v\n")
    (tmp_path / "large.md").write_text("render\n" + "x" * 140000)
    with CodeMap(tmp_path) as cm:
        unsupported = cm.structure.locality("core.py::x", result_mode=mode)
        oversized = cm.structure.locality("core.py::render", result_mode=mode)
    for packet in (unsupported, oversized):
        group = assert_object(packet["possible_references"])
        assert group["unobserved_match_count"] == "unknown"
        assert packet["negative_evidence_admissible"] is False
    group = assert_object(oversized["possible_references"])
    assert group["source_coverage_reasons"] == ["source-size-bound"]
    assert group["source_occurrences_not_examined"] == 0


@pytest.mark.parametrize("mode", _MODES)
def test_unavailable_targets_give_safe_guidance(
    tmp_path: Path, mode: str, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "private.py").write_text("def hidden(): return 42\n")
    (tmp_path / ".hashmarks-context.toml").write_text(
        '[[rule]]\npattern="private.py"\nvisibility="deny"\n'
    )
    for target, error in (
        ("private.py::hidden", PermissionError),
        ("gone.py::hidden", KeyError),
    ):
        with CodeMap(tmp_path) as cm, pytest.raises(error) as failure:
            cm.structure.locality(target, result_mode=mode)
        with pytest.raises(SystemExit) as cli:
            main(
                [
                    "--workspace",
                    str(tmp_path),
                    "structural-locality",
                    target,
                    "--result-mode",
                    mode,
                ]
            )
        captured = capsys.readouterr()
        assert not captured.out
        for message in (str(failure.value), str(cli.value) + captured.err):
            assert "find" in message
            assert "hidden" not in message and ".py" not in message
