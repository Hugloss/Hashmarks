"""Bound the real-request benchmark and its cross-commit evidence comparison."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import cast

import pytest

from benchmarks import navigation_profile_e2e as bench
from benchmarks import navigation_profile_e2e_pair as pair
from hashmarks.codemap import CodeMap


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
        "schema": "navigation-profile.v1",
        "provider": "hashmarks",
        "parser_provenance": {"python_grammar": "3.13"},
        "repository_identity": "sha256:test-repository",
        "bounds": {"overlap": True},
        "coverage": {"excluded_files": {}, "completeness": "partial"},
        "selection": {"selected_count": 1},
        "summary": {"file_count": 1},
        "targets": [
            {
                "target": "src/a.py::compute",
                "dimensions": {"context_lines": 12},
                "coverage": {"call_analysis": "bounded-static"},
                "verification_paths": ["tests/test_a.py"],
                "file": {"bytes": 42, "lines": 3},
            }
        ],
        "freshness": {"state": "current", "stale": False, "basis": "explicit-sync"},
        "negative_evidence_admissible": False,
        "execution_effect": "none",
        "overlap": {
            "scope": "scoped-files",
            "scanned_path_range": ["src/a.py", "src/b.py"],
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
    same["provider_implementation_identity"] = "different-implementation"
    same["measurement_configuration_identity"] = "new-binding"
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


def test_wide_preview_must_observe_the_same_repository_as_the_first_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def profile(**options: object) -> dict[str, object]:
        packet = _packet()
        # No later cursor request can expose this change of source.
        del cast("dict[str, object]", _overlap(packet)["python_defaults"])[
            "next_cursor"
        ]
        if options["overlap_preview"] == "wide":
            packet["repository_identity"] = "sha256:different-repository"
        return packet

    workspace = tmp_path / "consumer"
    workspace.mkdir()
    with CodeMap(
        workspace, state_dir=tmp_path / "state", artifact_db=tmp_path / "artifacts.db"
    ) as cm:
        monkeypatch.setattr(cm.structure, "navigation_profile", profile)
        with pytest.raises(ValueError, match="repository source identity drifted"):
            bench._run_requests(
                cm, scope="src", limit=1, file_limit=2, replays=1, page_cap=1
            )


def test_matching_missing_repository_identities_cannot_qualify() -> None:
    packet = _packet()
    del packet["repository_identity"]
    with pytest.raises(ValueError, match="repository identity"):
        bench._check_request(packet)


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
            "site_continued_page_shape_sha256": [],
            "site_continuation_count": 0,
            "site_continuation_truncated": False,
            "site_continuation_family": "no-site-continuation",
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
    serialized = json.dumps(result)
    assert "scanned_path_range" not in serialized
    assert "settings_0.py" not in serialized
    assert "settings_1.py" not in serialized
    assert not (workspace / ".hashmarks").exists()


def test_public_shape_rejects_all_disclosed_target_and_coverage_regressions() -> None:
    original = _packet()
    expected = bench._digest(bench.public_shape(original))
    for mutation in (
        ("context_lines", 13),
        ("call_analysis", "unavailable"),
        ("verification_path", "tests/wrong.py"),
        ("file_bytes", 43),
        ("repository_coverage", "incorrect"),
        ("scanned_path_range", ["src/a.py", "src/c.py"]),
        ("continuation_boundary", "3.2"),
    ):
        changed = deepcopy(original)
        targets = cast("list[dict[str, object]]", changed["targets"])
        target = targets[0]
        if mutation[0] == "context_lines":
            cast("dict[str, object]", target["dimensions"])["context_lines"] = mutation[
                1
            ]
        elif mutation[0] == "call_analysis":
            cast("dict[str, object]", target["coverage"])["call_analysis"] = mutation[1]
        elif mutation[0] == "verification_path":
            target["verification_paths"] = [mutation[1]]
        elif mutation[0] == "file_bytes":
            cast("dict[str, object]", target["file"])["bytes"] = mutation[1]
        elif mutation[0] == "repository_coverage":
            cast("dict[str, object]", changed["coverage"])["completeness"] = mutation[1]
        elif mutation[0] == "scanned_path_range":
            _overlap(changed)["scanned_path_range"] = mutation[1]
        else:
            cast("dict[str, object]", _overlap(changed)["python_defaults"])[
                "next_cursor"
            ] = mutation[1]
        assert bench._digest(bench.public_shape(changed)) != expected, mutation[0]


def test_benchmark_rejects_stale_evidence_and_unexpected_package(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import hashmarks

    packet = _packet()
    assert bench._check_request(packet)
    cast("dict[str, object]", packet["freshness"])["state"] = "stale"
    with pytest.raises(ValueError, match="requires current"):
        bench._check_request(packet)
    cast("dict[str, object]", packet["freshness"]).update(state="current", stale=None)
    assert bench._check_request(packet) is not None
    disclosed = cast("dict[str, object]", bench.public_shape(packet)["freshness"])
    assert disclosed["stale"] is None
    assert hashmarks.__file__ is not None
    monkeypatch.setenv(
        "HASHMARKS_BENCH_EXPECTED_PACKAGE",
        str(Path(hashmarks.__file__).resolve().parent),
    )
    bench._verify_package_owner()
    monkeypatch.setenv(
        "HASHMARKS_BENCH_EXPECTED_PACKAGE", "/not-the-checked-out-package"
    )
    with pytest.raises(RuntimeError, match="different Hashmarks checkout"):
        bench._verify_package_owner()


def test_pair_detects_changed_python_version() -> None:
    left: dict[str, object] = {"python": "3.11", "cpu_affinity": [0, 1], "result": {}}
    right: dict[str, object] = {"python": "3.13", "cpu_affinity": [0, 1], "result": {}}
    assert pair._parity([left, right]) == ["trial 1 changed Python interpreter version"]


def _labelled_trial(label: str, shape: str, rss: int = 1000) -> dict[str, object]:
    return {
        "label": label,
        "python": "3.11",
        "cpu_affinity": [0, 1],
        "scope": "src",
        "limit": 1,
        "overlap_file_limit": 2,
        "replays": 1,
        "page_cap": 2,
        "workspace_commit": "ws",
        "implementation_commit": label,
        "result": {
            "first_packet_shape_sha256": shape,
            "wide_packet_shape_sha256": shape,
            "continued_page_shape_sha256": [],
            "continuation_count": 0,
            "continuation_truncated": False,
            "continuation_family": "no-group-continuation",
            "site_continued_page_shape_sha256": [],
            "site_continuation_count": 0,
            "site_continuation_truncated": False,
            "site_continuation_family": "no-site-continuation",
            "observed_groups": {},
            "files_observed": 0,
            "files_skipped": 0,
            "peak_process_rss_kib": rss,
        },
    }


def test_pair_rejects_even_one_public_shape_outlier() -> None:
    trials = [
        _labelled_trial("baseline", "drifted"),
        _labelled_trial("candidate", "same"),
        _labelled_trial("candidate", "same"),
        _labelled_trial("baseline", "same"),
        _labelled_trial("baseline", "same"),
    ]
    report = pair._build_report(
        trials, [0, 1], {"baseline": "baseline", "candidate": "candidate"}
    )
    assert report["qualified"] is False
    assert report["shape_outliers"] == [0]
    assert report["timings"] == report["peak_process_rss_kib"] == {}
    assert report["runs"] == trials


def test_pair_majority_rejects_differing_label_shapes() -> None:
    trials = [
        _labelled_trial("baseline", "old"),
        _labelled_trial("baseline", "old"),
        _labelled_trial("candidate", "new"),
        _labelled_trial("candidate", "new"),
    ]
    assert "trial 2 changed visible first_packet_shape_sha256" in pair._parity(trials)


def test_pair_majority_rejects_split_label_without_majority() -> None:
    trials = [
        _labelled_trial("baseline", "a"),
        _labelled_trial("baseline", "b"),
        _labelled_trial("candidate", "a"),
        _labelled_trial("candidate", "a"),
    ]
    assert "trial 1 changed visible wide_packet_shape_sha256" in pair._parity(trials)


def test_pair_report_summarizes_peak_rss() -> None:
    trials = [
        _labelled_trial("baseline", "same", rss=1000),
        _labelled_trial("baseline", "same", rss=1200),
        _labelled_trial("candidate", "same", rss=900),
        _labelled_trial("candidate", "same", rss=1100),
    ]
    report = pair._build_report(
        trials, [0, 1], {"baseline": "baseline", "candidate": "candidate"}
    )
    assert report["qualified"] is True
    assert report["peak_process_rss_kib"] == {
        "baseline_median_kib": 1100.0,
        "candidate_median_kib": 1000.0,
    }
    assert report["shape_outliers"] == []


def test_site_continuation_uses_one_shared_bounded_cursor_loop() -> None:
    first = _packet()
    family = cast("dict[str, object]", _overlap(first)["python_defaults"])
    group = cast("list[dict[str, object]]", family["groups"])[0]
    group["site_count"] = 10
    group["next_sites_cursor"] = "3.0.4"
    assert bench._next_site_cursor(first) == (
        "o1.dummy.3.0.4",
        "python_defaults",
    )
    second = deepcopy(first)
    second_group = cast(
        "list[dict[str, object]]",
        cast("dict[str, object]", _overlap(second)["python_defaults"])["groups"],
    )[0]
    second_group["next_sites_cursor"] = "3.0.8"
    third = deepcopy(first)
    third_group = cast(
        "list[dict[str, object]]",
        cast("dict[str, object]", _overlap(third)["python_defaults"])["groups"],
    )[0]
    third_group.pop("next_sites_cursor", None)
    observed: list[str] = []

    def reply(received: str) -> object:
        observed.append(received)
        return second if len(observed) == 1 else third

    result = bench._continue_sites(reply, first, 3)
    assert observed == ["o1.dummy.3.0.4", "o1.dummy.3.0.8"]
    assert result["site_continuation_count"] == 2
    assert result["site_continuation_family"] == "python_defaults"
    assert result["site_continuation_truncated"] is False
    digests = cast("list[str]", result["site_continued_page_shape_sha256"])
    assert len(digests) == 2


def test_failed_capture_does_not_expose_raw_stderr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from argparse import Namespace
    from subprocess import CompletedProcess

    source = "SECRET SOURCE TEXT FROM PRIVATE REPOSITORY"
    failure = CompletedProcess(
        args=["python", "benchmark"],
        returncode=1,
        stdout="",
        stderr=source,
    )
    monkeypatch.setattr(pair.subprocess, "run", lambda *args, **kwargs: failure)
    params = Namespace(
        workspace=tmp_path,
        scope="src",
        limit=1,
        overlap_file_limit=2,
        replays=1,
        page_cap=2,
    )
    with pytest.raises(RuntimeError, match="stderr_sha256=") as failure_record:
        pair._run_checkout(params, tmp_path)
    assert source not in str(failure_record.value)


def test_optional_linux_peak_rss_is_a_scalar_without_source_paths() -> None:
    peak = bench._linux_peak_rss_kib()
    assert peak is None or (type(peak) is int and peak > 0)
