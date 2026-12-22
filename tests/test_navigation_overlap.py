"""Overlap observations preserve syntax, disclosure and selection boundaries."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records
from test_structural_locality import _codemap, _write

from hashmarks.cli import main
from hashmarks.codemap import navigation_overlap


def _groups(overlap: dict[str, object], key: str) -> list[dict[str, object]]:
    return assert_records(assert_object(overlap[key])["groups"])


def test_scoped_overlap_finds_different_spellings_and_identical_bodies(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "src/charge_item.py",
        'def charge_item(n, *, token="private token"):\n    """fee"""\n    net = n + 4\n    return net\n',
    )
    _write(
        tmp_path,
        "src/chargeItemFast.py",
        'def chargeItemFast(n, token="private token", /):\n    net = n + 4\n    return net\n',
    )
    _write(
        tmp_path,
        "src_extra/chargeItem.py",
        'def chargeItem(n, token="outside"):\n    net = n + 4\n    return net\n',
    )
    with _codemap(tmp_path) as cm:
        ordinary = cm.structure.navigation_profile(path="src", limit=1)
        result = cm.structure.navigation_profile(path="src", limit=1, overlap=True)
    assert "overlap" not in ordinary
    assert ordinary["targets"] == result["targets"]
    assert ordinary["evidence_identity"] != result["evidence_identity"]
    assert "private token" not in json.dumps(result)
    overlap = assert_object(result["overlap"])
    assert overlap["files_observed"] == 2
    for family in ("symbol_names", "file_names", "python_bodies", "python_defaults"):
        groups = _groups(overlap, family)
        assert len(groups) == 1
        assert groups[0]["site_count"] == 2
    assert _groups(overlap, "python_defaults")[0]["syntax"] == "matching-literals"
    assert _groups(overlap, "symbol_names")[0]["shared_terms"] == "charge item"


def test_explicit_files_reveal_default_drift_without_evaluating_expressions(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "options.py",
        "class Options:\n    timeout: int = 300\n    retry: int = read_retry()\n",
    )
    _write(tmp_path, "worker.py", "def run(timeout=100, retry=1): pass\n")
    _write(tmp_path, "other.py", "TIMEOUT = 100\n")
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile(
            ["options.py::Options", "worker.py::run"], overlap=True
        )
        _write(tmp_path, "worker.py", "def run(timeout=300, retry=1): pass\n")
        updated = cm.structure.navigation_profile(
            ["options.py::Options", "worker.py::run"], overlap=True
        )
    overlap = assert_object(profile["overlap"])
    assert overlap["scope"] == "target-files" and overlap["files_observed"] == 2
    retry, timeout = _groups(overlap, "python_defaults")
    assert retry["syntax"] == "expression-present"
    assert timeout["syntax"] == "different-literals"
    assert timeout["site_count"] == 2
    assert (
        _groups(assert_object(updated["overlap"]), "python_defaults")[1]["syntax"]
        == "matching-literals"
    )
    assert updated["repository_identity"] != profile["repository_identity"]


def test_overlap_respects_source_policy_and_checks_namespace_only_settings(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern="hidden.py"\nvisibility="deny"\n[[rule]]\npattern="outline.py"\nvisibility="outline"\n',
    )
    for name in ("config", "settings", "hidden", "outline"):
        _write(tmp_path, f"{name}.py", "DEFAULT_TIMEOUT = 30\n")
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile(overlap=True)
    assert profile["targets"] == []
    overlap = assert_object(profile["overlap"])
    assert overlap["negative_evidence_admissible"] is False
    group = _groups(overlap, "python_defaults")[0]
    assert [s["path"] for s in assert_records(group["sites"])] == [
        "config.py",
        "settings.py",
    ]


def test_overlap_reports_limits_and_omissions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for n in range(7):
        _write(
            tmp_path,
            f"price{n}.py",
            "def price(lines):\n    a = len(lines)\n    return a\n",
        )
    monkeypatch.setattr(navigation_overlap, "_MAX_FILES", 5)
    monkeypatch.setattr(navigation_overlap, "_MAX_BODY_NODES", 4)
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile(overlap=True)
        monkeypatch.setattr(navigation_overlap, "_MAX_BYTES", 3)
        limited = cm.structure.navigation_profile(overlap=True)
    overlap = assert_object(profile["overlap"])
    assert overlap["more_files"] is True
    assert overlap["body_limit_count"] == 5
    assert overlap["body_shape_exclusions"] == {"node-limit": 5}
    assert _groups(overlap, "python_bodies") == []
    group = _groups(overlap, "symbol_names")[0]
    assert group["site_count"] == 5
    assert len(assert_records(group["sites"])) == 4
    assert assert_object(limited["overlap"])["files_skipped"] == 5


def test_overlap_quantifies_the_unscanned_file_tail(tmp_path: Path) -> None:
    for name in ("alpha", "beta", "gamma"):
        _write(tmp_path, f"{name}.py", "def run(): pass\n")
    with _codemap(tmp_path) as cm:
        limited = cm.structure.navigation_profile(overlap=True, overlap_file_limit=2)
        full = cm.structure.navigation_profile(overlap=True)
    overlap = assert_object(limited["overlap"])
    assert overlap["files_eligible"] == 3
    assert overlap["files_unscanned"] == 1
    assert overlap["first_unscanned_path"] == "gamma.py"
    assert overlap["more_files"] is True
    full_overlap = assert_object(full["overlap"])
    assert full_overlap["files_eligible"] == 3
    assert full_overlap["files_unscanned"] == 0
    assert full_overlap["first_unscanned_path"] is None
    assert full_overlap["more_files"] is False


def test_overlap_reports_first_skipped_path_under_byte_budget(tmp_path: Path) -> None:
    from unittest.mock import patch

    for name in ("alpha", "beta", "gamma"):
        _write(tmp_path, f"{name}.py", "def run(): pass\n")
    with _codemap(tmp_path) as cm:
        with patch.object(navigation_overlap, "_MAX_BYTES", 0):
            limited = cm.structure.navigation_profile(overlap=True)
        full = cm.structure.navigation_profile(overlap=True)
    overlap = assert_object(limited["overlap"])
    assert overlap["files_skipped"] == 3
    assert overlap["skip_reasons"] == {"source-size-bound": 3}
    assert overlap["first_skipped_path"] == "alpha.py"
    assert assert_object(full["overlap"])["first_skipped_path"] is None


def test_explicit_target_overlap_quantifies_truncated_target_files(
    tmp_path: Path,
) -> None:
    for name in ("alpha", "beta", "gamma"):
        _write(tmp_path, f"{name}.py", "def run(): pass\n")
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile(
            ["alpha.py::run", "beta.py::run", "gamma.py::run"],
            overlap=True,
            overlap_file_limit=2,
        )
    overlap = assert_object(profile["overlap"])
    assert overlap["scope"] == "target-files"
    assert overlap["files_eligible"] == 3
    assert overlap["files_unscanned"] == 1
    assert overlap["first_unscanned_path"] == "gamma.py"
    assert overlap["more_files"] is True


def test_terminal_profile_counts_whole_files_and_keeps_distinct_bodies(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for n in (1, 2):
        _write(
            tmp_path,
            f"file{n}.py",
            f"# fixture\n\ndef calc_total():\n    cost = {n}\n    return cost",
        )
    args = ["--workspace", str(tmp_path), "navigation-profile", "--overlap"]
    assert main(args) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["targets"][0]["file"] == {
        "lines": 5,
        "bytes": (tmp_path / "file1.py").stat().st_size,
    }
    assert data["overlap"]["python_bodies"]["observed_groups"] == 0
    assert main([*args, "--table"]) == 0
    table = capsys.readouterr().out
    assert "Overlap in 2 files" in table and "file1.py:3 calc_total" in table


def test_repeated_settings_keep_same_line_occurrences_and_show_other_files(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "a.py", "TIMEOUT = 1; TIMEOUT = 2\n" + "TIMEOUT = 2\n" * 3)
    _write(tmp_path, "b.py", "TIMEOUT = 2\n")
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile(overlap=True)
    group = _groups(assert_object(profile["overlap"]), "python_defaults")[0]
    assert group["site_count"] == 6 and group["syntax"] == "different-literals"
    assert {s["path"] for s in assert_records(group["sites"])} == {"a.py", "b.py"}


def test_chained_defaults_retain_each_direct_name_and_shared_expression(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "a.py",
        "LIMIT = 1\nLIMIT = OTHER = 2\n"
        "class Settings:\n    COUNT = lower = read_count()\n"
        "    LEFT, RIGHT = pair = (1, 2)\n",
    )
    _write(tmp_path, "b.py", "LIMIT = 1\nOTHER = COUNT = 1\nLOWER = LEFT = RIGHT = 2\n")
    with _codemap(tmp_path) as cm:
        packet = cm.structure.navigation_profile(overlap=True)
    groups = _groups(assert_object(packet["overlap"]), "python_defaults")
    assert [(g["key"], g["syntax"], g["site_count"]) for g in groups] == [
        ("count", "expression-present", 2),
        ("limit", "different-literals", 3),
        ("other", "different-literals", 2),
    ]
    assert assert_records(groups[0]["sites"])[0] == {
        "kind": "class-member",
        "owner": "Settings",
        "name": "COUNT",
        "path": "a.py",
        "line": 4,
    }


def test_large_hex_constants_need_no_decimal_conversion(tmp_path: Path) -> None:
    for name in ("left", "right"):
        _write(
            tmp_path,
            f"{name}.py",
            "def worker(mask=0x"
            + "F" * 4000
            + "):\n    n = 0x"
            + "F" * 4000
            + "\n    return n + mask\n",
        )
    with _codemap(tmp_path) as cm:
        overlap = assert_object(
            cm.structure.navigation_profile(overlap=True)["overlap"]
        )
    assert _groups(overlap, "python_defaults")[0]["syntax"] == "matching-literals"
    assert "F" * 100 not in json.dumps(overlap)


def test_class_only_members_contribute_names_across_languages(tmp_path: Path) -> None:
    _write(tmp_path, "first.js", "export class InvoiceItem {}\n")
    _write(tmp_path, "second.ts", "export class InvoiceItemRecord {}\n")
    with _codemap(tmp_path) as cm:
        overlap = assert_object(
            cm.structure.navigation_profile(overlap=True)["overlap"]
        )
    assert _groups(overlap, "symbol_names")[0]["shared_terms"] == "invoice item"
    assert not _groups(overlap, "python_bodies")


def test_reused_sample_reports_only_current_explicit_paths(tmp_path: Path) -> None:
    for name in ("a", "b", "c", "d"):
        _write(tmp_path, f"{name}.py", "def run(): pass\n" + "LIMIT = 1\n" * 8)

    with _codemap(tmp_path) as cm:

        def profile(last: str) -> dict[str, object]:
            return cm.structure.navigation_profile(
                ["a.py::run", "b.py::run", f"{last}.py::run"],
                overlap=True,
                overlap_file_limit=2,
            )

        first = profile("c")
        assert assert_object(first["overlap"])["first_unscanned_path"] == "c.py"
        assert cm.structure._navigation_overlap_snapshot is not None
        second = profile("d")
        assert assert_object(second["overlap"])["first_unscanned_path"] == "d.py"
        assert "c.py" not in json.dumps(second)


def test_overlap_tail_counts_only_admitted_files(tmp_path: Path) -> None:
    _write(tmp_path, "a.py", "def run(): pass\n")
    _write(tmp_path, "b.py", "def broken(:\n")
    _write(tmp_path, "c.py", "def hidden(): pass\n")
    _write(tmp_path, "d.css", ".name {}\n")
    _write(tmp_path, "e.py", "LIMIT = 1\n")
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern="c.py"\nvisibility="deny"\n',
    )
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile(overlap=True, overlap_file_limit=1)
    overlap = assert_object(profile["overlap"])
    assert overlap["files_eligible"] == 2
    assert overlap["files_unscanned"] == 1
    assert overlap["first_unscanned_path"] == "e.py"
    assert "c.py" not in json.dumps(profile)
