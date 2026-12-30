"""Measure registered MCP defaults through the SDK on a disposable state root.

Run with the MCP extra from an installed checkout. The default fixture is
Hashmarks. Only aggregate lengths, schema identifiers and timings are emitted.
A byte-preserving stdio tap measures the actual JSON-RPC frames independently
of SDK serialization and host processing. No model tokens are estimated.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from hashmarks.mcp_contract import MCP_TOOL_NAMES, contract_from_tool_models
from hashmarks.mcp_launch import mcp_server_args
from hashmarks.operation_contract import operation_schema

if TYPE_CHECKING:
    from collections.abc import Sequence
    from typing import IO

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

    text = sum(
        len(block.text.encode())
        for block in reply.content
        if isinstance(block, TextContent)
    )
    structured = (
        json.dumps(
            reply.structured_content, ensure_ascii=False, separators=(",", ":")
        ).encode()
        if reply.structured_content is not None
        else b""
    )
    full = reply.model_dump_json(by_alias=True, exclude_none=True).encode()
    return {
        "status": "error"
        if reply.is_error or reply.structured_content is None
        else "ok",
        "schema": (reply.structured_content or {}).get("schema"),
        "text_bytes": text,
        "structured_bytes": len(structured),
        "sdk_result_bytes": len(full),
    }


def _frame_receipt(direction: str, raw: bytes) -> dict[str, object]:
    """Record byte counts and identities without retaining private payloads."""
    parsed = json.loads(raw)
    if not isinstance(parsed, dict) or not raw.endswith(b"\n"):
        raise ValueError("expected a newline-delimited JSON-RPC object")
    return {
        "direction": direction,
        "id": parsed.get("id"),
        "method": parsed.get("method"),
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }


def _capture_proxy(log_path: Path, command: Sequence[str]) -> int:
    """Forward actual binary stdio unchanged, counting each complete frame."""
    with (
        subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE
        ) as child,
        log_path.open("w", encoding="utf-8") as log,
    ):
        child_stdin, child_stdout = child.stdin, child.stdout
        assert child_stdin is not None and child_stdout is not None
        lock = threading.Lock()

        def forward(source: IO[bytes], sink: IO[bytes], direction: str) -> None:
            for raw in source:
                with lock:
                    log.write(json.dumps(_frame_receipt(direction, raw)) + "\n")
                    log.flush()
                sink.write(raw)
                sink.flush()

        def requests() -> None:
            try:
                forward(sys.stdin.buffer, child_stdin, "request")
            finally:
                child_stdin.close()

        sender = threading.Thread(target=requests, daemon=True)
        sender.start()
        forward(child_stdout, sys.stdout.buffer, "response")
        return child.wait()


def _wire_frames(log: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def _wire_calls(log: Path) -> list[dict[str, object]]:
    """Pair the exact request and response frame by JSON-RPC ID."""
    frames = _wire_frames(log)
    requests: dict[int | str, dict[str, object]] = {}
    responses: dict[int | str, dict[str, object]] = {}
    for frame in frames:
        identifier = frame["id"]
        method = frame["method"]
        if identifier is None and isinstance(method, str):
            continue  # notification, not part of an exchange
        if not isinstance(identifier, (int, str)) or isinstance(identifier, bool):
            raise ValueError("unpairable JSON-RPC frame ID")
        if frame["direction"] == "request" and isinstance(method, str):
            side = requests
        elif frame["direction"] == "response" and method is None:
            side = responses
        else:
            raise ValueError("unexpected reverse-direction JSON-RPC exchange")
        if identifier in side:
            raise ValueError("duplicate JSON-RPC frame ID")
        side[identifier] = frame
    if requests.keys() != responses.keys():
        raise ValueError("unpaired JSON-RPC frame ID")
    return [
        {
            "method": request["method"],
            "request_wire_bytes": request["bytes"],
            "response_wire_bytes": responses[identifier]["bytes"],
            "request_sha256": request["sha256"],
            "response_sha256": responses[identifier]["sha256"],
        }
        for identifier, request in requests.items()
    ]


def _capture_command(workspace: Path, root: Path) -> tuple[str, list[str]]:
    launcher = "hashmarks.exe" if os.name == "nt" else "hashmarks"
    executable = str(Path(sys.executable).with_name(launcher))
    return sys.executable, [
        "-I",
        str(Path(__file__).resolve()),
        "--capture-proxy",
        str(root / "wire.jsonl"),
        executable,
        *mcp_server_args(workspace, state_dir=root / "state"),
    ]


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

    command, args = _capture_command(workspace, root)
    params = StdioServerParameters(
        command=command,
        args=args,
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
            result = await _observe(session)
    calls = _wire_calls(root / "wire.jsonl")
    tool_calls = [row for row in calls if row["method"] == "tools/call"]
    rows = result["rows"]
    if not isinstance(rows, list) or len(tool_calls) != len(rows) + 1:
        raise ValueError("observed tool calls differ from framed calls")
    for row, wire in zip(rows, tool_calls[1:], strict=True):
        row.update(wire)
    result["transport_bytes"] = sum(
        cast(int, frame["bytes"]) for frame in _wire_frames(root / "wire.jsonl")
    )
    result["transport_frames"] = _wire_frames(root / "wire.jsonl")
    return result


def measure(workspace: str = ".") -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="hashmarks-mcp-sizes-") as temp:
        return asyncio.run(_measure(Path(workspace).resolve(), Path(temp)))


def main() -> None:
    if len(sys.argv) > 2 and sys.argv[1] == "--capture-proxy":
        raise SystemExit(_capture_proxy(Path(sys.argv[2]), sys.argv[3:]))
    report = measure(sys.argv[1] if len(sys.argv) > 1 else ".")
    sys.stdout.write(json.dumps(report, indent=2) + "\n")
    if any(row["status"] != "ok" for row in report["rows"]):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
