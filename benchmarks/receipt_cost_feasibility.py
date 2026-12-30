"""Bounded feasibility probe for #696, not a proposed receipt API.

Run on Linux: taskset -c 4,5 python -m benchmarks.receipt_cost_feasibility
Only synthetic fixtures, actual Source/binding routes, and existing native
watcher/decision owners. No model or host token accounting.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import math
import os
import platform
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager, redirect_stdout
from pathlib import Path
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

from benchmarks.receipt_scope_inventory import BINDING, RANGE, Probe, compact_bytes
from hashmarks import CodeMap
from hashmarks.cli import main
from hashmarks.file_store import FileDigestStore

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from mcp.server import MCPServer

    from hashmarks.digest import Digest

SOURCE = b"def owner():\n    return 1\n" + b"# filler\n" * 1024
OTHER = b"def other():\n    return 2\n"
PATH = "owner.py"
TRIALS = 3
ARMS = ("library-range", "cli-range", "mcp-range", "library-binding", "mcp-binding")
CASES = (
    "unchanged",
    "rewrite",
    "outside",
    "rename",
    "delete",
    "watcher-loss",
    "reopen",
)


def revision(raw: bytes) -> str:
    return hashlib.sha256(b"fastidentity.file.v1\0" + raw).hexdigest()


class Captures(Probe):
    """Count accepted producer captures/hashes in addition to audit opens."""

    def __init__(self) -> None:
        super().__init__()
        self.capture_sizes: list[int] = []
        self.hash_sizes: list[int] = []
        self.race: Callable[[], None] | None = None

    @contextmanager
    def counters(self) -> Iterator[None]:
        capture = FileDigestStore.read_bytes_stable
        stable_hash = FileDigestStore._hash_stable
        probe = self

        def read(
            store: FileDigestStore,
            path: str | Path,
            *,
            max_attempts: int = 3,
            max_bytes: int | None = None,
        ) -> tuple[bytes, Digest]:
            raw, digest = capture(
                store, path, max_attempts=max_attempts, max_bytes=max_bytes
            )
            if probe.root is not None and Path(path).parent == probe.root:
                probe.capture_sizes.append(len(raw))
                if probe.race is not None and Path(path).name == PATH:
                    trigger, probe.race = probe.race, None
                    trigger()
            return raw, digest

        def hash_stable(
            store: FileDigestStore,
            path: Path,
            initial: tuple[int, int, int, int, int, int],
            *,
            max_attempts: int = 3,
        ) -> tuple[Digest, tuple[int, int, int, int, int, int]]:
            digest, metadata = stable_hash(
                store, path, initial, max_attempts=max_attempts
            )
            if probe.root is not None and path.parent == probe.root:
                probe.hash_sizes.append(digest.size)
            return digest, metadata

        with (
            patch.object(FileDigestStore, "read_bytes_stable", read),
            patch.object(FileDigestStore, "_hash_stable", hash_stable),
        ):
            yield

    @contextmanager
    def fixture(self) -> Iterator[tuple[Path, Path]]:
        with tempfile.TemporaryDirectory(prefix="hashmarks-receipt-cost-") as temp:
            root = Path(temp)
            repo = root / "repo"
            repo.mkdir()
            (repo / PATH).write_bytes(SOURCE)
            (repo / "other.py").write_bytes(OTHER)
            self.root = repo
            try:
                yield repo, root / "state"
            finally:
                self.root = None

    def reset(self) -> None:
        self.opens.clear()
        self.capture_sizes.clear()
        self.hash_sizes.clear()

    def record(
        self,
        case: str,
        trial: int,
        arm: str,
        elapsed: float,
        sizes: tuple[int, int],
        facts: dict[str, Any],
    ) -> None:
        request_bytes, response_bytes = sizes
        self.rows.append(
            {
                "case": case,
                "trial": trial,
                "arm": arm,
                "elapsed_ms": round(elapsed * 1000, 6),
                "source_open_attempts": dict(sorted(self.opens.items())),
                "accepted_byte_capture_sizes": list(self.capture_sizes),
                "accepted_stable_hash_sizes": list(self.hash_sizes),
                "request_bytes": request_bytes,
                "response_bytes": response_bytes,
                "bytes_div_4_token_proxy": math.ceil(
                    (request_bytes + response_bytes) / 4
                ),
                "facts": facts,
            }
        )


@contextmanager
def watcher(repo: Path, state: Path) -> Iterator[subprocess.Popen[bytes]]:
    proc = subprocess.Popen(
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
        yield proc
    finally:
        stop_watcher(proc)


def stop_watcher(proc: subprocess.Popen[bytes]) -> None:
    if proc.poll() is not None:
        return
    proc.send_signal(signal.SIGCONT)
    proc.send_signal(signal.SIGINT)
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def wait_clean(
    cm: CodeMap, proc: subprocess.Popen[bytes], *, after: int | None = None
) -> int:
    for _ in range(150):
        assert proc.poll() is None
        generation, _identity, stale = cm.reads.generation_status()
        if stale is False and generation > 0 and (after is None or generation > after):
            return generation
        time.sleep(0.03)
    raise RuntimeError("watcher continuity was not qualified")


def edit(repo: Path, case: str) -> None:
    member = repo / PATH
    if case == "rewrite":
        before = member.stat()
        member.write_bytes(SOURCE.replace(b"return 1", b"return 9"))
        os.utime(member, ns=(before.st_atime_ns, before.st_mtime_ns))
        assert member.stat().st_size == before.st_size
        assert member.stat().st_mtime_ns == before.st_mtime_ns
    elif case == "outside":
        (repo / "other.py").write_bytes(OTHER.replace(b"return 2", b"return 9"))
    elif case == "rename":
        member.rename(repo / "renamed.py")
    elif case == "delete":
        member.unlink()


class Arm:
    def __init__(self, cm: CodeMap, server: MCPServer, repo: Path, state: Path):
        self.cm, self.server, self.repo, self.state = cm, server, repo, state

    async def call(self, arm: str) -> tuple[dict[str, Any], int, int]:
        from mcp.types import CallToolResult

        if arm == "library-range":
            self.cm.index.sync([PATH])
            result = self.cm.source.range_receipt(PATH, start_byte=0, end_byte=12)
            return result, compact_bytes(RANGE), compact_bytes(result)
        if arm == "library-binding":
            bindings = BINDING["bindings"]
            assert isinstance(bindings, list)
            result = self.cm.bindings.observe(bindings, include_relationships=False)
            return result, compact_bytes(BINDING), compact_bytes(result)
        if arm == "cli-range":
            args = [
                "--workspace",
                str(self.repo),
                "--state-dir",
                str(self.state),
                "source-observation",
                PATH,
                "--result-mode",
                "range",
                "--start-byte",
                "0",
                "--end-byte",
                "12",
            ]
            with redirect_stdout(io.StringIO()) as output:
                assert main(args) == 0
            # Exclude machine-specific workspace/state from request-size proxy.
            return (
                json.loads(output.getvalue()),
                compact_bytes(args[4:]),
                len(output.getvalue().encode()),
            )
        name, arguments = (
            ("source_observation", RANGE)
            if arm == "mcp-range"
            else ("repository_evidence", {"request": BINDING})
        )
        reply = await self.server.call_tool(name, arguments)
        assert (
            isinstance(reply, CallToolResult)
            and not reply.is_error
            and reply.structured_content is not None
        )
        return (
            reply.structured_content,
            compact_bytes({"name": name, "arguments": arguments}),
            len(reply.model_dump_json(by_alias=True, exclude_none=True).encode()),
        )


def summarize(
    packet: dict[str, Any], prior: dict[str, Any], case: str, arm: str
) -> dict[str, Any]:
    if arm.endswith("binding"):
        member = packet["bindings"][0]["evidence"][0]
        old = prior["bindings"][0]["evidence"][0]
        freshness = packet["repository"]["freshness"]
        assert (
            packet["repository"]["repository_identity"]
            == prior["repository"]["repository_identity"]
        )
        identity_equal = member.get("member_revision") == old.get("member_revision")
        present = member["state"] == "known-present"
        facts = {
            "scope": "member-revision-only",
            "freshness": freshness,
            "state": member["state"],
            "revision_equal": identity_equal,
            "explicit_declared_completeness": packet["completeness"]["state"],
            "range_bytes_observed": False,
        }
    else:
        member = packet["member"]
        freshness = packet["freshness"]
        identity_equal = packet["observation_identity"] == prior["observation_identity"]
        present = packet["availability"] == "observed"
        facts = {
            "scope": "exact-range",
            "freshness": freshness,
            "state": member["state"],
            "identity_equal": identity_equal,
            "availability": packet["availability"],
            "completeness": packet["completeness"],
            "truncation": packet["truncation"],
            "range_bytes_observed": present,
            "portable_repository_identity": "repository_identity" in packet,
        }
    if case in ("rename", "delete"):
        assert not present, (arm, case, facts)
    else:
        assert present
        expected = revision(
            SOURCE.replace(b"return 1", b"return 9") if case == "rewrite" else SOURCE
        )
        assert member["member_revision"] == expected
        assert identity_equal == (case != "rewrite")
    assert freshness == ("unknown" if case == "watcher-loss" else "current")
    return facts


async def measured_case(probe: Captures, case: str, trial: int, arm: str) -> None:
    with (
        probe.fixture() as (repo, state),
        watcher(repo, state) as proc,
        CodeMap(repo, state_dir=state) as cm,
    ):
        initial_generation = wait_clean(cm, proc)
        with probe.server(repo, state) as server:
            route = Arm(cm, server, repo, state)
            prior, _, _ = await route.call(arm)
            # Independently warmed arm; state and fixture never shared across arms.
            edit(repo, case)
            if case in ("rewrite", "outside", "rename", "delete"):
                wait_clean(cm, proc, after=initial_generation)
            if case == "watcher-loss":
                stop_watcher(proc)
            if case != "reopen":
                await observe_case(probe, route, prior, case, trial, arm)
                return
        with (
            probe.server(repo, state) as reopened,
            CodeMap(repo, state_dir=state) as fresh,
        ):
            await observe_case(
                probe, Arm(fresh, reopened, repo, state), prior, case, trial, arm
            )


async def observe_case(
    probe: Captures, route: Arm, prior: dict[str, Any], case: str, trial: int, arm: str
) -> None:
    probe.reset()
    started = time.perf_counter()
    packet, request_bytes, response_bytes = await route.call(arm)
    elapsed = time.perf_counter() - started
    facts = summarize(packet, prior, case, arm)
    probe.record(case, trial, arm, elapsed, (request_bytes, response_bytes), facts)


def paused_watcher(probe: Captures, trial: int) -> None:
    """Real watch dispatch lag: a live heartbeat is not a fresh target byte read."""
    with (
        probe.fixture() as (repo, state),
        watcher(repo, state) as proc,
        CodeMap(repo, state_dir=state) as cm,
    ):
        wait_clean(cm, proc)
        prior = cm.source.range_receipt(PATH, start_byte=0, end_byte=12)
        assert prior["freshness"] == "current"
        proc.send_signal(signal.SIGSTOP)
        try:
            edit(repo, "rewrite")
            assert cm.reads.generation_status()[2] is False
            for verified in (False, True):
                probe.reset()
                started = time.perf_counter()
                member, _ = cm.source.member(PATH, verify_indexed_revision=verified)
                stale = cm.reads.generation_status()[2]
                elapsed = time.perf_counter() - started
                assert stale is False
                if verified:
                    assert (
                        member["state"] == "unknown"
                        and member["reason"] == "member-revision-mismatch"
                    )
                else:
                    assert member["member_revision"] == revision(SOURCE)
                probe.record(
                    "paused-watch-rewrite",
                    trial,
                    "verified-member" if verified else "indexed-member",
                    elapsed,
                    (0, compact_bytes(member)),
                    {
                        "state": member["state"],
                        "reason": member.get("reason"),
                        "freshness_flag_current": stale is False,
                        "old_revision_returned": member.get("member_revision")
                        == revision(SOURCE),
                        "actual_revision_changed": True,
                    },
                )
            probe.reset()
            started = time.perf_counter()
            packet = cm.source.range_receipt(PATH, start_byte=0, end_byte=12)
            assert (
                packet["availability"] == "unavailable"
                and packet["observation_identity"] is None
            )
            packet_member = packet["member"]
            assert isinstance(packet_member, dict)
            probe.record(
                "paused-watch-rewrite",
                trial,
                "library-range-unsynced",
                time.perf_counter() - started,
                (compact_bytes(RANGE), compact_bytes(packet)),
                {
                    "freshness": packet["freshness"],
                    "availability": packet["availability"],
                    "reason": packet_member["reason"],
                },
            )
        finally:
            proc.send_signal(signal.SIGCONT)


async def mixed_generation(probe: Captures, trial: int, arm: str) -> None:
    """Publish a real generation between native byte capture and freshness read."""
    with (
        probe.fixture() as (repo, state),
        CodeMap(repo, state_dir=state) as cm,
        probe.server(repo, state) as server,
    ):
        route = Arm(cm, server, repo, state)
        prior, _, _ = await route.call(arm)
        before = cm.store.generation()

        def publish() -> None:
            edit(repo, "outside")
            with CodeMap(repo, state_dir=state) as writer:
                writer.index.sync(["other.py"])

        probe.race = publish
        probe.reset()
        started = time.perf_counter()
        result, request, response = await route.call(arm)
        elapsed = time.perf_counter() - started
        assert probe.race is None
        after = cm.store.generation()
        assert after > before and result["freshness"] == "stale"
        probe.record(
            "mixed-generation",
            trial,
            arm,
            elapsed,
            (request, response),
            {
                "before_generation": before,
                "after_generation": after,
                "freshness": result["freshness"],
                "availability": result["availability"],
                "identity_equal": result["observation_identity"]
                == prior["observation_identity"],
                "current_unchanged_admissible": False,
            },
        )


async def run() -> dict[str, object]:
    affinity = sorted(os.sched_getaffinity(0))
    assert len(affinity) == 2
    probe = Captures()
    start_load = os.getloadavg()
    with probe.counters():
        for trial in range(TRIALS):
            arms = ARMS[trial:] + ARMS[:trial]
            for case in CASES:
                for arm in arms:
                    await measured_case(probe, case, trial, arm)
            paused_watcher(probe, trial)
            for arm in ARMS[:3]:
                await mixed_generation(probe, trial, arm)
    # Reuse the maintained #714 native retention controls with its own fixture.
    retention = Probe()
    for trial in range(TRIALS):
        await retention.task_errors(trial)
    return {
        "schema": "hashmarks.receipt-cost-feasibility.v1",
        "producer_ref": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip(),
        "python": platform.python_version(),
        "affinity": affinity,
        "load_start": start_load,
        "load_end": os.getloadavg(),
        "fixture": {
            "owner_bytes": len(SOURCE),
            "other_bytes": len(OTHER),
            "owner_revision": revision(SOURCE),
            "other_revision": revision(OTHER),
            "range": [0, 12],
        },
        "trials": TRIALS,
        "host_tokens": None,
        "rows": probe.rows,
        "retention_rows": retention.rows,
    }


if __name__ == "__main__":
    sys.stdout.write(json.dumps(asyncio.run(run()), indent=2, sort_keys=True) + "\n")
