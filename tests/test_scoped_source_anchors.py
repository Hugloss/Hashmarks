"""Scoped explicit line anchors compose existing source receipts without new authority."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks import CodeMap
from hashmarks.codemap.scoped_source_anchors import validated_scoped_anchors
from hashmarks.evidence_presentation import present_repository_evidence
from hashmarks.mcp_launch import mcp_server_args
from hashmarks.mcp_surface import HashmarksMcpSurface, McpSurfaceError


def _groups(packet: dict[str, object]) -> list[dict[str, object]]:
    common = assert_object(packet.get("shared_member_qualifiers", {}))
    return [
        {**common, **group} for group in assert_records(packet["member_observations"])
    ]


def _compare_to_member(group: dict[str, object], native: dict[str, object]) -> None:
    member = assert_object(group["member"])
    assert member == native["member"]
    for field in (
        "requested_lines",
        "availability",
        "line_coverage",
        "freshness",
        "generation",
        "identity_generation",
    ):
        assert group[field] == native[field]
    assert group.get("member_observation_identity") == native.get(
        "observation_identity"
    )
    rows = []
    for row in assert_records(group["line_anchors"]):
        assert "path" not in row and "member_revision" not in row
        rows.append(
            {
                **row,
                "path": member["path"],
                "member_revision": member["member_revision"],
            }
            if row["state"] == "observed"
            else row
        )
    assert rows == native["line_anchors"]


def test_scoped_anchors_exact_member_parity_and_one_read_per_member(
    tmp_path: Path,
) -> None:
    (tmp_path / "a.py").write_bytes(b"before\r\nvalue = 1\r\nvalue = 1\r\n")
    (tmp_path / "b.py").write_text("before\nvalue = 'räksmörgås'\n", encoding="utf-8")
    request = {"b.py": [2], "a.py": [3, 2]}
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        natives = {
            path: cm.source.observe(path, lines=lines, anchor_context_lines=1)
            for path, lines in request.items()
        }
        with patch.object(cm.source, "member", wraps=cm.source.member) as reads:
            result = cm.source.scoped_anchors(request)
        assert [c.args[0] for c in reads.call_args_list] == ["a.py", "b.py"]
        same = cm.source.scoped_anchors({"a.py": [2, 3], "b.py": [2]})
    assert result == same
    assert result["source_coverage"] == result["line_coverage"] == "complete"
    assert result["negative_evidence"] == "not-admissible"
    assert result["observed_source_bytes"] == sum(
        len((tmp_path / path).read_bytes()) for path in request
    )
    for group in _groups(result):
        path = assert_object(group["member"])["path"]
        _compare_to_member(group, natives[str(path)])


def test_scoped_anchors_mixed_denied_invalid_blank_and_budget(
    tmp_path: Path,
) -> None:
    (tmp_path / ".env").write_text("PRIVATE=not-disclosed\n")
    (tmp_path / "a.py").write_bytes(b"\nvalue = 1\n")
    (tmp_path / "b.py").write_bytes(b"bad=\xff\n")
    (tmp_path / "c.py").write_text("value = 2\n")
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        result = cm.source.scoped_anchors(
            {".env": [1], "a.py": [1, 2, 99], "b.py": [1], "missing.py": [1]}
        )
        bounded = cm.source.scoped_anchors(
            {"a.py": [2], "c.py": [1]}, max_total_bytes=11
        )
        # Invalid UTF-8 bytes still consume the same canonical source budget.
        invalid_budget = cm.source.scoped_anchors(
            {"b.py": [1], "c.py": [1]}, max_total_bytes=6
        )
    assert result["source_coverage"] == result["line_coverage"] == "unknown"
    assert result["negative_evidence"] == "not-admissible"
    assert "PRIVATE" not in json.dumps(result)
    groups = _groups(result)
    assert (
        groups[0]["line_anchors"]
        == groups[2]["line_anchors"]
        == groups[3]["line_anchors"]
        == []
    )
    assert [row["state"] for row in assert_records(groups[1]["line_anchors"])] == [
        "unknown",
        "observed",
        "unknown",
    ]
    assert groups[2]["reason"] == "invalid-utf8"
    for limited in (bounded, invalid_budget):
        group = _groups(limited)[1]
        assert group["availability"] == "unavailable"
        assert assert_object(group["member"])["reason"] == "scope-byte-budget-exhausted"
        assert group["line_anchors"] == []
        assert limited["source_coverage"] == "unknown"


def test_scoped_anchors_generation_drift_never_qualifies_combined_scope(
    tmp_path: Path,
) -> None:
    (tmp_path / "a.py").write_text("value = 1\n")
    path = tmp_path / "b.py"
    path.write_text("value = 2\n")
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        original = cm.source.observe

        def observe_then_edit(
            relpath: str, *, lines: list[int], anchor_context_lines: int, max_bytes: int
        ) -> dict[str, object]:
            packet = original(
                relpath,
                lines=lines,
                anchor_context_lines=anchor_context_lines,
                max_bytes=max_bytes,
            )
            if relpath == "a.py":
                path.write_text("value = 3\n")
                cm.index.sync(["b.py"])
            return packet

        with patch.object(cm.source, "observe", side_effect=observe_then_edit):
            result = cm.source.scoped_anchors({"a.py": [1], "b.py": [1]})
    assert result["freshness"] == "stale"
    assert result["source_coverage"] == result["line_coverage"] == "unknown"
    assert _groups(result)[0]["generation"] != _groups(result)[1]["generation"]


@pytest.mark.parametrize(
    "invalid_request",
    [
        {},
        {"a.py": []},
        {"a.py": [0]},
        {"a.py": [True]},
        {"a.py": [1, 1]},
        {"a.py": [1], "./a.py": [2]},
        {"../a.py": [1]},
        {"a.py": list(range(1, 10))},
        {"a.py": [1, 2, 3, 4, 5], "b.py": [1, 2, 3, 4]},
    ],
)
def test_scoped_anchor_validation_before_reads(invalid_request: object) -> None:
    with pytest.raises(ValueError):
        validated_scoped_anchors(invalid_request)


def test_scoped_anchors_presentation_preserves_all_eight_members(
    tmp_path: Path,
) -> None:
    request = {f"member{i}.py": [1] for i in range(8)}
    for path in request:
        (tmp_path / path).write_text("value = 1\n")
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        result = cm.source.scoped_anchors(request)
    view = present_repository_evidence(result, format="compact")
    groups = assert_records(view["groups"])
    source = next(group for group in groups if group["family"] == "source")
    assert len(assert_records(source["findings"])) == 8
    qualification = next(
        group for group in groups if group["family"] == "qualification"
    )
    assert any(
        row["kind"] == "shared_member_qualifiers"
        for row in assert_records(qualification["findings"])
    )


def _cli(root: Path, state: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "hashmarks.cli",
            "--workspace",
            str(root),
            "--state-dir",
            str(state),
            "source-observation",
            *args,
        ],
        env={**os.environ, "HASHMARKS_NO_UPDATE_CHECK": "1"},
        capture_output=True,
        text=True,
        check=False,
    )


def test_scoped_anchors_cli_mcp_surface_and_invalid_selector_parity(
    tmp_path: Path,
) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    root.mkdir()
    (root / "a.py").write_text("value = 1\n")
    (root / "b.py").write_text("before\nvalue = 2\n")
    request: dict[str, object] = {"anchors": {"b.py": [2], "a.py": [1]}, "radius": 1}
    cli = _cli(root, state, ["b.py:2", "a.py:1", "--result-mode", "anchors"])
    assert cli.returncode == 0, cli.stderr
    assert len(cli.stdout.splitlines()) == 1
    surface = HashmarksMcpSurface(str(root), state_dir=str(state))
    try:
        native = surface.source_observation(
            ["b.py", "a.py"], result_mode="anchors", context_lines=request
        )
        assert json.loads(cli.stdout) == native
        invalid_contexts: list[tuple[list[str], dict[str, object]]] = [
            (["a.py"], request),
            (["a.py", "b.py"], {"anchors": {"a.py": [1]}, "radius": 1}),
            (["a.py"], {"anchors": {"a.py": [True]}, "radius": 1}),
            (["a.py"], {"anchors": {"a.py": [1]}, "radius": 0}),
        ]
        for paths, context in invalid_contexts:
            with pytest.raises(McpSurfaceError):
                surface.source_observation(
                    paths, result_mode="anchors", context_lines=context
                )
    finally:
        surface.close()
    for i, args in enumerate(
        [
            ["a.py"],
            ["a.py:0"],
            ["../a.py:1"],
            ["a.py:1", "a.py:1"],
            ["a.py:1", "--literal", "value"],
            ["a.py:1", "--line", "1"],
            ["a.py:1", "--limit", "2"],
            ["a.py:1", "--balance-paths"],
        ]
    ):
        invalid_state = tmp_path / f"invalid-{i}"
        p = _cli(root, invalid_state, ["--result-mode", "anchors", *args])
        assert p.returncode != 0
        assert not invalid_state.exists()


@pytest.mark.host_mcp_sdk
def test_scoped_anchors_actual_native_sdk(tmp_path: Path) -> None:
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    root, state = tmp_path / "repo", tmp_path / "state"
    root.mkdir()
    (root / "a.py").write_text("value = 1\n")
    (root / "b.py").write_text("value = 2\n")
    request = {
        "paths": ["a.py", "b.py"],
        "result_mode": "anchors",
        "context_lines": {"anchors": {"a.py": [1], "b.py": [1]}, "radius": 1},
    }

    async def exercise() -> None:
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "hashmarks.cli", *mcp_server_args(root, state_dir=state)],
            env={**os.environ, "HASHMARKS_NO_UPDATE_CHECK": "1"},
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                reply = await session.call_tool("source_observation", request)
                assert not reply.is_error
                packet = assert_object(reply.structured_content)
                (text,) = [part.text for part in reply.content if part.type == "text"]
                assert json.loads(text) == packet
                assert packet["line_coverage"] == "complete"
                assert len(_groups(packet)) == 2
                for invalid in (
                    {"paths": ["a.py"]},
                    {"limit": 1},
                    {"literal": "value"},
                    {"balance_paths": True},
                ):
                    error = await session.call_tool(
                        "source_observation", {**request, **invalid}
                    )
                    assert error.is_error

    asyncio.run(exercise())


def test_scoped_anchors_edit_changes_target_identity_not_unchanged_anchor(
    tmp_path: Path,
) -> None:
    (tmp_path / "a.py").write_text("value = 1\n")
    path = tmp_path / "b.py"
    path.write_text("value = 2\n\n")
    request = {"a.py": [1], "b.py": [1]}
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        before = cm.source.scoped_anchors(request)
        blank = cm.source.scoped_anchors({"a.py": [1], "b.py": [2]})
        assert blank["source_coverage"] == "complete"
        assert blank["line_coverage"] == "unknown"
        path.write_text("value = 3\n\n")
        cm.index.sync(["b.py"])
        after = cm.source.scoped_anchors(request)
    assert before["observation_identity"] != after["observation_identity"]
    assert before["line_coverage"] == after["line_coverage"] == "complete"
    old_a, old_b = _groups(before)
    new_a, new_b = _groups(after)
    assert old_a["line_anchors"] == new_a["line_anchors"]
    assert old_a["member_observation_identity"] == new_a["member_observation_identity"]
    assert old_b["line_anchors"] != new_b["line_anchors"]
    assert old_b["member_observation_identity"] != new_b["member_observation_identity"]
