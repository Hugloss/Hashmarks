"""Measure registered MCP defaults through the SDK on a disposable state root.

Run with the MCP extra from an installed checkout. The default fixture is
Hashmarks. Only aggregate lengths, schema identifiers and timings are emitted.
Serialization measures the SDK result, excluding JSON-RPC framing and host
processing. No estimates of model tokens are made.
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from hashmarks.mcp_contract import MCP_TOOL_NAMES, contract_from_tool_models
from hashmarks.mcp_launch import mcp_server_args
from hashmarks.operation_contract import operation_schema

if TYPE_CHECKING:
    from mcp import ClientSession
    from mcp.types import CallToolResult

_MEMBER = "hashmarks/codemap/git_observation.py"
_TASK = "fix the Git status failure in map sync"


def _requests() -> dict[str, dict[str, Any]]:
    """Use only required inputs. Endpoint comparisons reuse observed packets."""
    return {
        "repository_context": {},
        "find": {"query": "git_base_identity"},
        "task_evidence": {"task": _TASK},
        "post_change": {"task": _TASK, "changed_paths": [_MEMBER]},
        "change_impact": {"task": _TASK, "changed_paths": [_MEMBER]},
        "source_observation": {"paths": [_MEMBER]},
        "structural_locality": {"target": f"{_MEMBER}::git_overlay_paths"},
        "evidence_comparison": {},
        "navigation_profile": {},
        "repository_intelligence_query": {
            "surface_name": "snapshot",
            "task": _TASK,
            "changed_paths": [_MEMBER],
        },
        "repository_evidence": {
            "request": {
                "bindings": [
                    {
                        "binding_id": "sample",
                        "evidence": [{"scope": "member", "path": _MEMBER}],
                    }
                ]
            }
        },
        "repository_declarations": {"groups": []},
        "correlate_evidence": {"bundles": []},
        "dependency_codemap": {
            "snapshot": {
                "schema": "hashmarks.dependency-resolution.v3",
                "producer": {
                    "kind": "fixture",
                    "schema_version": "1",
                    "adapter_semantics": "fixture.v1",
                },
                "scope": {"environment": "fixture"},
                "contexts": ["runtime"],
                "roots": [],
                "evidence_sources": [],
                "components": [],
                "selections": [],
                "inventory": [],
                "relationships": [],
                "coverage": [],
                "repository_inputs": [],
                "module_ownership": [],
            }
        },
        "repository_findings": {},
    }


def _sizes(reply: CallToolResult) -> dict[str, object]:
    from mcp.types import TextContent

    if reply.is_error or reply.structured_content is None:
        return {"status": "error"}
    text = sum(
        len(block.text.encode())
        for block in reply.content
        if isinstance(block, TextContent)
    )
    structured = json.dumps(
        reply.structured_content, ensure_ascii=False, separators=(",", ":")
    ).encode()
    full = reply.model_dump_json(by_alias=True, exclude_none=True).encode()
    return {
        "status": "ok",
        "schema": reply.structured_content.get("schema"),
        "text_bytes": text,
        "structured_bytes": len(structured),
        "sdk_result_bytes": len(full),
    }


async def _observe(session: ClientSession) -> dict[str, object]:
    init = await session.initialize()
    catalog = (await session.list_tools()).tools
    requests = _requests()
    if {t.name for t in catalog} != set(requests) or set(requests) != set(
        MCP_TOOL_NAMES
    ):
        raise ValueError("fixture coverage differs from the installed catalog")
    manifest = contract_from_tool_models(init.server_info.version, catalog)
    # First sync is separate from the timed calls. No shared user state is used.
    warmup = await session.call_tool("repository_context", {})
    if warmup.is_error:
        raise RuntimeError("MCP warmup failed")
    rows: list[dict[str, object]] = []
    for name, args in requests.items():
        started = time.perf_counter()
        reply = await session.call_tool(name, args)
        elapsed = time.perf_counter() - started
        rows.append(
            {"tool": name, "elapsed_seconds": round(elapsed, 6), **_sizes(reply)}
        )
        packet = reply.structured_content
        if not packet or reply.is_error:
            continue
        if name == "task_evidence" and packet.get("schema") == operation_schema(
            "task_evidence", "initial"
        ):
            requests["post_change"]["previous_evidence"] = {
                "source_evidence_identity": packet["source_evidence_identity"]
            }
        if name == "structural_locality":
            requests["evidence_comparison"].update(before=packet, after=packet)
    return {
        "schema": "hashmarks.mcp-default-response-sizes.v2",
        "contract_identity": manifest["contract_identity"],
        "rows": rows,
        "host_tokens": None,
        "transport_bytes": None,
    }


async def _measure(workspace: Path, root: Path) -> dict[str, object]:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable,
        args=[
            "-m",
            "hashmarks.cli",
            *mcp_server_args(workspace, state_dir=root / "state"),
        ],
        env={
            "HOME": str(root),
            "USERPROFILE": str(root),
            "XDG_CACHE_HOME": str(root / "cache"),
            "LOCALAPPDATA": str(root / "cache"),
            "HASHMARKS_NO_UPDATE_CHECK": "1",
        },
    )
    with (root / "stderr.log").open("w", encoding="utf-8") as stderr:
        async with (
            stdio_client(params, errlog=stderr) as (read, write),
            ClientSession(read, write) as session,
        ):
            return await _observe(session)


def measure(workspace: str = ".") -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="hashmarks-mcp-sizes-") as temp:
        return asyncio.run(_measure(Path(workspace).resolve(), Path(temp)))


def main() -> None:
    report = measure(sys.argv[1] if len(sys.argv) > 1 else ".")
    sys.stdout.write(json.dumps(report, indent=2) + "\n")
    if any(row["status"] != "ok" for row in report["rows"]):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
