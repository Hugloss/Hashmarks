from __future__ import annotations

import json
import os
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from hashmarks.state_prune import (
    find_state_dirs,
    maybe_prune_state_dir,
    prune_state_dir,
    start_automatic_prune_thread,
)


def _write(root: Path, relative: str, content: bytes = b"x") -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def _age(path: Path, days: float) -> None:
    moment = time.time() - days * 86400
    os.utime(path, (moment, moment))


def test_prune_removes_stale_scratch_and_preserves_live_state(tmp_path: Path) -> None:
    state = tmp_path / ".hashmarks"
    _write(state, "codemap.sqlite3", b"store")
    _write(state, "identity.sqlite3", b"identity")
    _write(state, "runtime/daemon.json", b"live")
    stale = _write(state, "backend-e2e/explicit-retrieval/run.json", b"old")
    fresh = _write(state, "recent-scratch/run.json", b"new")
    _age(stale, 30)
    _age(stale.parent, 30)
    _age(stale.parent.parent, 30)

    report = prune_state_dir(state, max_age_days=14)

    assert report.removed == (state / "backend-e2e",)
    assert not (state / "backend-e2e").exists()
    assert fresh.exists()
    assert (state / "codemap.sqlite3").exists()
    assert (state / "runtime/daemon.json").exists()
    assert report.reclaimed_bytes >= len(b"old")


def test_prune_uses_newest_contained_activity(tmp_path: Path) -> None:
    state = tmp_path / ".hashmarks"
    stale_dir = state / "scratch"
    _write(stale_dir, "old.json", b"old")
    _age(stale_dir / "old.json", 30)
    _age(stale_dir, 30)
    _write(stale_dir, "fresh.json", b"fresh")

    report = prune_state_dir(state, max_age_days=14)

    assert report.removed == ()
    assert (stale_dir / "old.json").exists()


def test_prune_dry_run_reports_without_removing(tmp_path: Path) -> None:
    state = tmp_path / ".hashmarks"
    stale = _write(state, "scratch/run.json", b"old")
    _age(stale, 30)
    _age(stale.parent, 30)

    report = prune_state_dir(state, max_age_days=14, dry_run=True)

    assert report.dry_run is True
    assert report.removed == (state / "scratch",)
    assert stale.exists()


def test_prune_refuses_missing_or_symlinked_state_dir(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="not a real directory"):
        prune_state_dir(tmp_path / "absent")
    target = tmp_path / "real"
    target.mkdir()
    link = tmp_path / "link"
    link.symlink_to(target, target_is_directory=True)
    with pytest.raises(ValueError, match="not a real directory"):
        prune_state_dir(link)


def test_prune_preserves_runtime_regardless_of_age(tmp_path: Path) -> None:
    state = tmp_path / ".hashmarks"
    runtime_file = _write(state, "runtime/daemon.json", b"live")
    _age(runtime_file, 90)
    _age(state / "runtime", 90)

    report = prune_state_dir(state, max_age_days=14)

    assert report.removed == ()
    assert runtime_file.exists()


def test_prune_rejects_negative_and_non_finite_age(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="finite, non-negative"):
        prune_state_dir(tmp_path, max_age_days=-1)
    with pytest.raises(ValueError, match="finite, non-negative"):
        prune_state_dir(tmp_path, max_age_days=float("nan"))
    with pytest.raises(ValueError, match="finite, non-negative"):
        prune_state_dir(tmp_path, max_age_days=float("inf"))


def test_maybe_prune_honors_disable_env_var(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = tmp_path / ".hashmarks"
    stale = _write(state, "scratch/run.json", b"old")
    _age(stale, 30)
    _age(stale.parent, 30)
    monkeypatch.setenv("HASHMARKS_DISABLE_AUTO_PRUNE", "1")

    assert maybe_prune_state_dir(state) is None
    assert stale.exists()


def test_prune_removes_stale_top_level_files_but_preserves_store_files(
    tmp_path: Path,
) -> None:
    state = tmp_path / ".hashmarks"
    store = _write(state, "codemap.sqlite3", b"store")
    wal = _write(state, "codemap.sqlite3-wal", b"wal")
    helper = _write(state, "vitest-vite-abc.mjs", b"helper")
    log = _write(state, "identity-daemon.log", b"log")
    for path in (store, wal, helper, log):
        _age(path, 30)

    report = prune_state_dir(state, max_age_days=14)

    assert report.removed == (state / "vitest-vite-abc.mjs",)
    assert store.exists() and wal.exists() and log.exists()
    assert not helper.exists()


def test_find_state_dirs_discovers_nested_hashmarks_without_following_links(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "exp-a/.hashmarks/codemap.sqlite3", b"store")
    _write(tmp_path, "exp-b/nested/.hashmarks/codemap.sqlite3", b"store")
    _write(tmp_path, "exp-c/.hashmarks/codemap.sqlite3", b"store")
    link = tmp_path / "linked"
    link.symlink_to(tmp_path / "exp-a", target_is_directory=True)

    found = find_state_dirs([tmp_path], max_depth=3)

    assert set(found) == {
        tmp_path / "exp-a" / ".hashmarks",
        tmp_path / "exp-b" / "nested" / ".hashmarks",
        tmp_path / "exp-c" / ".hashmarks",
    }


def test_prune_thread_bounds_state_dir_while_it_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import threading

    from hashmarks import state_prune
    from hashmarks.codemap.context_cache import ContextCache

    state = tmp_path / ".hashmarks"
    stale = _write(state, "scratch/run.json", b"old")
    with closing(ContextCache(state)) as cache:
        old = cache.put({"query": "old"}, {"results": [1]})
        live = cache.put({"query": "live"}, {"results": [2]})
        for path in (
            stale,
            stale.parent,
            cache.cas._path(old.result_digest),
            state / ".context-cas-eviction-last-run",
        ):
            _age(path, 30)
        stop = threading.Event()
        maintain = state_prune.maintain_caches

        def once(root: Path, *, artifact_db: Path | None = None) -> None:
            try:
                maintain(root, artifact_db=artifact_db)
            finally:
                stop.set()

        monkeypatch.setattr(state_prune, "maintain_caches", once)
        thread = start_automatic_prune_thread(
            state, check_interval_seconds=0, stop_event=stop
        )
        thread.join(timeout=5)
        assert not thread.is_alive()
        assert not stale.exists()
        assert cache.get({"query": "old"}) is None
        assert cache.get({"query": "live"}) == live


def test_cli_prune_all_under(tmp_path: Path) -> None:
    from hashmarks.cli import main

    stale = _write(tmp_path, "exp-a/.hashmarks/scratch/run.json", b"old")
    _age(stale, 30)
    _age(stale.parent, 30)

    assert main(["prune", "--all-under", str(tmp_path), "--dry-run"]) == 0
    assert stale.exists()
    assert main(["prune", "--all-under", str(tmp_path)]) == 0
    assert not stale.exists()
    with pytest.raises(SystemExit, match="not a directory"):
        main(["prune", "--all-under", str(tmp_path / "missing")])


def test_codemap_open_runs_automatic_prune(tmp_path: Path) -> None:
    from hashmarks.codemap import CodeMap

    state = tmp_path / ".hashmarks"
    stale = _write(state, "scratch/run.json", b"old")
    _age(stale, 30)
    _age(stale.parent, 30)
    (tmp_path / "a.py").write_text("def alpha():\n    return 1\n")

    with CodeMap(tmp_path):
        pass

    assert not stale.exists()


def test_prune_preserves_context_cas_regardless_of_age(tmp_path: Path) -> None:
    state = tmp_path / ".hashmarks"
    blob = _write(state, "context-cas/abc123", b"payload")
    _age(blob, 90)
    _age(state / "context-cas", 90)

    report = prune_state_dir(state, max_age_days=14)

    assert report.removed == ()
    assert blob.exists()


def test_prune_does_not_follow_symlinked_subtrees(tmp_path: Path) -> None:
    state = tmp_path / ".hashmarks"
    state.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    victim = _write(outside, "keep.txt", b"keep")
    _age(victim, 30)
    _age(outside, 30)
    scratch = state / "scratch"
    scratch.mkdir()
    (scratch / "link").symlink_to(outside, target_is_directory=True)
    fresh = _write(scratch, "fresh.json", b"fresh")

    report = prune_state_dir(state, max_age_days=14)

    assert report.removed == ()
    assert victim.exists()
    assert fresh.exists()


def test_maybe_prune_throttles_with_marker(tmp_path: Path) -> None:
    state = tmp_path / ".hashmarks"
    stale = _write(state, "scratch/run.json", b"old")
    _age(stale, 30)
    _age(stale.parent, 30)

    first = maybe_prune_state_dir(state)
    second = maybe_prune_state_dir(state)

    assert first is not None and first.removed == (state / "scratch",)
    assert not (state / "scratch").exists()
    assert second is None


def test_maybe_prune_skips_missing_and_symlinked_dirs(tmp_path: Path) -> None:
    assert maybe_prune_state_dir(tmp_path / "absent") is None
    target = tmp_path / "real"
    target.mkdir()
    link = tmp_path / "link"
    link.symlink_to(target, target_is_directory=True)
    assert maybe_prune_state_dir(link) is None


def test_only_repository_use_runs_automatic_prune(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("HASHMARKS_DISABLE_AUTO_PRUNE", raising=False)
    from hashmarks.cli import main

    state = tmp_path / ".hashmarks"
    stale = _write(state, "scratch/run.json", b"old")
    _age(stale, 30)
    _age(stale.parent, 30)

    assert main(["--workspace", str(tmp_path), "version"]) == 0
    assert stale.exists()
    assert not (state / ".prune-last-run").exists()
    (tmp_path / "cart.py").write_text("def price(): return 42\n")
    assert main(["--workspace", str(tmp_path), "symbol", "price"]) == 0
    assert not stale.exists()
    assert (state / ".prune-last-run").exists()


def test_cli_prune_reports_reclaimed_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from hashmarks.cli import main

    state = tmp_path / ".hashmarks"
    stale = _write(state, "scratch/run.json", b"old")
    _age(stale, 30)
    _age(stale.parent, 30)
    _write(state, "codemap.sqlite3", b"store")

    assert main(["prune", "--workspace", str(tmp_path), "--dry-run"]) == 0
    assert stale.exists()
    assert main(["prune", "--workspace", str(tmp_path)]) == 0
    assert not stale.exists()
    assert (state / "codemap.sqlite3").exists()


def test_workspace_override_never_grants_permission_to_delete_source(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from hashmarks.cli import main

    source = _write(tmp_path, "src/app.py", b"def keep(): pass\n")
    other = _write(tmp_path, "scratch/notes.txt", b"not a cache")
    for path in (source, source.parent, other, other.parent):
        _age(path, 60)
    args = ["--workspace", str(tmp_path), "--state-dir", "."]
    assert main([*args, "version"]) == 0
    capsys.readouterr()
    with pytest.raises(SystemExit, match="workspace"):
        main([*args, "prune", "--max-age-days", "0"])
    assert source.exists() and other.exists()
    assert not (tmp_path / ".prune-last-run").exists()


def test_explicit_cleanup_rejects_symlink_before_canonicalization(
    tmp_path: Path,
) -> None:
    from hashmarks.cli import main

    outside = tmp_path / "elsewhere" / ".hashmarks"
    payload = _write(outside, "scratch/old.json")
    link = tmp_path / "shortcut"
    link.symlink_to(outside, target_is_directory=True)
    with pytest.raises(SystemExit, match="real directory"):
        main(["prune", "--state-dir", str(link), "--max-age-days", "0"])
    assert payload.exists()


def test_new_runs_do_not_pin_old_evaluation_outputs(tmp_path: Path) -> None:
    state = tmp_path / ".hashmarks"
    old = _write(state, "backend-e2e/first-run/rows.json", b"old result")
    recent = _write(state, "backend-e2e/second-run/rows.json")
    checkout = _write(state, "backend-e2e/upstream/.git/HEAD")
    notes = _write(state, "notes.txt")
    journal = _write(state, "codemap.sqlite3-journal")
    for item in (
        old,
        old.parent,
        checkout,
        checkout.parent,
        checkout.parent.parent,
        notes,
        journal,
    ):
        _age(item, 90)
    report = prune_state_dir(state)
    assert report.removed == (old.parent,)
    assert report.reclaimed_bytes == len(b"old result")
    assert not old.exists()
    assert all(path.exists() for path in (recent, checkout, notes, journal))


def test_overlap_does_not_double_count_preview_or_delete_twice(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from hashmarks.cli import main

    scratch = _write(tmp_path, "a/.hashmarks/scratch/file", b"payload")
    _age(scratch, 40)
    _age(scratch.parent, 40)
    opts = ["prune", "--all-under", str(tmp_path), "--all-under", str(tmp_path / "a")]
    for flags in (["--dry-run"], []):
        assert main([*opts, *flags]) == 0
        result = json.loads(capsys.readouterr().out)
        assert len(result["state_dirs"]) == 1
        assert result["reclaimed_bytes"] == 7
        assert scratch.exists() == bool(flags)


@pytest.mark.parametrize("kind", ["soft", "hard"])
def test_throttle_cannot_change_a_linked_file(tmp_path: Path, kind: str) -> None:
    state = tmp_path / ".hashmarks"
    state.mkdir()
    target = _write(tmp_path, "source.py")
    _age(target, 90)
    original = target.stat().st_mtime_ns
    marker = state / ".prune-last-run"
    if kind == "soft":
        marker.symlink_to(target)
    else:
        marker.hardlink_to(target)
    maybe_prune_state_dir(state)
    assert target.stat().st_mtime_ns == original
    assert target.read_bytes() == b"x"


def test_invalid_age_is_rejected_even_with_empty_bulk_search(tmp_path: Path) -> None:
    from hashmarks.cli import main

    with pytest.raises(SystemExit, match="finite"):
        main(["prune", "--all-under", str(tmp_path), "--max-age-days", "inf"])
    assert prune_state_dir(tmp_path, max_age_days=1e12).removed == ()


def test_custom_state_cannot_delete_a_project_benchmark_tree(
    tmp_path: Path,
) -> None:
    from hashmarks.cli import main
    from hashmarks.codemap import CodeMap

    repo = tmp_path / "workspace"
    repo.mkdir()
    state = tmp_path / "custom"
    source = _write(state, "benchmarks/measure.py", b"def measure(): pass\n")
    _age(source, 60)
    _age(source.parent, 60)
    with CodeMap(repo, state_dir=state) as cm:
        cm.index.sync()
    assert main(["--workspace", str(repo), "prune", "--state-dir", str(state)]) == 0
    assert source.exists()


def test_recent_in_place_write_vetoes_old_scratch_removal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from hashmarks import state_prune

    state = tmp_path / ".hashmarks"
    nested = _write(state, "scratch/job/results", b"old")
    for path in (nested, nested.parent, nested.parent.parent):
        _age(path, 45)
    measure = state_prune._stale_tree_size

    def write_after_scan(path: Path, cutoff: float) -> int | None:
        size = measure(path, cutoff)
        if size is not None:
            nested.write_bytes(b"new")
        return size

    monkeypatch.setattr(state_prune, "_stale_tree_size", write_after_scan)
    assert not prune_state_dir(state).removed
    assert nested.read_bytes() == b"new"
