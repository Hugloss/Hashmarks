from __future__ import annotations

import argparse
import json
import logging
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from hashmarks._command_output import log_command_output
from hashmarks.mcp_contract import (
    MCP_BASIC_HOST_QUALIFICATION_TOOLS,
    qualification_response_schemas,
)
from hashmarks.mcp_launch import installed_mcp_command

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
REPOSITORY_ROOT = SCRIPTS_DIR.parent
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from scripts.mcp_host_gate_common import (  # noqa: E402 - import follows standalone script path setup
    HostGateEnvironmentBlocked,
    HostGateError,
    basic_qualification_proof_from_payloads,
    build_installed_wheel,
    completed_at,
    installed_mcp_contract,
    parse_jsonl,
    run,
    sha256,
    source_binding,
    validate_basic_qualification_response,
    write_fixture,
)

logger = logging.getLogger(__name__)

EXPECTED = qualification_response_schemas(MCP_BASIC_HOST_QUALIFICATION_TOOLS)


def _trust_override(repo: Path) -> str:
    path = json.dumps(str(repo.resolve()))
    return f'projects={{{path}={{trust_level="trusted"}}}}'


def _write_codex_config(repo: Path, hashmarks: Path) -> Path:
    path = repo / ".codex" / "config.toml"
    path.parent.mkdir(parents=True)
    launch = installed_mcp_command(hashmarks, repo)
    rendered_args = ", ".join(json.dumps(value) for value in launch[1:])
    path.write_text(
        "[mcp_servers.hashmarks]\n"
        f"command = {json.dumps(launch[0])}\n"
        f"args = [{rendered_args}]\n"
        "enabled = true\n",
        encoding="utf-8",
    )
    return path


def _prompt() -> str:
    return (
        "Hashmarks 1.0 Codex host qualification. Use only the Hashmarks MCP server. "
        "Do not use shell, file, web, patch, or other built-in tools. "
        "Call hashmarks/repository_context exactly once with max_areas=8, then "
        "hashmarks/find exactly once with query='flare041' and limit=5. "
        "After the two calls reply exactly CODEX_HASHMARKS_HOST_GATE_COMPLETE."
    )


def _mcp_completed(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    completed: list[dict[str, Any]] = []
    forbidden = {"command_execution", "file_change", "web_search"}
    for event in events:
        if event.get("type") != "item.completed":
            continue
        item = event.get("item")
        if not isinstance(item, dict):
            continue
        item_type = item.get("type")
        if item_type in forbidden:
            raise HostGateError(
                f"Codex used forbidden built-in tool surface: {item_type}"
            )
        if item_type == "mcp_tool_call":
            completed.append(item)
    return completed


def _structured_payload(item: dict[str, Any], tool: str) -> dict[str, object]:
    if item.get("status") != "completed":
        raise HostGateError(
            f"Codex MCP call did not complete: {item.get('server')}/{item.get('tool')} status={item.get('status')!r}"
        )
    return validate_basic_qualification_response(
        tool,
        item.get("result"),
        host="Codex",
    )


def _validate_events(events: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    calls = _mcp_completed(events)
    if len(calls) != len(EXPECTED):
        observed = [
            (row.get("server"), row.get("tool"), row.get("status")) for row in calls
        ]
        raise HostGateError(
            f"Codex did not make exactly two required MCP calls: {observed}"
        )
    by_tool: dict[str, dict[str, Any]] = {}
    for item in calls:
        if item.get("server") != "hashmarks":
            raise HostGateError(
                f"Codex used unexpected MCP server: {item.get('server')!r}"
            )
        tool = str(item.get("tool"))
        if tool not in EXPECTED:
            raise HostGateError(f"Codex used unexpected Hashmarks MCP tool: {tool!r}")
        if tool in by_tool:
            raise HostGateError(
                f"Codex called Hashmarks MCP tool more than once: {tool}"
            )
        by_tool[tool] = _structured_payload(item, tool)
    if set(by_tool) != set(EXPECTED):
        raise HostGateError(
            f"Codex missing required Hashmarks MCP tools: {sorted(set(EXPECTED) - set(by_tool))}"
        )
    return by_tool


def _looks_like_headless_mcp_approval_block(text: str) -> bool:
    lowered = text.lower()
    markers = (
        "user cancelled mcp tool call",
        "mcp tool call",
        "approval",
        "cancelled",
    )
    return "mcp" in lowered and any(marker in lowered for marker in markers)


def _gate(args: argparse.Namespace, project_root: Path) -> dict[str, Any]:
    if shutil.which(args.codex) is None:
        raise HostGateEnvironmentBlocked(f"{args.codex!r} is not installed")
    version = run([args.codex, "--version"], cwd=project_root).stdout.strip()
    receipt_path = Path(args.receipt).resolve()
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    event_log = receipt_path.with_name(receipt_path.stem + "-events.jsonl")

    with tempfile.TemporaryDirectory(prefix="hashmarks-codex-host-gate-") as tmp_text:
        tmp = Path(tmp_text)
        wheel, python, hashmarks, versions = build_installed_wheel(
            project_root=project_root,
            tmp=tmp,
            uv=args.uv,
            python_selector=args.python,
        )
        repo = tmp / "repo"
        repo.mkdir()
        write_fixture(repo)
        config_path = _write_codex_config(repo, hashmarks)

        argv = [
            args.codex,
            "-c",
            _trust_override(repo),
            "exec",
            "--json",
            "--skip-git-repo-check",
            "-C",
            str(repo),
        ]
        if args.dangerous_bypass:
            argv.append("--dangerously-bypass-approvals-and-sandbox")
        else:
            argv.extend(["--sandbox", "read-only"])
        if args.model:
            argv.extend(["-m", args.model])
        argv.append(_prompt())

        result = subprocess.run(
            argv,
            cwd=repo,
            text=True,
            capture_output=True,
            timeout=900,
            check=False,
        )
        event_log.write_text(result.stdout, encoding="utf-8")
        if result.returncode != 0:
            detail = f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
            if not result.stdout.strip() and (
                "Error: failed to initialize in-process app-server client: "
                "Read-only file system (os error 30)" in result.stderr.splitlines()
            ):
                raise HostGateEnvironmentBlocked(
                    "Codex could not initialize its host before emitting any events. "
                    "Run the unchanged gate in a writable native Codex environment.\n"
                    f"{detail}"
                )
            if not args.dangerous_bypass and _looks_like_headless_mcp_approval_block(
                detail
            ):
                raise HostGateEnvironmentBlocked(
                    "Codex exec blocked the MCP call in non-interactive read-only mode. "
                    "The gate does not bypass the sandbox by default. Rerun only if you accept the disposable-repo risk with CODEX_HOST_DANGEROUS=1."
                )
            raise HostGateError(
                f"Codex host process failed ({result.returncode})\n{detail}"
            )

        events = parse_jsonl(result.stdout, host="Codex")
        payloads = _validate_events(events)
        return {
            "schema": "hashmarks.codex-mcp-host-gate.v1",
            "status": "PASS",
            "completed_at": completed_at(),
            **source_binding(project_root, project_root / ".codex" / "config.toml"),
            "host": {"name": "codex", "version": version},
            "model": args.model or "configured-default",
            "dangerous_bypass": bool(args.dangerous_bypass),
            "python_selector": args.python,
            "installed_versions": versions,
            "mcp_contract": installed_mcp_contract(
                python,
                repo,
                expected_version=versions["hashmarks"],
            ),
            "wheel": {"name": wheel.name, "sha256": sha256(wheel)},
            "qualified_registration": {
                "path": str(config_path.relative_to(repo)),
                "sha256": sha256(config_path),
            },
            "observed_tools": sorted(payloads),
            "qualification": basic_qualification_proof_from_payloads(
                payloads["repository_context"],
                payloads["find"],
                host="Codex",
            ),
            "event_log": {"path": str(event_log), "sha256": sha256(event_log)},
        }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Qualify the installed Hashmarks MCP wheel through Codex CLI."
    )
    parser.add_argument("--model", default="")
    parser.add_argument("--python", default="3.14")
    parser.add_argument("--uv", default="uv")
    parser.add_argument("--codex", default="codex")
    parser.add_argument("--dangerous-bypass", action="store_true")
    parser.add_argument("--receipt", default="dist/codex-mcp-host-gate.json")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    project_root = REPOSITORY_ROOT
    receipt_path = Path(args.receipt).resolve()
    try:
        receipt = _gate(args, project_root)
    except HostGateEnvironmentBlocked as exc:
        receipt = {
            "schema": "hashmarks.codex-mcp-host-gate.v1",
            "status": "ENVIRONMENT_BLOCKED",
            "error": str(exc),
        }
        code = 2
    except (HostGateError, OSError, subprocess.TimeoutExpired) as exc:
        receipt = {
            "schema": "hashmarks.codex-mcp-host-gate.v1",
            "status": "FAIL",
            "error": str(exc),
        }
        code = 1
    else:
        code = 0
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.write_text(
        json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    log_command_output(
        logger,
        f"HASHMARKS CODEX MCP HOST GATE: {receipt['status']}\nreceipt: {receipt_path}",
    )
    if receipt["status"] != "PASS" and receipt.get("error"):
        log_command_output(logger, receipt["error"])
    return code


if __name__ == "__main__":
    raise SystemExit(main())
