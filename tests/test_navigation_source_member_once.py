"""Reuse already qualified source bytes once in one disposable read scope."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_object, assert_records
from test_navigation_overlap_preview import _group_pages
from test_navigation_target_reuse import _fixture
from test_structural_locality import _codemap, _write

from hashmarks.codemap.decision_session import DecisionRefreshRequired
from hashmarks.codemap import source_member_reuse


def test_single_canonical_source_read_for_each_navigation_member(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path)
    with _codemap(tmp_path) as cm:
        with patch.object(
            cm.source, "member", wraps=cm.source.member
        ) as member:
            packet = cm.structure.navigation_profile(path="src", overlap=True)
        members = Counter(
            call.args[0]
            for call in member.call_args_list
            if call.kwargs.get("include_bytes") is True
        )
    assert members == Counter(
        {"src/settings_0.py": 1, "src/settings_1.py": 1, "src/worker.py": 1}
    )
    assert len(assert_records(packet["targets"])) == 3
    assert assert_object(packet["overlap"])["files_observed"] == 3


def test_seven_requests_observe_each_member_once_per_request(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path)
    with _codemap(tmp_path) as cm:
        with (
            patch.object(cm.source, "member", wraps=cm.source.member) as member,
            patch.object(cm.index, "sync", wraps=cm.index.sync) as sync,
        ):
            pages = _group_pages(cm, None)
    counts = Counter(
        call.args[0]
        for call in member.call_args_list
        if call.kwargs.get("include_bytes") is True
    )
    assert len(pages) == 7
    assert counts == Counter(
        {"src/settings_0.py": 7, "src/settings_1.py": 7, "src/worker.py": 7}
    )
    assert sync.call_count == 7


def test_scope_memo_enforces_smaller_budget_without_new_read(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "member.py", "def measure(): return 42\n")
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        with (
            patch.object(cm.source, "member", wraps=cm.source.member) as member,
            cm.structure.reads.session() as scope,
        ):
            meta, source = source_member_reuse.source_member_once(
                cm.source, "member.py", max_bytes=512
            )
            assert meta["state"] == "known-present" and source is not None
            meta["path"] = "mutated.py"
            replay, again = source_member_reuse.source_member_once(
                cm.source, "member.py", max_bytes=512
            )
            assert replay["path"] == "member.py"
            assert source == again
            limited, denied = source_member_reuse.source_member_once(
                cm.source, "member.py", max_bytes=len(source) - 1
            )
            assert denied is None
            assert limited["reason"] == "source-size-bound"
            assert scope.source_member_reads.hits == 1
            assert scope.source_member_reads.bytes_retained == len(source)
            assert member.call_count == 1
        assert scope.source_member_reads.active is False
        assert scope.source_member_reads.members == {}
        assert scope.source_member_reads.bytes_retained == 0


def test_reuse_detects_same_session_source_drift_without_replaying_bytes(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "member.py", "def measure(): return 42\n")
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        with cm.structure.reads.session():
            original, raw = source_member_reuse.source_member_once(
                cm.source, "member.py"
            )
            assert original["state"] == "known-present" and raw is not None
            _write(tmp_path, "member.py", "def measure(): return 999\n")
            with pytest.raises(DecisionRefreshRequired):
                source_member_reuse.source_member_once(cm.source, "member.py")


def test_bounded_reuse_chooses_canonical_source_fallback(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "member.py", "def measure(): return 42\n")
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        with (
            patch.object(source_member_reuse, "_MAX_RETAINED_SOURCE_BYTES", 0),
            patch.object(cm.source, "member", wraps=cm.source.member) as member,
            cm.structure.reads.session() as scope,
        ):
            source_member_reuse.source_member_once(cm.source, "member.py")
            source_member_reuse.source_member_once(cm.source, "member.py")
            assert member.call_count == 2
            assert scope.source_member_reads.members == {}


def test_read_scope_cache_never_survives_a_new_decision(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "member.py", "def measure(): return 42\n")
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        with patch.object(
            cm.source, "member", wraps=cm.source.member
        ) as member:
            with cm.structure.reads.session() as first:
                source_member_reuse.source_member_once(cm.source, "member.py")
                source_member_reuse.source_member_once(cm.source, "member.py")
            assert first.source_member_reads.active is False
            with cm.structure.reads.session() as second:
                source_member_reuse.source_member_once(cm.source, "member.py")
            assert second is not first
            assert member.call_count == 2
