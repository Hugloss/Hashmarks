"""Qualification for the optional, source-safe warm-navigation CPU profiler."""

from __future__ import annotations

import cProfile
import json
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from benchmarks import navigation_profile_cpu as cpu


def test_only_hashmarks_code_paths_can_enter_hot_function_receipt(
    tmp_path: Path,
) -> None:
    root = tmp_path / "checkout" / "hashmarks"
    owner = root / "codemap" / "navigation_overlap.py"
    external = tmp_path / "private-consumer" / "secret_source.py"
    assert cpu._owned_module(str(owner), root) == "codemap/navigation_overlap.py"
    assert cpu._owned_module(str(external), root) is None
    assert cpu._owned_module("<built-in method open>", root) is None
    assert cpu._owned_module(str(root / ".." / "secret.py"), root) is None
    assert cpu._owner_bucket(None) == "external_stdlib_or_native"
    assert cpu._owner_bucket("codemap/source_member_reuse.py") == (
        "source_qualification"
    )
    for module in (
        "codemap/python_exports.py",
        "codemap/python_binding_scope.py",
        "codemap/python_bindings.py",
        "codemap/python_call_bindings.py",
    ):
        assert cpu._owner_bucket(module) == "python_binding_observation"


def test_cpu_profile_summarizes_exclusive_owners_and_nonadditive_anchors(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    root = tmp_path / "repo" / "hashmarks"
    private = tmp_path / "private-source" / "secret.py"
    rows = {
        (str(root / "codemap" / "indexing_lifecycle.py"), 1234, "sync"): (
            2,
            2,
            0.02,
            0.08,
            {},
        ),
        (str(root / "codemap" / "navigation_overlap.py"), 10, "navigation_overlap"): (
            2,
            2,
            0.04,
            0.10,
            {},
        ),
        (str(root / "codemap" / "python_exports.py"), 13, "_binding_writes"): (
            2,
            2,
            0.05,
            0.07,
            {},
        ),
        (str(private), 1, "SECRET_CONSUMER_NAME"): (2, 2, 0.03, 0.03, {}),
    }
    monkeypatch.setattr(
        cpu.pstats, "Stats", lambda _profile: SimpleNamespace(stats=rows)
    )
    report = cpu.summarize_profile(
        cProfile.Profile(), package_root=root, requests=2, top=5
    )
    buckets = cast(
        "dict[str, float]", report["exclusive_cpu_by_code_owner_ms_per_request"]
    )
    assert buckets["index_lifecycle_and_store"] == 10.0
    assert buckets["overlap_derived_evidence"] == 20.0
    assert buckets["python_binding_observation"] == 25.0
    assert buckets["external_stdlib_or_native"] == 15.0
    anchors = cast("dict[str, dict[str, object]]", report["inclusive_root_calls"])
    assert anchors["index_sync"] == {
        "calls": 2,
        "inclusive_cpu_ms_per_request": 40.0,
    }
    serialized = json.dumps(report)
    assert str(private) not in serialized
    assert "SECRET_CONSUMER_NAME" not in serialized
    assert str(root) not in serialized


def test_profile_requires_positive_bounded_receipt(tmp_path: Path) -> None:
    profiler = cProfile.Profile()
    with pytest.raises(ValueError, match="requests"):
        cpu.summarize_profile(profiler, package_root=tmp_path, requests=0, top=10)
    with pytest.raises(ValueError, match="top"):
        cpu.summarize_profile(profiler, package_root=tmp_path, requests=1, top=101)


def test_profiled_navigation_replays_complete_public_request(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "private-consumer"
    root = workspace / "src"
    root.mkdir(parents=True)
    for index in range(2):
        (root / f"secret_{index}.py").write_text(
            "DEFAULT_TIMEOUT = 30\n"
            f"def special_{index}(value: int) -> int:\n"
            "    return value * DEFAULT_TIMEOUT\n",
            encoding="utf-8",
        )
    report = cpu.run_capture(
        workspace, scope="src", limit=1, file_limit=2, requests=2, top=10
    )
    assert report["profiled_requests_qualified"] == 2
    assert report["public_shape_sha256"]
    assert cast("float", report["profiled_median_process_cpu_ms"]) > 0
    profile = cast("dict[str, object]", report["profile"])
    assert profile["requests"] == 2
    assert cast("list[object]", profile["top_hashmarks_functions"])
    # Private paths and source strings cannot leave this benchmark.
    serialized = json.dumps(report)
    assert "secret_0.py" not in serialized
    assert "DEFAULT_TIMEOUT" not in serialized
    assert str(workspace) not in serialized
    assert not (workspace / ".hashmarks").exists()
