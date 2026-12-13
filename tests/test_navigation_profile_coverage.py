"""Navigation coverage distinguishes unavailable evidence from observed zeros."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records, assert_text
from test_ecmascript_index_ssot import native as native
from test_structural_locality import _write

from hashmarks import CodeMap
from hashmarks.codemap.providers import TreeSitterRangeProvider
from hashmarks.evidence_presentation import presentation_response
from hashmarks.navigation_table import navigation_table


def _repository(root: Path, provider: TreeSitterRangeProvider | None = None) -> CodeMap:
    workspace = root / "repo"
    workspace.mkdir(exist_ok=True)
    return CodeMap(
        workspace,
        state_dir=root / "state",
        artifact_db=root / "artifacts.sqlite3",
        range_provider=TreeSitterRangeProvider() if provider is None else provider,
    )


def test_unavailable_syntax_is_distinct_from_empty_or_settings_only_scope(
    tmp_path: Path,
) -> None:
    with _repository(tmp_path) as repository:
        _write(
            repository.workspace,
            "web/view.ts",
            "export function view() { return 1; }\n",
        )
        _write(repository.workspace, "config/settings.py", "TIMEOUT = 5\n")
        unavailable = repository.structure.navigation_profile(path="web")
        empty = repository.structure.navigation_profile(path="missing")
        settings = repository.structure.navigation_profile(path="config")
    assert unavailable["targets"] == empty["targets"] == settings["targets"] == []
    coverage = assert_object(unavailable["coverage"])
    assert coverage["basis"] == "source-visible-indexed-files"
    assert coverage["scope"] == "selection-path"
    assert coverage["file_count"] == coverage["files_with_parse_error"] == 1
    assert coverage["groups"] == [
        {
            "language": "typescript",
            "reason": "native-syntax-unavailable",
            "file_count": 1,
        }
    ]
    assert coverage["repository_wide_completeness"] == "not-claimed"
    empty_coverage = assert_object(empty["coverage"])
    assert empty_coverage["file_count"] == empty_coverage["files_with_parse_error"] == 0
    assert empty_coverage["groups"] == []
    settings_coverage = assert_object(settings["coverage"])
    assert settings_coverage["file_count"] == 1
    assert settings_coverage["files_with_parse_error"] == 0
    assert settings_coverage["groups"] == [
        {"language": "python", "reason": None, "file_count": 1}
    ]
    assert "native-syntax-unavailable" in navigation_table(unavailable)
    assert "0 source-visible files" in navigation_table(empty)
    assert "1 source-visible files" in navigation_table(settings)
    for packet in (unavailable, empty, settings):
        assert packet["negative_evidence_admissible"] is False


@pytest.mark.parametrize(
    ("path", "source", "language", "reason"),
    [
        ("broken.py", "def PRIVATE_SOURCE_SENTINEL(:\n", "python", "parse-error"),
        (
            "broken.ts",
            "export function PRIVATE_SOURCE_SENTINEL( {",
            "typescript",
            "native-syntax-parse-failed",
        ),
    ],
)
def test_parse_errors_have_stable_reasons_without_source_disclosure(
    tmp_path: Path,
    native: TreeSitterRangeProvider,
    path: str,
    source: str,
    language: str,
    reason: str,
) -> None:
    with _repository(tmp_path, native) as repository:
        _write(repository.workspace, path, source)
        packet = repository.structure.navigation_profile()
    coverage = assert_object(packet["coverage"])
    assert packet["targets"] == []
    assert coverage["file_count"] == coverage["files_with_parse_error"] == 1
    assert coverage["groups"] == [
        {"language": language, "reason": reason, "file_count": 1}
    ]
    assert "PRIVATE_SOURCE_SENTINEL" not in json.dumps(packet)
    table = navigation_table(packet)
    assert reason in table
    assert "PRIVATE_SOURCE_SENTINEL" not in table


def test_coverage_excludes_outline_and_denied_members(tmp_path: Path) -> None:
    with _repository(tmp_path) as repository:
        _write(
            repository.workspace,
            ".hashmarks-context.toml",
            '[[rule]]\npattern="src/denied.ts"\nvisibility="deny"\n'
            '[[rule]]\npattern="src/outline.ts"\nvisibility="outline"\n',
        )
        _write(repository.workspace, "src/public.py", "def public(): return 1\n")
        for path in ("src/outline.ts", "src/denied.ts"):
            _write(
                repository.workspace, path, "export function hidden() { return 1; }\n"
            )
        packet = repository.structure.navigation_profile(path="src", overlap=True)
    coverage = assert_object(packet["coverage"])
    assert coverage["file_count"] == 1
    assert coverage["files_with_parse_error"] == 0
    assert coverage["groups"] == [
        {"language": "python", "reason": None, "file_count": 1}
    ]
    assert [row["target"] for row in assert_records(packet["targets"])] == [
        "src/public.py::public"
    ]
    assert "hidden" not in json.dumps(packet)
    assert "native-syntax-unavailable" not in navigation_table(packet)


def test_coverage_uses_literal_scope_and_is_independent_of_target_limit(
    tmp_path: Path,
) -> None:
    with _repository(tmp_path) as repository:
        _write(
            repository.workspace,
            "pkg_/owner.py",
            "def first(): return 1\ndef second():\n    return 2\n",
        )
        _write(repository.workspace, "pkg_/nested/peer.py", "def peer(): return 3\n")
        _write(repository.workspace, "pkg_/settings.py", "LIMIT = 4\n")
        for prefix in ("pkgX", "pkg_extra"):
            _write(
                repository.workspace, f"{prefix}/other.py", "def other(): return 4\n"
            )
        limited = repository.structure.navigation_profile(path="pkg_", limit=1)
        complete_selection = repository.structure.navigation_profile(
            path="pkg_", limit=3
        )
        exact_file = repository.structure.navigation_profile(path="pkg_/owner.py")
        missing_prefix = repository.structure.navigation_profile(path="pkg")
    assert limited["coverage"] == complete_selection["coverage"]
    assert assert_object(limited["coverage"])["file_count"] == 3
    assert assert_object(limited["selection"])["eligible_count"] == 3
    assert assert_object(limited["selection"])["selected_count"] == 1
    assert assert_object(complete_selection["selection"])["selected_count"] == 3
    assert assert_object(exact_file["coverage"])["file_count"] == 1
    assert assert_object(missing_prefix["coverage"])["file_count"] == 0


def test_explicit_same_file_targets_contribute_one_coverage_member(
    tmp_path: Path,
) -> None:
    with _repository(tmp_path) as repository:
        _write(
            repository.workspace,
            "owner.py",
            "def first(): return 1\ndef second(): return first()\n",
        )
        _write(repository.workspace, "unselected.ts", "export function other() {}\n")
        packet = repository.structure.navigation_profile(
            ["owner.py::second", "owner.py::first"]
        )
    coverage = assert_object(packet["coverage"])
    assert coverage["scope"] == "explicit-target-files"
    assert coverage["file_count"] == 1
    assert coverage["files_with_parse_error"] == 0
    assert coverage["groups"] == [
        {"language": "python", "reason": None, "file_count": 1}
    ]
    assert assert_object(packet["selection"])["selected_count"] == 2


def test_typescript_calls_remain_unsupported_in_profile_and_terminal(
    tmp_path: Path, native: TreeSitterRangeProvider
) -> None:
    with _repository(tmp_path, native) as repository:
        _write(
            repository.workspace,
            "owner.ts",
            "function helper() { return 1; }\nexport function owner() { return helper(); }\n",
        )
        packet = repository.structure.navigation_profile(["owner.ts::owner"])
        syntax = repository.source.ecmascript("owner.ts")
    assert any(row["kind"] == "call-site" for row in assert_records(syntax["facts"]))
    row = assert_records(packet["targets"])[0]
    coverage = assert_object(row["coverage"])
    assert coverage["language"] == "typescript"
    assert coverage["indexed_call_relations"] == {
        "state": "unsupported",
        "basis": "no-qualified-indexed-call-provider",
    }
    assert (
        assert_object(coverage["verification"])["negative_evidence_admissible"] is False
    )
    dimensions = assert_object(row["dimensions"])
    assert (
        dimensions["unresolved_call_count"]
        == dimensions["external_or_unindexed_call_count"]
        == 0
    )
    table = navigation_table(packet)
    rendered = next(line for line in table.splitlines() if "owner.ts::owner" in line)
    assert rendered.split()[5:7] == ["?", "?"]
    assert "[unavailable: indexed calls/callers]" in rendered
    assert "Zero related tests does not establish absence" in table


def test_python_zero_calls_still_has_indexed_call_capability(tmp_path: Path) -> None:
    with _repository(tmp_path) as repository:
        _write(repository.workspace, "owner.py", "def owner():\n    return 1\n")
        packet = repository.structure.navigation_profile(["owner.py::owner"])
    row = assert_records(packet["targets"])[0]
    coverage = assert_object(row["coverage"])
    assert coverage["indexed_call_relations"] == {
        "state": "available",
        "basis": "python-ast-index",
    }
    dimensions = assert_object(row["dimensions"])
    assert (
        dimensions["unresolved_call_count"]
        == dimensions["external_or_unindexed_call_count"]
        == 0
    )
    rendered = next(
        line
        for line in navigation_table(packet).splitlines()
        if "owner.py::owner" in line
    )
    assert rendered.split()[5:7] == ["0", "0"]
    assert "unavailable" not in rendered
    assert packet["negative_evidence_admissible"] is False


@pytest.mark.parametrize("format", ["structured", "compact", "text"])
def test_empty_profile_presentations_keep_scope_coverage(
    tmp_path: Path, format: str
) -> None:
    with _repository(tmp_path) as repository:
        _write(repository.workspace, "owner.ts", "export function owner() {}\n")
        packet = repository.structure.navigation_profile()
    assert packet["targets"] == []
    response = presentation_response("navigation_profile", packet, format=format)
    assert response["result"] == packet
    presentation = assert_object(response["presentation"])
    findings = [
        finding
        for group in assert_records(presentation["groups"])
        for finding in assert_records(group["findings"])
        if finding["source_refs"] == ["/coverage"]
    ]
    assert len(findings) == 1
    assert findings[0]["details"] == packet["coverage"]
    if format == "text":
        assert "native-syntax-unavailable" in assert_text(presentation["text"])
