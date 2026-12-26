from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from typing import Any

from hashmarks._command_output import log_command_output
from hashmarks.codemap.ecmascript_syntax import (
    SyntaxObservationBound,
    SyntaxProjection,
    syntax_visits,
)
from hashmarks.codemap.providers import (
    SourceSyntaxError,
    StructuralNode,
    TreeSitterRangeProvider,
    source_grammar,
)
from hashmarks.mcp_contract import (
    MCP_WORKFLOW_HOST_QUALIFICATION_TOOLS,
    qualification_response_schemas,
)
from hashmarks.mcp_launch import installed_mcp_command

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from scripts.mcp_host_gate_common import (  # noqa: E402 - import follows standalone script path setup
    basic_qualification_proof,
)

logger = logging.getLogger(__name__)

SELECTION_RESPONSE_SCHEMAS = qualification_response_schemas(
    MCP_WORKFLOW_HOST_QUALIFICATION_TOOLS,
    name_prefix="hashmarks_",
)
EXPECTED_HASHMARKS_TOOLS = set(SELECTION_RESPONSE_SCHEMAS)
TASK = "change flare041 behavior and verify it"
CHANGED_PATH = "src/feature.py"


class HostGateError(RuntimeError):
    pass


class HostGateEnvironmentBlocked(HostGateError):
    pass


def _run(
    argv: list[str],
    *,
    cwd: Path,
    env: dict[str, str] | None = None,
    timeout: int = 600,
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        argv,
        cwd=cwd,
        env=env,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    if result.returncode != 0:
        if argv[1:] == ["debug", "config"]:
            raise HostGateError(
                f"OpenCode config inspection exited {result.returncode}"
            )
        command = " ".join(argv)
        raise HostGateError(
            f"command failed ({result.returncode}): {command}\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _venv_executable(venv: Path, name: str) -> Path:
    if os.name == "nt":
        suffix = ".exe" if name in {"python", "hashmarks"} else ""
        return venv / "Scripts" / f"{name}{suffix}"
    return venv / "bin" / name


def _parse_jsonl(text: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise HostGateError(
                f"OpenCode emitted non-JSON stdout on line {line_number}: {line!r}"
            ) from exc
        if not isinstance(value, dict):
            raise HostGateError(f"OpenCode JSON event {line_number} is not an object")
        events.append(value)
    if not events:
        raise HostGateError("OpenCode emitted no JSON events")
    return events


def _session_id(events: list[dict[str, Any]]) -> str:
    for event in events:
        session_id = event.get("sessionID")
        if isinstance(session_id, str) and session_id:
            return session_id
    raise HostGateError("OpenCode JSON events did not expose a sessionID")


def _tool_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for event in events:
        if event.get("type") != "tool_use":
            continue
        part = event.get("part")
        if isinstance(part, dict) and part.get("type") == "tool":
            rows.append(part)
    return rows


def _assert_completed_tool_set(
    events: list[dict[str, Any]], expected: set[str]
) -> dict[str, dict[str, Any]]:
    tool_parts = _tool_events(events)
    observed_list = [str(part.get("tool")) for part in tool_parts]
    observed = set(observed_list)
    unexpected = observed - EXPECTED_HASHMARKS_TOOLS
    missing = expected - observed
    if unexpected:
        raise HostGateError(f"OpenCode used unexpected tools: {sorted(unexpected)}")
    if missing:
        raise HostGateError(f"OpenCode did not call required tools: {sorted(missing)}")
    duplicates = sorted(tool for tool in observed if observed_list.count(tool) > 1)
    if duplicates:
        raise HostGateError(
            f"OpenCode called qualification tools more than once: {duplicates}"
        )
    extra_hashmarks = observed - expected
    if extra_hashmarks:
        raise HostGateError(
            f"OpenCode called Hashmarks tools outside this phase: {sorted(extra_hashmarks)}"
        )
    completed: dict[str, dict[str, Any]] = {}
    for part in tool_parts:
        tool = str(part.get("tool"))
        state = part.get("state")
        if not isinstance(state, dict) or state.get("status") != "completed":
            raise HostGateError(f"OpenCode tool did not complete successfully: {tool}")
        completed[tool] = part
    return completed


def _decode_json_object(value: object) -> dict[str, object] | None:
    if isinstance(value, dict):
        return value
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    try:
        decoded = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        if start < 0:
            return None
        try:
            decoded, _ = json.JSONDecoder().raw_decode(text[start:])
        except json.JSONDecodeError:
            return None
    return decoded if isinstance(decoded, dict) else None


def _tool_payload(part: dict[str, Any], expected_schema: str) -> dict[str, Any]:
    state = part.get("state")
    if not isinstance(state, dict):
        raise HostGateError("OpenCode tool event has no state object")
    payload = _decode_json_object(state.get("output"))
    if payload is None:
        raise HostGateError(
            f"unable to decode structured output for {part.get('tool')}"
        )
    if payload.get("schema") != expected_schema:
        raise HostGateError(
            f"unexpected schema from {part.get('tool')}: {payload.get('schema')!r}"
        )
    if "BUILDING" in json.dumps(payload, sort_keys=True):
        raise HostGateError(
            f"transient BUILDING state escaped through {part.get('tool')}"
        )
    return payload


def _write_fixture(repo: Path) -> None:
    (repo / "src").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "src" / "feature.py").write_text(
        "def flare041(value: int) -> int:\n    return value + 1\n",
        encoding="utf-8",
    )
    (repo / "tests" / "test_feature.py").write_text(
        "from src.feature import flare041\n\n"
        "def test_flare041():\n    assert flare041(1) == 2\n",
        encoding="utf-8",
    )


def _opencode_server_config(hashmarks: Path, repo: Path) -> dict[str, Any]:
    # Match the narrow OpenCode registration shape used by mature integrations:
    # one local command, explicitly enabled. Use an absolute workspace path so
    # correctness does not depend on the host subprocess working directory.
    return {
        "type": "local",
        "command": list(installed_mcp_command(hashmarks, repo)),
        "enabled": True,
    }


def _init_git_repo(repo: Path) -> None:
    """Give a disposable fixture the git root OpenCode uses for config discovery."""
    if (repo / ".git").exists():
        return
    if shutil.which("git") is None:
        raise HostGateEnvironmentBlocked("git is required for disposable fixture repos")
    subprocess.run(
        ["git", "init", "-q", str(repo)],
        capture_output=True,
        text=True,
        check=False,
    )
    if not (repo / ".git").exists():
        raise HostGateEnvironmentBlocked(f"git init failed for fixture repo: {repo}")


def _write_opencode_project_config(repo: Path, hashmarks: Path) -> Path:
    # Use the root project config path supported by OpenCode 2.0.x and current releases.
    # This deliberately avoids OPENCODE_CONFIG/OPENCODE_CONFIG_CONTENT because
    # those override paths have changed across host versions and are not what a
    # normal user installation exercises.
    path = repo / "opencode.json"
    doc = {
        "$schema": "https://opencode.ai/config.json",
        "mcp": {"hashmarks": _opencode_server_config(hashmarks, repo)},
    }
    path.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def _write_opencode_control_config(repo: Path) -> Path:
    """Write a project config with no MCP servers: the native-tools-only arm."""
    path = repo / "opencode.json"
    path.write_text(
        json.dumps(
            {"$schema": "https://opencode.ai/config.json"}, indent=2, sort_keys=True
        )
        + "\n",
        encoding="utf-8",
    )
    return path


def _project_env(repo: Path) -> dict[str, str]:
    _init_git_repo(repo)
    env = os.environ.copy()
    env["PWD"] = str(repo)
    env.pop("OPENCODE_CONFIG", None)
    env.pop("OPENCODE_CONFIG_CONTENT", None)
    return env


def _active_servers(info: object) -> dict[str, object]:
    if not isinstance(info, dict):
        raise HostGateError("OpenCode did not provide inspectable configuration")
    mcp = info.get("mcp", {})
    servers = mcp.get("servers", mcp) if isinstance(mcp, dict) else None
    if not isinstance(servers, dict):
        raise HostGateError("OpenCode did not provide inspectable MCP configuration")
    return {
        name: server
        for name, server in servers.items()
        if not isinstance(server, dict)
        or (
            server.get("disabled", False) is False
            and server.get("enabled", True) is True
        )
    }


def _project_servers(
    opencode: str, config: Path, env: dict[str, str]
) -> dict[str, object]:
    # Only retain the project registration. Debug output may include unrelated
    # home configuration and must never be copied into receipts or errors.
    result = _run(
        [opencode, "debug", "config"], cwd=config.parent, env=env, timeout=120
    )
    try:
        documents = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise HostGateError("OpenCode debug config was not JSON") from exc
    if isinstance(documents, dict):
        return _active_servers(documents)
    project = None
    for document in documents if isinstance(documents, list) else []:
        if not isinstance(document, dict) or "info" not in document:
            continue
        servers = _active_servers(document["info"])
        if document.get("path") == str(config):
            project = servers
        elif servers:
            raise HostGateError(
                "OpenCode loaded additional MCP servers outside the fixture"
            )
    if project is None:
        raise HostGateError(
            "OpenCode did not load the repo-local Hashmarks MCP registration"
        )
    return project


def _configure_opencode_mcp(
    opencode: str,
    *,
    repo: Path,
    hashmarks: Path,
) -> tuple[str, dict[str, str]]:
    config = _write_opencode_project_config(repo, hashmarks)
    env = _project_env(repo)
    servers = _project_servers(opencode, config, env)
    server = servers.get("hashmarks")
    if (
        set(servers) != {"hashmarks"}
        or not isinstance(server, dict)
        or server.get("type") != "local"
        or server.get("command") != list(installed_mcp_command(hashmarks, repo))
    ):
        raise HostGateError(
            "OpenCode did not enable the exact repo-local Hashmarks MCP registration"
        )
    return config.name, env


def _configure_opencode_control(opencode: str, *, repo: Path) -> dict[str, str]:
    config = _write_opencode_control_config(repo)
    env = _project_env(repo)
    if _project_servers(opencode, config, env):
        raise HostGateError("OpenCode loaded MCP servers in the control arm")
    return env


def _phase1_prompt() -> str:
    return f"""Hashmarks 1.0 host qualification. Use only the Hashmarks MCP tools; built-in repository tools are forbidden.
Call these tools and do not edit any file:
1. hashmarks_repository_context with max_areas=12.
2. hashmarks_find with query=flare041 and limit=5.
3. hashmarks_task_evidence with task={TASK!r}, limit=20, per_role=3, token_budget=512.
4. hashmarks_change_impact with task={TASK!r}, changed_paths=[{CHANGED_PATH!r}], max_depth=4.
Do not call hashmarks_post_change yet. After the four calls, reply exactly HOST_GATE_PHASE1_COMPLETE.
"""


def _phase2_prompt(previous_evidence: dict[str, Any]) -> str:
    encoded = json.dumps(previous_evidence, separators=(",", ":"), ensure_ascii=False)
    return f"""Continue the Hashmarks 1.0 host qualification. The harness externally changed {CHANGED_PATH}; do not edit or read files with built-in tools.
Call hashmarks_post_change exactly once with task={TASK!r}, changed_paths=[{CHANGED_PATH!r}], token_budget=512, and previous_evidence equal to this exact JSON object:
{encoded}
Then call hashmarks_repository_context exactly once with max_areas=12.
Do not call any other tool. Reply exactly HOST_GATE_PHASE2_COMPLETE.
"""


def _opencode_run(
    opencode: str,
    *,
    repo: Path,
    prompt: str,
    env: dict[str, str],
    session_id: str | None = None,
    model: str | None = None,
) -> subprocess.CompletedProcess[str]:
    # OpenCode 2.6 removed --dir; the subprocess cwd is the repository.
    argv = [
        opencode,
        "run",
        "--auto",
        "--format",
        "json",
    ]
    if model is not None:
        argv.extend(["--model", model])
    if session_id is None:
        argv.extend(["--title", "Repository localization"])
    else:
        argv.extend(["--session", session_id])
    argv.append(prompt)
    if model is not None:
        return subprocess.run(
            argv,
            cwd=repo,
            env=env,
            text=True,
            capture_output=True,
            timeout=120,
            check=False,
        )
    return _run(argv, cwd=repo, env=env, timeout=900)


@dataclass(frozen=True)
class SelectionScenario:
    name: str
    prompt: str
    expected_paths: tuple[str, ...]


SELECTION_SCENARIOS = (
    SelectionScenario(
        "unresolved-task",
        "A checkout discount result is wrong. Identify the likely implementation "
        "owner, its verification test, and the file to read next. Do not change files.",
        ("src/checkout/pricing.py", "tests/test_checkout.py"),
    ),
    SelectionScenario(
        "ambiguous-owner",
        "Several functions named apply_discount exist. Determine which one the checkout "
        "handler uses and cite the repository link that distinguishes them. "
        "Do not change files.",
        ("src/checkout/pricing.py", "src/checkout/handler.py"),
    ),
    SelectionScenario(
        "read-only-owner",
        "Explain where checkout discounts are implemented and what evidence "
        "establishes that ownership. Do not change files.",
        ("src/checkout/pricing.py",),
    ),
    SelectionScenario(
        "exact-lookup",
        "Locate src/checkout/pricing.py::apply_discount and report its source "
        "location. Do not change files.",
        ("src/checkout/pricing.py",),
    ),
    SelectionScenario(
        "orientation",
        "Summarize the repository's languages, main code areas, and layout. "
        "Do not change files.",
        (),
    ),
    SelectionScenario(
        "changed-paths",
        "The caller changed src/checkout/pricing.py. Identify repository "
        "dependents and relevant tests. Do not change files.",
        ("src/checkout/handler.py", "tests/test_checkout.py"),
    ),
    SelectionScenario(
        "ts-ambiguous-owner",
        "Several functions named applyDiscount exist in TypeScript. Determine "
        "which one the checkout handler uses and cite the repository link "
        "that distinguishes them. Do not change files.",
        ("src/checkout/pricing.ts", "src/checkout/handler.ts"),
    ),
    SelectionScenario(
        "ts-exact-lookup",
        "Locate src/checkout/pricing.ts::applyDiscount and report its source "
        "location. Do not change files.",
        ("src/checkout/pricing.ts",),
    ),
)


def _python_selection_fixture_sources() -> dict[str, str]:
    sources = {
        "README.md": (
            "# Commerce service\n"
            "Python packages implement checkout, billing, returns, rewards, and older flows.\n"
        ),
        "pyproject.toml": "[tool.pytest.ini_options]\ntestpaths = ['tests']\n",
        "src/__init__.py": "",
        "src/checkout/__init__.py": "",
        "src/checkout/pricing.py": (
            "def apply_discount(subtotal: int) -> int:\n"
            "    return subtotal - 10 if subtotal >= 100 else subtotal\n"
        ),
        "src/checkout/handler.py": (
            "from src.checkout.pricing import apply_discount\n\n"
            "def checkout_total(subtotal: int) -> int:\n"
            "    return apply_discount(subtotal)\n"
        ),
        "tests/test_checkout.py": (
            "from src.checkout.handler import checkout_total\n\n"
            "def test_checkout_discount():\n"
            "    assert checkout_total(100) == 90\n"
        ),
    }
    for area, reduction in (
        ("billing", 3),
        ("returns", 7),
        ("rewards", 2),
        ("legacy", 5),
    ):
        sources[f"src/{area}/__init__.py"] = ""
        sources[f"src/{area}/pricing.py"] = (
            "def apply_discount(subtotal: int) -> int:\n"
            f"    return subtotal - {reduction}\n"
        )
        sources[f"src/{area}/handler.py"] = (
            f"from src.{area}.pricing import apply_discount\n\n"
            f"def {area}_total(subtotal: int) -> int:\n"
            "    return apply_discount(subtotal)\n"
        )
        sources[f"tests/test_{area}.py"] = (
            f"from src.{area}.handler import {area}_total\n\n"
            f"def test_{area}_discount():\n"
            f"    assert {area}_total(100) == {100 - reduction}\n"
        )
    return sources


def _typescript_selection_fixture_sources() -> dict[str, str]:
    # TypeScript-only mirror of the checkout ambiguity: same-named
    # implementations in several areas, distinguished only by the handler's
    # import. Kept separate from the Python fixture so the two conditions
    # measure each language without diluting the other's retrieval window.
    # No README: doc retrieval mentioning every domain displaces the source
    # evidence the import-owner proof needs in this small fixture.
    sources: dict[str, str] = {
        "tsconfig.json": '{"compilerOptions": {"strict": true}}\n',
    }
    for area, reduction in (("checkout", 10), ("billing", 3)):
        sources[f"src/{area}/pricing.ts"] = (
            "export function applyDiscount(subtotal: number): number {\n"
            f"  return subtotal - {reduction};\n"
            "}\n"
        )
        sources[f"src/{area}/handler.ts"] = (
            'import { applyDiscount } from "./pricing";\n\n'
            f"export function {area}Total(subtotal: number): number {{\n"
            "  return applyDiscount(subtotal);\n"
            "}\n"
        )
        sources[f"tests/{area}.test.ts"] = (
            f'import {{ {area}Total }} from "../src/{area}/handler";\n\n'
            f'test("{area} discount", () => {{ expect({area}Total(100)).toBe({100 - reduction}); }});\n'
        )
    return sources


def _selection_fixture_sources(
    scenario: SelectionScenario | None = None,
) -> dict[str, str]:
    if scenario is not None and scenario.name.startswith("ts-"):
        return _typescript_selection_fixture_sources()
    return _python_selection_fixture_sources()


def _write_selection_fixture(
    repo: Path, scenario: SelectionScenario | None = None
) -> None:
    sources = _selection_fixture_sources(scenario)
    for relative, content in sources.items():
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def _selection_manifest_identity() -> str:
    manifest = [
        {"name": row.name, "prompt": row.prompt, "expected_paths": row.expected_paths}
        for row in SELECTION_SCENARIOS
    ]
    return hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()


def _selection_fixture_identity() -> str:
    return hashlib.sha256(
        json.dumps(
            {
                "python": _python_selection_fixture_sources(),
                "typescript": _typescript_selection_fixture_sources(),
            },
            sort_keys=True,
        ).encode()
    ).hexdigest()


def _hashmarks_callee(node: StructuralNode, projection: SyntaxProjection) -> str | None:
    callee = node.child_by_field_name("function")
    if callee is None or callee.type != "member_expression":
        return None
    namespace = callee.child_by_field_name("object")
    if (
        namespace is None
        or namespace.type != "member_expression"
        or projection.name(namespace.child_by_field_name("object")) != "tools"
        or projection.name(namespace.child_by_field_name("property")) != "hashmarks"
    ):
        return None
    return projection.name(callee.child_by_field_name("property"))


def _execute_sites(inputs: object) -> list[str] | None:
    """A call site in submitted code does not establish runtime execution."""
    code = inputs.get("code") if isinstance(inputs, dict) else None
    grammar = source_grammar("execute.js")
    if not isinstance(code, str) or grammar is None:
        return None
    raw = code.encode("utf-8")
    projection = SyntaxProjection(raw)
    try:
        tree = TreeSitterRangeProvider.auto().syntax_tree(raw, grammar)
        if tree is None:
            return None
        return [
            name
            for visit in syntax_visits(tree)
            if visit.node.type == "call_expression"
            and (name := _hashmarks_callee(visit.node, projection)) is not None
        ]
    except (SourceSyntaxError, SyntaxObservationBound):
        return None


def _tool_usage(calls: list[dict[str, Any]]) -> dict[str, Any]:
    native = [call["tool"] for call in calls if call["tool"].startswith("hashmarks_")]
    execute = [
        _execute_sites(call["input"]) for call in calls if call["tool"] == "execute"
    ]
    sites = [name for names in execute if names is not None for name in names]
    unknown = execute.count(None)
    return {
        "hashmarks_invoked": True if native else None if sites or unknown else False,
        "hashmarks_invocations_native": len(native),
        "hashmarks_execute_call_sites": sites,
        "unclassified_execute_inputs": unknown,
        "task_evidence_invoked": True
        if "hashmarks_task_evidence" in native
        else None
        if "task_evidence" in sites or unknown
        else False,
    }


def _selection_result(
    events: list[dict[str, Any]], scenario: SelectionScenario
) -> dict[str, Any]:
    parts = _tool_events(events)
    calls = []
    for part in parts:
        tool = str(part.get("tool") or "")
        raw_state = part.get("state")
        state = raw_state if isinstance(raw_state, dict) else {}
        status = state.get("status")
        payload_schema = None
        if status != "completed":
            raise HostGateError(f"OpenCode tool did not complete: {tool}: {status}")
        if tool.startswith("hashmarks_"):
            expected_schema = SELECTION_RESPONSE_SCHEMAS.get(tool)
            if expected_schema is not None:
                payload = _tool_payload(part, expected_schema)
            else:
                payload = _decode_json_object(state.get("output"))
                if payload is None or not isinstance(payload.get("schema"), str):
                    raise HostGateError(f"Hashmarks output was not structured: {tool}")
                if "BUILDING" in json.dumps(payload, sort_keys=True):
                    raise HostGateError(
                        f"transient BUILDING state escaped through {tool}"
                    )
            payload_schema = payload["schema"]
        calls.append(
            {
                "tool": tool,
                "input": state.get("input") if isinstance(state, dict) else None,
                "status": status,
                "schema": payload_schema,
            }
        )
    final_text = "\n".join(
        str(part.get("text"))
        for event in events
        if event.get("type") == "text"
        for part in [event.get("part")]
        if isinstance(part, dict) and isinstance(part.get("text"), str)
    )
    token_rows = [
        part["tokens"]
        for event in events
        for part in [event.get("part")]
        if isinstance(part, dict) and isinstance(part.get("tokens"), dict)
    ]
    return {
        "scenario": scenario.name,
        "prompt": scenario.prompt,
        "tool_calls": calls,
        **_tool_usage(calls),
        "expected_paths_mentioned": {
            path: path in final_text for path in scenario.expected_paths
        },
        "semantic_outcome": "needs-manual-review",
        "final_text": final_text,
        "native_token_rows": token_rows,
    }


def _catalog_rows(requests: list[dict[str, Any]]) -> list[dict[str, Any]]:
    tools = next(
        (
            value["tools"]
            for value in reversed(requests)
            if isinstance(value.get("tools"), list)
        ),
        None,
    )
    if tools is None:
        raise HostGateError("OpenCode did not send a model-facing tool catalog")
    rows = []
    for entry in tools:
        if not isinstance(entry, dict):
            continue
        function = entry.get("function", entry)
        if isinstance(function, dict):
            rows.append(
                {
                    "name": function.get("name"),
                    "description": function.get("description"),
                    "parameters": function.get("parameters"),
                }
            )
    return rows


def _opencode_model_catalog(
    opencode: str, *, repo: Path, hashmarks: Path
) -> dict[str, Any]:
    # OpenCode's /experimental/tool endpoint lists built-ins but omits MCP tools.
    # Capture the actual outgoing model request using a local, non-reasoning endpoint.
    requests: list[dict[str, Any]] = []

    class CaptureHandler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("content-length", "0"))
            body = json.loads(self.rfile.read(length))
            if isinstance(body, dict):
                requests.append(body)
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(
                b'{"error":{"message":"catalog captured","type":"invalid_request_error"}}'
            )

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), CaptureHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        _init_git_repo(repo)
        config_path = _write_opencode_project_config(repo, hashmarks)
        config = json.loads(config_path.read_text(encoding="utf-8"))
        # OpenCode 2.6 provider schema; hosts that only load providers from
        # home config never route this probe, which is reported as
        # unavailable below instead of aborting the trial campaign.
        config["providers"] = {
            "catalog-probe": {
                "name": "Catalog Probe",
                "package": "@ai-sdk/openai-compatible",
                "settings": {
                    "baseURL": f"http://127.0.0.1:{server.server_port}/v1",
                    "apiKey": "local-probe",
                },
                "models": {
                    "capture": {
                        "limit": {"context": 128000, "output": 1024},
                    }
                },
            }
        }
        config_path.write_text(json.dumps(config), encoding="utf-8")
        env = os.environ.copy()
        env["PWD"] = str(repo)
        env.pop("OPENCODE_CONFIG", None)
        env.pop("OPENCODE_CONFIG_CONTENT", None)
        subprocess.run(
            [
                opencode,
                "run",
                "--auto",
                "--format",
                "json",
                "--model",
                "catalog-probe/capture",
                "Locate the checkout discount owner.",
            ],
            cwd=repo,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    if not requests:
        return {
            "status": "unavailable",
            "provider": "local-catalog-probe",
            "reason": "host did not send a model request for the probe provider",
            "tools": [],
        }
    try:
        rows = _catalog_rows(requests)
    except HostGateError:
        return {
            "status": "unavailable",
            "provider": "local-catalog-probe",
            "reason": "captured request carried no tool catalog",
            "tools": [],
        }
    names = {row["name"] for row in rows}
    if not EXPECTED_HASHMARKS_TOOLS <= names:
        return {
            "status": "unavailable",
            "provider": "local-catalog-probe",
            "reason": (
                "model request omitted Hashmarks tools: "
                f"{sorted(EXPECTED_HASHMARKS_TOOLS - names)}"
            ),
            "tools": rows,
        }
    return {"status": "captured", "provider": "local-catalog-probe", "tools": rows}


def _selection_error(events: list[dict[str, Any]]) -> tuple[str | None, str | None]:
    errors = [event.get("error") for event in events if event.get("type") == "error"]
    if not errors:
        return None, None
    error = errors[-1]
    if not isinstance(error, dict):
        return "FAIL", "OpenCode emitted an unstructured error"
    data = error.get("data")
    if not isinstance(data, dict):
        data = {}
    message = data.get("message")
    detail = str(message) if isinstance(message, str) else str(error.get("name"))
    metadata = data.get("metadata")
    provider_url = metadata.get("url") if isinstance(metadata, dict) else None
    provider_failure = error.get("name") == "APIError" and (
        isinstance(data.get("statusCode"), int) or isinstance(provider_url, str)
    )
    return ("ENVIRONMENT_BLOCKED" if provider_failure else "FAIL"), detail


def _installed_hashmarks_source(executable: Path, project_root: Path) -> dict[str, str]:
    python = _venv_executable(executable.parent.parent, "python")
    if not python.is_file():
        raise HostGateEnvironmentBlocked(
            f"Hashmarks executable has no adjacent Python environment: {executable}"
        )
    code = "import hashmarks.mcp_server as m; print(m.__file__)"
    source = Path(
        _run([str(python), "-I", "-c", code], cwd=project_root).stdout.strip()
    )
    if not source.is_file():
        raise HostGateError(f"installed Hashmarks MCP source is missing: {source}")
    return {"path": str(source), "sha256": _sha256(source)}


def _selection_trial(  # noqa: PLR0913 - arm is an independent trial dimension
    args: argparse.Namespace,
    executable: Path,
    root: Path,
    receipt_path: Path,
    scenario: SelectionScenario,
    repeat: int,
    arm: str = "hashmarks",
) -> dict[str, Any]:
    if arm not in ("hashmarks", "control"):
        raise ValueError(f"unknown selection arm: {arm!r}")
    repo = root / f"{arm}-{scenario.name}-{repeat}"
    repo.mkdir()
    _write_selection_fixture(repo, scenario)
    if arm == "control":
        env = _configure_opencode_control(args.opencode, repo=repo)
    else:
        _, env = _configure_opencode_mcp(args.opencode, repo=repo, hashmarks=executable)
    log = receipt_path.with_name(
        f"{receipt_path.stem}-{arm}-{scenario.name}-{repeat}.jsonl"
    )
    started = time.monotonic()
    try:
        completed = _opencode_run(
            args.opencode, repo=repo, prompt=scenario.prompt, env=env, model=args.model
        )
    except subprocess.TimeoutExpired as exc:
        output = exc.stdout or b""
        if isinstance(output, bytes):
            output = output.decode("utf-8", errors="replace")
        log.write_text(output, encoding="utf-8")
        return {
            "arm": arm,
            "scenario": scenario.name,
            "repeat": repeat,
            "host_exit_code": None,
            "host_error": "OpenCode model call timed out",
            "duration_seconds": round(time.monotonic() - started, 3),
            "event_log": str(log),
            "event_log_sha256": _sha256(log),
            "tool_calls": [],
            "trial_status": "INCOMPLETE",
            "semantic_outcome": "incomplete",
        }
    log.write_text(completed.stdout, encoding="utf-8")
    try:
        events = _parse_jsonl(completed.stdout)
        failure_status, failure_detail = _selection_error(events)
        if failure_status is None and completed.returncode != 0:
            failure_status = "FAIL"
            failure_detail = f"OpenCode exited with status {completed.returncode}"
        result = _selection_result(events, scenario)
        if arm == "control" and result.get("hashmarks_invoked") is not False:
            raise HostGateError(
                "control arm may have used Hashmarks: contaminated trial"
            )
    except HostGateError as exc:
        failure_status, failure_detail = "FAIL", str(exc)
        result = {
            "scenario": scenario.name,
            "prompt": scenario.prompt,
            "tool_calls": [],
        }
    result.update(
        {
            "arm": arm,
            "repeat": repeat,
            "duration_seconds": round(time.monotonic() - started, 3),
            "host_exit_code": completed.returncode,
            "host_error": failure_detail,
            "trial_status": failure_status or "OBSERVED",
            "semantic_outcome": (
                "needs-manual-review" if failure_status is None else "unavailable"
            ),
            "event_log": str(log),
            "event_log_sha256": _sha256(log),
        }
    )
    return result


def _selection_executable(args: argparse.Namespace, project_root: Path) -> Path:
    executable = Path(args.hashmarks_executable)
    if not executable.is_absolute():
        executable = project_root / executable
    if not executable.is_file():
        raise HostGateEnvironmentBlocked(
            f"Hashmarks executable is missing: {executable}"
        )
    if shutil.which(args.opencode) is None:
        raise HostGateEnvironmentBlocked(
            f"OpenCode executable is missing: {args.opencode}"
        )
    if not args.catalog_only and not args.model:
        raise HostGateEnvironmentBlocked(
            "pass --model provider/model for paired host trials"
        )
    return executable


def _selection_arms(args: argparse.Namespace) -> tuple[str, ...]:
    return (
        ("hashmarks",)
        if getattr(args, "hashmarks_only", False)
        else (
            "hashmarks",
            "control",
        )
    )


def _selection_trials(
    args: argparse.Namespace, executable: Path, root: Path, receipt_path: Path
) -> tuple[str, list[dict[str, Any]]]:
    results = []
    # Interleave arms within each scenario/repeat so a pair shares host,
    # model and workload conditions; stop on the first non-observed trial
    # (provider/host failure makes later trials unmeasured, not zero-cost).
    for scenario in SELECTION_SCENARIOS:
        for repeat in range(args.repeats):
            for arm in _selection_arms(args):
                result = _selection_trial(
                    args, executable, root, receipt_path, scenario, repeat, arm=arm
                )
                results.append(result)
                if result["trial_status"] != "OBSERVED":
                    return str(result["trial_status"]), results
    return "OBSERVED", results


def _token_totals(results: list[dict[str, Any]]) -> dict[str, int]:
    """Only total final-row fields reported by every observed trial."""
    totals: dict[str, int] = {}
    for index, result in enumerate(results):
        rows = result.get("native_token_rows")
        if not rows or not isinstance(rows[-1], dict):
            return {}
        totals = {
            key: totals.get(key, 0) + value
            for key, value in rows[-1].items()
            if type(value) is int and (not index or key in totals)
        }
    return totals


def _arm_summary(trials: list[dict[str, Any]]) -> dict[str, Any]:
    observed = [row for row in trials if row.get("trial_status") == "OBSERVED"]
    durations = [
        row["duration_seconds"]
        for row in observed
        if type(row.get("duration_seconds")) in (int, float)
    ]
    expected = [
        row["expected_paths_mentioned"]
        for row in observed
        if row.get("expected_paths_mentioned")
    ]
    invoked = sum(row.get("hashmarks_invoked") is True for row in observed)
    unknown = sum(row.get("hashmarks_invoked") is None for row in observed)
    return {
        "trials": len(trials),
        "observed": len(observed),
        "hashmarks_invoked": invoked,
        "hashmarks_invocation_unknown": unknown,
        "hashmarks_execute_call_sites": sum(
            len(row.get("hashmarks_execute_call_sites", [])) for row in observed
        ),
        "adoption_rate": round(invoked / len(observed), 4)
        if observed and not unknown
        else None,
        "median_duration_seconds": round(statistics.median(durations), 3)
        if durations
        else None,
        "expected_paths_all_mentioned": sum(all(paths.values()) for paths in expected),
        "expected_path_trials": len(expected),
        "token_rows_present": any(row.get("native_token_rows") for row in observed),
        "token_totals": _token_totals(observed),
    }


def _selection_summary(
    results: list[dict[str, Any]], *, arms: tuple[str, ...] = ("hashmarks", "control")
) -> dict[str, Any]:
    """Keep unknown invocation outcomes distinct from observed non-use."""
    by_arm_key = {
        (row.get("arm"), row.get("scenario"), row.get("repeat")): row
        for row in results
        if row.get("trial_status") == "OBSERVED"
    }
    paired: list[dict[str, Any]] = []
    for scenario in SELECTION_SCENARIOS if "control" in arms else ():
        repeats = {row["repeat"] for row in results if row["scenario"] == scenario.name}
        for repeat in sorted(repeats):
            with_arm = by_arm_key.get(("hashmarks", scenario.name, repeat))
            control = by_arm_key.get(("control", scenario.name, repeat))
            if with_arm is None or control is None:
                paired.append(
                    {"scenario": scenario.name, "repeat": repeat, "valid": False}
                )
                continue
            entry: dict[str, Any] = {
                "scenario": scenario.name,
                "repeat": repeat,
                "valid": True,
                "hashmarks_invoked": with_arm.get("hashmarks_invoked"),
                "duration_delta_seconds": round(
                    control["duration_seconds"] - with_arm["duration_seconds"], 3
                )
                if isinstance(with_arm.get("duration_seconds"), (int, float))
                and isinstance(control.get("duration_seconds"), (int, float))
                else None,
            }
            if with_arm.get("expected_paths_mentioned") and control.get(
                "expected_paths_mentioned"
            ):
                entry["hashmarks_expected_all_mentioned"] = all(
                    with_arm["expected_paths_mentioned"].values()
                )
                entry["control_expected_all_mentioned"] = all(
                    control["expected_paths_mentioned"].values()
                )
            paired.append(entry)
    return {
        "design": {
            "arms": list(arms),
            "paired_by": ["scenario", "repeat"] if "control" in arms else [],
            "native_tools_available": True,
        },
        "arms": {
            arm: _arm_summary([row for row in results if row.get("arm") == arm])
            for arm in arms
        },
        "valid_pairs": sum(1 for row in paired if row["valid"]),
        "pairs": paired,
    }


def _selection_diagnostic(
    args: argparse.Namespace, project_root: Path
) -> dict[str, Any]:
    executable = _selection_executable(args, project_root)
    receipt_path = Path(args.receipt).resolve()
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix="hashmarks-opencode-selection-"
    ) as tmp_text:
        root = Path(tmp_text)
        catalog_repo = root / "catalog"
        catalog_repo.mkdir()
        _write_selection_fixture(catalog_repo)
        catalog = _opencode_model_catalog(
            args.opencode, repo=catalog_repo, hashmarks=executable
        )
        if args.catalog_only:
            status = (
                "CATALOG_ONLY"
                if catalog["status"] == "captured"
                else "CATALOG_UNAVAILABLE"
            )
            results = []
        else:
            status, results = _selection_trials(args, executable, root, receipt_path)
    return {
        "schema": "hashmarks.opencode-selection-diagnostic.v1",
        "status": status,
        "host_version": _run(
            [args.opencode, "--version"], cwd=project_root
        ).stdout.strip(),
        "model": args.model,
        "manifest_sha256": _selection_manifest_identity(),
        "fixture_sha256": _selection_fixture_identity(),
        "runner_sha256": _sha256(Path(__file__)),
        "hashmarks_executable": str(executable),
        "hashmarks_executable_sha256": _sha256(executable),
        "hashmarks_mcp_source": _installed_hashmarks_source(executable, project_root),
        "catalog_sha256": hashlib.sha256(
            json.dumps(catalog["tools"], sort_keys=True).encode()
        ).hexdigest(),
        "catalog": catalog,
        "results": results,
        "summary": _selection_summary(results, arms=_selection_arms(args)),
    }


def _installed_mcp_contract(
    python: Path,
    workspace: Path,
    *,
    expected_version: str,
) -> dict[str, Any]:
    output = _run(
        [
            str(python),
            "-I",
            "-m",
            "hashmarks.mcp_contract",
            "--workspace",
            str(workspace),
        ],
        cwd=workspace,
    ).stdout
    try:
        value = json.loads(output)
    except json.JSONDecodeError as exc:
        raise HostGateError(
            f"installed Hashmarks MCP contract was not JSON: {output!r}"
        ) from exc
    if not isinstance(value, dict):
        raise HostGateError("installed Hashmarks MCP contract is not an object")
    if value.get("server_version") != expected_version:
        raise HostGateError(
            "installed Hashmarks package/MCP contract version differs: "
            f"package={expected_version!r} mcp={value.get('server_version')!r}"
        )
    return value


def _package_versions(python: Path) -> dict[str, str]:
    code = (
        "import importlib.metadata as m,json;"
        "print(json.dumps({n:m.version(n) for n in ('hashmarks','mcp')},sort_keys=True))"
    )
    output = _run([str(python), "-I", "-c", code], cwd=python.parent).stdout
    value = json.loads(output)
    return {str(key): str(version) for key, version in value.items()}


def _opencode_version(version_text: str) -> tuple[int, int]:
    match = re.search(r"(?:^|\D)(\d+)\.(\d+)", version_text)
    if match is None:
        raise HostGateError(
            f"unable to parse OpenCode version from {version_text.strip()!r}"
        )
    version = (int(match.group(1)), int(match.group(2)))
    if version < (1, 18):
        raise HostGateError(
            f"OpenCode 1.18 or newer is required for this host gate; found {version_text.strip()!r}"
        )
    return version


@dataclass(frozen=True)
class SourceBinding:
    registration: Path
    repository_identity: str
    opencode_version: str


@dataclass(frozen=True)
class HostRuntime:
    wheel: Path
    versions: dict[str, str]
    mcp_contract: dict[str, Any]
    repo: Path
    mcp_config_path: str
    opencode_env: dict[str, str]


@dataclass(frozen=True)
class PhaseOneResult:
    session_id: str
    generation: int
    evidence: dict[str, Any]
    evidence_receipt: dict[str, Any]
    impact: dict[str, Any]
    found_paths: set[str]


@dataclass(frozen=True)
class PhaseTwoResult:
    generation: int
    post_change: dict[str, Any]
    path_changes: list[Any]


@dataclass(frozen=True)
class GateEvidence:
    phase_one: PhaseOneResult
    phase_two: PhaseTwoResult
    logs: tuple[Path, Path]


def _source_binding(args: argparse.Namespace, project_root: Path) -> SourceBinding:
    from hashmarks.test_shards import repository_content_identity

    if shutil.which(args.opencode) is None:
        raise HostGateEnvironmentBlocked(
            f"{args.opencode!r} is not installed; install OpenCode before running this gate"
        )
    opencode_version = _run(
        [args.opencode, "--version"], cwd=project_root
    ).stdout.strip()
    _opencode_version(opencode_version)
    source_registration = project_root / "opencode.json"
    if not source_registration.is_file():
        raise HostGateError("project opencode.json registration is missing")
    return SourceBinding(
        registration=source_registration,
        repository_identity=repository_content_identity(
            project_root,
            excluded_paths=(project_root / "dist",),
        ),
        opencode_version=opencode_version,
    )


def _build_host_runtime(
    args: argparse.Namespace, project_root: Path, tmp: Path
) -> HostRuntime:
    build_dir = tmp / "dist"
    build_dir.mkdir()
    _run([args.uv, "build", "--out-dir", str(build_dir)], cwd=project_root)
    wheels = sorted(build_dir.glob("*.whl"))
    if len(wheels) != 1:
        raise HostGateError(f"expected exactly one wheel, found {len(wheels)}")
    wheel = wheels[0]
    venv = tmp / "venv"
    _run([args.uv, "venv", "--python", args.python, str(venv)], cwd=project_root)
    python = _venv_executable(venv, "python")
    hashmarks = _venv_executable(venv, "hashmarks")
    _run(
        [args.uv, "pip", "install", "--python", str(python), f"{wheel}[mcp]"],
        cwd=project_root,
    )
    repo = tmp / "repo"
    repo.mkdir()
    _write_fixture(repo)
    versions = _package_versions(python)
    mcp_contract = _installed_mcp_contract(
        python,
        repo,
        expected_version=versions["hashmarks"],
    )
    config_path, opencode_env = _configure_opencode_mcp(
        args.opencode, repo=repo, hashmarks=hashmarks
    )
    return HostRuntime(
        wheel=wheel,
        versions=versions,
        mcp_contract=mcp_contract,
        repo=repo,
        mcp_config_path=config_path,
        opencode_env=opencode_env,
    )


def _run_phase_one(
    args: argparse.Namespace, runtime: HostRuntime, log_path: Path
) -> PhaseOneResult:
    completed = _opencode_run(
        args.opencode,
        repo=runtime.repo,
        prompt=_phase1_prompt(),
        env=runtime.opencode_env,
    )
    log_path.write_text(completed.stdout, encoding="utf-8")
    events = _parse_jsonl(completed.stdout)
    tools = _assert_completed_tool_set(
        events,
        {
            "hashmarks_repository_context",
            "hashmarks_find",
            "hashmarks_task_evidence",
            "hashmarks_change_impact",
        },
    )
    context = _tool_payload(
        tools["hashmarks_repository_context"],
        SELECTION_RESPONSE_SCHEMAS["hashmarks_repository_context"],
    )
    find = _tool_payload(
        tools["hashmarks_find"],
        SELECTION_RESPONSE_SCHEMAS["hashmarks_find"],
    )
    evidence = _tool_payload(
        tools["hashmarks_task_evidence"],
        SELECTION_RESPONSE_SCHEMAS["hashmarks_task_evidence"],
    )
    impact = _tool_payload(
        tools["hashmarks_change_impact"],
        SELECTION_RESPONSE_SCHEMAS["hashmarks_change_impact"],
    )
    found_paths = {
        str(row.get("path")) for row in find.get("results", []) if isinstance(row, dict)
    }
    if CHANGED_PATH not in found_paths:
        raise HostGateError(
            f"OpenCode-hosted Hashmarks find did not return {CHANGED_PATH}"
        )
    ownership = evidence.get("ownership")
    owner = ownership.get("owner") if isinstance(ownership, dict) else None
    if not isinstance(owner, dict) or owner.get("path") != CHANGED_PATH:
        raise HostGateError(
            f"task_evidence did not resolve the expected owner: {ownership!r}"
        )
    generation = context.get("generation")
    evidence_receipt = evidence.get("evidence_receipt")
    if not isinstance(generation, int) or not isinstance(evidence_receipt, dict):
        raise HostGateError("phase 1 did not expose generation-bound evidence")
    if evidence_receipt.get("codemap_generation") != generation:
        raise HostGateError(
            "task_evidence generation does not match repository_context"
        )
    return PhaseOneResult(
        session_id=_session_id(events),
        generation=generation,
        evidence=evidence,
        evidence_receipt=evidence_receipt,
        impact=impact,
        found_paths=found_paths,
    )


def _run_phase_two(
    args: argparse.Namespace,
    runtime: HostRuntime,
    phase_one: PhaseOneResult,
    log_path: Path,
) -> PhaseTwoResult:
    (runtime.repo / CHANGED_PATH).write_text(
        "def flare041(value: int) -> int:\n    return value + 2\n",
        encoding="utf-8",
    )
    completed = _opencode_run(
        args.opencode,
        repo=runtime.repo,
        prompt=_phase2_prompt(phase_one.evidence),
        env=runtime.opencode_env,
        session_id=phase_one.session_id,
    )
    log_path.write_text(completed.stdout, encoding="utf-8")
    events = _parse_jsonl(completed.stdout)
    if _session_id(events) != phase_one.session_id:
        raise HostGateError("OpenCode did not resume the phase 1 session")
    tools = _assert_completed_tool_set(
        events, {"hashmarks_post_change", "hashmarks_repository_context"}
    )
    post = _tool_payload(
        tools["hashmarks_post_change"],
        SELECTION_RESPONSE_SCHEMAS["hashmarks_post_change"],
    )
    context = _tool_payload(
        tools["hashmarks_repository_context"],
        SELECTION_RESPONSE_SCHEMAS["hashmarks_repository_context"],
    )
    generation = context.get("generation")
    if post.get("change") != "changed":
        raise HostGateError(
            f"post_change did not report change=changed: {post.get('change')!r}"
        )
    if post.get("generation_before") != phase_one.generation:
        raise HostGateError(
            "post_change generation_before does not match pre-edit generation"
        )
    if not isinstance(generation, int) or generation <= phase_one.generation:
        raise HostGateError(
            "repository generation did not advance after external mutation"
        )
    if post.get("generation_after") != generation:
        raise HostGateError(
            "post_change generation_after does not match final repository_context"
        )
    changes = post.get("path_changes")
    if not isinstance(changes, list) or not any(
        isinstance(row, dict)
        and row.get("path") == CHANGED_PATH
        and row.get("state") == "changed"
        for row in changes
    ):
        raise HostGateError("post_change did not report the externally changed path")
    return PhaseTwoResult(generation=generation, post_change=post, path_changes=changes)


def _gate_receipt(
    args: argparse.Namespace,
    project_root: Path,
    source: SourceBinding,
    runtime: HostRuntime,
    evidence: GateEvidence,
) -> dict[str, Any]:
    phase_one = evidence.phase_one
    phase_two = evidence.phase_two
    return {
        "schema": "hashmarks.opencode-mcp-host-gate.v1",
        "status": "PASS",
        "completed_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "source_repository_identity": source.repository_identity,
        "source_project_registration": {
            "path": source.registration.relative_to(project_root).as_posix(),
            "sha256": _sha256(source.registration),
        },
        "host": {"name": "opencode", "version": source.opencode_version},
        "opencode_version": source.opencode_version,
        "model_authority": "opencode-native-config",
        "python_selector": args.python,
        "installed_versions": runtime.versions,
        "mcp_contract": runtime.mcp_contract,
        "wheel": {"name": runtime.wheel.name, "sha256": _sha256(runtime.wheel)},
        "mcp_registration": "exact-project-command",
        "opencode_mcp_config_path": runtime.mcp_config_path,
        "session_id": phase_one.session_id,
        "observed_tools": sorted(EXPECTED_HASHMARKS_TOOLS),
        "qualification": basic_qualification_proof(
            generation=phase_one.generation,
            find_paths=phase_one.found_paths,
        ),
        "phase1": {
            "generation": phase_one.generation,
            "find_paths": sorted(phase_one.found_paths),
            "task_evidence_identity": phase_one.evidence_receipt.get(
                "evidence_identity"
            ),
            "impact_schema": phase_one.impact.get("schema"),
        },
        "phase2": {
            "generation_before": phase_two.post_change.get("generation_before"),
            "generation_after": phase_two.post_change.get("generation_after"),
            "change": phase_two.post_change.get("change"),
            "invalidated": phase_two.post_change.get("invalidated"),
            "path_changes": phase_two.path_changes,
        },
        "logs": {
            "phase1": {
                "path": str(evidence.logs[0]),
                "sha256": _sha256(evidence.logs[0]),
            },
            "phase2": {
                "path": str(evidence.logs[1]),
                "sha256": _sha256(evidence.logs[1]),
            },
        },
    }


def _host_gate(args: argparse.Namespace, project_root: Path) -> dict[str, Any]:
    source = _source_binding(args, project_root)
    receipt_path = Path(args.receipt).resolve()
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    logs = (
        receipt_path.with_name(receipt_path.stem + "-phase1.jsonl"),
        receipt_path.with_name(receipt_path.stem + "-phase2.jsonl"),
    )
    with tempfile.TemporaryDirectory(
        prefix="hashmarks-opencode-host-gate-"
    ) as tmp_text:
        runtime = _build_host_runtime(args, project_root, Path(tmp_text))
        phase_one = _run_phase_one(args, runtime, logs[0])
        phase_two = _run_phase_two(args, runtime, phase_one, logs[1])
        return _gate_receipt(
            args,
            project_root,
            source,
            runtime,
            GateEvidence(phase_one=phase_one, phase_two=phase_two, logs=logs),
        )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Qualify the installed Hashmarks MCP wheel through a real OpenCode host."
    )
    parser.add_argument(
        "--python",
        default="3.14",
        help="Python selector for the isolated wheel environment",
    )
    parser.add_argument("--uv", default="uv")
    parser.add_argument("--opencode", default="opencode")
    parser.add_argument("--receipt")
    parser.add_argument("--selection-diagnostic", action="store_true")
    parser.add_argument("--catalog-only", action="store_true")
    parser.add_argument("--model", help="fixed provider/model for selection trials")
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument(
        "--hashmarks-only",
        action="store_true",
        help="run only the Hashmarks-configured arm (default: paired with a native-tools-only control arm)",
    )
    parser.add_argument("--hashmarks-executable", default=".venv/bin/hashmarks")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.repeats < 1 or args.repeats > 5:
        raise SystemExit("--repeats must be between 1 and 5")
    if args.receipt is None:
        args.receipt = (
            "dist/opencode-selection-diagnostic.json"
            if args.selection_diagnostic
            else "dist/opencode-mcp-host-gate.json"
        )
    project_root = Path(__file__).resolve().parents[2]
    receipt_path = Path(args.receipt).resolve()
    receipt_schema = (
        "hashmarks.opencode-selection-diagnostic.v1"
        if args.selection_diagnostic
        else "hashmarks.opencode-mcp-host-gate.v1"
    )
    label = (
        "HASHMARKS OPENCODE SELECTION DIAGNOSTIC"
        if args.selection_diagnostic
        else "HASHMARKS OPENCODE MCP HOST GATE"
    )
    try:
        receipt = (
            _selection_diagnostic(args, project_root)
            if args.selection_diagnostic
            else _host_gate(args, project_root)
        )
    except HostGateEnvironmentBlocked as exc:
        receipt_path.parent.mkdir(parents=True, exist_ok=True)
        receipt_path.write_text(
            json.dumps(
                {
                    "schema": receipt_schema,
                    "status": "ENVIRONMENT_BLOCKED",
                    "error": str(exc),
                },
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        log_command_output(
            logger,
            f"{label}: ENVIRONMENT_BLOCKED\n{exc}",
            file=sys.stderr,
        )
        return 2
    except (HostGateError, OSError, subprocess.TimeoutExpired) as exc:
        receipt_path.parent.mkdir(parents=True, exist_ok=True)
        receipt_path.write_text(
            json.dumps(
                {
                    "schema": receipt_schema,
                    "status": "FAIL",
                    "error": str(exc),
                },
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        log_command_output(logger, f"{label}: FAIL\n{exc}", file=sys.stderr)
        return 1

    receipt_path.write_text(
        json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    if receipt.get("status") == "ENVIRONMENT_BLOCKED":
        log_command_output(
            logger,
            f"{label}: ENVIRONMENT_BLOCKED\nreceipt: {receipt_path}",
            file=sys.stderr,
        )
        return 2
    if receipt.get("status") in {"FAIL", "INCOMPLETE"}:
        log_command_output(
            logger,
            f"{label}: {receipt['status']}\nreceipt: {receipt_path}",
            file=sys.stderr,
        )
        return 1
    log_command_output(
        logger,
        f"{label}: {receipt.get('status')}\nreceipt: {receipt_path}",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
