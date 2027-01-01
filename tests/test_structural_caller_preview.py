"""One shared caller projection preserves visible and unshown observed paths."""

from __future__ import annotations

from typing import TYPE_CHECKING

from contract_assertions import assert_object, assert_records

from hashmarks import CodeMap
from hashmarks.codemap.structural_caller_preview import caller_preview

if TYPE_CHECKING:
    from pathlib import Path


def _write(root: Path, path: str, text: str) -> None:
    member = root / path
    member.parent.mkdir(parents=True, exist_ok=True)
    member.write_text(text)


def test_member_and_dependents_keep_same_cross_file_caller(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "core.py",
        "def render(x): return x\n"
        + "".join(f"def local{i}(): return render({i})\n" for i in range(5)),
    )
    _write(
        tmp_path,
        "view.py",
        "from core import render as draw\ndef show(): return draw(1)\n",
    )
    with CodeMap(tmp_path) as cm:
        responses = [
            cm.structure.locality("core.py::render", result_mode=mode)
            for mode in ("dependents", "member", "member-brief")
        ]
        find = cm.context.find_member_brief("render", limit=20)
        assert (
            assert_object(find["member_brief"])["exact_callers"]
            == responses[-1]["exact_callers"]
        )
        for response in responses:
            group = assert_object(response["exact_callers"])
            assert [r["path"] for r in assert_records(group["shown"])] == [
                "core.py",
                "core.py",
                "core.py",
                "view.py",
            ]
            assert group["omitted"] == 2
            assert group["omitted_from_other_files"] == 0
            assert "unshown_other_files" not in group
            assert response["negative_evidence_admissible"] is False
        _write(tmp_path, "other.py", "def render(x): return x + 1\n")
        _write(
            tmp_path,
            "view.py",
            "from other import render as draw\ndef show(): return draw(1)\n",
        )
        rerouted = cm.structure.locality("core.py::render", result_mode="member-brief")
        assert all(
            r["path"] == "core.py"
            for r in assert_records(assert_object(rerouted["exact_callers"])["shown"])
        )
        _write(
            tmp_path,
            "view.py",
            "from core import render as draw\ndef show(): return draw(1)\n",
        )
        restored = cm.structure.locality("core.py::render", result_mode="member-brief")
        assert restored["exact_callers"] == responses[-1]["exact_callers"]


def test_unshown_paths_census_is_bounded_and_distinct_from_hidden_rows() -> None:
    rows = [{"path": "core.py", "line": line} for line in range(1, 5)]
    rows += [{"path": f"view{i}.py", "line": line} for i in range(9) for line in (1, 2)]
    result = caller_preview(rows, "core.py", limit=4)
    assert [r["path"] for r in assert_records(result["shown"])] == [
        "core.py",
        "view0.py",
        "view1.py",
        "view2.py",
    ]
    assert result["omitted"] == 18
    assert result["omitted_from_other_files"] == 15
    assert result["unshown_other_file_count"] == 6
    assert result["unshown_other_files_omitted"] == 2
    assert result["unshown_other_files"] == [
        {"path": f"view{i}.py", "observed_rows": 2} for i in range(3, 7)
    ]
    tiny = caller_preview(rows[:4], "core.py", limit=4)
    assert tiny == {"shown": rows[:4], "omitted": 0}


def test_member_unresolved_preview_and_test_callers_remain_separate(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "core.py", "def render(x): return x\n")
    for path in ("a.py", "b.py"):
        _write(
            tmp_path,
            path,
            "from core import render\nrender = other\n"
            + "".join(f"def use{i}(): return render({i})\n" for i in range(5)),
        )
    for path in ("tests/test_a.py", "tests/test_b.py"):
        _write(
            tmp_path,
            path,
            "from core import render\n"
            + "".join(
                f"def test_use{i}(): assert render({i}) == {i}\n" for i in range(5)
            ),
        )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("core.py::render", result_mode="member-brief")
        focus = cm.structure.locality("core.py::render", result_mode="source-tests")
    exact = assert_object(packet["exact_callers"])
    unresolved = assert_object(packet["unresolved_caller_candidates"])
    assert {r["path"] for r in assert_records(exact["shown"])} == {
        "tests/test_a.py",
        "tests/test_b.py",
    }
    assert {r["path"] for r in assert_records(unresolved["shown"])} == {"a.py", "b.py"}
    assert all(
        r["target_in_native_candidate_ids"] for r in assert_records(unresolved["shown"])
    )
    assert (
        exact["omitted_from_other_files"] == unresolved["omitted_from_other_files"] == 6
    )
    tests = assert_object(packet["related_tests"])
    assert tests["exact_test_callers"] == exact
    assert assert_object(focus["related_tests"])["exact_test_callers"] == exact
    assert tests["test_selection_authority"] is False


def test_mcp_depth_zero_expands_same_native_incoming_rows(tmp_path: Path) -> None:
    import asyncio
    import json

    from mcp.types import CallToolResult, TextContent

    from hashmarks.mcp_sdk_server import close_sdk_server
    from hashmarks.mcp_server import build_server

    root = tmp_path / "repo"
    _write(root, "core.py", "def render(x): return x\n")
    _write(
        root, "view.py", "from core import render as draw\ndef show(): return draw(1)\n"
    )
    state = tmp_path / "state"
    with CodeMap(root, state_dir=state) as cm:
        expected = cm.structure.locality("core.py::render", max_depth=0)
    server = build_server(root, state_dir=state)

    async def run() -> None:
        reply = await server.call_tool(
            "structural_locality", {"target": "core.py::render", "max_depth": 0}
        )
        assert isinstance(reply, CallToolResult) and not reply.is_error
        assert isinstance(reply.content[0], TextContent)
        assert json.loads(reply.content[0].text) == reply.structured_content == expected
        assert assert_object(expected["bounds"])["max_depth"] == 0
        assert (
            assert_records(assert_records(expected["nodes"])[0]["exact_callers"])[0][
                "path"
            ]
            == "view.py"
        )

    try:
        asyncio.run(run())
    finally:
        close_sdk_server(server)
