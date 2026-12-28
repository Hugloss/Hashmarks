from __future__ import annotations

from pathlib import Path

import pytest

from hashmarks.mcp_surface import HashmarksMcpSurface, McpSurfaceError


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "owner.py").write_text("def owner():\n    return 1\n", encoding="utf-8")
    (repo / "other.py").write_text("def other():\n    return 2\n", encoding="utf-8")
    return repo


def _baseline(surface: HashmarksMcpSurface) -> str:
    evidence = surface.task_evidence(
        "change owner behavior", token_budget=256, result_mode="initial"
    )
    return evidence["source_evidence_identity"]


def test_retained_reference_reports_unchanged_scope(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    surface = HashmarksMcpSurface(str(repo), state_dir=str(tmp_path / "state"))
    try:
        identity = _baseline(surface)
        delta = surface.post_change(
            "change owner behavior",
            ["owner.py"],
            {"source_evidence_identity": identity},
        )
        assert delta["schema"].startswith("hashmarks.task-post-change-delta.v")
        assert delta["scope"] == "changed-paths-only"
        states = {row["path"]: row["state"] for row in delta["path_changes"]}
        assert states == {"owner.py": "unchanged"}
        assert delta["freshness"] == "unknown"
    finally:
        surface.close()


def test_retained_reference_reports_rewrite(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    surface = HashmarksMcpSurface(str(repo), state_dir=str(tmp_path / "state"))
    try:
        identity = _baseline(surface)
        (repo / "owner.py").write_text("def owner():\n    return 9\n", encoding="utf-8")
        delta = surface.post_change(
            "change owner behavior",
            ["owner.py"],
            {"source_evidence_identity": identity},
        )
        states = {row["path"]: row["state"] for row in delta["path_changes"]}
        assert states.get("owner.py") == "changed"
        assert delta["change"] == "changed"
    finally:
        surface.close()


def test_retained_reference_reports_delete_and_rename(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    surface = HashmarksMcpSurface(str(repo), state_dir=str(tmp_path / "state"))
    try:
        identity = _baseline(surface)
        (repo / "owner.py").unlink()
        (repo / "renamed.py").write_text(
            "def owner():\n    return 1\n", encoding="utf-8"
        )
        delta = surface.post_change(
            "change owner behavior",
            ["owner.py", "renamed.py"],
            {"source_evidence_identity": identity},
        )
        states = {row["path"]: row["state"] for row in delta["path_changes"]}
        assert states == {"owner.py": "removed", "renamed.py": "added"}
    finally:
        surface.close()


def test_retained_reference_ignores_outside_scope_edits(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    surface = HashmarksMcpSurface(str(repo), state_dir=str(tmp_path / "state"))
    try:
        identity = _baseline(surface)
        (repo / "other.py").write_text("def other():\n    return 9\n", encoding="utf-8")
        delta = surface.post_change(
            "change owner behavior",
            ["owner.py"],
            {"source_evidence_identity": identity},
        )
        assert delta["scope"] == "changed-paths-only"
        assert [(row["path"], row["state"]) for row in delta["path_changes"]] == [
            ("owner.py", "unchanged")
        ]
        assert delta["freshness"] == "unknown"
    finally:
        surface.close()


def test_retained_reference_evicted_after_four_newer_baselines(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path)
    surface = HashmarksMcpSurface(str(repo), state_dir=str(tmp_path / "state"))
    try:
        first = _baseline(surface)
        for index in range(4):
            evidence = surface.task_evidence(
                f"change owner behavior variant {index}", token_budget=256
            )
            assert evidence["evidence_packet_identity"] != first
        with pytest.raises(McpSurfaceError) as failure:
            surface.post_change(
                "change owner behavior",
                ["owner.py"],
                {"source_evidence_identity": first},
            )
        assert failure.value.reason == "stale-or-foreign-evidence"
    finally:
        surface.close()


def test_retained_reference_rejects_unknown_identity(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    surface = HashmarksMcpSurface(str(repo), state_dir=str(tmp_path / "state"))
    try:
        with pytest.raises(McpSurfaceError) as failure:
            surface.post_change(
                "change owner behavior",
                ["owner.py"],
                {"source_evidence_identity": "sha256:" + "0" * 64},
            )
        assert failure.value.reason == "stale-or-foreign-evidence"
    finally:
        surface.close()
