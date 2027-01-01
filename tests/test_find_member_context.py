"""One-request exact locator plus member evidence, never inferred ownership."""

from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING

from contract_assertions import assert_object, assert_records
from mcp.types import CallToolResult, TextContent

from hashmarks.cli import main
from hashmarks.codemap import CodeMap
from hashmarks.mcp_sdk_server import close_sdk_server
from hashmarks.mcp_server import build_server

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def _fixture(root: Path) -> None:
    (root / "tests").mkdir(parents=True)
    (root / "core.py").write_text("def price_total(value):\n    return value + 1\n")
    (root / "tests/test_core.py").write_text(
        "from core import price_total as total\n\ndef test_total():\n    assert total(2) == 3\n"
    )


def test_find_member_brief_reuses_exact_find_and_member(tmp_path: Path) -> None:
    _fixture(tmp_path)
    with CodeMap(tmp_path) as cm:
        ordinary = cm.search.packet("price_total")
        compound = cm.context.find_member_brief("price_total", limit=20)
        member = assert_object(compound["member_brief"])
        assert member == cm.structure.locality(
            "core.py::price_total", result_mode="member-brief"
        )
        for key, value in ordinary.items():
            if key not in {"schema", "results"}:
                assert compound[key] == value
        assert assert_records(compound["results"])[0] == {
            k: v
            for k, v in assert_records(ordinary["results"])[0].items()
            if k
            not in {"score", "signature", "signature_preview", "signature_truncated"}
        }
        assert compound["uniqueness_evidence"] == ordinary["uniqueness_evidence"]
        assert assert_object(compound["member_lookup"])["selection_authority"] is False
        assert "return value + 1" in str(assert_object(member["definition"])["content"])
        assert "assert total(2) == 3" in str(
            assert_object(assert_object(member["related_tests"])["test_definition"])[
                "content"
            ]
        )


def test_find_member_brief_does_not_select_ambiguous_or_missing(tmp_path: Path) -> None:
    _fixture(tmp_path)
    with CodeMap(tmp_path) as cm:
        assert (
            cm.context.find_member_brief("price_total", limit=20)["member_brief"]
            is not None
        )
        (tmp_path / "legacy.py").write_text(
            "def price_total(value):\n    return value - 1\n"
        )
        ambiguous = cm.context.find_member_brief("price_total", limit=20)
        assert ambiguous["observed_exact_match_count"] == 2
        assert len(assert_records(ambiguous["results"])) == 2
        assert ambiguous["member_brief"] is None
        limited = cm.context.find_member_brief("price_total", limit=1)
        assert limited["member_brief"] is None
        assert limited["completeness"] == "incomplete"
        missing = cm.context.find_member_brief("unknown_name", limit=20)
        assert missing["member_brief"] is None
        assert missing["observed_exact_match_count"] == 0
        assert cm.context.find_member_brief("core.py", limit=20)["member_brief"] is None


def test_find_member_brief_reconciles_changed_source_and_respects_visibility(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path)
    with CodeMap(tmp_path) as cm:
        first = assert_object(
            cm.context.find_member_brief("price_total", limit=20)["member_brief"]
        )
        (tmp_path / "core.py").write_text(
            "def price_total(value):\n    return value + 2\n"
        )
        changed = cm.context.find_member_brief("price_total", limit=20)
        member = assert_object(changed["member_brief"])
        assert member["target_source_identity"] != first["target_source_identity"]
        assert "return value + 2" in str(assert_object(member["definition"])["content"])
        assert changed["generation"] == assert_object(member["freshness"])["generation"]
    (tmp_path / ".hashmarks-context.toml").write_text(
        '[[rule]]\npattern = "core.py"\nvisibility = "outline"\n'
    )
    with CodeMap(tmp_path) as cm:
        result = cm.context.find_member_brief("price_total", limit=20)
        assert result["member_brief"] is None


def test_find_member_brief_cli_sdk_parity(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "repo"
    _fixture(root)
    state = tmp_path / "state"
    args = [
        "--workspace",
        str(root),
        "--state-dir",
        str(state),
        "find",
        "price_total",
        "--result-mode",
        "member-brief",
    ]
    assert main(args) == 0
    cli = json.loads(capsys.readouterr().out)
    server = build_server(root, state_dir=state)

    async def run() -> None:
        reply = await server.call_tool(
            "find", {"query": "price_total", "result_mode": "member-brief"}
        )
        assert isinstance(reply, CallToolResult) and not reply.is_error
        assert isinstance(reply.content[0], TextContent)
        assert json.loads(reply.content[0].text) == reply.structured_content == cli
        presented = await server.call_tool(
            "find",
            {
                "query": "price_total",
                "result_mode": "member-brief",
                "presentation": "structured",
            },
        )
        assert isinstance(presented, CallToolResult) and not presented.is_error
        assert "member_brief" in str(presented.structured_content)

    try:
        asyncio.run(run())
    finally:
        close_sdk_server(server)


def test_find_member_brief_rechecks_existing_file_for_new_ambiguity(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path)
    (tmp_path / "legacy.py").write_text("def old_name(value):\n    return value - 1\n")
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        (tmp_path / "legacy.py").write_text(
            "def price_total(value):\n    return value - 1\n"
        )
        result = cm.context.find_member_brief("price_total", limit=20)
        assert result["member_brief"] is None
        assert result["observed_exact_match_count"] == 2


def test_find_member_brief_ambiguous_lookup_does_not_force_full_sync(
    tmp_path: Path,
) -> None:
    from unittest.mock import patch

    _fixture(tmp_path)
    (tmp_path / "legacy.py").write_text(
        "def price_total(value):\n    return value - 1\n"
    )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        with patch.object(cm.index, "sync", wraps=cm.index.sync) as sync:
            result = cm.context.find_member_brief("price_total", limit=20)
        assert result["member_brief"] is None
        sync.assert_not_called()


def test_find_member_brief_rejects_its_own_schema_drift(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import pytest

    from hashmarks.codemap import find_member_context as producer

    _fixture(tmp_path)
    monkeypatch.setattr(
        producer, "operation_schema", lambda *_args: "hashmarks.wrong.v1"
    )
    with (
        CodeMap(tmp_path) as cm,
        pytest.raises(RuntimeError, match="operation response schema drift"),
    ):
        cm.context.find_member_brief("price_total", limit=20)


def test_find_member_context_rejects_nonmember_modes_before_lookup(
    tmp_path: Path,
) -> None:
    from unittest.mock import patch

    import pytest

    _fixture(tmp_path)
    with (
        CodeMap(tmp_path) as cm,
        patch.object(cm.search, "packet", wraps=cm.search.packet) as lookup,
    ):
        for mode in ("default", "unknown"):
            with pytest.raises(
                ValueError, match="requires member-brief or source-tests"
            ):
                cm.context.find_member_brief("price_total", limit=20, result_mode=mode)
        lookup.assert_not_called()
