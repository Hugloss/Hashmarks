from __future__ import annotations

import argparse
import asyncio
import logging
import runpy
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, cast

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from hashmarks._command_output import log_command_output

if TYPE_CHECKING:
    from collections.abc import Callable

logger = logging.getLogger(__name__)

_EXPECTED_TOOLS = [
    "repository_context",
    "find",
    "task_evidence",
    "change_impact",
    "correlate_evidence",
    "dependency_codemap",
    "repository_declarations",
    "post_change",
    "repository_intelligence_query",
    "source_observation",
    "repository_evidence",
    "repository_findings",
    "structural_locality",
    "navigation_profile",
    "evidence_comparison",
]


def _fixture(root: Path) -> Path:
    repo = root / "repo"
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
    (repo / "runtime-a.txt").write_text("3.12\n", encoding="utf-8")
    (repo / "runtime-b.txt").write_text("3.12\n", encoding="utf-8")
    return repo


@dataclass(frozen=True)
class _NativeSyntaxContract:
    targets: list[str]
    range_targets: list[str]
    check_navigation: Callable[[dict[str, object]], str]
    check_native_ranges: Callable[[dict[str, object]], str]
    check_source: Callable[[dict[str, object]], None]


def _native_syntax_fixture(repo: Path) -> _NativeSyntaxContract:
    # Keep the release owner authoritative without adding source imports to the
    # isolated host's module path. This loads only trusted qualification machinery.
    owner = runpy.run_path(str(Path(__file__).with_name("release_contract.py")))
    for fixture in ("_STANDALONE_SYNTAX_FILES", "_STANDALONE_NATIVE_RANGE_FILES"):
        for filename, source in cast("dict[str, str]", owner[fixture]).items():
            (repo / filename).write_text(source, encoding="utf-8", newline="\n")
    return _NativeSyntaxContract(
        list(cast("dict[str, object]", owner["_STANDALONE_SYNTAX_TARGETS"])),
        list(cast("dict[str, object]", owner["_STANDALONE_NATIVE_RANGE_DECLARATIONS"])),
        cast(
            "Callable[[dict[str, object]], str]", owner["_check_standalone_navigation"]
        ),
        cast(
            "Callable[[dict[str, object]], str]",
            owner["_check_standalone_native_ranges"],
        ),
        cast(
            "Callable[[dict[str, object]], None]", owner["_check_standalone_ecmascript"]
        ),
    )


async def _native_call(
    session: ClientSession, name: str, arguments: dict[str, object]
) -> dict[str, object]:
    result = await session.call_tool(name, arguments=arguments)
    if result.is_error is True or not isinstance(result.structured_content, dict):
        raise ValueError(f"installed MCP native syntax {name} did not return evidence")
    return result.structured_content


async def _exercise_native_syntax(
    session: ClientSession, contract: _NativeSyntaxContract
) -> None:
    implementation_identity = contract.check_navigation(
        await _native_call(session, "navigation_profile", {"targets": contract.targets})
    )
    contract.check_source(
        await _native_call(
            session,
            "source_observation",
            {"paths": ["feature.mjs"], "result_mode": "ecmascript", "limit": 32},
        )
    )
    range_identity = contract.check_native_ranges(
        await _native_call(
            session, "navigation_profile", {"targets": contract.range_targets}
        )
    )
    if range_identity != implementation_identity:
        raise ValueError("installed MCP native range implementation identity changed")


async def _check_protocol_catalog(session: ClientSession) -> None:
    initialized = await session.initialize()
    assert initialized.server_info.name == "Hashmarks"
    assert (await session.list_prompts()).prompts == []
    assert (await session.list_resources()).resources == []
    tools = await session.list_tools()
    assert [tool.name for tool in tools.tools] == _EXPECTED_TOOLS


async def _exercise(
    executable: Path,
    repo: Path,
    state_dir: Path,
    *,
    boundary_only: bool = False,
    native_syntax: bool = False,
) -> None:
    syntax = _native_syntax_fixture(repo) if native_syntax else None
    params = StdioServerParameters(
        command=str(executable),
        cwd=str(repo),
        env={
            "XDG_CACHE_HOME": str(state_dir.parent / "cache"),
            "LOCALAPPDATA": str(state_dir.parent / "cache"),
            "HASHMARKS_NO_UPDATE_CHECK": "1",
        },
        args=[
            "--workspace",
            str(repo),
            "--state-dir",
            str(state_dir),
            "mcp",
        ],
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await _check_protocol_catalog(session)

            if syntax is not None:
                await _exercise_native_syntax(session, syntax)

            if not boundary_only:
                found = await session.call_tool(
                    "find", arguments={"query": "flare041", "limit": 5}
                )
                assert found.is_error is not True
                assert found.structured_content is not None
                assert found.structured_content["schema"] == "hashmarks.find.v2"
                assert any(
                    row["path"] == "src/feature.py"
                    for row in found.structured_content["results"]
                )

                formatted = await session.call_tool(
                    "find",
                    arguments={"query": "flare041", "limit": 5, "presentation": "text"},
                )
                assert formatted.is_error is not True
                assert formatted.structured_content is not None
                envelope = formatted.structured_content
                assert (
                    envelope["schema"] == "hashmarks.evidence-presentation-envelope.v1"
                )
                assert envelope["operation"] == "find"
                assert envelope["result"] == found.structured_content
                assert envelope["presentation"]["format"] == "text"
                assert "flare041" in envelope["presentation"]["text"]

                query = await session.call_tool(
                    "repository_intelligence_query",
                    arguments={
                        "surface_name": "profile",
                        "task": "inspect flare041",
                        "changed_paths": ["src/feature.py"],
                    },
                )
                assert query.is_error is not True
                assert query.structured_content is not None
                assert (
                    query.structured_content["schema"]
                    == "hashmarks.repository-intelligence-query.v1"
                )
                assert query.structured_content["presentation"]["format"] == "compact"

                declarations = await session.call_tool(
                    "repository_declarations",
                    arguments={
                        "groups": [
                            {
                                "group_id": "runtime",
                                "semantic_namespace": "installed-smoke",
                                "concept": {"kind": "runtime", "identity": "python"},
                                "scope": {},
                                "correspondence": {
                                    "state": "declared",
                                    "basis": {"provider": "installed-smoke"},
                                },
                                "declarations": [
                                    {
                                        "declaration_id": "a",
                                        "semantic_role": {"kind": "project-intent"},
                                        "value_state": "resolved",
                                        "value": "3.12",
                                        "producer": {"kind": "fixture"},
                                        "evidence": [
                                            {
                                                "path": "runtime-a.txt",
                                                "start_line": 1,
                                                "end_line": 1,
                                            }
                                        ],
                                    },
                                    {
                                        "declaration_id": "b",
                                        "semantic_role": {"kind": "container-runtime"},
                                        "value_state": "resolved",
                                        "value": "3.12",
                                        "producer": {"kind": "fixture"},
                                        "evidence": [
                                            {
                                                "path": "runtime-b.txt",
                                                "start_line": 1,
                                                "end_line": 1,
                                            }
                                        ],
                                    },
                                ],
                                "coverage": {
                                    "state": "complete",
                                    "truncation": "complete",
                                    "expected_declaration_ids": ["a", "b"],
                                    "scope": {},
                                    "provenance": {"provider": "installed-smoke"},
                                },
                            }
                        ]
                    },
                )
                assert declarations.is_error is not True
                assert declarations.structured_content is not None
                assert (
                    declarations.structured_content["schema"]
                    == "hashmarks.repository-declarations.v1"
                )
                assert (
                    declarations.structured_content["groups"][0]["comparison"]["state"]
                    == "equivalent"
                )
                assert all(
                    row["semantic_declaration_identity"].startswith("sha256:")
                    for row in declarations.structured_content["groups"][0][
                        "declarations"
                    ]
                )

            invalid = await session.call_tool(
                "find", arguments={"query": "", "limit": 5}
            )
            assert invalid.is_error is True
            text = "\n".join(getattr(block, "text", "") for block in invalid.content)
            assert "query must not be empty" in text
            assert "Traceback" not in text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Smoke the installed Hashmarks MCP console script through the official SDK."
    )
    parser.add_argument("--hashmarks", required=True)
    parser.add_argument(
        "--boundary-only",
        action="store_true",
        help=(
            "Exercise the portable MCP protocol/tool boundary without "
            "daemon-backed repository reads."
        ),
    )
    parser.add_argument(
        "--native-syntax",
        action="store_true",
        help=(
            "Also require native syntax through navigation_profile and source_observation. "
            "May be combined with --boundary-only for standalone qualification."
        ),
    )
    args = parser.parse_args(argv)
    executable = Path(args.hashmarks).absolute()
    if not executable.is_file():
        raise SystemExit(f"installed hashmarks console script not found: {executable}")
    with tempfile.TemporaryDirectory(prefix="hashmarks-mcp-installed-") as raw:
        root = Path(raw)
        asyncio.run(
            _exercise(
                executable,
                _fixture(root),
                root / "state",
                boundary_only=args.boundary_only,
                native_syntax=args.native_syntax,
            )
        )
    log_command_output(logger, "Hashmarks installed MCP artifact smoke: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
