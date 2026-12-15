"""Qualification for the optional, source-safe cold navigation CPU diagnostic."""

from __future__ import annotations

import json
from pathlib import Path
from typing import cast

import pytest

from benchmarks import navigation_profile_cold_cpu as cold


def _private_workspace(tmp_path: Path) -> Path:
    workspace = tmp_path / "private-consumer-CANARY"
    root = workspace / "src"
    root.mkdir(parents=True)
    for index in range(2):
        (root / f"private_canary_{index}.py").write_text(
            "SECRET_SOURCE_CANARY = 44\n"
            f"def special_{index}(value: int) -> int:\n"
            "    return value * SECRET_SOURCE_CANARY\n",
            encoding="utf-8",
        )
    return workspace


def test_first_request_is_profiled_before_warm_reuse_without_source_leak(
    tmp_path: Path,
) -> None:
    workspace = _private_workspace(tmp_path)
    report = cold.run_capture(
        workspace, scope="src", limit=1, file_limit=2, warm_replays=2, top=10
    )
    assert report["qualified"] is True
    assert len(cast("str", report["public_shape_sha256"])) == 64
    assert cast("float", report["preindex_sync_wall_ms"]) >= 0
    first = cast("dict[str, object]", report["first_postindex_request"])
    warm = cast("dict[str, object]", report["warm_replays"])
    assert first["profiled_requests_qualified"] == 1
    assert warm["profiled_requests_qualified"] == 2
    assert cast("float", first["profiled_median_process_cpu_ms"]) > 0
    assert cast("float", warm["profiled_median_process_cpu_ms"]) > 0
    first_roots = cast(
        "dict[str, dict[str, object]]",
        cast("dict[str, object]", first["profile"])["inclusive_root_calls"],
    )
    warm_roots = cast(
        "dict[str, dict[str, object]]",
        cast("dict[str, object]", warm["profile"])["inclusive_root_calls"],
    )
    # A previous unprofiled warm-up would hide the real cold request.
    assert first_roots["full_navigation_profile"]["calls"] == 1
    assert warm_roots["full_navigation_profile"]["calls"] == 2
    serialized = json.dumps(report)
    for source_secret in (
        "private-consumer-CANARY",
        "private_canary",
        "SECRET_SOURCE_CANARY",
        str(workspace),
    ):
        assert source_secret not in serialized
    assert not (workspace / ".hashmarks").exists()


def test_public_evidence_mismatch_rejects_profile(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    workspace = _private_workspace(tmp_path)
    outputs = iter(("a" * 64, "b" * 64))
    monkeypatch.setattr(cold, "_digest", lambda _packet: next(outputs))
    with pytest.raises(ValueError, match="public evidence changed"):
        cold.run_capture(
            workspace, scope="src", limit=1, file_limit=2, warm_replays=1, top=10
        )


@pytest.mark.parametrize(
    ("warm_replays", "top"),
    [(0, 10), (1, 0), (1, 101)],
)
def test_invalid_diagnostic_budgets_fail_before_indexing(
    tmp_path: Path, warm_replays: int, top: int
) -> None:
    with pytest.raises(ValueError, match="warm_replays"):
        cold.run_capture(
            tmp_path,
            scope="src",
            limit=1,
            file_limit=2,
            warm_replays=warm_replays,
            top=top,
        )


def test_request_profiler_rejects_empty_or_unbounded_rings(tmp_path: Path) -> None:
    for count, top in ((0, 10), (1, 0), (1, 101)):
        with pytest.raises(ValueError, match="count"):
            cold._profile_requests(
                lambda: object(),
                package_root=tmp_path,
                count=count,
                top=top,
                expected_shape=None,
            )
