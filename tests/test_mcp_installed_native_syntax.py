"""Installed MCP qualification exercises native syntax only when requested."""

from __future__ import annotations

import asyncio
import importlib
import os
import subprocess
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

import pytest
from test_standalone_syntax_smoke import _ecmascript_packet, _navigation_packet

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from mcp import ClientSession, StdioServerParameters

pytest.importorskip("mcp")
smoke = importlib.import_module("scripts.mcp_installed_artifact_smoke")
pytestmark = pytest.mark.host_mcp_sdk


class _Session:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, object]]] = []
        self.errors: set[str] = set()
        self.packets: dict[str, dict[str, object] | None] = {
            "navigation_profile": _navigation_packet(),
            "source_observation": _ecmascript_packet(),
        }

    async def __aenter__(self) -> _Session:
        return self

    async def __aexit__(self, *_error: object) -> None:
        pass

    async def initialize(self) -> SimpleNamespace:
        return SimpleNamespace(server_info=SimpleNamespace(name="Hashmarks"))

    async def list_prompts(self) -> SimpleNamespace:
        return SimpleNamespace(prompts=[])

    async def list_resources(self) -> SimpleNamespace:
        return SimpleNamespace(resources=[])

    async def list_tools(self) -> SimpleNamespace:
        return SimpleNamespace(
            tools=[SimpleNamespace(name=name) for name in smoke._EXPECTED_TOOLS]
        )

    async def call_tool(
        self, name: str, arguments: dict[str, object]
    ) -> SimpleNamespace:
        self.calls.append((name, arguments))
        if name == "find":
            assert arguments["query"] == ""
            return SimpleNamespace(
                is_error=True,
                content=[SimpleNamespace(text="query must not be empty")],
            )
        return SimpleNamespace(
            is_error=name in self.errors,
            structured_content=self.packets[name],
            content=[],
        )


@pytest.mark.parametrize("native_syntax", [False, True])
def test_boundary_smoke_preserves_optional_syntax_and_runs_requested_native_tools(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, native_syntax: bool
) -> None:
    repo = smoke._fixture(tmp_path)
    executable = tmp_path / "installed-hashmarks"
    session = _Session()

    @asynccontextmanager
    async def transport(
        parameters: StdioServerParameters,
    ) -> AsyncIterator[tuple[object, object]]:
        assert parameters.command == str(executable)
        assert parameters.cwd == str(repo)
        assert parameters.env == {
            "XDG_CACHE_HOME": str(tmp_path / "cache"),
            "LOCALAPPDATA": str(tmp_path / "cache"),
            "HASHMARKS_NO_UPDATE_CHECK": "1",
        }
        assert (repo / "feature.mjs").is_file() is native_syntax
        yield object(), object()

    monkeypatch.setattr(smoke, "stdio_client", transport)
    monkeypatch.setattr(smoke, "ClientSession", lambda _read, _write: session)
    asyncio.run(
        smoke._exercise(
            executable,
            repo,
            tmp_path / "state",
            boundary_only=True,
            native_syntax=native_syntax,
        )
    )
    expected = ["navigation_profile", "source_observation"] if native_syntax else []
    assert [name for name, _ in session.calls] == [*expected, "find"]
    if native_syntax:
        assert session.calls[1][1] == {
            "paths": ["feature.mjs"],
            "result_mode": "ecmascript",
            "limit": 32,
        }


@pytest.mark.parametrize("operation", ["navigation_profile", "source_observation"])
@pytest.mark.parametrize("failure", ["error", "missing-structured-content"])
def test_native_mcp_transport_must_return_successful_structured_evidence(
    tmp_path: Path, operation: str, failure: str
) -> None:
    session = _Session()
    if failure == "error":
        session.errors.add(operation)
    else:
        session.packets[operation] = None
    contract = smoke._native_syntax_fixture(smoke._fixture(tmp_path))
    with pytest.raises(ValueError, match=operation + " did not return evidence"):
        asyncio.run(
            smoke._exercise_native_syntax(cast("ClientSession", session), contract)
        )


@pytest.mark.parametrize(
    ("operation", "field", "value", "message"),
    [
        ("navigation_profile", "targets", [], "declarations are missing"),
        ("navigation_profile", "coverage", {}, "coverage is missing"),
        (
            "navigation_profile",
            "negative_evidence_admissible",
            True,
            "uncertainty is missing",
        ),
        ("source_observation", "facts", [], "import/call evidence is missing"),
        ("source_observation", "availability", "unavailable", "syntax is unavailable"),
        (
            "source_observation",
            "negative_evidence",
            "admissible",
            "uncertainty is missing",
        ),
    ],
)
def test_native_mcp_reuses_release_declaration_coverage_and_source_checks(
    tmp_path: Path, operation: str, field: str, value: object, message: str
) -> None:
    session = _Session()
    packet = session.packets[operation]
    assert packet is not None
    packet[field] = value
    contract = smoke._native_syntax_fixture(smoke._fixture(tmp_path))
    with pytest.raises(ValueError, match=message):
        asyncio.run(
            smoke._exercise_native_syntax(cast("ClientSession", session), contract)
        )


@pytest.mark.host_console_script
def test_isolated_script_qualifies_real_native_stdio_navigation_and_source(
    tmp_path: Path,
) -> None:
    script_path = smoke.__file__
    assert script_path is not None
    executable = Path(sys.executable).with_name(
        "hashmarks.exe" if os.name == "nt" else "hashmarks"
    )
    completed = subprocess.run(
        [
            sys.executable,
            "-I",
            str(Path(script_path).resolve()),
            "--hashmarks",
            str(executable),
            "--boundary-only",
            "--native-syntax",
        ],
        cwd=tmp_path,
        check=False,
        text=True,
        capture_output=True,
        timeout=60,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "Hashmarks installed MCP artifact smoke: PASS" in completed.stdout
