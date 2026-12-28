"""Measure OpenCode's advertised tools via a local model endpoint.

Some hosts advertise MCP functions directly. Code Mode advertises execute
and gives it a separate discovery API. Ask only for that catalog. Neither
tool names in the prompt nor a submitted search prove an invocation.
"""

from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

from scripts.mcp_host_gate_common import HostGateError

_SEARCH = 'return await search({query:"hashmarks",limit:40});'
_PREFIX = "tools.hashmarks."


def catalog_rows(body: dict[str, Any]) -> list[dict[str, Any]]:
    tools = body.get("tools")
    if not isinstance(tools, list):
        return []
    rows = []
    for entry in tools:
        if not isinstance(entry, dict):
            continue
        function = entry.get("function", entry)
        if isinstance(function, dict) and isinstance(function.get("name"), str):
            rows.append(
                {
                    "name": function["name"],
                    "description": function.get("description"),
                    "parameters": function.get("parameters"),
                }
            )
    return rows


def _search_rows(content: object) -> list[dict[str, Any]]:
    if not isinstance(content, str):
        raise HostGateError("missing Code Mode search output")
    try:
        result = json.loads(content)
    except ValueError as exc:
        raise HostGateError("invalid Code Mode search output") from exc
    if (
        not isinstance(result, dict)
        or type(result.get("remaining")) is not int
        or result["remaining"] != 0
        or result.get("next", False) is not None
        or not isinstance(result.get("items"), list)
    ):
        raise HostGateError("incomplete Code Mode search")
    rows = {}
    for item in result["items"]:
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            raise HostGateError("invalid Code Mode tool path")
        path = item["path"]
        if not path.startswith(_PREFIX):
            continue
        name = path.removeprefix(_PREFIX)
        signature = item.get("signature")
        if (
            not name.isidentifier()
            or name in rows
            or not isinstance(item.get("description"), str)
            or not isinstance(signature, str)
            or not signature.startswith(path + "(")
        ):
            raise HostGateError("invalid or duplicate Code Mode tool")
        rows[name] = {
            "name": f"hashmarks_{name}",
            "path": path,
            "signature": signature,
            "description": item["description"],
        }
    return list(rows.values())


def _search_response(call_id: str) -> bytes:
    """One fixed streamed tool call for the local OpenAI-compatible probe."""
    call = {
        "index": 0,
        "id": call_id,
        "type": "function",
        "function": {"name": "execute", "arguments": json.dumps({"code": _SEARCH})},
    }
    message = {"role": "assistant", "tool_calls": [call]}
    chunks = []
    for delta, reason in ((message, None), ({}, "tool_calls")):
        row = {
            "id": "chatcmpl-probe",
            "model": "capture",
            "object": "chat.completion.chunk",
            "created": 1,
            "choices": [{"index": 0, "delta": delta, "finish_reason": reason}],
        }
        chunks.append("data: " + json.dumps(row) + "\n\n")
    return ("".join(chunks) + "data: [DONE]\n\n").encode()


class CatalogProbe:
    """Keep only the catalog and correlate a single discovery response."""

    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []
        self.call_id: str | None = None
        self.error: str | None = None
        self.complete = False

    def receive(self, body: dict[str, Any]) -> bytes | None:
        if self.complete or self.error:
            return None
        if self.call_id is not None:
            self._receive_search(body)
            return None
        rows = catalog_rows(body)
        names = {row["name"] for row in rows}
        if any(name.startswith("hashmarks_") for name in names):
            self.rows = rows
            self.complete = True
        elif "execute" in names and body.get("stream") is True:
            self.call_id = "call_" + uuid4().hex
            return _search_response(self.call_id)
        return None

    def _receive_search(self, body: dict[str, Any]) -> None:
        messages = body.get("messages")
        if not isinstance(messages, list):
            return
        results = [
            entry.get("content")
            for entry in messages
            if isinstance(entry, dict)
            and entry.get("role") == "tool"
            and entry.get("tool_call_id") == self.call_id
        ]
        if not results:
            return
        if len(results) != 1:
            self.error = "duplicate Code Mode search result"
            return
        try:
            self.rows = _search_rows(results[0])
        except HostGateError as exc:
            self.error = str(exc)
        else:
            self.complete = True
