"""Small targeted caller tail improves bounded positive evidence, not absence."""

from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING
from unittest.mock import patch

from contract_assertions import assert_object, assert_records
from mcp.types import CallToolResult, TextContent

from hashmarks import CodeMap
from hashmarks.mcp_sdk_server import close_sdk_server
from hashmarks.mcp_server import build_server

if TYPE_CHECKING:
    from pathlib import Path


def _write(root: Path, path: str, text: str) -> None:
    member = root / path
    member.parent.mkdir(parents=True, exist_ok=True)
    member.write_text(text)


def _fixture(
    root: Path, count: int, *, relative: bool = False, alias: bool = True
) -> str:
    prefix = "pkg/" if relative else ""
    if relative:
        _write(root, "pkg/__init__.py", "")
    _write(
        root,
        prefix + "a_core.py",
        "def render(x): return x\n"
        + "".join(f"def local{i}(): return render({i})\n" for i in range(count)),
    )
    module = ".a_core" if relative else "a_core"
    if alias:
        _write(
            root,
            prefix + "z_view.py",
            f"from {module} import render as draw\ndef show(): return draw(1)\n",
        )
    else:
        _write(
            root,
            prefix + "z_view.py",
            f"from {module} import render\ndef show(): return render(1)\n",
        )
    return prefix + "a_core.py::render"


def test_late_external_alias_survives_same_candidate_budget(tmp_path: Path) -> None:
    target = _fixture(tmp_path, 300)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        prefix = cm.store.refs_many(["render"], limit_per_target=257)["render"]
        assert not any(row["path"] == "z_view.py" for row in prefix)
        native = cm.structure.locality(target, max_depth=0, ref_limit_per_symbol=256)
        packet = cm.structure.locality(target, result_mode="dependents")
        brief = assert_object(
            cm.context.find_member_brief("render", limit=20)["member_brief"]
        )
    node = assert_records(native["nodes"])[0]
    rows = assert_records(node["exact_callers"])
    assert len(rows) == 255  # one import seed charged; unused alias reserve returned
    assert sum(r["path"] == "z_view.py" for r in rows) == 1
    assert node["caller_reference_bound_complete"] is False
    assert not packet["indexed_call_candidate_bound_complete"]
    assert "reference-limit" in str(packet["caller_bound_reasons"])
    assert packet["negative_evidence_admissible"] is False
    assert assert_object(brief["bounds"])["ref_limit"] == 32
    assert brief["caller_reference_bound_complete"] is False
    assert any(
        r["path"] == "z_view.py"
        for r in assert_records(assert_object(brief["exact_callers"])["shown"])
    )
    assert any(
        r["path"] == "z_view.py"
        for r in assert_records(assert_object(packet["exact_callers"])["shown"])
    )


def test_late_relative_alias_and_unaliased_direct_import(tmp_path: Path) -> None:
    for label, relative, alias in [("relative", True, True), ("direct", False, False)]:
        root = tmp_path / label
        target = _fixture(root, 70, relative=relative, alias=alias)
        with CodeMap(root) as cm:
            p = cm.structure.locality(
                target, result_mode="dependents", ref_limit_per_symbol=64
            )
        rows = assert_records(assert_object(p["exact_callers"])["shown"])
        assert any(str(r["path"]).endswith("z_view.py") for r in rows)
        assert p["indexed_call_candidate_bound_complete"] is False
        assert p["negative_evidence_admissible"] is False


def test_complete_prefix_no_targeted_queries_and_no_rebinding_promotion(
    tmp_path: Path,
) -> None:
    target = _fixture(tmp_path, 2)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        with patch.object(
            cm.store,
            "refs_matching_target_suffix",
            wraps=cm.store.refs_matching_target_suffix,
        ) as suffix:
            result = cm.structure.locality(target, result_mode="dependents")
        suffix.assert_not_called()
        assert result["indexed_call_candidate_bound_complete"] is True
        _fixture(tmp_path, 70)
        _write(
            tmp_path,
            "z_view.py",
            "from a_core import render as draw\ndraw = other\ndef show(): return draw(1)\n",
        )
        changed = cm.structure.locality(
            target, result_mode="dependents", ref_limit_per_symbol=64
        )
        assert not any(
            row["path"] == "z_view.py"
            for row in assert_records(assert_object(changed["exact_callers"])["shown"])
        )
        assert changed["negative_evidence_admissible"] is False


def test_targeted_tail_preserves_small_bound_and_ignores_suffix_decoy(
    tmp_path: Path,
) -> None:
    target = _fixture(tmp_path, 70)
    _write(tmp_path, "wrong_a_core.py", "def render(x): return x + 1\n")
    _write(
        tmp_path,
        "z_decoy.py",
        "from wrong_a_core import render as draw\ndef show(): return draw(2)\n",
    )
    with CodeMap(tmp_path) as cm:
        p = cm.structure.locality(target, max_depth=0, ref_limit_per_symbol=64)
        small = cm.structure.locality(
            target, result_mode="dependents", ref_limit_per_symbol=1
        )
    rows = assert_records(assert_records(p["nodes"])[0]["exact_callers"])
    assert any(r["path"] == "z_view.py" for r in rows)
    assert not any(r["path"] == "z_decoy.py" for r in rows)
    assert len(rows) <= 64
    assert small["indexed_call_candidate_bound_complete"] is False
    assert len(assert_records(assert_object(small["exact_callers"])["shown"])) <= 1


def test_mcp_explicit_ref_limit_matches_native_cli_scope(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    target = _fixture(root, 70)
    state = tmp_path / "state"
    with CodeMap(root, state_dir=state) as cm:
        expected = cm.structure.locality(
            target, result_mode="dependents", ref_limit_per_symbol=128
        )
    server = build_server(root, state_dir=state)

    async def run() -> None:
        reply = await server.call_tool(
            "structural_locality",
            {"target": target, "result_mode": "dependents", "ref_limit": 128},
        )
        assert isinstance(reply, CallToolResult) and not reply.is_error
        assert isinstance(reply.content[0], TextContent)
        assert json.loads(reply.content[0].text) == reply.structured_content == expected
        assert assert_object(expected["limits"])["indexed_call_candidates"] == 128
        assert expected["indexed_call_candidate_bound_complete"] is True

    try:
        asyncio.run(run())
    finally:
        close_sdk_server(server)


def test_suffix_component_boundary_stops_decoys_consuming_targeted_seed_bound(
    tmp_path: Path,
) -> None:
    target = _fixture(tmp_path, 300)
    _write(tmp_path, "wrong_a_core.py", "def render(x): return x + 1\n")
    _write(tmp_path, "aXcore.py", "def render(x): return x + 1\n")
    for idx in range(30):
        _write(
            tmp_path,
            f"b_decoy{idx:02d}.py",
            "from wrong_a_core import render as draw\ndef show(): return draw(2)\n",
        )
    _write(
        tmp_path,
        "b_wildcard.py",
        "from aXcore import render as draw\ndef show(): return draw(2)\n",
    )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        candidates = cm.store.refs_matching_target_suffix(
            "render", "a_core.render", limit=4
        )
        assert [row["path"] for row in candidates] == ["z_view.py"]
        p = cm.structure.locality(target, result_mode="dependents")
    rows = assert_records(assert_object(p["exact_callers"])["shown"])
    assert any(r["path"] == "z_view.py" for r in rows)
    assert not any(
        "decoy" in str(r["path"]) or "wildcard" in str(r["path"]) for r in rows
    )
    assert p["indexed_call_candidate_bound_complete"] is False
