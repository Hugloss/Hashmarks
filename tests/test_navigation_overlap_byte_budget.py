"""Overlap charges returned source bytes even when later qualification fails."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks import CodeMap
from hashmarks.codemap import navigation_overlap
from hashmarks.codemap.providers import ProviderStatus, TreeSitterRangeProvider

if TYPE_CHECKING:
    from hashmarks.codemap.model import ParsedArtifact
    from hashmarks.codemap.providers import SourceRangeProvider
    from hashmarks.codemap.structural_locality import RepositoryStructure


class _RecoveringProvider:
    """Custom artifacts can retain a member without attesting Python syntax."""

    def signature(self, language: str) -> str:
        return "recovered-source-fixture-v1"

    def status(self) -> ProviderStatus:
        return ProviderStatus("recovered-source-fixture", True)

    def enrich(
        self, artifact: ParsedArtifact, source: str | bytes, language: str
    ) -> ParsedArtifact:
        return replace(artifact, parse_error=None)


def _repository(
    root: Path, files: dict[str, bytes], provider: SourceRangeProvider
) -> CodeMap:
    workspace = root / "repo"
    workspace.mkdir()
    for path, raw in files.items():
        (workspace / path).write_bytes(raw)
    return CodeMap(
        workspace,
        state_dir=root / "state",
        artifact_db=root / "artifacts.sqlite3",
        range_provider=provider,
    )


def test_failed_parse_consumes_the_entire_remaining_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    invalid = b"def broken(\n" + b"# padding\n" * 5
    files = {"a.py": invalid, "b.py": invalid, "c.py": b"TIMEOUT = 1\n"}
    monkeypatch.setattr(navigation_overlap, "_MAX_BYTES", len(invalid))
    with _repository(tmp_path, files, _RecoveringProvider()) as cm:
        packet = cm.structure.navigation_profile(overlap=True)
    assert packet["targets"] == []
    overlap = assert_object(packet["overlap"])
    assert overlap["files_observed"] == 0
    assert overlap["files_skipped"] == 3
    assert overlap["skip_reasons"] == {"parse-failed": 1, "source-size-bound": 2}
    assert overlap["negative_evidence_admissible"] is False


def test_failed_parse_leaves_only_the_unconsumed_budget_for_later_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    invalid = b"def broken(\n" + b"# padding\n" * 5
    setting = b"TIMEOUT = 1\n"
    monkeypatch.setattr(navigation_overlap, "_MAX_BYTES", len(invalid) + len(setting))
    with _repository(
        tmp_path,
        {"a.py": invalid, "b.py": setting, "c.py": setting},
        _RecoveringProvider(),
    ) as cm:
        packet = cm.structure.navigation_profile(overlap=True)
    overlap = assert_object(packet["overlap"])
    assert overlap["files_observed"] == 1
    assert overlap["files_skipped"] == 2
    assert overlap["skip_reasons"] == {"parse-failed": 1, "source-size-bound": 1}
    assert assert_object(overlap["python_defaults"])["observed_groups"] == 0


def test_pre_read_size_rejection_preserves_the_budget_for_smaller_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    setting = b"TIMEOUT = 1\n"
    monkeypatch.setattr(navigation_overlap, "_MAX_BYTES", 2 * len(setting))
    with _repository(
        tmp_path,
        {
            "a.py": b"def broken(\n" + b"# padding\n" * 5,
            "b.py": setting,
            "c.py": setting,
        },
        _RecoveringProvider(),
    ) as cm:
        packet = cm.structure.navigation_profile(overlap=True)
    overlap = assert_object(packet["overlap"])
    assert overlap["files_observed"] == 2
    assert overlap["files_skipped"] == 1
    assert overlap["skip_reasons"] == {"source-size-bound": 1}
    (group,) = assert_records(assert_object(overlap["python_defaults"])["groups"])
    assert [site["path"] for site in assert_records(group["sites"])] == [
        "b.py",
        "c.py",
    ]


@pytest.mark.parametrize("admitted", [2, 3])
def test_successful_files_consume_budget_and_keep_observed_overlap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, admitted: int
) -> None:
    setting = b"TIMEOUT = 1\n"
    monkeypatch.setattr(navigation_overlap, "_MAX_BYTES", admitted * len(setting))
    with _repository(
        tmp_path,
        {f"{name}.py": setting for name in "abc"},
        TreeSitterRangeProvider(),
    ) as cm:
        packet = cm.structure.navigation_profile(overlap=True)
    overlap = assert_object(packet["overlap"])
    assert overlap["files_observed"] == admitted
    assert overlap["files_skipped"] == 3 - admitted
    assert overlap["skip_reasons"] == (
        {"source-size-bound": 1} if admitted == 2 else {}
    )
    (group,) = assert_records(assert_object(overlap["python_defaults"])["groups"])
    assert group["site_count"] == admitted
    assert [site["path"] for site in assert_records(group["sites"])] == [
        f"{name}.py" for name in "abc"[:admitted]
    ]


@pytest.mark.parametrize(
    ("index_state", "row", "reason"),
    [
        ("unindexed", None, "unindexed"),
        ("indexed", None, "syntax-unavailable"),
        ("indexed", {"parse_error": "native-syntax-unavailable"}, "syntax-unavailable"),
    ],
)
def test_post_read_qualification_exclusions_preserve_consumed_bytes(
    index_state: str, row: dict[str, object] | None, reason: str
) -> None:
    raw = b"TIMEOUT = 1\n"
    structure = SimpleNamespace(
        source=SimpleNamespace(
            member=lambda _path, **_kwargs: ({"index_state": index_state}, raw)
        ),
        reads=SimpleNamespace(file_row=lambda _path: row),
    )
    facts = navigation_overlap._Observations()
    consumed, skipped = navigation_overlap._observe_file(
        cast("RepositoryStructure", structure), facts, "source.py", len(raw)
    )
    assert consumed == len(raw)
    assert skipped == reason
    assert not facts.names and not facts.bodies and not facts.defaults
