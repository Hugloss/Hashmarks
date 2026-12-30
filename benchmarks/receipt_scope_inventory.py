"""Native MCP receipt-scope probe on deterministic, disposable public fixtures.

Run: taskset -c 4,5 python -m benchmarks.receipt_scope_inventory
Each timed call uses the installed SDK's registered server. No agents or host
billing are invoked. The output contains measured bytes and an explicit proxy.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import platform
import signal
import subprocess
import sys
import tempfile
import time
from collections import Counter
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING, Any

from hashmarks import __version__
from hashmarks.evidence_context import describe_evidence_binding_reacquisition
from hashmarks.evidence_reacquisition_integrity import compare_reacquisition_observation
from hashmarks.mcp_contract import contract_from_tool_models
from hashmarks.mcp_sdk_server import close_sdk_server
from hashmarks.mcp_server import build_server

if TYPE_CHECKING:
    from collections.abc import Iterator

    from mcp.server import MCPServer

TASK = "change owner behavior"
OPTIONS = {"limit": 8, "per_role": 3, "token_budget": 256}
SOURCE = "def owner():\n    return 1\n# marker\n# marker\n"
FILES = {"owner.py": SOURCE, "other.py": "def other():\n    return 2\n"}
RANGE = {
    "paths": ["owner.py"],
    "result_mode": "range",
    "byte_range": {"start_byte": 0, "end_byte": 12},
}
BINDING = {
    "bindings": [
        {"binding_id": "owner", "evidence": [{"scope": "member", "path": "owner.py"}]}
    ],
    "include_relationships": False,
}
TRIALS = 3


def compact_bytes(value: object) -> int:
    return len(json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode())


class Probe:
    def __init__(self) -> None:
        self.root: Path | None = None
        self.opens: Counter[str] = Counter()
        self.rows: list[dict[str, Any]] = []
        sys.addaudithook(self.audit_open)

    def audit_open(self, event: str, args: tuple[Any, ...]) -> None:
        if event != "open" or self.root is None:
            return
        raw, _mode, flags = args
        if not isinstance(raw, (str, bytes)) or not isinstance(flags, int):
            return
        if flags & os.O_ACCMODE == os.O_WRONLY:
            return
        # Count attempted read/read-write Python opens of all fixture members,
        # not filesystem stats, SQLite, subprocess, watcher, or native syscalls.
        path = Path(os.fsdecode(raw))
        if path.is_absolute():
            try:
                relative = path.relative_to(self.root).as_posix()
            except ValueError:
                return
            if relative in FILES:
                self.opens[relative] += 1

    @contextmanager
    def fixture(self) -> Iterator[tuple[Path, Path]]:
        with tempfile.TemporaryDirectory(prefix="hashmarks-receipt-scope-") as temp:
            root = Path(temp)
            repo = root / "repo"
            repo.mkdir()
            for path, content in FILES.items():
                (repo / path).write_text(content, encoding="utf-8")
            self.root = repo
            try:
                yield repo, root / "state"
            finally:
                self.root = None

    @contextmanager
    def server(self, repo: Path, state: Path) -> Iterator[MCPServer]:
        server = build_server(repo, state_dir=state)
        try:
            yield server
        finally:
            close_sdk_server(server)

    async def call(
        self,
        server: MCPServer,
        case: str,
        trial: int,
        name: str,
        arguments: dict[str, Any],
        *,
        expected_error: str | None = None,
    ) -> dict[str, Any]:
        from mcp.server.mcpserver.exceptions import ToolError
        from mcp.types import CallToolResult, TextContent

        self.opens.clear()
        started = time.perf_counter_ns()
        try:
            result = await server.call_tool(name, arguments)
        except ToolError as exc:
            elapsed = time.perf_counter_ns() - started
            # The native SDK exception contains the producer's JSON reason.
            detail = str(exc)
            error_packet = json.loads(detail[detail.index("{") :])
            if expected_error is None or error_packet.get("reason") != expected_error:
                raise
            packet = {"error": expected_error}
            # This is exception text, not an actual wire error frame.
            response_bytes = len(detail.encode())
            text_bytes, structured_bytes = response_bytes, None
        else:
            elapsed = time.perf_counter_ns() - started
            assert expected_error is None, (case, expected_error)
            assert isinstance(result, CallToolResult) and not result.is_error
            assert result.structured_content is not None
            packet = result.structured_content
            response_bytes = len(
                result.model_dump_json(by_alias=True, exclude_none=True).encode()
            )
            text_bytes = sum(
                len(block.text.encode())
                for block in result.content
                if isinstance(block, TextContent)
            )
            structured_bytes = compact_bytes(packet)
        request_bytes = compact_bytes({"name": name, "arguments": arguments})
        self.rows.append(
            {
                "case": case,
                "trial": trial,
                "tool": name,
                "elapsed_ms": round(elapsed / 1e6, 6),
                "source_open_attempts": dict(sorted(self.opens.items())),
                "request_bytes": request_bytes,
                "text_bytes": text_bytes,
                "structured_bytes": structured_bytes,
                "sdk_result_or_exception_bytes": response_bytes,
                "bytes_div_4_token_proxy": math.ceil(
                    (request_bytes + response_bytes) / 4
                ),
                "outcome": {},
            }
        )
        return packet

    def outcome(self, **facts: object) -> None:
        self.rows[-1]["outcome"] = facts

    async def task_cost(self, trial: int, edit: str, arm: str) -> None:
        with self.fixture() as (repo, state), self.server(repo, state) as server:
            baseline = await self.call(
                server,
                f"{edit}/{arm}/baseline",
                trial,
                "task_evidence",
                {"task": TASK, **OPTIONS, "result_mode": "initial"},
            )
            self.outcome(retained_ref=True)
            if edit == "rewrite":
                (repo / "owner.py").write_text(
                    SOURCE.replace("return 1", "return 9"), encoding="utf-8"
                )
            elif edit == "outside":
                (repo / "other.py").write_text(
                    FILES["other.py"].replace("return 2", "return 9"), encoding="utf-8"
                )
            if arm == "reference":
                delta = await self.call(
                    server,
                    f"{edit}/{arm}",
                    trial,
                    "post_change",
                    {
                        "task": TASK,
                        "changed_paths": ["owner.py"],
                        "token_budget": OPTIONS["token_budget"],
                        "previous_evidence": {
                            "source_evidence_identity": baseline[
                                "source_evidence_identity"
                            ]
                        },
                    },
                )
                paths = {row["path"]: row["state"] for row in delta["path_changes"]}
                assert paths == {
                    "owner.py": "changed" if edit == "rewrite" else "unchanged"
                }
                assert (
                    delta["scope"] == "changed-paths-only"
                    and delta["freshness"] == "unknown"
                )
                self.outcome(
                    path_states=paths,
                    freshness=delta["freshness"],
                    scope=delta["scope"],
                    change=delta["change"],
                )
            else:
                # Independent warmed surface and matched original candidate limits.
                # A raw task request alone is not a guaranteed reconciliation.
                if arm == "full-sync":
                    source = await self.call(
                        server,
                        f"{edit}/{arm}/reported-path-sync",
                        trial,
                        "source_observation",
                        {"paths": ["owner.py"]},
                    )
                    expected_revision = hashlib.sha256(
                        b"fastidentity.file.v1\0" + (repo / "owner.py").read_bytes()
                    ).hexdigest()
                    assert source["member"]["member_revision"] == expected_revision
                    self.outcome(
                        freshness=source["freshness"],
                        coverage=source["completeness"],
                        revision_matches_written=True,
                    )
                full = await self.call(
                    server,
                    f"{edit}/{arm}",
                    trial,
                    "task_evidence",
                    {"task": TASK, **OPTIONS, "result_mode": "default"},
                )
                assert full["schema"] == "hashmarks.task-evidence.v5"
                self.outcome(
                    freshness=full["freshness"]["state"],
                    ownership=full["ownership"]["status"],
                    scope="bounded-task-reacquisition",
                )

    async def foreign_packet(
        self,
        repo: Path,
        trial: int,
        request: dict[str, Any],
        baseline: dict[str, Any],
    ) -> None:
        foreign = repo.parent / "foreign"
        foreign.mkdir()
        for path, content in FILES.items():
            (foreign / path).write_text(content, encoding="utf-8")
        self.root = foreign
        try:
            with self.server(foreign, repo.parent / "foreign-state") as foreign_server:
                await foreign_server.call_tool(
                    "task_evidence", {"task": TASK, **OPTIONS}
                )
                await self.call(
                    foreign_server,
                    "foreign-full",
                    trial,
                    "post_change",
                    {**request, "previous_evidence": baseline},
                    expected_error="stale-or-foreign-evidence",
                )
                self.outcome(error="stale-or-foreign-evidence")
        finally:
            self.root = repo

    async def task_errors(self, trial: int) -> None:
        with self.fixture() as (repo, state):
            with self.server(repo, state) as server:
                baseline = await self.call(
                    server,
                    "controls/full-baseline",
                    trial,
                    "task_evidence",
                    {"task": TASK, **OPTIONS, "result_mode": "default"},
                )
                ref = {"source_evidence_identity": baseline["evidence_packet_identity"]}
                request = {
                    "task": TASK,
                    "changed_paths": ["owner.py"],
                    "token_budget": OPTIONS["token_budget"],
                    "previous_evidence": ref,
                }
                for name, previous, error in (
                    (
                        "unknown-ref",
                        {"source_evidence_identity": "sha256:" + "0" * 64},
                        "stale-or-foreign-evidence",
                    ),
                    ("malformed", {"schema": "garbage"}, "invalid-request"),
                    ("receipt-only", baseline["evidence_receipt"], "invalid-request"),
                ):
                    await self.call(
                        server,
                        name,
                        trial,
                        "post_change",
                        {**request, "previous_evidence": previous},
                        expected_error=error,
                    )
                    self.outcome(error=error)
                await self.call(
                    server,
                    "wrong-task",
                    trial,
                    "post_change",
                    {**request, "task": TASK + " wrong"},
                    expected_error="continuity-mismatch",
                )
                self.outcome(error="continuity-mismatch")
                initial = await self.call(
                    server,
                    "initial/envelope",
                    trial,
                    "task_evidence",
                    {"task": TASK, **OPTIONS, "result_mode": "initial"},
                )
                delta = await self.call(
                    server,
                    "initial/envelope-retained",
                    trial,
                    "post_change",
                    {**request, "previous_evidence": initial},
                )
                assert delta["path_changes"] == [
                    {"path": "owner.py", "state": "unchanged"}
                ]
                self.outcome(freshness=delta["freshness"], scope=delta["scope"])
                tampered = {**initial, "data": initial["data"] + "x"}
                await self.call(
                    server,
                    "initial/envelope-tampered",
                    trial,
                    "post_change",
                    {**request, "previous_evidence": tampered},
                    expected_error="stale-or-foreign-evidence",
                )
                self.outcome(error="stale-or-foreign-evidence")
                await self.foreign_packet(repo, trial, request, baseline)
                for i in range(4):
                    await server.call_tool(
                        "task_evidence", {"task": f"{TASK} variant {i}", **OPTIONS}
                    )
                await self.call(
                    server,
                    "evicted",
                    trial,
                    "post_change",
                    request,
                    expected_error="stale-or-foreign-evidence",
                )
                self.outcome(error="stale-or-foreign-evidence")
            with self.server(repo, state) as server:
                await self.call(
                    server,
                    "cross-session-reference",
                    trial,
                    "post_change",
                    request,
                    expected_error="stale-or-foreign-evidence",
                )
                self.outcome(error="stale-or-foreign-evidence")
                full = await self.call(
                    server,
                    "cross-session-full",
                    trial,
                    "post_change",
                    {**request, "previous_evidence": baseline},
                )
                assert full["path_changes"] == [
                    {"path": "owner.py", "state": "unchanged"}
                ]
                self.outcome(
                    freshness=full["freshness"],
                    path_states={"owner.py": "unchanged"},
                    scope=full["scope"],
                )
            with self.server(repo, state) as server:
                renewed = await self.call(
                    server,
                    "stale/baseline",
                    trial,
                    "task_evidence",
                    {"task": TASK, **OPTIONS, "result_mode": "initial"},
                )
                (repo / "owner.py").write_text(
                    SOURCE.replace("return 1", "return 9"), encoding="utf-8"
                )
                await server.call_tool("source_observation", RANGE)
                await self.call(
                    server,
                    "stale-generation",
                    trial,
                    "post_change",
                    {
                        **request,
                        "previous_evidence": {
                            "source_evidence_identity": renewed[
                                "source_evidence_identity"
                            ]
                        },
                    },
                    expected_error="stale-or-foreign-evidence",
                )
                self.outcome(error="stale-or-foreign-evidence")

    async def source_and_binding(self, trial: int) -> None:
        with self.fixture() as (repo, state), self.server(repo, state) as server:
            before = await self.call(
                server, "range/before", trial, "source_observation", RANGE
            )
            assert (
                before["availability"] == "observed"
                and before["completeness"] == "complete"
            )
            self.outcome(
                freshness=before["freshness"],
                coverage=before["completeness"],
                selected_bytes=before["content"]["byte_count"],
                member_bytes=before["source_byte_count"],
            )
            again = await self.call(
                server, "range/unchanged", trial, "source_observation", RANGE
            )
            assert again["observation_identity"] == before["observation_identity"]
            self.outcome(
                identity_equal=True,
                freshness=again["freshness"],
                coverage=again["completeness"],
            )
            whole = await self.call(
                server,
                "range/full-member",
                trial,
                "source_observation",
                {
                    **RANGE,
                    "byte_range": {"start_byte": 0, "end_byte": len(SOURCE.encode())},
                },
            )
            assert whole["content"]["byte_count"] == len(SOURCE.encode())
            self.outcome(
                freshness=whole["freshness"],
                coverage=whole["completeness"],
                selected_bytes=whole["content"]["byte_count"],
            )
            bounded = await self.call(
                server,
                "range/oversize",
                trial,
                "source_observation",
                {**RANGE, "max_bytes": 12},
            )
            assert (
                bounded["availability"] == "unavailable" and bounded["content"] is None
            )
            self.outcome(
                available=bounded["availability"],
                coverage=bounded["completeness"],
                freshness=bounded["freshness"],
            )
            literals = await self.call(
                server,
                "literal/truncated",
                trial,
                "source_observation",
                {
                    "paths": ["owner.py"],
                    "result_mode": "scope",
                    "literal": "# marker",
                    "limit": 1,
                },
            )
            assert literals["truncation"] == "truncated"
            self.outcome(
                coverage=literals["source_coverage"],
                completeness=literals["completeness"],
                truncation=literals["truncation"],
                freshness=literals["freshness"],
            )
            binding = await self.call(
                server,
                "binding/before",
                trial,
                "repository_evidence",
                {"request": BINDING},
            )
            descriptor = describe_evidence_binding_reacquisition(
                binding, binding_id="owner"
            )
            equality = compare_reacquisition_observation(descriptor, binding)
            assert equality["current_freshness_proven"] is False
            self.outcome(
                freshness=binding["repository"]["freshness"],
                descriptor_equal=equality["observation_correspondence"],
                descriptor_current=False,
            )
            preserved = await self.call(
                server,
                "binding/preserved",
                trial,
                "evidence_comparison",
                {"before": binding, "after": binding, "result_mode": "bindings"},
            )
            assert preserved["bindings"]["preserved"] == ["owner"]
            self.outcome(
                preserved=True,
                carried_freshness=preserved["repository"]["after"]["freshness"],
            )
            (repo / "owner.py").write_text(
                SOURCE.replace("return 1", "return 9"), encoding="utf-8"
            )
            after = await self.call(
                server,
                "range/outside-selected-bytes",
                trial,
                "source_observation",
                RANGE,
            )
            assert (
                after["content"]["digest"] == before["content"]["digest"]
                and after["observation_identity"] != before["observation_identity"]
            )
            self.outcome(
                selected_bytes_equal=True,
                observation_identity_equal=False,
                freshness=after["freshness"],
                coverage=after["completeness"],
            )
            rebound = await self.call(
                server,
                "binding/requery",
                trial,
                "repository_evidence",
                {"request": BINDING},
            )
            comparison = compare_reacquisition_observation(descriptor, rebound)
            assert (
                comparison["observation_correspondence"] == "different-or-unknown"
                and not comparison["current_freshness_proven"]
            )
            self.outcome(
                freshness=rebound["repository"]["freshness"],
                descriptor_current=False,
                claims=comparison["observation_correspondence"],
            )
            delta = await self.call(
                server,
                "binding/delta",
                trial,
                "evidence_comparison",
                {"before": binding, "after": rebound, "result_mode": "bindings"},
            )
            assert delta["bindings"]["changed"][0]["binding_id"] == "owner"
            self.outcome(
                changed=True,
                carried_freshness=delta["repository"]["after"]["freshness"],
            )

    async def freshness_and_delta(self, trial: int) -> None:
        with self.fixture() as (repo, state), self.server(repo, state) as server:
            query = {
                "task": TASK,
                "changed_paths": ["owner.py"],
                "presentation": "none",
            }
            previous = await self.call(
                server,
                "snapshot/before",
                trial,
                "repository_intelligence_query",
                {**query, "surface_name": "snapshot"},
            )
            snapshot = previous["result"]
            self.outcome(
                completeness=snapshot["completeness"],
                generation=snapshot["repository"]["codemap_generation"],
            )
            fresh = await self.call(
                server,
                "freshness",
                trial,
                "repository_intelligence_query",
                {**query, "surface_name": "freshness"},
            )
            self.outcome(
                continuity=fresh["result"]["repository"]["continuity"],
                entries={r["kind"]: r["state"] for r in fresh["result"]["entries"]},
            )
            unchanged = await self.call(
                server,
                "snapshot/unchanged",
                trial,
                "repository_intelligence_query",
                {**query, "surface_name": "delta", "previous_snapshot": snapshot},
            )
            self.outcome(
                semantic=unchanged["result"]["semantic"],
                completeness=unchanged["result"]["completeness"],
            )
            (repo / "owner.py").write_text(
                SOURCE.replace("return 1", "return 9"), encoding="utf-8"
            )
            changed = await self.call(
                server,
                "snapshot/changed",
                trial,
                "repository_intelligence_query",
                {**query, "surface_name": "delta", "previous_snapshot": snapshot},
            )
            expected_revision = hashlib.sha256(
                b"fastidentity.file.v1\0" + (repo / "owner.py").read_bytes()
            ).hexdigest()
            revision_change = next(
                row
                for row in changed["result"]["changes"]
                if row["path"] == ["paths", "owner.py", "revision"]
            )
            assert revision_change["value"] == expected_revision
            self.outcome(
                changed_member_revision_matches_written=True,
                semantic=changed["result"]["semantic"],
                completeness=changed["result"]["completeness"],
                before_generation=changed["result"]["from"]["codemap_generation"],
                after_generation=changed["result"]["to"]["codemap_generation"],
            )
            await server.call_tool("source_observation", RANGE)
            reconciled = await self.call(
                server,
                "snapshot/changed-reconciled",
                trial,
                "repository_intelligence_query",
                {**query, "surface_name": "delta", "previous_snapshot": snapshot},
            )
            self.outcome(
                semantic=reconciled["result"]["semantic"],
                completeness=reconciled["result"]["completeness"],
                before_generation=reconciled["result"]["from"]["codemap_generation"],
                after_generation=reconciled["result"]["to"]["codemap_generation"],
            )
            assert (
                reconciled["result"]["from"]["codemap_generation"]
                != reconciled["result"]["to"]["codemap_generation"]
            )
            forged = deepcopy(snapshot)
            forged["task_identity"] = "foreign"
            await self.call(
                server,
                "snapshot/misbound",
                trial,
                "repository_intelligence_query",
                {**query, "surface_name": "delta", "previous_snapshot": forged},
                expected_error="invalid-request",
            )
            self.outcome(error="invalid-request")

    async def watched(self, trial: int) -> None:
        with self.fixture() as (repo, state):
            watcher = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "hashmarks.cli",
                    "--workspace",
                    str(repo),
                    "--state-dir",
                    str(state),
                    "map",
                    "watch",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                with self.server(repo, state) as server:
                    await wait_current(server, watcher)
                    first = await self.call(
                        server,
                        "watched/range-before",
                        trial,
                        "source_observation",
                        RANGE,
                    )
                    assert (
                        first["freshness"] == "current"
                        and first["completeness"] == "complete"
                    )
                    self.outcome(freshness="current", coverage="complete")
                    again = await self.call(
                        server,
                        "watched/range-unchanged",
                        trial,
                        "source_observation",
                        RANGE,
                    )
                    assert (
                        again["freshness"] == "current"
                        and again["completeness"] == "complete"
                        and again["observation_identity"]
                        == first["observation_identity"]
                    )
                    self.outcome(
                        freshness="current", coverage="complete", identity_equal=True
                    )
                    whole = await self.call(
                        server,
                        "watched/full-member",
                        trial,
                        "source_observation",
                        {
                            **RANGE,
                            "byte_range": {
                                "start_byte": 0,
                                "end_byte": len(SOURCE.encode()),
                            },
                        },
                    )
                    assert (
                        whole["freshness"] == "current"
                        and whole["completeness"] == "complete"
                    )
                    self.outcome(
                        freshness="current",
                        coverage="complete",
                        selected_bytes=whole["content"]["byte_count"],
                    )
                    (repo / "owner.py").write_text(
                        SOURCE.replace("owner", "other"), encoding="utf-8"
                    )
                    await wait_current(
                        server, watcher, changed_from=first["observation_identity"]
                    )
                    changed = await self.call(
                        server,
                        "watched/range-changed",
                        trial,
                        "source_observation",
                        RANGE,
                    )
                    assert (
                        changed["freshness"] == "current"
                        and changed["completeness"] == "complete"
                        and changed["content"]["digest"] != first["content"]["digest"]
                    )
                    self.outcome(
                        freshness="current", coverage="complete", identity_equal=False
                    )
            finally:
                if watcher.poll() is None:
                    watcher.send_signal(signal.SIGINT)
                    try:
                        watcher.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        watcher.kill()
                        watcher.wait()


async def wait_current(
    server: MCPServer,
    watcher: subprocess.Popen[bytes],
    *,
    changed_from: str | None = None,
) -> None:
    from mcp.types import CallToolResult

    for _ in range(100):
        if watcher.poll() is not None:
            raise RuntimeError("native watcher stopped before qualification")
        ready = await server.call_tool("source_observation", RANGE)
        assert isinstance(ready, CallToolResult) and not ready.is_error
        packet = ready.structured_content
        if (
            packet
            and packet.get("freshness") == "current"
            and (changed_from is None or packet["observation_identity"] != changed_from)
        ):
            return
        await asyncio.sleep(0.05)
    raise RuntimeError("native watcher did not qualify current scoped evidence")


async def run() -> dict[str, object]:
    probe = Probe()
    affinity = sorted(os.sched_getaffinity(0))
    if len(affinity) != 2:
        raise ValueError("run with exactly two CPU cores")
    load_start = os.getloadavg()
    with probe.fixture() as (repo, state), probe.server(repo, state) as server:
        catalog = contract_from_tool_models(__version__, await server.list_tools())
    for trial in range(TRIALS):
        for edit in ("unchanged", "rewrite", "outside"):
            arms = ("reference", "full", "full-sync")
            for arm in (*arms[trial:], *arms[:trial]):
                await probe.task_cost(trial, edit, arm)
        await probe.task_errors(trial)
        await probe.source_and_binding(trial)
        await probe.freshness_and_delta(trial)
        await probe.watched(trial)
    return {
        "schema": "hashmarks.receipt-scope-inventory.v1",
        "trials": TRIALS,
        "producer_ref": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        "contract_identity": catalog["contract_identity"],
        "python": platform.python_version(),
        "os": platform.system(),
        "affinity": affinity,
        "load_start": load_start,
        "load_end": os.getloadavg(),
        "fixture": FILES,
        "host_tokens": None,
        "rows": probe.rows,
    }


if __name__ == "__main__":
    sys.stdout.write(json.dumps(asyncio.run(run()), indent=2, sort_keys=True) + "\n")
