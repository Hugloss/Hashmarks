from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from argparse import Namespace
from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records

from scripts.host_qualification.opencode_catalog import CatalogProbe

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "host_qualification" / "opencode_mcp_host_gate.py"
SPEC = importlib.util.spec_from_file_location("opencode_mcp_host_gate", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
host_gate = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = host_gate
SPEC.loader.exec_module(host_gate)


def _tool_event(
    tool: str, output: dict[str, object], *, session: str = "ses_123"
) -> dict[str, object]:
    return {
        "type": "tool_use",
        "sessionID": session,
        "part": {
            "type": "tool",
            "tool": tool,
            "state": {
                "status": "completed",
                "input": {},
                "output": json.dumps(output, sort_keys=True),
            },
        },
    }


def test_parse_jsonl_and_session_id_accept_current_opencode_event_shape() -> None:
    text = (
        json.dumps(_tool_event("hashmarks_find", {"schema": "hashmarks.find.v2"}))
        + "\n"
    )
    events = host_gate._parse_jsonl(text)
    assert host_gate._session_id(events) == "ses_123"
    assert host_gate._tool_events(events)[0]["tool"] == "hashmarks_find"


def test_parse_jsonl_rejects_non_json_stdout() -> None:
    with pytest.raises(host_gate.HostGateError, match="non-JSON stdout"):
        host_gate._parse_jsonl("not-json\n")


def test_completed_tool_set_rejects_missing_unexpected_and_duplicate_calls() -> None:
    expected = {"hashmarks_find"}
    with pytest.raises(host_gate.HostGateError, match="required tools"):
        host_gate._assert_completed_tool_set([], expected)

    unexpected = [_tool_event("shell", {"schema": "x"})]
    with pytest.raises(host_gate.HostGateError, match="unexpected tools"):
        host_gate._assert_completed_tool_set(unexpected, expected)

    duplicate = [
        _tool_event("hashmarks_find", {"schema": "hashmarks.find.v2"}),
        _tool_event("hashmarks_find", {"schema": "hashmarks.find.v2"}),
    ]
    with pytest.raises(host_gate.HostGateError, match="more than once"):
        host_gate._assert_completed_tool_set(duplicate, expected)


def test_completed_tool_set_rejects_hashmarks_tool_from_wrong_phase() -> None:
    events = [
        _tool_event("hashmarks_find", {"schema": "hashmarks.find.v2"}),
        _tool_event(
            "hashmarks_post_change", {"schema": "hashmarks.task-post-change-delta.v2"}
        ),
    ]
    with pytest.raises(host_gate.HostGateError, match="outside this phase"):
        host_gate._assert_completed_tool_set(events, {"hashmarks_find"})


def test_tool_payload_requires_schema_and_rejects_building_state() -> None:
    part = host_gate._tool_events(
        [
            _tool_event(
                "hashmarks_find",
                {"schema": "hashmarks.find.v2", "status": "complete"},
            )
        ]
    )[0]
    assert host_gate._tool_payload(part, "hashmarks.find.v2")["status"] == "complete"

    building = host_gate._tool_events(
        [
            _tool_event(
                "hashmarks_find",
                {"schema": "hashmarks.find.v2", "status": "BUILDING"},
            )
        ]
    )[0]
    with pytest.raises(host_gate.HostGateError, match="BUILDING"):
        host_gate._tool_payload(building, "hashmarks.find.v2")


def test_opencode_project_config_is_real_repo_local_minimal_registration(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    fake_hashmarks = tmp_path / "venv" / "bin" / "hashmarks"
    path = host_gate._write_opencode_project_config(repo, fake_hashmarks)
    assert path == repo / "opencode.json"
    config = json.loads(path.read_text())
    assert config["$schema"] == "https://opencode.ai/config.json"
    assert config["mcp"]["hashmarks"] == {
        "type": "local",
        "command": [str(fake_hashmarks), "--workspace", str(repo), "mcp"],
        "enabled": True,
    }


def test_configure_opencode_mcp_uses_natural_project_config_discovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    fake_hashmarks = tmp_path / "venv" / "bin" / "hashmarks"
    monkeypatch.setenv("OPENCODE_CONFIG", "/tmp/foreign.json")
    monkeypatch.setenv("OPENCODE_CONFIG_CONTENT", '{"mcp":{}}')

    def fake_run(
        argv: list[str],
        *,
        cwd: Path,
        env: dict[str, str] | None = None,
        timeout: int = 600,
    ) -> subprocess.CompletedProcess[str]:
        del timeout
        assert argv == ["opencode", "debug", "config"]
        assert cwd == repo
        assert env is not None
        assert env["PWD"] == str(repo)
        assert "OPENCODE_CONFIG" not in env
        assert "OPENCODE_CONFIG_CONTENT" not in env
        config_path = repo / "opencode.json"
        config = json.loads(config_path.read_text())
        assert "hashmarks" in config["mcp"]
        import subprocess

        return subprocess.CompletedProcess(
            argv,
            0,
            json.dumps(
                [
                    {
                        "type": "document",
                        "path": str(config_path),
                        "info": {
                            "mcp": {
                                "servers": {
                                    "hashmarks": {
                                        "type": "local",
                                        "command": config["mcp"]["hashmarks"][
                                            "command"
                                        ],
                                        "disabled": False,
                                    }
                                }
                            }
                        },
                    }
                ]
            )
            + "\n",
            "",
        )

    monkeypatch.setattr(host_gate, "_run", fake_run)
    config_path, env = host_gate._configure_opencode_mcp(
        "opencode", repo=repo, hashmarks=fake_hashmarks
    )
    assert (repo / ".git").is_dir()
    assert config_path == "opencode.json"
    assert "OPENCODE_CONFIG" not in env
    assert "OPENCODE_CONFIG_CONTENT" not in env


def test_configure_opencode_mcp_fails_when_real_project_registration_is_not_loaded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    fake_hashmarks = tmp_path / "venv" / "bin" / "hashmarks"

    def fake_run(
        argv: list[str],
        *,
        cwd: Path,
        env: dict[str, str] | None = None,
        timeout: int = 600,
    ) -> subprocess.CompletedProcess[str]:
        del argv, cwd, env, timeout
        import subprocess

        return subprocess.CompletedProcess(
            ["opencode", "debug", "config"], 0, "[]\n", ""
        )

    monkeypatch.setattr(host_gate, "_run", fake_run)
    with pytest.raises(
        host_gate.HostGateError, match="repo-local Hashmarks MCP registration"
    ):
        host_gate._configure_opencode_mcp(
            "opencode", repo=repo, hashmarks=fake_hashmarks
        )


def test_configure_opencode_mcp_rejects_disabled_registration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    fake_hashmarks = tmp_path / "venv" / "bin" / "hashmarks"

    def fake_run(
        argv: list[str],
        *,
        cwd: Path,
        env: dict[str, str] | None = None,
        timeout: int = 600,
    ) -> subprocess.CompletedProcess[str]:
        del cwd, env, timeout
        import subprocess

        return subprocess.CompletedProcess(
            argv,
            0,
            json.dumps(
                [
                    {
                        "path": str(repo / "opencode.json"),
                        "info": {"mcp": {"servers": {"hashmarks": {"disabled": True}}}},
                    }
                ]
            )
            + "\n",
            "",
        )

    monkeypatch.setattr(host_gate, "_run", fake_run)
    with pytest.raises(
        host_gate.HostGateError, match="repo-local Hashmarks MCP registration"
    ):
        host_gate._configure_opencode_mcp(
            "opencode", repo=repo, hashmarks=fake_hashmarks
        )


def test_opencode_version_gate_accepts_stable_v1_and_v2() -> None:
    assert host_gate._opencode_version("opencode 1.18.31") == (1, 18)
    assert host_gate._opencode_version("2.0.4") == (2, 0)
    with pytest.raises(host_gate.HostGateError, match="1.18 or newer"):
        host_gate._opencode_version("opencode 1.17.9")


def test_opencode_run_uses_native_model_authority(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: list[str] = []

    def fake_run(
        argv: list[str],
        *,
        cwd: Path,
        env: dict[str, str] | None = None,
        timeout: int = 600,
    ) -> subprocess.CompletedProcess[str]:
        del cwd, env, timeout
        captured.extend(argv)
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(host_gate, "_run", fake_run)
    host_gate._opencode_run(
        "opencode",
        repo=tmp_path,
        prompt="qualify",
        env={},
    )

    assert "--model" not in captured
    # OpenCode 2.6 removed --dir; the subprocess cwd selects the repository.
    assert "--dir" not in captured
    assert captured[:4] == ["opencode", "run", "--auto", "--format"]


def test_selection_scenarios_are_neutral_and_keep_negative_controls(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from hashmarks.mcp_surface import HashmarksMcpSurface

    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    names = {row.name for row in host_gate.SELECTION_SCENARIOS}
    assert names == {
        "unresolved-task",
        "ambiguous-owner",
        "read-only-owner",
        "exact-lookup",
        "orientation",
        "changed-paths",
        "ts-ambiguous-owner",
        "ts-exact-lookup",
    }
    forbidden = ("hashmarks", "mcp", "task_evidence", "repository_context")
    assert all(
        not any(word in row.prompt.lower() for word in forbidden)
        for row in host_gate.SELECTION_SCENARIOS
    )
    host_gate._write_selection_fixture(tmp_path)
    assert (
        "from src.checkout.pricing import apply_discount"
        in (tmp_path / "src/checkout/handler.py").read_text()
    )
    assert "def apply_discount" in (tmp_path / "src/legacy/pricing.py").read_text()
    assert len(host_gate._python_selection_fixture_sources()) == 23
    assert len(host_gate._typescript_selection_fixture_sources()) == 7
    assert len(host_gate._selection_manifest_identity()) == 64
    assert len(host_gate._selection_fixture_identity()) == 64
    surface = HashmarksMcpSurface(str(tmp_path), state_dir=str(tmp_path / "state"))
    try:
        matches = surface.find("apply_discount")["results"]
        assert (
            len(
                {
                    row["path"]
                    for row in assert_records(matches)
                    if row["name"] == "apply_discount"
                }
            )
            >= 5
        )
        expected = (
            ("unresolved-task", "src/checkout/pricing.py", "tests/test_checkout.py"),
            ("ambiguous-owner", "src/checkout/pricing.py", "tests/test_checkout.py"),
            ("read-only-owner", "src/checkout/pricing.py", "tests/test_checkout.py"),
        )
        for name, owner, verification in expected:
            scenario = next(
                row for row in host_gate.SELECTION_SCENARIOS if row.name == name
            )
            packet = surface.task_evidence(scenario.prompt)
            assert packet["ownership"]["candidate"] is not None
            assert packet["verification"]["selected"] is not None
            assert packet["ownership"]["candidate"]["path"] == owner
            assert packet["verification"]["selected"]["path"] == verification
        ambiguous = surface.task_evidence(host_gate.SELECTION_SCENARIOS[1].prompt)
        assert ambiguous["ownership"]["basis"] == "exact-import-owner"
        assert ambiguous["ownership"]["owner"] is not None
        assert ambiguous["ownership"]["owner"]["path"] == "src/checkout/pricing.py"
    finally:
        surface.close()


def test_typescript_ambiguous_owner_resolves_in_ts_only_fixture(
    tmp_path: Path,
) -> None:
    from hashmarks.mcp_surface import HashmarksMcpSurface

    # TypeScript scenarios run against a TS-only fixture, like the Python
    # scenarios run against a Python-only fixture.
    ts_root = tmp_path / "ts-fixture"
    ts_root.mkdir()
    ts_ambiguous = next(
        row for row in host_gate.SELECTION_SCENARIOS if row.name == "ts-ambiguous-owner"
    )
    host_gate._write_selection_fixture(ts_root, ts_ambiguous)
    ts_surface = HashmarksMcpSurface(str(ts_root), state_dir=str(ts_root / "state"))
    try:
        ts_packet = ts_surface.task_evidence(ts_ambiguous.prompt)
        assert ts_packet["ownership"]["owner"] is not None
        assert ts_packet["ownership"]["owner"]["path"] == "src/checkout/pricing.ts"
        assert ts_packet["verification"]["selected"] is not None
        assert ts_packet["verification"]["selected"]["path"] == "tests/checkout.test.ts"
    finally:
        ts_surface.close()


def test_selection_result_keeps_native_calls_and_validates_hashmarks() -> None:
    scenario = host_gate.SELECTION_SCENARIOS[0]
    events = [
        _tool_event("grep", {"matches": 2}),
        _tool_event(
            "hashmarks_task_evidence",
            {"schema": host_gate.SELECTION_RESPONSE_SCHEMAS["hashmarks_task_evidence"]},
        ),
        {
            "type": "text",
            "part": {"text": "src/checkout/pricing.py tests/test_checkout.py"},
        },
    ]
    result = host_gate._selection_result(events, scenario)
    assert [row["tool"] for row in result["tool_calls"]] == [
        "grep",
        "hashmarks_task_evidence",
    ]
    assert result["task_evidence_invoked"] is True
    assert all(result["expected_paths_mentioned"].values())
    with pytest.raises(host_gate.HostGateError, match="unexpected schema"):
        host_gate._selection_result(
            [_tool_event("hashmarks_task_evidence", {"unexpected": True})], scenario
        )
    failed = _tool_event("hashmarks_task_evidence", {})
    assert_object(assert_object(failed["part"])["state"])["status"] = "error"
    with pytest.raises(host_gate.HostGateError, match="did not complete"):
        host_gate._selection_result([failed], scenario)


def test_selection_result_distinguishes_code_mode_sites_from_invocations() -> None:
    scenario = host_gate.SELECTION_SCENARIOS[0]
    execute = {
        "type": "tool_use",
        "part": {
            "type": "tool",
            "tool": "execute",
            "state": {
                "status": "completed",
                "input": {
                    "code": "return await tools.hashmarks.task_evidence({task: 'x'});"
                },
                "output": "{}",
            },
        },
    }
    result = host_gate._selection_result([execute], scenario)
    assert result["hashmarks_invoked"] is None
    assert result["hashmarks_execute_call_sites"] == ["task_evidence"]
    assert result["task_evidence_invoked"] is None
    state = assert_object(assert_object(execute["part"])["state"])
    state["input"] = {
        "code": "return 'tools.hashmarks.task_evidence()'; // tools.hashmarks.find()"
    }
    quoted = host_gate._selection_result([execute], scenario)
    assert quoted["hashmarks_execute_call_sites"] == []
    assert quoted["task_evidence_invoked"] is False
    state["input"] = {"code": "tools.hashmarks.task_evidence("}
    assert host_gate._selection_result([execute], scenario)["hashmarks_invoked"] is None
    state["status"] = "error"
    with pytest.raises(host_gate.HostGateError, match="did not complete"):
        host_gate._selection_result([execute], scenario)
    # A namespace search alone is not an invocation.
    search_only = {
        "type": "tool_use",
        "part": {
            "type": "tool",
            "tool": "execute",
            "state": {
                "status": "completed",
                "input": {"code": "return await search({namespace: 'hashmarks'});"},
                "output": "{}",
            },
        },
    }
    assert (
        host_gate._selection_result([search_only], scenario)["hashmarks_invoked"]
        is False
    )


def test_selection_error_distinguishes_provider_from_host_failure() -> None:
    provider_error = {
        "type": "error",
        "error": {
            "name": "APIError",
            "data": {"message": "User not found.", "statusCode": 401},
        },
    }
    assert host_gate._selection_error([provider_error]) == (
        "ENVIRONMENT_BLOCKED",
        "User not found.",
    )
    host_error = {
        "type": "error",
        "error": {"name": "ToolError", "data": {"message": "tool failed"}},
    }
    assert host_gate._selection_error([host_error]) == ("FAIL", "tool failed")


def test_selection_receipt_binds_fixture_runner_and_installed_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    executable = tmp_path / "hashmarks"
    executable.write_text("entrypoint", encoding="utf-8")
    monkeypatch.setattr(host_gate, "_selection_executable", lambda *_args: executable)
    monkeypatch.setattr(
        host_gate,
        "_opencode_model_catalog",
        lambda *_args, **_kwargs: {"status": "captured", "tools": [{"name": "find"}]},
    )
    monkeypatch.setattr(
        host_gate,
        "_installed_hashmarks_source",
        lambda *_args: {"path": "/installed/mcp_server.py", "sha256": "source-digest"},
    )
    monkeypatch.setattr(
        host_gate,
        "_run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            [], 0, "opencode 1.18.34\n", ""
        ),
    )
    receipt = host_gate._selection_diagnostic(
        Namespace(
            opencode="opencode",
            model=None,
            catalog_only=True,
            receipt=str(tmp_path / "receipt.json"),
        ),
        ROOT,
    )
    assert receipt["fixture_sha256"] == host_gate._selection_fixture_identity()
    assert receipt["runner_sha256"] == host_gate._sha256(SCRIPT)
    assert receipt["hashmarks_executable_sha256"] == host_gate._sha256(executable)
    assert receipt["hashmarks_mcp_source"]["sha256"] == "source-digest"
    assert len(receipt["catalog_sha256"]) == 64


def test_selection_trial_keeps_provider_error_unmeasured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        host_gate,
        "_configure_opencode_mcp",
        lambda *_args, **_kwargs: ("opencode.json", {}),
    )
    error = {
        "type": "error",
        "error": {
            "name": "APIError",
            "data": {"message": "User not found.", "statusCode": 401},
        },
    }
    monkeypatch.setattr(
        host_gate,
        "_opencode_run",
        lambda *_args, **_kwargs: subprocess.CompletedProcess(
            [], 1, json.dumps(error) + "\n", ""
        ),
    )
    result = host_gate._selection_trial(
        Namespace(opencode="opencode", model="provider/model"),
        tmp_path / "hashmarks",
        tmp_path,
        tmp_path / "receipt.json",
        host_gate.SELECTION_SCENARIOS[0],
        0,
    )
    assert result["trial_status"] == "ENVIRONMENT_BLOCKED"
    assert result["semantic_outcome"] == "unavailable"
    assert result["tool_calls"] == []
    assert Path(result["event_log"]).is_file()


def test_catalog_rows_selects_actual_tool_bearing_model_request() -> None:
    probe = CatalogProbe()
    probe.receive({"messages": []})
    function = {
        "name": "hashmarks_task_evidence",
        "description": "task",
        "parameters": {"required": ["task"]},
    }
    assert probe.receive({"tools": [{"function": function}]}) is None
    assert probe.complete and probe.rows == [function]


def _search_request() -> tuple[CatalogProbe, str]:
    probe = CatalogProbe()
    stream = probe.receive(
        {"stream": True, "tools": [{"function": {"name": "execute"}}]}
    )
    assert stream is not None
    first = json.loads(stream.splitlines()[0].removeprefix(b"data: "))
    call = first["choices"][0]["delta"]["tool_calls"][0]
    assert call["function"]["name"] == "execute"
    assert "search(" in json.loads(call["function"]["arguments"])["code"]
    return probe, call["id"]


def test_catalog_records_the_discovered_signature_only_after_a_matching_reply() -> None:
    probe, request = _search_request()
    tool = {
        "path": "tools.hashmarks.find",
        "description": "Locate a symbol",
        "signature": "tools.hashmarks.find({query: string}): Promise<{}>",
    }
    content = json.dumps({"items": [tool], "remaining": 0, "next": None})
    probe.receive(
        {
            "messages": [
                {"role": "assistant", "tool_call_id": request, "content": content},
                {"role": "tool", "tool_call_id": "unrelated", "content": content},
            ]
        }
    )
    assert not probe.complete and not probe.rows
    probe.receive(
        {"messages": [{"role": "tool", "tool_call_id": request, "content": content}]}
    )
    assert probe.complete
    assert probe.rows == [{"name": "hashmarks_find", **tool}]


@pytest.mark.parametrize(
    "output",
    [
        "tool search failed",
        '{"items":[],"remaining":1,"next":{"offset":10}}',
        '{"items":[{"path":"tools.hashmarks.find","signature":"other()","description":"wrong"}],"remaining":0,"next":null}',
    ],
)
def test_failed_or_partial_discovery_cannot_prove_a_catalog(output: str) -> None:
    probe, request = _search_request()
    probe.receive(
        {"messages": [{"role": "tool", "tool_call_id": request, "content": output}]}
    )
    assert probe.error and not probe.complete and not probe.rows


def test_main_resolves_repository_root_for_diagnostic(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    roots = []

    def fake_diagnostic(args: Namespace, project_root: Path) -> dict[str, object]:
        roots.append(project_root)
        return {
            "schema": "hashmarks.opencode-selection-diagnostic.v1",
            "status": "CATALOG_ONLY",
        }

    monkeypatch.setattr(host_gate, "_selection_diagnostic", fake_diagnostic)
    receipt = tmp_path / "receipt.json"
    assert (
        host_gate.main(
            ["--selection-diagnostic", "--catalog-only", "--receipt", str(receipt)]
        )
        == 0
    )
    assert roots == [ROOT]
    assert json.loads(receipt.read_text())["status"] == "CATALOG_ONLY"


def test_selection_stops_after_model_environment_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = []

    def fake_trial(*args: object, **kwargs: object) -> dict[str, object]:
        calls.append((args, kwargs))
        return {"trial_status": "ENVIRONMENT_BLOCKED"}

    monkeypatch.setattr(host_gate, "_selection_trial", fake_trial)
    status, rows = host_gate._selection_trials(
        Namespace(opencode="opencode", model="provider/model", repeats=2),
        tmp_path / "hashmarks",
        tmp_path,
        tmp_path / "receipt.json",
    )
    assert status == "ENVIRONMENT_BLOCKED"
    assert len(calls) == len(rows) == 1
    # The Hashmarks arm runs first so a provider outage still measures it.
    assert calls[0][1]["arm"] == "hashmarks"


def test_selection_trials_interleave_paired_arms(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = []

    def fake_trial(*args: object, **kwargs: object) -> dict[str, object]:
        calls.append(kwargs["arm"])
        return {"trial_status": "OBSERVED", "arm": kwargs["arm"]}

    monkeypatch.setattr(host_gate, "_selection_trial", fake_trial)
    status, rows = host_gate._selection_trials(
        Namespace(opencode="opencode", model="provider/model", repeats=1),
        tmp_path / "hashmarks",
        tmp_path,
        tmp_path / "receipt.json",
    )
    assert status == "OBSERVED"
    assert calls == ["hashmarks", "control"] * len(host_gate.SELECTION_SCENARIOS)
    assert len(rows) == 2 * len(host_gate.SELECTION_SCENARIOS)


def test_selection_summary_pairs_arms_and_preserves_unknown_tokens() -> None:
    results = [
        {
            "arm": "hashmarks",
            "scenario": "unresolved-task",
            "repeat": 0,
            "trial_status": "OBSERVED",
            "hashmarks_invoked": True,
            "duration_seconds": 10.0,
            "expected_paths_mentioned": {"src/checkout/pricing.py": True},
            # Host rows are cumulative; only the final row counts.
            "native_token_rows": [{"input": 3, "output": 1}, {"input": 5, "output": 2}],
        },
        {
            "arm": "control",
            "scenario": "unresolved-task",
            "repeat": 0,
            "trial_status": "OBSERVED",
            "hashmarks_invoked": False,
            "duration_seconds": 14.0,
            "expected_paths_mentioned": {"src/checkout/pricing.py": False},
            "native_token_rows": [],
        },
        {
            "arm": "control",
            "scenario": "orientation",
            "repeat": 0,
            "trial_status": "FAIL",
            "duration_seconds": 1.0,
        },
    ]
    summary = host_gate._selection_summary(results)
    assert summary["arms"]["hashmarks"]["adoption_rate"] == 1.0
    assert summary["arms"]["hashmarks"]["token_totals"] == {"input": 5, "output": 2}
    assert summary["arms"]["control"]["observed"] == 1
    assert summary["arms"]["control"]["token_rows_present"] is False
    assert summary["arms"]["control"]["token_totals"] == {}
    assert summary["valid_pairs"] == 1
    pair = summary["pairs"][0]
    assert pair["valid"] is True
    assert pair["duration_delta_seconds"] == 4.0
    assert pair["hashmarks_expected_all_mentioned"] is True
    assert pair["control_expected_all_mentioned"] is False


def test_control_config_registers_no_mcp_server(tmp_path: Path) -> None:
    path = host_gate._write_opencode_control_config(tmp_path)
    config = json.loads(path.read_text())
    assert "mcp" not in config
    assert config["$schema"] == "https://opencode.ai/config.json"


def test_selection_trial_control_arm_rejects_hashmarks_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        host_gate,
        "_configure_opencode_control",
        lambda *_args, **_kwargs: {},
    )
    monkeypatch.setattr(
        host_gate,
        "_opencode_run",
        lambda *_args, **_kwargs: subprocess.CompletedProcess(
            [],
            0,
            json.dumps(
                _tool_event(
                    "hashmarks_find",
                    {"schema": host_gate.SELECTION_RESPONSE_SCHEMAS["hashmarks_find"]},
                )
            )
            + "\n",
            "",
        ),
    )
    result = host_gate._selection_trial(
        Namespace(opencode="opencode", model="provider/model"),
        tmp_path / "hashmarks",
        tmp_path,
        tmp_path / "receipt.json",
        host_gate.SELECTION_SCENARIOS[3],
        0,
        arm="control",
    )
    assert result["trial_status"] == "FAIL"
    assert result["arm"] == "control"
    assert "contaminated" in str(result["host_error"])


def test_selection_timeout_keeps_partial_event_log_as_incomplete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        host_gate,
        "_configure_opencode_mcp",
        lambda *_args, **_kwargs: ("opencode.json", {}),
    )

    def timed_out(*_args: object, **_kwargs: object) -> None:
        raise subprocess.TimeoutExpired(
            ["opencode", "run"], 120, output=b'{"type":"text"}\n'
        )

    monkeypatch.setattr(host_gate, "_opencode_run", timed_out)
    result = host_gate._selection_trial(
        Namespace(opencode="opencode", model="provider/model"),
        tmp_path / "hashmarks",
        tmp_path,
        tmp_path / "receipt.json",
        host_gate.SELECTION_SCENARIOS[0],
        0,
    )
    assert result["semantic_outcome"] == "incomplete"
    assert result["trial_status"] == "INCOMPLETE"
    assert result["host_error"] == "OpenCode model call timed out"
    assert Path(result["event_log"]).read_text() == '{"type":"text"}\n'


def test_main_retains_environment_blocked_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        host_gate,
        "_selection_diagnostic",
        lambda *_args: {
            "schema": "hashmarks.opencode-selection-diagnostic.v1",
            "status": "ENVIRONMENT_BLOCKED",
            "results": [],
        },
    )
    receipt = tmp_path / "blocked.json"
    assert host_gate.main(["--selection-diagnostic", "--receipt", str(receipt)]) == 2
    assert json.loads(receipt.read_text())["status"] == "ENVIRONMENT_BLOCKED"


@pytest.mark.parametrize("status", ["FAIL", "INCOMPLETE"])
def test_main_does_not_accept_failed_or_incomplete_selection(
    status: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        host_gate,
        "_selection_diagnostic",
        lambda *_args: {
            "schema": "hashmarks.opencode-selection-diagnostic.v1",
            "status": status,
        },
    )
    receipt = tmp_path / "failed.json"
    assert host_gate.main(["--selection-diagnostic", "--receipt", str(receipt)]) == 1
    assert json.loads(receipt.read_text())["status"] == status


def test_host_gate_runs_both_protocol_phases_and_binds_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / "opencode.json").write_text("{}\n", encoding="utf-8")
    receipt_path = tmp_path / "receipts" / "gate.json"
    args = Namespace(
        opencode="opencode",
        uv="uv",
        python="3.14",
        receipt=str(receipt_path),
    )
    monkeypatch.setattr(host_gate.shutil, "which", lambda _name: "/bin/opencode")

    def fake_run(
        argv: list[str],
        *,
        cwd: Path,
        env: dict[str, str] | None = None,
        timeout: int = 600,
    ) -> subprocess.CompletedProcess[str]:
        del cwd, env, timeout
        if argv == ["opencode", "--version"]:
            return subprocess.CompletedProcess(argv, 0, "opencode 2.0.4\n", "")
        if argv[:2] == ["uv", "build"]:
            build_dir = Path(argv[argv.index("--out-dir") + 1])
            (build_dir / "hashmarks-1.0.0-py3-none-any.whl").write_bytes(b"wheel")
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(host_gate, "_run", fake_run)
    monkeypatch.setattr(
        host_gate,
        "_package_versions",
        lambda _python: {"hashmarks": "1.0.0", "mcp": "1.0"},
    )
    monkeypatch.setattr(
        host_gate,
        "installed_mcp_contract",
        lambda *_args, **_kwargs: {
            "schema": "hashmarks.mcp-contract.v1",
            "contract_identity": "sha256:" + "a" * 64,
            "server_version": "1.0.0",
            "tools": list(host_gate.MCP_WORKFLOW_HOST_QUALIFICATION_TOOLS),
        },
    )
    registration_env = {"QUALIFICATION": "opencode"}
    monkeypatch.setattr(
        host_gate,
        "_configure_opencode_mcp",
        lambda *args, **kwargs: (
            "opencode.json",
            registration_env,
        ),
    )
    phase1_events = [
        _tool_event(
            "hashmarks_repository_context",
            {"schema": "hashmarks.repository-capsule.v1", "generation": 1},
        ),
        _tool_event(
            "hashmarks_find",
            {
                "schema": "hashmarks.find.v2",
                "results": [{"path": host_gate.CHANGED_PATH}],
            },
        ),
        _tool_event(
            "hashmarks_task_evidence",
            {
                "schema": host_gate.SELECTION_RESPONSE_SCHEMAS[
                    "hashmarks_task_evidence"
                ],
                "ownership": {
                    "status": "resolved",
                    "owner": {"path": host_gate.CHANGED_PATH},
                },
                "evidence_receipt": {
                    "codemap_generation": 1,
                    "evidence_identity": "sha256:evidence",
                },
            },
        ),
        _tool_event(
            "hashmarks_change_impact",
            {"schema": "hashmarks.task-change-impact.v1"},
        ),
    ]
    phase2_events = [
        _tool_event(
            "hashmarks_post_change",
            {
                "schema": "hashmarks.task-post-change-delta.v2",
                "change": "changed",
                "generation_before": 1,
                "generation_after": 2,
                "invalidated": [host_gate.CHANGED_PATH],
                "path_changes": [{"path": host_gate.CHANGED_PATH, "state": "changed"}],
            },
        ),
        _tool_event(
            "hashmarks_repository_context",
            {"schema": "hashmarks.repository-capsule.v1", "generation": 2},
        ),
    ]
    calls = []

    def fake_opencode_run(
        opencode: object,
        *,
        repo: Path,
        prompt: str,
        env: dict[str, str],
        session_id: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        del opencode, repo, prompt
        calls.append((env, session_id))
        events = phase1_events if session_id is None else phase2_events
        return subprocess.CompletedProcess(
            [], 0, "\n".join(json.dumps(event) for event in events) + "\n", ""
        )

    monkeypatch.setattr(host_gate, "_opencode_run", fake_opencode_run)

    receipt = host_gate._host_gate(args, project)

    assert receipt["status"] == "PASS"
    assert receipt["host"] == {"name": "opencode", "version": "opencode 2.0.4"}
    assert "mcp_list" not in receipt
    assert receipt["model_authority"] == "opencode-native-config"
    assert receipt["mcp_contract"]["schema"] == "hashmarks.mcp-contract.v1"
    assert receipt["mcp_contract"]["server_version"] == "1.0.0"
    assert "model" not in receipt
    assert receipt["phase1"]["generation"] == 1
    assert receipt["phase2"]["generation_after"] == 2
    assert receipt["phase2"]["change"] == "changed"
    assert "status" not in receipt["phase2"]
    assert calls == [(registration_env, None), (registration_env, "ses_123")]
    assert Path(receipt["logs"]["phase1"]["path"]).is_file()
    assert Path(receipt["logs"]["phase2"]["path"]).is_file()


def test_selection_single_arm_uses_true_median_and_preserves_partial_metrics() -> None:
    base = {"arm": "hashmarks", "scenario": "orientation", "trial_status": "OBSERVED"}
    summary = host_gate._selection_summary(
        [
            {
                **base,
                "duration_seconds": 2,
                "repeat": 0,
                "hashmarks_invoked": True,
                "native_token_rows": [{"input": 50}],
            },
            {**base, "duration_seconds": 8, "repeat": 1, "hashmarks_invoked": None},
        ],
        arms=("hashmarks",),
    )
    assert summary["design"]["arms"] == ["hashmarks"]
    assert summary["pairs"] == []
    assert "control" not in summary["arms"]
    arm = summary["arms"]["hashmarks"]
    assert arm["median_duration_seconds"] == 5
    assert arm["adoption_rate"] is None
    assert arm["hashmarks_invocation_unknown"] == 1
    assert arm["token_totals"] == {}


def test_project_check_rejects_wrong_command_and_inherited_control_without_raw_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = {
        "mcp": {"hashmarks": {"type": "local", "command": ["other", "mcp"]}},
        "unrelated": "private-value",
    }
    monkeypatch.setattr(
        host_gate,
        "_run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            [], 0, json.dumps(config), ""
        ),
    )
    with pytest.raises(host_gate.HostGateError, match="repo-local") as failure:
        host_gate._configure_opencode_mcp(
            "opencode", repo=tmp_path, hashmarks=tmp_path / "hashmarks"
        )
    assert "private-value" not in str(failure.value)
    with pytest.raises(host_gate.HostGateError, match="control arm"):
        host_gate._configure_opencode_control("opencode", repo=tmp_path)
