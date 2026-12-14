"""Bound the real-request benchmark and its cross-commit evidence comparison."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import cast

from benchmarks import navigation_profile_e2e as bench
from benchmarks import navigation_profile_e2e_pair as pair


def _packet() -> dict[str, object]:
    families: dict[str, object] = {
        family: {"observed_groups": 0, "groups": []}
        for family in bench.OVERLAP_EVIDENCE_FAMILIES
    }
    families["python_defaults"] = {
        "observed_groups": 10,
        "groups": [
            {
                "key": "timeout",
                "site_count": 2,
                "sites": [{"path": "a.py", "line": 1, "name": "TIMEOUT"}],
            }
        ],
        "next_cursor": "3.1",
    }
    return {
        "repository_identity": "sha256:test-repository",
        "selection": {"selected_count": 0},
        "summary": {"file_count": 0},
        "targets": [],
        "negative_evidence_admissible": False,
        "overlap": {
            "scope": "scoped-files",
            "bounds": {"files": 256, "groups_per_family": 8},
            "files_observed": 2,
            "files_skipped": 0,
            "skip_reasons": {},
            "more_files": False,
            "body_limit_count": 0,
            "body_shape_exclusions": {},
            "invalid_symbol_span_count": 0,
            "negative_evidence_admissible": False,
            "cursor_prefix": "o1.dummy.",
            **families,
        },
    }


def _overlap(packet: dict[str, object]) -> dict[str, object]:
    return cast("dict[str, object]", packet["overlap"])


def test_fingerprint_ignores_bound_cursor_digest_but_not_visible_groups() -> None:
    original = _packet()
    same = deepcopy(original)
    same["evidence_identity"] = "sha256:another-producer"
    _overlap(same)["cursor_prefix"] = "o1.changed."
    assert bench.public_shape(original) == bench.public_shape(same)
    changed = deepcopy(original)
    family = cast("dict[str, object]", _overlap(changed)["python_defaults"])
    groups = cast("list[dict[str, object]]", family["groups"])
    groups[0]["key"] = "different"
    assert bench._digest(bench.public_shape(original)) != bench._digest(
        bench.public_shape(changed)
    )


def test_group_cursor_is_joined_and_pagination_stops() -> None:
    first = _packet()
    cursor, family = bench._next_group_cursor(first)
    assert cursor == "o1.dummy.3.1"
    assert family == "python_defaults"
    second = deepcopy(first)
    del cast("dict[str, object]", _overlap(second)["python_defaults"])["next_cursor"]
    observed: list[str] = []

    def reply(received: str) -> object:
        observed.append(received)
        return second

    result = bench._continue_groups(reply, first, 3)
    assert observed == [cursor]
    assert result["continuation_count"] == 1
    assert result["continuation_truncated"] is False


def test_cross_commit_parity_does_not_consider_implementation_identity() -> None:
    template: dict[str, object] = {
        "cpu_affinity": [0, 1],
        "scope": "classification_engine",
        "limit": 5,
        "overlap_file_limit": 128,
        "replays": 4,
        "page_cap": 8,
        "workspace_commit": "consumer-commit",
        "result": {
            "first_packet_shape_sha256": "first",
            "wide_packet_shape_sha256": "wide",
            "continued_page_shape_sha256": [],
            "continuation_count": 0,
            "continuation_truncated": False,
            "continuation_family": "no-group-continuation",
            "observed_groups": {"python_defaults": 0},
            "files_observed": 0,
            "files_skipped": 0,
        },
    }
    alternate = deepcopy(template)
    alternate["implementation_commit"] = "different-commit"
    assert pair._parity([template, alternate]) == []
    result = cast("dict[str, object]", alternate["result"])
    counts = cast("dict[str, int]", result["observed_groups"])
    counts["python_defaults"] = 1
    assert pair._parity([template, alternate])


def test_full_navigation_capture_on_small_real_files(tmp_path: Path) -> None:
    workspace = tmp_path / "consumer"
    source_dir = workspace / "src"
    source_dir.mkdir(parents=True)
    for number in range(2):
        content = "".join(f"TIMEOUT_{index:02d} = {index}\n" for index in range(11))
        content += f"def calculate_{number}(value):\n    return value * 2\n"
        (source_dir / f"settings_{number}.py").write_text(content, encoding="utf-8")
    result = bench.run_capture(
        workspace, scope="src", limit=1, file_limit=2, replays=1, page_cap=3
    )
    assert result["files_observed"] == 2
    counts = cast("dict[str, int]", result["observed_groups"])
    assert counts["python_defaults"] == 11
    assert result["replay_count"] == 1
    assert result["continuation_count"] == 1
    assert result["first_packet_shape_sha256"]
    assert not (workspace / ".hashmarks").exists()
