"""Byte-returning observations enforce their budget before accumulation."""

from __future__ import annotations

from collections.abc import Generator, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO, cast

import pytest

from hashmarks.digest import FILE_DOMAIN, hash_bytes
from hashmarks.file_store import FileDigestStore, FileReadBoundError


@pytest.fixture
def store(tmp_path: Path) -> Iterator[FileDigestStore]:
    native = FileDigestStore(tmp_path / "identity.sqlite3")
    try:
        yield native
    finally:
        native.close()


@pytest.mark.parametrize("raw", [b"", b"exact"])
def test_exact_transfer_bound_retains_the_same_bytes_and_native_digest(
    tmp_path: Path, store: FileDigestStore, raw: bytes
) -> None:
    path = tmp_path / "member.bin"
    path.write_bytes(raw)

    observed, digest = store.read_bytes_stable(path, max_bytes=len(raw))

    assert observed == raw
    assert digest == hash_bytes(raw, domain=FILE_DOMAIN)


def test_known_oversized_source_is_refused_before_opening_its_contents(
    tmp_path: Path, store: FileDigestStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "member.bin"
    path.write_bytes(b"oversized")

    def forbidden_open(_path: Path, _mode: str = "r") -> BinaryIO:
        raise AssertionError("known oversized source contents must not be opened")

    monkeypatch.setattr(Path, "open", forbidden_open)

    with pytest.raises(FileReadBoundError):
        store.read_bytes_stable(path, max_bytes=4)


class _TrackingReader:
    def __init__(self, stream: BinaryIO, requests: list[int], max_bytes: int) -> None:
        self.stream = stream
        self.requests = requests
        self.remaining = max_bytes + 1

    def read(self, size: int = -1) -> bytes:
        assert 0 <= size <= self.remaining, "reads must share one transfer budget"
        self.requests.append(size)
        data = self.stream.read(size)
        self.remaining -= len(data)
        return data


def _track_reads(
    path: Path,
    monkeypatch: pytest.MonkeyPatch,
    max_bytes: int,
    *,
    grow_to: bytes | None = None,
) -> list[int]:
    native_open = Path.open
    requests: list[int] = []

    @contextmanager
    def tracked_open(
        selected: Path, mode: str = "r"
    ) -> Generator[_TrackingReader, None, None]:
        assert selected == path and mode == "rb"
        if grow_to is not None and not requests:
            with native_open(path, "wb") as writer:
                writer.write(grow_to)
        with native_open(path, mode) as stream:
            yield _TrackingReader(cast(BinaryIO, stream), requests, max_bytes)

    monkeypatch.setattr(Path, "open", tracked_open)
    return requests


@pytest.mark.parametrize("raw", [b"", b"small"])
def test_small_member_requests_its_size_plus_one_under_large_budget(
    tmp_path: Path, store: FileDigestStore, monkeypatch: pytest.MonkeyPatch, raw: bytes
) -> None:
    path = tmp_path / "member.bin"
    path.write_bytes(raw)
    budget = 1_048_576
    requests = _track_reads(path, monkeypatch, budget)

    observed, digest = store.read_bytes_stable(path, max_bytes=budget)

    assert requests == [len(raw) + 1]
    assert observed == raw
    assert digest == hash_bytes(raw, domain=FILE_DOMAIN)


@pytest.mark.parametrize("budget", [5, 8, 12])
def test_understated_size_cannot_qualify_a_prefix(
    tmp_path: Path, store: FileDigestStore, monkeypatch: pytest.MonkeyPatch, budget: int
) -> None:
    path = tmp_path / "member.bin"
    raw = b"abcdefgh"
    path.write_bytes(raw)
    # Stable before/after stamps must not turn the initial hint into EOF.
    monkeypatch.setattr(store, "_metadata", lambda _path: (1, 2, 2, 3, 4, 0))
    requests = _track_reads(path, monkeypatch, budget)

    if budget < len(raw):
        with pytest.raises(FileReadBoundError):
            store.read_bytes_stable(path, max_bytes=budget)
    else:
        observed, digest = store.read_bytes_stable(path, max_bytes=budget)
        assert observed == raw
        assert digest == hash_bytes(raw, domain=FILE_DOMAIN)
    assert requests[0] == 3
    assert len(requests) >= 2


def test_growth_after_preflight_cannot_accumulate_the_oversized_member(
    tmp_path: Path, store: FileDigestStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "member.bin"
    path.write_bytes(b"tiny")
    requests = _track_reads(
        path, monkeypatch, 4, grow_to=b"oversized after metadata observation"
    )

    with pytest.raises(FileReadBoundError):
        store.read_bytes_stable(path, max_bytes=4)

    assert sum(requests) <= 5


def test_growth_within_budget_retries_before_returning_a_digest(
    tmp_path: Path, store: FileDigestStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "member.bin"
    path.write_bytes(b"ab")
    grown = b"abcdefgh"
    requests = _track_reads(path, monkeypatch, len(grown), grow_to=grown)

    raw, digest = store.read_bytes_stable(path, max_bytes=len(grown))

    assert requests == [3, 6, 9]
    assert raw == grown
    assert digest == hash_bytes(grown, domain=FILE_DOMAIN)


@pytest.mark.parametrize("bound", [-1, True, 1.5])
def test_invalid_transfer_bound_is_rejected_before_source_observation(
    tmp_path: Path, store: FileDigestStore, bound: int
) -> None:
    with pytest.raises(ValueError, match="max_bytes"):
        store.read_bytes_stable(tmp_path / "missing", max_bytes=bound)
