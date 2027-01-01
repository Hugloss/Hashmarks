"""An indexed spelling must identify the same member when used as a source path."""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_object, assert_records
from test_navigation_overlap_preview import _cursor, _family
from test_structural_locality import _codemap, _write

from hashmarks.cli import main
from hashmarks.codemap import navigation_overlap
from hashmarks.codemap.source_member_reuse import source_member_once
from hashmarks.mcp_surface import HashmarksMcpSurface, McpSurfaceError


@pytest.mark.parametrize("mode", ["default", "relationships", "dependents"])
@pytest.mark.parametrize("visibility", ["source", "outline", "deny"])
def test_locality_cannot_trim_a_selector_into_a_different_member(
    tmp_path: Path, mode: str, visibility: str
) -> None:
    _write(tmp_path, "entry.py", "def run(): return 1\n")
    _write(tmp_path, " entry.py", "def run():\n    value = 2\n    return value\n")
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        f'[[rule]]\npattern=" entry.py"\nvisibility="{visibility}"\n',
    )
    with _codemap(tmp_path) as cm:
        clean = cm.structure.locality("./entry.py::run", result_mode=mode)
        assert clean.get("target_symbol_id", clean["target"]) == "entry.py::run"
        for selector in (
            " entry.py::run",
            "./ entry.py::run",
            "entry.py ::run",
            "entry.py:: run",
            "entry.py::run\u2002",
        ):
            with pytest.raises(ValueError, match="surrounding whitespace"):
                cm.structure.navigation_profile([selector])
            with pytest.raises(ValueError, match="surrounding whitespace"):
                cm.structure.locality(selector, result_mode=mode, refresh=False)


@pytest.mark.parametrize("mode", ["default", "relationships", "dependents"])
def test_cli_and_mcp_preserve_exact_locality_target_inputs(
    tmp_path: Path, mode: str
) -> None:
    _write(tmp_path, "some file.py", "def run(): return 1\n")
    target = "some file.py::run"
    args = ["--workspace", str(tmp_path), "structural-locality", "--result-mode", mode]
    surface = HashmarksMcpSurface(str(tmp_path), state_dir=str(tmp_path / ".hashmarks"))
    try:
        clean = surface.structural_locality(target, result_mode=mode)
        assert clean["target"] == target
        for selector in (" " + target, target + "\u2002"):
            with pytest.raises(SystemExit, match="surrounding whitespace"):
                main([*args, selector])
            with pytest.raises(
                McpSurfaceError, match="surrounding whitespace"
            ) as error:
                surface.structural_locality(selector, result_mode=mode)
            assert error.value.reason == "invalid-request"
    finally:
        surface.close()


@pytest.mark.parametrize("spelling", [r"pkg\entry.py", "pkg/./entry.py", "../entry.py"])
def test_noncanonical_member_cannot_borrow_a_read(
    tmp_path: Path, spelling: str
) -> None:
    _write(tmp_path, "pkg/entry.py", "VALUE = 1\n")
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        with (
            cm.structure.reads.session() as scope,
            patch.object(cm.source, "member", wraps=cm.source.member) as member,
        ):
            for cached in (False, True):
                if cached:
                    _, raw = source_member_once(cm.source, "pkg/entry.py")
                    assert raw == b"VALUE = 1\n"
                meta, raw = source_member_once(cm.source, spelling)
                assert raw is None
                assert meta == {
                    "path": spelling,
                    "state": "unsupported",
                    "reason": "noncanonical-source-path",
                }
            assert member.call_count == 1
            assert scope.source_statistics()["hits"] == 0


@pytest.mark.skipif(
    os.name == "nt", reason="Requires a literal backslash in a filename"
)
def test_overlap_keeps_distinct_members_and_charges_only_the_bytes_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    literal = r"pkg\entry.py"
    source = (
        "def nested(items):\n    values = [i + 1 for i in items]\n    return values\n"
    )
    _write(tmp_path, literal, "def unrelated(): pass\n")
    _write(tmp_path, "pkg/entry.py", source)
    _write(tmp_path, "z.py", source.replace("+ 1", "+ 2"))
    monkeypatch.setattr(navigation_overlap, "_MAX_BYTES", 2 * len(source.encode()))
    with _codemap(tmp_path) as cm:
        for _ in range(2):
            packet = cm.structure.navigation_profile(overlap=True)
            assert assert_object(packet["coverage"])["admitted_files"] == 3
            overlap = assert_object(packet["overlap"])
            assert overlap["files_observed"] == 2
            assert overlap["files_skipped"] == 1
            assert overlap["skip_reasons"] == {"noncanonical-source-path": 1}
            assert overlap["negative_evidence_admissible"] is False
            assert assert_object(overlap["python_bodies"])["observed_groups"] == 0
            shapes = assert_object(overlap["python_body_shapes"])
            (group,) = assert_records(shapes["groups"])
            assert [site["path"] for site in assert_records(group["sites"])] == [
                "pkg/entry.py",
                "z.py",
            ]
        bounded = cm.structure.navigation_profile(overlap=True, overlap_file_limit=2)
        sample = assert_object(bounded["overlap"])
        assert sample["scanned_path_range"] == ["pkg/entry.py", literal]
        assert sample["more_files"] is True
        assert sample["files_observed"] == sample["files_skipped"] == 1


@pytest.mark.skipif(
    os.name == "nt", reason="Requires a literal backslash in a filename"
)
def test_skipped_member_never_supplies_a_site_on_later_pages(tmp_path: Path) -> None:
    settings = "".join(f"OPTION_{n:02d} = {n}\n" for n in range(9))
    _write(tmp_path, r"pkg\entry.py", "OTHER = 0\n")
    _write(tmp_path, "pkg/entry.py", settings)
    _write(tmp_path, "z.py", settings)
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(overlap=True)
        second = cm.structure.navigation_profile(
            overlap=True, overlap_cursor=_cursor(first)
        )
        assert cm.structure._navigation_overlap_snapshot is None
    for page in (first, second):
        assert assert_object(page["overlap"])["skip_reasons"] == {
            "noncanonical-source-path": 1
        }
        groups = assert_records(_family(page)["groups"])
        assert groups and all(group["site_count"] == 2 for group in groups)


@pytest.mark.skipif(
    os.name == "nt", reason="Requires a literal backslash in a filename"
)
def test_verification_paths_round_trip_without_losing_indexed_callers(
    tmp_path: Path,
) -> None:
    literal = r"tests/dir\test_b.py"
    valid = "tests/test_a.py"
    consumer = "from impl import publish\ndef test_use(): assert publish()\n"
    _write(tmp_path, "impl.py", "def publish(): return 42\n")
    _write(tmp_path, literal, consumer)
    _write(tmp_path, valid, consumer)
    _write(tmp_path, "tests/dir/test_b.py", "def test_else(): pass\n")
    with _codemap(tmp_path) as cm:
        for _ in range(2):
            packet = cm.structure.navigation_profile(["impl.py::publish"])
            (row,) = assert_records(packet["targets"])
            assert row["verification_paths"] == [valid]
            assert row["verification_path_reasons"] == [["file-impact", "exact-caller"]]
            assert row["exact_test_caller_files"] == 1
            assert assert_object(packet["summary"])["verifier_file_count"] == 1
        detail = cm.structure.locality("impl.py::publish")
    assert detail["verification_paths"] == [valid]
    root = assert_records(detail["nodes"])[0]
    assert {caller["path"] for caller in assert_records(root["exact_callers"])} == {
        literal,
        valid,
    }
