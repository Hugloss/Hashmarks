from __future__ import annotations

import json
import os
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from hashmarks.codemap.context_cache import ContextCache


def _age(path: Path, days: float) -> None:
    moment = time.time() - days * 86400
    os.utime(path, (moment, moment))


def _blob_files(root: Path) -> list[Path]:
    return [
        path
        for path in (root / "context-cas").rglob("*")
        if path.is_file() and not path.name.startswith(".tmp-")
    ]


def test_evict_stale_removes_old_blobs_and_index_rows(tmp_path: Path) -> None:
    cache = ContextCache(tmp_path)
    old_action = {"kind": "old"}
    new_action = {"kind": "new"}
    old_entry = cache.put(old_action, {"value": 1})
    cache.put(new_action, {"value": 2})
    assert len(_blob_files(tmp_path)) == 2
    _age(cache.cas._path(old_entry.result_digest), 30)

    reclaimed = cache.evict_stale(now=datetime.now(timezone.utc))

    assert reclaimed > 0
    assert len(_blob_files(tmp_path)) == 1
    assert cache.get(old_action) is None
    assert cache.get(new_action) is not None
    cache.close()


def test_evict_stale_rejects_non_finite_age(tmp_path: Path) -> None:
    cache = ContextCache(tmp_path)
    try:
        with pytest.raises(ValueError, match="finite, non-negative"):
            cache.evict_stale(max_age_days=float("nan"))
    finally:
        cache.close()


def test_open_evicts_stale_payloads_once_marker_expires(tmp_path: Path) -> None:
    first = ContextCache(tmp_path)
    first.put({"kind": "stale"}, {"value": 1})
    first.close()
    for blob in _blob_files(tmp_path):
        _age(blob, 30)
    marker = tmp_path / ".context-cas-eviction-last-run"
    _age(marker, 30)

    second = ContextCache(tmp_path)

    assert _blob_files(tmp_path) == []
    assert second.get({"kind": "stale"}) is None
    second.close()


def test_open_does_not_evict_while_marker_is_fresh(tmp_path: Path) -> None:
    first = ContextCache(tmp_path)
    first.put({"kind": "kept"}, {"value": 1})
    first.close()
    for blob in _blob_files(tmp_path):
        _age(blob, 30)

    second = ContextCache(tmp_path)

    assert len(_blob_files(tmp_path)) == 1
    assert second.get({"kind": "kept"}) is not None
    second.close()


def test_manual_prune_previews_and_removes_expired_context_even_with_fresh_marker(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from hashmarks.cli import main

    state = tmp_path / ".hashmarks"
    with closing(ContextCache(state)) as cache:
        old = cache.put({"query": "previous"}, {"body": "a" * 8192})
        cache.put({"query": "alias"}, old.payload)
        live = cache.put({"query": "recent"}, {"body": "live"})
        stale = cache.cas._path(old.result_digest)
        _age(stale, 60)
        marker = state / ".context-cas-eviction-last-run"
        modified = marker.stat().st_mtime_ns
        args = ["prune", "--workspace", str(tmp_path)]
        assert main([*args, "--dry-run"]) == 0
        preview = json.loads(capsys.readouterr().out)
        assert preview["context_blobs"] == 1
        assert preview["reclaimed_bytes"] == stale.stat().st_size
        assert cache.count() == 3
        assert marker.stat().st_mtime_ns == modified
        assert main(args) == 0
        assert (
            json.loads(capsys.readouterr().out)["reclaimed_bytes"]
            == preview["reclaimed_bytes"]
        )
        assert not stale.exists() and cache.count() == 1
        assert cache.get({"query": "recent"}) == live
    with closing(ContextCache(state)) as reopened:
        assert reopened.get({"query": "previous"}) is None
        assert reopened.get({"query": "recent"}) == live


def test_reused_old_bytes_are_retained_by_both_reads_and_writes(tmp_path: Path) -> None:
    with closing(ContextCache(tmp_path)) as cache:
        read = cache.put({"a": 1}, {"value": "read"})
        written = cache.put({"a": 2}, {"value": "written"})
        for value in (read, written):
            _age(cache.cas._path(value.result_digest), 40)
        assert cache.get({"a": 1}) == read
        alias = cache.put({"a": 3}, written.payload)
        assert cache.evict_stale() == 0
        assert cache.get({"a": 3}) == alias
        assert cache.count() == 3


def test_context_cache_cannot_evict_outside_a_linked_root(tmp_path: Path) -> None:
    from hashmarks.state_prune import prune_state_dir

    state = tmp_path / ".hashmarks"
    state.mkdir()
    outside = tmp_path / "elsewhere"
    bucket = outside / "ab"
    bucket.mkdir(parents=True)
    file = bucket / ("c" * 62)
    file.write_text("outside")
    _age(file, 60)
    (state / "context-cas").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="real directories"):
        ContextCache(state)
    assert prune_state_dir(state).reclaimed_bytes == 0
    assert file.read_text() == "outside"


def test_invalid_shards_and_unrelated_payloads_survive_eviction(tmp_path: Path) -> None:
    with closing(ContextCache(tmp_path)) as cache:
        root = cache.cas.root
        files = [
            root / "ab" / "note",
            root / "xx" / ("b" * 62),
            root / "nested" / "ab" / ("c" * 62),
        ]
        for path in files:
            path.parent.mkdir(parents=True)
            path.write_text("keep")
            _age(path, 60)
        assert cache.evict_stale() == 0
        assert all(path.read_text() == "keep" for path in files)
