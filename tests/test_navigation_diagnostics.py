"""Navigation costs belong to one request and never enter evidence or cursors."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import (
    assert_integer,
    assert_number,
    assert_object,
    assert_records,
)
from test_navigation_overlap_preview import _cursor
from test_navigation_target_reuse import _fixture
from test_structural_locality import _codemap, _write
from test_structural_locality_freshness import assert_navigation_retry_freshness

from hashmarks.cli import main
from hashmarks.codemap import CodeMap
from hashmarks.codemap.reconciliation_costs import (
    index_reconciliation_span,
    observe_index_reconciliation,
)
from hashmarks.navigation_table import navigation_table


def _read(report: dict[str, object]) -> dict[str, object]:
    assert report["schema"] == "hashmarks.navigation-profile-diagnostics.v1"
    assert report["negative_evidence_admissible"] is False
    costs = assert_object(report["diagnostics"])
    assert costs["authority"] == "runtime-diagnostics-only"
    assert costs["execution_effect"] == "none"
    read = assert_object(costs["accepted_read"])
    profile = assert_object(report["profile"])
    assert costs["profile_evidence_identity"] == profile["evidence_identity"]
    assert read["generation"] == assert_object(profile["freshness"])["generation"]
    assert "diagnostics" not in profile
    phases = assert_object(read["phase_seconds"])
    assert {"target_selection", "coverage", "evidence_identity"} <= phases.keys()
    assert all(isinstance(v, float) and v >= 0 for v in phases.values())
    return read


def test_diagnostics_follow_cold_and_warm_work_without_extra_observations(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path)
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile
        with patch.object(cm.index, "sync", wraps=cm.index.sync) as sync:
            cold = profile(path="src", overlap=True, result_mode="diagnostics")
            with patch.object(cm.source, "member", wraps=cm.source.member) as member:
                warm = profile(path="src", overlap=True, result_mode="diagnostics")
                observed_reads = member.call_args_list.copy()
                member.reset_mock()
                normal = profile(path="src", overlap=True)
                assert member.call_args_list == observed_reads
            assert sync.call_count == 3
        assert cold["profile"] == warm["profile"] == normal
        first = _read(cold)
        assert first["targets_reused"] is first["overlap_reused"] is False
        assert {
            "target_measurement",
            "overlap_analysis",
            "overlap_projection",
        } <= assert_object(first["phase_seconds"]).keys()
        repeat = _read(warm)
        assert repeat["targets_reused"] is repeat["overlap_reused"] is True
        assert "Targets revalidated  Overlap revalidated" in navigation_table(warm)
        phases = assert_object(repeat["phase_seconds"])
        assert {
            "target_validation",
            "overlap_validation",
            "overlap_projection",
        } <= phases.keys()
        assert "target_measurement" not in phases and "overlap_analysis" not in phases
        source = assert_object(repeat["source_reads"])
        assert source["misses"] == len(observed_reads) == 3
        assert source["hits"] == 1
        assert "store_file_rows" in assert_object(repeat["store_reads"])
        costs = assert_object(warm["diagnostics"])
        assert "worker.py" not in json.dumps(costs)
        assert "phase_seconds" in assert_object(costs["sync"])
        source.clear()
        assert (
            _read(profile(path="src", result_mode="diagnostics"))["overlap_reused"]
            is None
        )


def test_diagnostics_surface_reuse_and_sync_economics(tmp_path: Path) -> None:
    """Private read-scope and sync measurements must bubble to public costs."""
    _fixture(tmp_path)
    with _codemap(tmp_path) as cm:
        report = cm.structure.navigation_profile(
            path="src", overlap=True, result_mode="diagnostics"
        )
        read = _read(report)
        reuse = assert_object(read["reuse"])
        assert assert_integer(reuse["symbols_miss"]) > 0
        assert assert_integer(reuse["file_row_miss"]) > 0
        sync = assert_object(assert_object(report["diagnostics"])["sync"])
        assert {
            "cache_state",
            "phase_seconds",
            "digest_batches",
            "persisted_file_writes",
            "files_per_second",
            "source_bytes",
            "workspace_map_bytes",
            "lexical_occurrences",
            "files",
            "parse_errors",
            "surfaces",
        } <= sync.keys()


def test_index_reconciliation_subspans_preserve_evidence_and_parse_coverage(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "good.py").write_text("def owner():\n    return 1\n")
    (repo / "broken.py").write_text("def broken(:\n    return 1\n")
    artifact_db = tmp_path / "artifacts.sqlite3"
    phases = {
        "artifact_lookup",
        "source_read",
        "parse",
        "artifact_write",
        "map_projection_write",
        "unattributed",
    }

    def recorded(
        packet: dict[str, object],
    ) -> tuple[dict[str, object], dict[str, int | float]]:
        sync = assert_object(assert_object(packet["diagnostics"])["sync"])
        work = assert_object(sync["file_reconciliation_work_seconds"])
        assert set(work) == phases
        measured = {key: assert_number(value) for key, value in work.items()}
        parent = assert_number(
            assert_object(sync["phase_seconds"])["file_reconciliation"]
        )
        assert all(value >= 0 for value in measured.values())
        assert sum(measured.values()) == pytest.approx(parent)
        assert sync["parse_errors"] == 1
        assert sync["parse_error_causes"] == {"syntax": 1}
        return sync, measured

    with CodeMap(repo, state_dir=tmp_path / "cold", artifact_db=artifact_db) as cm:
        profile = cm.structure.navigation_profile
        first = profile(targets=["good.py::owner"], result_mode="diagnostics")
        sync, cold = recorded(first)
        assert sync["parsed_artifacts"] == sync["persisted_file_writes"] == 2
        assert all(cold[key] > 0 for key in phases - {"unattributed"})
        normal = profile(targets=["good.py::owner"])
        assert first["profile"] == normal
        warm = profile(targets=["good.py::owner"], result_mode="diagnostics")
        sync, work = recorded(warm)
        assert warm["profile"] == normal
        assert sync["parsed_artifacts"] == sync["persisted_file_writes"] == 0
        assert all(work[key] == 0 for key in phases - {"unattributed"})

    with CodeMap(repo, state_dir=tmp_path / "new-map", artifact_db=artifact_db) as cm:
        packet = cm.structure.navigation_profile(
            targets=["good.py::owner"], result_mode="diagnostics"
        )
        sync, work = recorded(packet)
        assert sync["parsed_artifacts"] == 0
        assert sync["reused_artifacts"] == sync["persisted_file_writes"] == 2
        assert work["artifact_lookup"] > 0 and work["map_projection_write"] > 0
        assert work["source_read"] == work["parse"] == work["artifact_write"] == 0
        assert packet["profile"] == cm.structure.navigation_profile(
            targets=["good.py::owner"]
        )


def test_index_reconciliation_costs_reset_after_failed_pass() -> None:
    abandoned: dict[str, float] = {}
    accepted: dict[str, float] = {}
    with pytest.raises(RuntimeError, match="synthetic interrupted reconciliation"):
        with (
            observe_index_reconciliation(abandoned),
            index_reconciliation_span("parse"),
        ):
            raise RuntimeError("synthetic interrupted reconciliation")
    previous = abandoned.copy()
    assert set(previous) == {"parse"}
    # Single-member reconciliation outside a sync must not write into the
    # failed sync's cost record.
    with index_reconciliation_span("artifact_lookup"):
        pass
    assert abandoned == previous
    with (
        observe_index_reconciliation(accepted),
        index_reconciliation_span("map_projection_write"),
    ):
        pass
    assert set(accepted) == {"map_projection_write"}
    assert abandoned == previous


def test_each_qualified_source_is_parsed_once_per_read_scope(
    tmp_path: Path,
) -> None:
    """First request, warm replay, and continuation revalidate, never re-parse."""
    _fixture(tmp_path)
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile
        first = profile(path="src", overlap=True, result_mode="diagnostics")
        cold = _read(first)
        parsing = assert_object(cold["python_parsing"])
        inputs = assert_object(parsing["inputs"])
        total = assert_object(inputs["total"])
        assert assert_object(total["repeated"])["misses"] == 0
        assert assert_object(total["unclassified"])["misses"] == 0
        for phase in assert_object(inputs["by_phase"]).values():
            assert assert_object(assert_object(phase)["repeated"])["misses"] == 0
        for label, report in (
            ("warm", profile(path="src", overlap=True, result_mode="diagnostics")),
            (
                "continuation",
                profile(
                    path="src",
                    overlap=True,
                    overlap_cursor=_cursor(assert_object(first["profile"])),
                    result_mode="diagnostics",
                ),
            ),
        ):
            read = _read(report)
            assert assert_object(read["python_parsing"])["misses"] == 0, label
            assert read["overlap_reused"] is True, label


def test_diagnostic_pages_preserve_cursor_and_invalidation(tmp_path: Path) -> None:
    _fixture(tmp_path)
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile
        first = profile(path="src", overlap=True)
        cursor = _cursor(first)
        report = profile(
            path="src", overlap=True, overlap_cursor=cursor, result_mode="diagnostics"
        )
        assert report["profile"] == profile(
            path="src", overlap=True, overlap_cursor=cursor
        )
        assert _read(report)["overlap_reused"] is True
        _write(tmp_path, "src/worker.py", "def moved(): return 42\n")
        with pytest.raises(ValueError, match="no longer matches"):
            profile(
                path="src",
                overlap=True,
                overlap_cursor=cursor,
                result_mode="diagnostics",
            )
        updated = profile(path="src", overlap=True, result_mode="diagnostics")
        assert _read(updated)["overlap_reused"] is False
        assert (
            assert_object(updated["profile"])["repository_identity"]
            != first["repository_identity"]
        )


def test_diagnostics_separate_abandoned_work_from_the_accepted_read(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path)
    with _codemap(tmp_path) as cm:
        cm.structure.navigation_profile(path="src")
        original = cm.source.ensure_current
        changed = False

        def edit_before_validation(path: str) -> None:
            nonlocal changed
            if not changed:
                changed = True
                assert cm.artifacts.get("abandoned") is None
                _write(tmp_path, path, "def replaced(): return 123\n")
            original(path)

        with patch.object(
            cm.source, "ensure_current", side_effect=edit_before_validation
        ):
            report = cm.structure.navigation_profile(
                path="src", result_mode="diagnostics"
            )
        assert_navigation_retry_freshness(
            assert_object(report["profile"]),
            cm.structure.navigation_profile(path="src"),
        )
    costs = assert_object(report["diagnostics"])
    observation = assert_object(costs["observation"])
    assert observation["attempts"] == 2
    assert observation["abandoned_attempts"] == observation["reconciliations"] == 1
    read = _read(report)
    assert "target_validation" not in assert_object(read["phase_seconds"])
    assert (
        assert_object(assert_object(read["artifact_reads"])["full"])["payload_queries"]
        == 0
    )
    assert assert_object(assert_object(read["target_work"])["graph"])["calls"] == 1
    assert read["generation"] != assert_object(costs["sync"])["generation"]


def test_diagnostic_validation_precedes_sync(tmp_path: Path) -> None:
    _fixture(tmp_path)
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        with (
            cm.reads.session(),
            patch.object(cm.index, "sync", side_effect=AssertionError),
        ):
            with pytest.raises(ValueError, match="outermost"):
                cm.structure.navigation_profile(result_mode="diagnostics")
            with pytest.raises(ValueError, match="result_mode"):
                cm.structure.navigation_profile(result_mode="other")


def test_diagnostics_cli_table_and_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _fixture(tmp_path)
    args = ["--workspace", str(tmp_path), "navigation-profile", "--overlap"]
    assert main([*args, "--diagnostics"]) == 0
    report = json.loads(capsys.readouterr().out)
    _read(report)
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out) == report["profile"]
    assert main([*args, "--result-mode", "diagnostics", "--table"]) == 0
    table = capsys.readouterr().out
    assert "Navigation diagnostics (ms)" in table and "Source reads (included)" in table
    assert "target selection" in table and "overlap projection" in table
    assert "Targets measured  Overlap measured" in table


@pytest.mark.host_mcp_sdk
def test_diagnostics_mcp_matches_the_default_profile(tmp_path: Path) -> None:
    import asyncio

    from mcp.types import CallToolResult, TextContent

    from hashmarks.mcp_sdk_server import close_sdk_server
    from hashmarks.mcp_server import build_server

    _fixture(tmp_path)
    server = build_server(
        tmp_path, state_dir=tmp_path / "state", tool_names=("navigation_profile",)
    )

    async def request(mode: str) -> dict[str, object]:
        result = await server.call_tool(
            "navigation_profile",
            {"path": "src", "overlap": True, "result_mode": mode},
        )
        assert isinstance(result, CallToolResult) and not result.is_error
        body = result.content[0]
        assert isinstance(body, TextContent)
        packet = assert_object(result.structured_content)
        assert json.loads(body.text) == packet
        return packet

    async def exercise() -> None:
        normal = await request("default")
        report = await request("diagnostics")
        assert report["profile"] == normal
        assert _read(report)["targets_reused"] is True

    try:
        asyncio.run(exercise())
    finally:
        close_sdk_server(server)


def test_target_work_counts_nested_calls_beyond_the_span_limit(tmp_path: Path) -> None:
    _write(tmp_path, "service.py", "def compute(): return 42\n")
    _write(
        tmp_path,
        "client.py",
        "from service import compute as invoke\n"
        + "".join(f"def caller_{n}(): return invoke()\n" for n in range(80)),
    )
    with _codemap(tmp_path) as cm:
        targets = ["service.py::compute"]
        cm.index.sync()
        imports = cm.structure.imports
        with (
            patch.object(
                imports,
                "_resolve_import_symbol_evidence",
                wraps=imports._resolve_import_symbol_evidence,
            ) as resolve,
            patch.object(
                imports,
                "_python_export_observation",
                wraps=imports._python_export_observation,
            ) as exports,
            patch.object(
                cm.structure,
                "_resolve_call_target",
                wraps=cm.structure._resolve_call_target,
            ) as calls,
        ):
            report = cm.structure.navigation_profile(targets, result_mode="diagnostics")
        warm = cm.structure.navigation_profile(targets, result_mode="diagnostics")
        assert (
            report["profile"]
            == warm["profile"]
            == cm.structure.navigation_profile(targets)
        )
        assert _read(warm)["target_work"] == {}
        assert not any(assert_object(_read(warm)["python_exports"]).values())
        assert "Python exports" not in navigation_table(warm)
        assert "Target work" not in navigation_table(warm)
    read = _read(report)
    work = assert_object(read["target_work"])
    expected = {
        "graph": 1,
        "verification": 1,
        "callers": 1,
        "reverse_references": 1,
        "call_resolution": calls.call_count,
        "import_resolution": resolve.call_count,
        "export_observation": exports.call_count,
    }
    assert calls.call_count == 80 and exports.call_count > 256
    phases = assert_object(read["phase_seconds"])
    assert work.keys() == expected.keys() and work.keys().isdisjoint(phases)
    measurement = phases["target_measurement"]
    assert isinstance(measurement, float)
    for name, count in expected.items():
        stats = assert_object(work[name])
        assert stats["calls"] == count
        elapsed = stats["seconds"]
        assert isinstance(elapsed, float) and 0 <= elapsed <= measurement
    _assert_export_costs(report, exports.call_count)
    assert "import resolution" in navigation_table(report)
    assert "invoke" not in json.dumps(report["diagnostics"])


def _assert_export_costs(report: dict[str, object], requests: int) -> None:
    read = _read(report)
    work = assert_object(read["target_work"])
    costs = assert_object(read["python_exports"])
    assert costs["requests"] == requests
    hits, walks = costs["reuses"], costs["walks"]
    assert isinstance(hits, int) and hits > 0
    assert isinstance(walks, int) and 0 < walks < requests
    assert hits + walks <= requests
    elapsed = assert_object(work["export_observation"])["seconds"]
    assert isinstance(elapsed, float)
    for field in ("freshness_seconds", "source_seconds", "binding_seconds"):
        duration = costs[field]
        assert isinstance(duration, float) and 0 <= duration <= elapsed
    detail = assert_object(costs["source_detail"])
    assert detail["failures"] == detail["unstable_reads"] == 0
    assert detail["lookups"] == detail["path_reuses"] == requests
    assert (
        assert_integer(detail["source_cache_hits"])
        + assert_integer(detail["read_attempts"])
        == detail["lookups"]
    )
    assert assert_integer(detail["grammar_checks"]) >= requests
    assert assert_integer(detail["snapshot_reuses"]) > 0
    parts = [
        assert_number(detail[k])
        for k in ("metadata_seconds", "read_seconds", "parse_seconds", "other_seconds")
    ]
    assert all(part >= 0 for part in parts)
    assert sum(parts) == pytest.approx(assert_number(costs["source_seconds"]))
    table = navigation_table(report)
    assert f"{hits} reused  {walks} ordered walks" in table
    assert "grammar checks" in table and "longest miss" in table
    assert "source cache hits" in table and "snapshot reuses" in table
    assert "client.py" not in json.dumps(report["diagnostics"])


def test_scope_work_is_request_local_and_does_not_authorize_an_old_binding(
    tmp_path: Path,
) -> None:
    from hashmarks.codemap import python_call_bindings as calls
    from hashmarks.codemap import python_function_fallback
    from hashmarks.python_ast_cache import clear_ast_cache

    _write(tmp_path, "service.py", "def produce(value): return value\n")
    prefix = "from service import produce\ndef run(items):\n"
    _write(
        tmp_path,
        "caller.py",
        prefix
        + "    return produce([(seen := v) for v in items]) if items else None\n",
    )
    targets = ["service.py::produce"]
    with patch.object(python_function_fallback, "_MAX_ENTRIES", 0):
        reference = _produce_profile(tmp_path)
    clear_ast_cache()
    calls._call_facts.cache_clear()
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile
        first = profile(targets, result_mode="diagnostics")
        warm = profile(targets, result_mode="diagnostics")
        assert reference["profile"] == first["profile"] == warm["profile"]
        _check_function_fallback(reference, first, warm)
        _write(
            tmp_path,
            "caller.py",
            prefix + "    produce = items\n    return produce(items)\n",
        )
        changed = profile(targets, result_mode="diagnostics")
        assert changed["profile"] == profile(targets)
        assert _read(changed)["targets_reused"] is False

    def callers(report: dict[str, object]) -> object:
        (row,) = assert_records(assert_object(report["profile"])["targets"])
        return assert_object(row["dimensions"])["target_exact_caller_count"]

    assert callers(first) == 1
    assert callers(changed) == 0


def _check_function_fallback(
    reference: dict[str, object], first: dict[str, object], warm: dict[str, object]
) -> None:
    full, fast = _read(reference), _read(first)
    assert full["store_reads"] == fast["store_reads"]
    for field in ("checks", "digests"):
        assert (
            assert_object(full["reconciliation"])[field]
            == assert_object(fast["reconciliation"])[field]
        )
    original = assert_object(full["python_scopes"])
    assert original["rescanned_entries"] == 1 and original["function_reuses"] == 0
    costs = assert_object(fast["python_scopes"])
    assert original["nodes"] == costs["nodes"]
    for name in (
        "builds",
        "scopes",
        "nodes",
        "reused_entries",
        "function_reuses",
        "handler_lookups",
    ):
        value = costs[name]
        assert isinstance(value, int) and value > 0
    # Every parent type in this fixture has a direct child layout.
    assert costs["generic_walks"] == 0
    assert "generic_walks_by_type" not in costs
    assert costs["bounded"] == 0
    writes = assert_object(_read(first)["python_binding_writes"])
    assert writes["visitor"] == costs["reused_entries"]
    assert writes["fallback"] == costs["rescanned_entries"] == 0
    assert costs["function_reuses_by_type"] == {"Return": 1}
    assert costs["function_empty_reuses"] == 0
    assert writes["function_fallback_entries"] == 1
    assert "1 reused from function checks" in navigation_table(first)
    assert writes["unclassified"] == 0
    assert assert_object(_read(warm)["python_binding_writes"])["started"] == 0
    assert "Binding entries" in navigation_table(first)
    assert isinstance(costs["seconds"], float)
    table = navigation_table(first)
    assert "Python scopes (included)" in table
    assert "handler lookups" in table and "generic child walks" in table
    assert "Most frequent generic walks" not in table
    assert all(
        value == 0 for value in assert_object(_read(warm)["python_scopes"]).values()
    )
    assert "Python scopes (included)" not in navigation_table(warm)


def test_navigation_separates_sync_payload_reads_from_accepted_read(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "one.py", "def measure(): return 42\n")
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile
        first = profile(result_mode="diagnostics")
        warm = profile(result_mode="diagnostics")
        assert first["profile"] == warm["profile"] == profile()
    for report, queries in ((first, 1), (warm, 0)):
        sync = assert_object(assert_object(report["diagnostics"])["sync"])
        reads = assert_object(sync["artifact_reads"])
        assert assert_object(reads["full"])["payload_queries"] == queries
        assert assert_object(reads["full"])["payload_rows"] == 0
        assert not any(assert_object(reads["binding"]).values())
        for projection in assert_object(_read(report)["artifact_reads"]).values():
            assert not any(assert_object(projection).values())
        assert f"Sync artifacts (full)  0 hits  {queries} queries" in navigation_table(
            report
        )
        assert "Read artifacts (binding)" in navigation_table(report)


def test_receiver_reuse_keeps_live_checks_and_navigation_evidence(
    tmp_path: Path,
) -> None:
    from hashmarks.codemap import python_exports
    from hashmarks.python_ast_cache import clear_ast_cache

    _write(
        tmp_path,
        "service.py",
        "class Worker:\n    flag = 1\n    def __init__(self): pass\n    def send(self): return 1\n    def run(self):\n        self.send()\n        return self.send()\n",
    )
    targets = ["service.py::Worker.run"]
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        clear_ast_cache()
        report = cm.structure.navigation_profile(targets, result_mode="diagnostics")
        warm = cm.structure.navigation_profile(targets, result_mode="diagnostics")
        assert warm["profile"] == report["profile"]
        assert "Ordered queries" not in navigation_table(warm)
    clear_ast_cache()
    with (
        _codemap(tmp_path) as cm,
        patch.object(python_exports, "_MAX_EXPORT_RESULTS", 0),
    ):
        full = cm.structure.navigation_profile(targets, result_mode="diagnostics")
    assert report["profile"] == full["profile"]
    new, old = _read(report), _read(full)
    assert new["store_reads"] == old["store_reads"]
    for field in ("checks", "digests"):
        assert (
            assert_object(new["reconciliation"])[field]
            == assert_object(old["reconciliation"])[field]
        )
    work = assert_object(new["python_binding_writes"])
    assert work["repeated_queries"] == 0
    assert assert_object(work["by_query"])["class"] == {
        "walks": 3,
        "repeated": 0,
        "reuses": 3,
    }
    assert work["receiver_statements"] == 5 and work["receiver_skipped"] == 3
    table = navigation_table(report)
    assert "class  3 walked  0 repeated  3 reused" in table
    assert "Receiver statements  5 visited  3 skipped" in table
    assert "Worker" not in json.dumps(work)


def test_complete_function_writes_save_walks_without_changing_evidence(
    tmp_path: Path,
) -> None:
    from hashmarks.codemap import python_call_bindings as calls
    from hashmarks.codemap import python_exports
    from hashmarks.python_ast_cache import clear_ast_cache

    _write(
        tmp_path,
        "service.py",
        "class Runner:\n"
        "    global reserved\n"
        "    def perform(self): return 1\n"
        "    def run(self):\n"
        "        token = self.perform()\n"
        "        return self.perform() + token\n",
    )

    def profile() -> dict[str, object]:
        with _codemap(tmp_path) as cm:
            cm.index.sync()
            clear_ast_cache()
            calls._call_facts.cache_clear()
            return cm.structure.navigation_profile(
                ["service.py::Runner.run"], result_mode="diagnostics"
            )

    with patch.object(python_exports, "_MAX_SHARED_FUNCTIONS", 0):
        reference = profile()
    with patch.object(python_exports, "_MAX_FALLBACK_FLAGS", 0):
        rescanned = profile()
    report = profile()
    assert reference["profile"] == report["profile"]
    fast, full = _read(report), _read(reference)
    assert fast["store_reads"] == full["store_reads"]
    for field in ("checks", "digests"):
        assert (
            assert_object(fast["reconciliation"])[field]
            == assert_object(full["reconciliation"])[field]
        )
    before, after = (assert_object(r["python_binding_writes"]) for r in (full, fast))
    assert before["function_summary_overflow"] == 2
    assert (
        before["function"]
        == assert_object(before["by_first_and_current"])["visitor_to_function"]
        == 2
    )
    assert after["function_summaries"] == after["function_summary_hits"] == 2
    assert after["function"] == after["function_summary_overflow"] == 0
    assert "visitor_to_function" not in assert_object(after["by_first_and_current"])
    assert "Function writes  2 summaries  2 hits" in navigation_table(report)
    _check_export_fallback(report, rescanned)
    assert "Runner" not in json.dumps(after)


def _check_export_fallback(
    report: dict[str, object], rescanned: dict[str, object]
) -> None:
    assert report["profile"] == rescanned["profile"]
    fast, full = _read(report), _read(rescanned)
    assert fast["store_reads"] == full["store_reads"]
    for field in ("checks", "digests"):
        assert (
            assert_object(fast["reconciliation"])[field]
            == assert_object(full["reconciliation"])[field]
        )
    before, after = (assert_object(r["python_scopes"]) for r in (full, fast))
    for field in ("nodes", "scopes", "reused_entries", "bounded"):
        assert before[field] == after[field]
    assert before["rescanned_entries"] == after["export_reuses"] == 1
    assert before["export_reuses"] == after["rescanned_entries"] == 0
    assert after["export_reuses_by_type"] == {"ClassDef": 1}
    work = assert_object(fast["python_binding_writes"])
    assert "export_to_fallback" not in assert_object(work["by_first_and_current"])
    assert work["fallback_flags"] == 1 and work["fallback_flag_overflow"] == 0
    assert "1 reused from exports" in navigation_table(report)
    assert "Statements tracked 1" in navigation_table(report)


def test_module_writes_reuse_preserves_profile_and_freshness(tmp_path: Path) -> None:
    from hashmarks.codemap import python_call_bindings as calls
    from hashmarks.codemap import python_exports
    from hashmarks.python_ast_cache import clear_ast_cache

    _write(
        tmp_path,
        "service.py",
        "import impl\nflag: int\nclass Config: global reserved\ndef run(): return impl.send(42)\n",
    )
    _write(tmp_path, "impl.py", "def send(x): return x\n")

    def profile() -> dict[str, object]:
        with _codemap(tmp_path) as cm:
            cm.index.sync()
            clear_ast_cache()
            calls._call_facts.cache_clear()
            return cm.structure.navigation_profile(
                ["service.py::run"], result_mode="diagnostics"
            )

    with patch.object(python_exports, "_MAX_MODULE_STATEMENTS", 0):
        reference = profile()
    report = profile()
    assert reference["profile"] == report["profile"]
    fast, full = _read(report), _read(reference)
    assert fast["store_reads"] == full["store_reads"]
    for field in ("checks", "digests"):
        assert (
            assert_object(fast["reconciliation"])[field]
            == assert_object(full["reconciliation"])[field]
        )
    before, after = (assert_object(r["python_binding_writes"]) for r in (full, fast))
    assert before["module_summary_overflow"] == 1
    assert assert_object(before["by_first_and_current"])["visitor_to_export"] == 3
    assert assert_object(before["by_first_and_current"])["fallback_to_export"] == 1
    assert after["module_summary_entries"] == after["module_summary_hits"] == 4
    assert assert_integer(before["export"]) - assert_integer(after["export"]) == 4
    assert "Module writes  4 statements published  4 reused" in navigation_table(report)
    scopes = assert_object(fast["python_scopes"])
    module = assert_object(assert_object(scopes["annotation_only"])["module"])
    assert module["visits"] == module["named"] == module["visitor_empty"] == 1
    assert "Annotation only (module)  1 visited  1 named" in navigation_table(report)
    assert "service.py" not in json.dumps(after)


def test_function_prefixes_save_repeated_entries_with_identical_evidence(
    tmp_path: Path,
) -> None:
    from hashmarks.codemap import python_exports
    from hashmarks.python_ast_cache import clear_ast_cache

    _write(tmp_path, "service.py", "class Runner:\n    def perform(self): return 1\n")
    _write(
        tmp_path,
        "user.py",
        "def run(a, b):\n"
        "    marker = 0\n"
        "    left = a\n"
        "    left.perform()\n"
        "    left.perform()\n"
        "    right = b\n"
        "    right.perform()\n",
    )

    def profile() -> dict[str, object]:
        clear_ast_cache()
        with _codemap(tmp_path) as cm:
            cm.index.sync()
            return cm.structure.navigation_profile(
                ["service.py::Runner.perform"], result_mode="diagnostics"
            )

    with patch.object(python_exports, "_MAX_PREFIX_STATEMENTS", 0):
        reference = profile()
    report = profile()
    assert reference["profile"] == report["profile"]
    fast, full = _read(report), _read(reference)
    assert fast["store_reads"] == full["store_reads"]
    for field in ("checks", "digests"):
        assert (
            assert_object(fast["reconciliation"])[field]
            == assert_object(full["reconciliation"])[field]
        )
    before, after = (assert_object(r["python_binding_writes"]) for r in (full, fast))
    assert before["function_prefix_overflow"] == 3
    assert assert_object(before["by_first_and_current"])["function_to_function"] == 2
    assert "function_to_function" not in assert_object(after["by_first_and_current"])
    assert after["function_prefix_hits"] == after["function_prefix_resumes"] == 1
    assert (
        after["function_prefix_entries"] == 2
        and after["function_prefix_resumed_entries"] == 1
    )
    assert after["function_early_exits"] == 2
    assert "Function prefixes" in navigation_table(report)
    assert "perform" not in json.dumps(after)


def _produce_profile(tmp_path: Path) -> dict[str, object]:
    from hashmarks.codemap import python_call_bindings as calls
    from hashmarks.python_ast_cache import clear_ast_cache

    with _codemap(tmp_path) as cm:
        cm.index.sync()
        clear_ast_cache()
        calls._call_facts.cache_clear()
        return cm.structure.navigation_profile(
            ["service.py::produce"], result_mode="diagnostics"
        )


def test_visitor_reuse_preserves_navigation_and_freshness(tmp_path: Path) -> None:
    from hashmarks.codemap import python_binding_scope as lexical

    _write(tmp_path, "service.py", "def produce(value): return value\n")
    _write(
        tmp_path,
        "caller.py",
        "from service import produce, produce as alias\n"
        "def run(items):\n"
        "    local = (local := items)\n"
        "    return produce(local)\n",
    )

    with patch.object(lexical, "_visitor_sources", return_value={}):
        control = _produce_profile(tmp_path)
    report = _produce_profile(tmp_path)
    assert control["profile"] == report["profile"]
    full, fast = _read(control), _read(report)
    assert full["store_reads"] == fast["store_reads"]
    for field in ("checks", "digests"):
        assert (
            assert_object(full["reconciliation"])[field]
            == assert_object(fast["reconciliation"])[field]
        )
    before, after = (assert_object(r["python_scopes"]) for r in (full, fast))
    for field in ("nodes", "scopes", "handler_lookups", "bounded", "rescanned_entries"):
        assert before[field] == after[field]
    assert after["visitor_from_function"] == 2
    assert after["visitor_from_export"] == 3
    assert after["visitor_duplicate_writes"] == 1
    assert after["visitor_ordered_exports"] == 1
    assert after["visitor_empty_reuses"] == 1
    assert after["visitor_invalidated"] == 0
    left, right = (assert_object(r["python_binding_writes"]) for r in (full, fast))
    assert left["repeated_entries"] == 5 and right["repeated_entries"] == 0
    assert left["repeated_writes"] == after["visitor_writes_saved"] == 6
    assert left["by_query"] == right["by_query"]
    assert (
        "Visitor write reuse  3 from exports  2 from function checks"
        in navigation_table(report)
    )
    assert "Ordered exports  1 retained" in navigation_table(report)


def test_rescan_breakdown_and_comprehension_resume_preserve_profile(
    tmp_path: Path,
) -> None:
    from hashmarks.codemap import python_binding_scope as lexical
    from hashmarks.codemap import python_function_fallback as fallback

    _write(tmp_path, "service.py", "def produce(value): return value\n")
    _write(
        tmp_path,
        "caller.py",
        "from service import produce\n"
        "def run(items):\n"
        "    local = [x for x in items if x]\n"
        "    return produce([(seen := v) for v in local])\n",
    )

    with patch.object(fallback, "_MAX_ENTRIES", 0):
        with patch.object(lexical, "_comprehension_can_resume", return_value=False):
            control = _produce_profile(tmp_path)
        report = _produce_profile(tmp_path)
    assert control["profile"] == report["profile"]
    full, fast = _read(control), _read(report)
    assert full["store_reads"] == fast["store_reads"]
    for field in ("checks", "digests"):
        assert (
            assert_object(full["reconciliation"])[field]
            == assert_object(fast["reconciliation"])[field]
        )
    before, after = (assert_object(r["python_scopes"]) for r in (full, fast))
    for field in ("nodes", "scopes", "handler_lookups", "bounded"):
        assert before[field] == after[field]
    assert before["rescanned_entries"] == 2
    assert after["rescanned_entries"] == after["comprehension_resumes"] == 1
    row = assert_object(assert_object(after["rescans_by_reason"])["comprehension"])
    assert row["by_entry_type"] == {"Return": 1}
    assert row["by_scope"] == {"function": 1}
    assert row["entries"] == row["writes"] == 1 and row["empty"] == 0
    assert row["seconds"] == after["rescan_seconds"]
    left, right = (assert_object(r["python_binding_writes"]) for r in (full, fast))
    assert left["by_query"] == right["by_query"]
    assert right["fallback"] == after["rescanned_entries"]
    table = navigation_table(report)
    assert "Lexical rescans" in table and "Top entries  Return 1" in table
    assert "Scopes  function 1" in table and "comprehension" in table
    assert "seen" not in json.dumps(after)


def test_exception_diagnostics_preserve_evidence_and_query_bounds(
    tmp_path: Path,
) -> None:
    from hashmarks.codemap import python_function_fallback as fallback

    _write(tmp_path, "service.py", "def produce(value): return value\n")
    _write(
        tmp_path,
        "caller.py",
        "from service import produce\n"
        "def run(value):\n"
        "    try: return produce(value)\n"
        "    except LookupError as hidden_error: return hidden_error\n"
        "    except TypeError: return None\n",
    )
    with patch.object(fallback, "_MAX_ENTRIES", 0):
        collected = _produce_profile(tmp_path)
    supplied = _produce_profile(tmp_path)
    assert collected["profile"] == supplied["profile"]
    left, right = _read(collected), _read(supplied)
    assert left["store_reads"] == right["store_reads"]
    for field in ("checks", "digests"):
        assert (
            assert_object(left["reconciliation"])[field]
            == assert_object(right["reconciliation"])[field]
        )
    before, after = (assert_object(r["python_scopes"]) for r in (left, right))
    for field in ("nodes", "scopes", "bounded", "handler_lookups"):
        assert before[field] == after[field]
    a, b = (assert_object(r["exception_handlers"]) for r in (before, after))
    assert a["visits"] == b["visits"] == 2
    assert a["named"] == b["named"] == 1
    assert a["visitor_entries"] == a["visitor_writes"] == b["supplied_entries"] == 1
    assert b["visitor_entries"] == a["supplied_entries"] == 0
    assert a["rescans_by_reason"] == b["rescans_by_reason"] == {}
    assert (
        assert_object(left["python_binding_writes"])["by_query"]
        == assert_object(right["python_binding_writes"])["by_query"]
    )
    assert "Exception handlers  2 visited  1 named" in navigation_table(collected)
    assert "1 collected during visit  0 supplied  0 rescanned" in navigation_table(
        collected
    )
    assert "0 collected during visit  1 supplied  0 rescanned" in navigation_table(
        supplied
    )
    assert "hidden_error" not in json.dumps(collected["diagnostics"])


def test_handler_alias_shadows_import_after_edit(tmp_path: Path) -> None:
    from hashmarks.codemap import python_function_fallback as fallback

    _write(tmp_path, "service.py", "def produce(value): return value\n")
    prefix = (
        "from service import produce\ndef run(value):\n    try: return produce(value)\n"
    )

    def callers(report: dict[str, object]) -> object:
        (row,) = assert_records(assert_object(report["profile"])["targets"])
        return assert_object(row["dimensions"])["target_exact_caller_count"]

    with _codemap(tmp_path) as cm, patch.object(fallback, "_MAX_ENTRIES", 0):
        profile = cm.structure.navigation_profile
        targets = ["service.py::produce"]
        _write(
            tmp_path, "caller.py", prefix + "    except ValueError as exc: return exc\n"
        )
        assert callers(profile(targets, result_mode="diagnostics")) == 1
        _write(
            tmp_path,
            "caller.py",
            prefix + "    except ValueError as produce: return produce\n",
        )
        changed = profile(targets, result_mode="diagnostics")
        assert _read(changed)["targets_reused"] is False
        assert changed["profile"] == profile(targets)
        assert callers(changed) == 0


def test_annotation_rescan_diagnostics_preserve_navigation_and_freshness(
    tmp_path: Path,
) -> None:
    import ast

    from hashmarks.codemap import python_binding_scope as lexical

    _write(tmp_path, "service.py", "def produce(value): return value\n")
    prefix = "from service import produce\nclass Record:\n    hidden_field: int\ndef run(value):\n"
    _write(tmp_path, "caller.py", prefix + "    return produce(value)\n")
    original = lexical.PythonScopes._visit_annotation_target

    def require_walk(visitor: lexical.PythonScopes, node: ast.AnnAssign) -> None:
        if visitor.current.kind in {"module", "class"}:
            visitor._require_walk(lexical._Missing.ANNOTATION)
        original(visitor, node)

    with patch.object(lexical.PythonScopes, "_visit_annotation_target", require_walk):
        reference = _produce_profile(tmp_path)
    report = _produce_profile(tmp_path)
    assert reference["profile"] == report["profile"]
    left, right = _read(reference), _read(report)
    assert left["store_reads"] == right["store_reads"]
    for field in ("checks", "digests"):
        assert (
            assert_object(left["reconciliation"])[field]
            == assert_object(right["reconciliation"])[field]
        )
    before, after = (assert_object(r["python_scopes"]) for r in (left, right))
    for field in ("nodes", "scopes", "bounded", "handler_lookups"):
        assert before[field] == after[field]
    assert (
        assert_integer(before["rescanned_entries"])
        == assert_integer(after["rescanned_entries"]) + 1
    )
    row = assert_object(assert_object(after["annotation_only"])["class"])
    assert row["visitor_empty"] == row["visitor_entries"] == 1
    assert row["visitor_writes"] == 0 and row["rescans_by_reason"] == {}
    assert (
        assert_object(left["python_binding_writes"])["by_query"]
        == assert_object(right["python_binding_writes"])["by_query"]
    )
    assert "Annotation only (class)  1 visited  1 named" in navigation_table(report)
    assert "hidden_field" not in json.dumps(report["diagnostics"])


def test_class_global_diagnostics_keep_navigation_evidence_and_checks(
    tmp_path: Path,
) -> None:
    import ast

    from hashmarks.codemap import python_binding_scope as lexical
    from hashmarks.codemap import python_function_fallback as fallback

    _write(tmp_path, "service.py", "def produce(value): return value\n")
    _write(
        tmp_path,
        "caller.py",
        "from service import produce\n"
        "def run(value):\n"
        "    class Outer:\n"
        "        class Inner: pass\n"
        "    return produce(value)\n",
    )
    visit = lexical.PythonScopes.visit_ClassDef

    def require_walk(visitor: lexical.PythonScopes, node: ast.ClassDef) -> None:
        visitor._require_walk(lexical._Missing.CLASS)
        visit(visitor, node)

    with patch.object(fallback, "_MAX_ENTRIES", 0):
        with patch.object(lexical.PythonScopes, "visit_ClassDef", require_walk):
            reference = _produce_profile(tmp_path)
        report = _produce_profile(tmp_path)
    assert reference["profile"] == report["profile"]
    left, right = _read(reference), _read(report)
    assert left["store_reads"] == right["store_reads"]
    for field in ("checks", "digests"):
        assert (
            assert_object(left["reconciliation"])[field]
            == assert_object(right["reconciliation"])[field]
        )
    before, after = (assert_object(r["python_scopes"]) for r in (left, right))
    for field in ("nodes", "scopes", "bounded", "handler_lookups"):
        assert before[field] == after[field]
    assert before["rescanned_entries"] == 2 and after["rescanned_entries"] == 0
    classes = assert_object(after["class_globals"])
    assert classes["visits"] == classes["visitor_entries"] == 2
    assert classes["with_declarations"] == classes["with_global_writes"] == 0
    assert classes["rescans_by_reason"] == {}
    assert (
        assert_object(left["python_binding_writes"])["by_query"]
        == assert_object(right["python_binding_writes"])["by_query"]
    )
    assert "Class globals  2 visited  0 with declarations" in navigation_table(report)
    assert "Outer" not in json.dumps(after)


def test_nested_class_write_invalidates_imported_caller_after_edit(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "service.py", "def produce(value): return value\n")
    prefix = "from service import produce\nclass Outer:\n    class Inner:\n"
    suffix = "def run(value): return produce(value)\n"

    def callers(report: dict[str, object]) -> object:
        (row,) = assert_records(assert_object(report["profile"])["targets"])
        return assert_object(row["dimensions"])["target_exact_caller_count"]

    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile
        targets = ["service.py::produce"]
        _write(tmp_path, "caller.py", prefix + "        produce = other\n" + suffix)
        assert callers(profile(targets, result_mode="diagnostics")) == 1
        _write(
            tmp_path,
            "caller.py",
            prefix + "        global produce\n        produce = other\n" + suffix,
        )
        changed = profile(targets, result_mode="diagnostics")
        assert _read(changed)["targets_reused"] is False
        assert changed["profile"] == profile(targets)
        assert callers(changed) == 0
