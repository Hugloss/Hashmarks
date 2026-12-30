"""Model-free CLI/MCP mode compatibility and baseline portability qualification.

Run on exactly two cores. Actual CLI processes and native MCP SDK stdio
sessions use synthetic repository bytes, never agent/model calls.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any

from hashmarks import __version__
from hashmarks.codemap.task_evidence_initial import decode_initial_packet
from hashmarks.evidence_inspection import task_first_look
from hashmarks.mcp_contract import contract_from_tool_models
from hashmarks.mcp_launch import installed_mcp_command

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from mcp import ClientSession

TASK = "Change owner in owner.py to return 9."
SOURCE = "def owner():\n    return 1\n"
EDIT = SOURCE.replace("1", "9")
OPTIONS = {"limit": 8, "per_role": 3, "token_budget": 256}
_FLAGS = ("--limit", "8", "--per-role", "3", "--budget", "256")
FULL = "hashmarks.task-evidence.v5"
INITIAL = "hashmarks.task-evidence-initial.v2"


def _fixture(root: Path, label: str) -> tuple[Path, Path]:
    repo = root / label
    repo.mkdir()
    (repo / "owner.py").write_text(SOURCE, encoding="utf-8")
    (repo / "other.py").write_text("def other():\n    return 2\n", encoding="utf-8")
    return repo, root / f"{label}-state"


def _native(packet: dict[str, Any]) -> dict[str, Any]:
    return packet.get("result", packet)


def _task_summary(packet: dict[str, Any]) -> dict[str, Any]:
    packet = _native(packet)
    observed = decode_initial_packet(packet) if packet["schema"] == INITIAL else packet
    owner = observed["ownership"]["owner"]
    return {
        "schema": packet["schema"],
        "source_identity": packet.get(
            "source_evidence_identity", packet["evidence_packet_identity"]
        ),
        "packet_identity": packet["evidence_packet_identity"],
        "authority_proof_identity": observed["ownership"]["authority_proof_identity"],
        "owner": None if owner is None else [owner["path"], owner["qualname"]],
        "freshness": observed["freshness"]["state"],
        "retrieval_authority": observed["retrieval"]["ownership_authority"],
    }


def _same_task(left: dict[str, Any], right: dict[str, Any]) -> None:
    first, second = _task_summary(left), _task_summary(right)
    for key in (
        "source_identity",
        "authority_proof_identity",
        "owner",
        "freshness",
        "retrieval_authority",
    ):
        assert first[key] == second[key], key
    assert first["retrieval_authority"] is False


def _delta(packet: dict[str, Any], *, changed: bool) -> dict[str, Any]:
    assert packet["scope"] == "changed-paths-only"
    assert packet["freshness"] == "unknown"
    paths = {row["path"]: row["state"] for row in packet["path_changes"]}
    assert paths == {"owner.py": "changed" if changed else "unchanged"}
    return {
        "schema": packet["schema"],
        "scope": packet["scope"],
        "freshness": packet["freshness"],
        "paths": paths,
    }


def _check_revision(packet: dict[str, Any]) -> dict[str, Any]:
    expected = hashlib.sha256(b"fastidentity.file.v1\0" + EDIT.encode()).hexdigest()
    assert packet["member"]["member_revision"] == expected
    return {
        "schema": packet["schema"],
        "member_revision": expected,
        "matches_written_bytes": True,
    }


class Probe:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def cli(
        self,
        repo: Path,
        state: Path,
        label: str,
        *args: str,
        expected_error: str | None = None,
    ) -> dict[str, Any]:
        started = time.perf_counter_ns()
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "hashmarks.cli",
                "--workspace",
                str(repo),
                "--state-dir",
                str(state),
                *args,
            ],
            env={**os.environ, "HASHMARKS_NO_UPDATE_CHECK": "1", "PYTHONUTF8": "1"},
            capture_output=True,
            check=False,
        )
        row = {
            "case": label,
            "transport": "cli-process",
            "elapsed_ms": (time.perf_counter_ns() - started) / 1e6,
            "returncode": completed.returncode,
            "stdout_bytes": len(completed.stdout),
            "stderr_bytes": len(completed.stderr),
        }
        if expected_error is not None:
            assert (
                completed.returncode != 0
                and expected_error in completed.stderr.decode()
            ), completed.stderr
            row["error"] = expected_error
            self.rows.append(row)
            return {}
        assert completed.returncode == 0, completed.stderr
        packet = json.loads(completed.stdout)
        self.rows.append(row)
        return packet

    def outcome(self, value: dict[str, Any]) -> None:
        self.rows[-1]["outcome"] = value

    @asynccontextmanager
    async def session(self, repo: Path, state: Path) -> AsyncIterator[ClientSession]:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        command = installed_mcp_command(
            Path(sys.executable).with_name("hashmarks"), repo, state_dir=state
        )
        parameters = StdioServerParameters(
            command=command[0],
            args=list(command[1:]),
            env={**os.environ, "HASHMARKS_NO_UPDATE_CHECK": "1"},
        )
        with tempfile.TemporaryFile(mode="w", encoding="utf-8") as stderr:
            async with (
                stdio_client(parameters, errlog=stderr) as (read, write),
                ClientSession(read, write) as session,
            ):
                await session.initialize()
                yield session

    async def mcp(
        self,
        session: ClientSession,
        label: str,
        tool: str,
        arguments: dict[str, Any],
        *,
        expected_error: str | None = None,
    ) -> tuple[dict[str, Any], str]:
        started = time.perf_counter_ns()
        reply = await session.call_tool(tool, arguments)
        texts = [part.text for part in reply.content if part.type == "text"]
        assert len(texts) == 1
        text = texts[0]
        native = reply.structured_content
        row = {
            "case": label,
            "transport": "mcp-sdk-stdio",
            "elapsed_ms": (time.perf_counter_ns() - started) / 1e6,
            "text_bytes": len(text.encode()),
            "sdk_result_bytes": len(
                reply.model_dump_json(by_alias=True, exclude_none=True).encode()
            ),
            "structured_bytes": None
            if native is None
            else len(
                json.dumps(native, separators=(",", ":"), ensure_ascii=False).encode()
            ),
        }
        if expected_error is not None:
            assert reply.is_error and expected_error in text, text
            row["error"] = expected_error
            self.rows.append(row)
            return {}, text
        assert not reply.is_error and isinstance(native, dict), text
        self.rows.append(row)
        return native, text

    def cli_flow(self, root: Path) -> None:
        repo, state = _fixture(root, "cli")
        full = self.cli(repo, state, "omitted", "task-evidence", TASK, *_FLAGS)
        self.outcome(_task_summary(full))
        assert full["schema"] == FULL
        explicit = self.cli(
            repo,
            state,
            "explicit-full",
            "task-evidence",
            TASK,
            *_FLAGS,
            "--result-mode",
            "default",
        )
        self.outcome(_task_summary(explicit))
        assert full == explicit
        initial = self.cli(
            repo,
            state,
            "explicit-initial",
            "task-evidence",
            TASK,
            *_FLAGS,
            "--result-mode",
            "initial",
        )
        self.outcome(_task_summary(initial))
        assert initial["schema"] == INITIAL
        _same_task(full, initial)
        for mode, expected in (("default", full), ("initial", initial)):
            packet = self.cli(
                repo,
                state,
                f"{mode}-readable",
                "task-evidence",
                TASK,
                *_FLAGS,
                "--result-mode",
                mode,
                "--presentation",
                "text",
            )
            assert _native(packet) == expected and isinstance(
                packet["presentation"]["text"], str
            )
            self.outcome(_task_summary(packet))
        full_path, initial_path = root / "full.json", root / "initial.json"
        full_path.write_text(json.dumps(full), encoding="utf-8")
        initial_path.write_text(json.dumps(initial), encoding="utf-8")
        (repo / "owner.py").write_text(EDIT, encoding="utf-8")
        args = (
            "post-change",
            TASK,
            "--changed",
            "owner.py",
            *_FLAGS,
            "--previous-evidence",
        )
        self.cli(
            repo,
            state,
            "reject-initial-file",
            *args,
            str(initial_path),
            expected_error="previous_evidence must be a hashmarks.task-evidence.v5 packet",
        )
        delta = self.cli(repo, state, "saved-full-after-edit", *args, str(full_path))
        self.outcome(_delta(delta, changed=True))
        self.outcome_for_revision(repo, state)

    def outcome_for_revision(self, repo: Path, state: Path) -> None:
        packet = self.cli(
            repo, state, "source-revision-after-edit", "source-observation", "owner.py"
        )
        self.outcome(_check_revision(packet))

    async def mcp_modes(
        self, session: ClientSession
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        arguments = {"task": TASK, **OPTIONS}
        catalog = await session.list_tools()
        tool = next(t for t in catalog.tools if t.name == "task_evidence")
        self.rows.append(
            {
                "case": "registered-schema",
                "transport": "mcp-sdk-stdio",
                "catalog_identity": contract_from_tool_models(
                    __version__, catalog.tools
                )["contract_identity"],
                "properties": {
                    key: tool.input_schema["properties"][key]
                    for key in (
                        "result_mode",
                        "view",
                        "presentation",
                        "limit",
                        "per_role",
                        "token_budget",
                    )
                },
            }
        )
        initial, text = await self.mcp(session, "omitted", "task_evidence", arguments)
        self.outcome(_task_summary(initial))
        assert initial["schema"] == INITIAL and text
        explicit, explicit_text = await self.mcp(
            session,
            "explicit-initial",
            "task_evidence",
            {**arguments, "result_mode": "initial"},
        )
        assert initial == explicit and text == explicit_text
        self.outcome(_task_summary(explicit))
        full, mirror = await self.mcp(
            session,
            "explicit-full",
            "task_evidence",
            {**arguments, "result_mode": "default"},
        )
        assert full["schema"] == FULL and json.loads(mirror) == full
        _same_task(full, initial)
        self.outcome(_task_summary(full))
        for mode, expected in (
            ("default", full),
            ("initial", initial),
            (None, initial),
        ):
            mode_args = {} if mode is None else {"result_mode": mode}
            packet, focused = await self.mcp(
                session,
                f"{mode or 'omitted'}-first-look",
                "task_evidence",
                {**arguments, **mode_args, "view": "first_look"},
            )
            assert packet == expected and json.loads(focused) == task_first_look(packet)
            self.outcome(
                {
                    **_task_summary(packet),
                    "first_look_coverage": "locators-only",
                    "negative_evidence_admissible": False,
                }
            )
        return full, initial

    async def mcp_flow(self, root: Path) -> None:
        repo, state = _fixture(root, "mcp")
        args = {"task": TASK, "changed_paths": ["owner.py"], "token_budget": 256}
        async with self.session(repo, state) as session:
            full, initial = await self.mcp_modes(session)
            ref = {"source_evidence_identity": initial["source_evidence_identity"]}
            # Unretained references are not portable across independent SDK sessions.
            async with self.session(repo, state) as other:
                for label, previous in (
                    ("cross-session-reference", ref),
                    ("cross-session-initial", initial),
                ):
                    await self.mcp(
                        other,
                        label,
                        "post_change",
                        {**args, "previous_evidence": previous},
                        expected_error="stale-or-foreign-evidence",
                    )
            foreign_repo, foreign_state = _fixture(root, "foreign")
            async with self.session(foreign_repo, foreign_state) as foreign:
                await self.mcp(
                    foreign,
                    "foreign-full",
                    "post_change",
                    {**args, "previous_evidence": full},
                    expected_error="stale-or-foreign-evidence",
                )
            (repo / "owner.py").write_text(EDIT, encoding="utf-8")
            delta, _ = await self.mcp(
                session,
                "same-session-reference-after-edit",
                "post_change",
                {**args, "previous_evidence": ref},
            )
            self.outcome(_delta(delta, changed=True))
            revision, _ = await self.mcp(
                session,
                "source-revision-after-edit",
                "source_observation",
                {"paths": ["owner.py"]},
            )
            self.outcome(_check_revision(revision))
        # Full historical v5 is portable across processes on the same valid cut.
        repo, state = _fixture(root, "portable")
        async with self.session(repo, state) as producer:
            full, _ = await self.mcp(
                producer,
                "portable-full-before-edit",
                "task_evidence",
                {"task": TASK, **OPTIONS, "result_mode": "default"},
            )
            self.outcome(_task_summary(full))
        (repo / "owner.py").write_text(EDIT, encoding="utf-8")
        async with self.session(repo, state) as consumer:
            delta, _ = await self.mcp(
                consumer,
                "portable-full-new-session-after-edit",
                "post_change",
                {**args, "previous_evidence": full},
            )
            self.outcome(_delta(delta, changed=True))
        # Distinct fixture so eviction is tested without generation changes.
        repo, state = _fixture(root, "eviction")
        async with self.session(repo, state) as session:
            first, _ = await self.mcp(
                session, "eviction-baseline", "task_evidence", {"task": TASK, **OPTIONS}
            )
            self.outcome(_task_summary(first))
            ref = {"source_evidence_identity": first["source_evidence_identity"]}
            for i in range(4):
                row, _ = await self.mcp(
                    session,
                    f"newer-{i}",
                    "task_evidence",
                    {"task": f"{TASK} variant {i}", **OPTIONS},
                )
                self.outcome(_task_summary(row))
                assert (
                    row["source_evidence_identity"] != ref["source_evidence_identity"]
                )
            await self.mcp(
                session,
                "evicted-reference",
                "post_change",
                {**args, "previous_evidence": ref},
                expected_error="stale-or-foreign-evidence",
            )


async def run() -> dict[str, Any]:
    affinity = sorted(os.sched_getaffinity(0))
    assert len(affinity) == 2
    probe = Probe()
    load = os.getloadavg()
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        probe.cli_flow(root)
        await probe.mcp_flow(root)
    return {
        "schema": "hashmarks.task-mode-compatibility.v1",
        "producer_ref": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        "python": platform.python_version(),
        "affinity": affinity,
        "load_start": load,
        "load_end": os.getloadavg(),
        "model": None,
        "host_tokens": None,
        "fixture": {
            "owner.py": SOURCE,
            "other.py": "def other():\n    return 2\n",
            "edit": EDIT,
        },
        "rows": probe.rows,
    }


if __name__ == "__main__":
    sys.stdout.write(json.dumps(asyncio.run(run()), indent=2, sort_keys=True) + "\n")
