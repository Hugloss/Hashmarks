"""Overlap timings are request-local. File bounds still bind each projection."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_integer, assert_number, assert_object
from test_navigation_diagnostics import _read
from test_navigation_overlap_preview import _cursor, _settings
from test_structural_locality import _codemap, _write

from hashmarks.codemap import navigation_overlap
from hashmarks.codemap import navigation_overlap_costs as costs
from hashmarks.navigation_table import navigation_table


def test_overlap_operation_counts_are_disjoint_and_unbounded_by_span_preview(
    tmp_path: Path,
) -> None:
    source = "".join(
        f"def secret_{i}(x=1):\n    a=x + 42\n    return a\n" for i in range(300)
    )
    _write(tmp_path, "scope/private.py", source + "def trivial(): return 1\n")
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile
        first = profile(path="scope", overlap=True, result_mode="diagnostics")
        warm = profile(path="scope", overlap=True, result_mode="diagnostics")
        without = profile(path="scope", result_mode="diagnostics")
        cm.structure._navigation_overlap_snapshot = None
        with patch.object(costs, "perf_counter_ns", side_effect=AssertionError):
            assert (
                profile(path="scope", overlap=True)
                == first["profile"]
                == warm["profile"]
            )
    read = _read(first)
    work = assert_object(read["overlap_work"])
    for op in (
        "sample_inputs",
        "source",
        "python_parse",
        "indexed_symbols",
        "python_statements",
        "python_fields",
        "name_groups",
        "exact_groups",
        "default_groups",
        "shape_groups",
    ):
        assert assert_object(work[op])["calls"] == 1
    assert assert_object(work["python_defaults"])["calls"] == 301
    assert assert_object(work["body_facts"])["calls"] == 301
    for op in ("body_render", "body_exact_hash", "body_shape"):
        assert assert_object(work[op])["calls"] == 300
    durations = [assert_number(assert_object(row)["seconds"]) for row in work.values()]
    assert all(t >= 0 for t in durations)
    assert sum(durations) <= assert_number(
        assert_object(read["phase_seconds"])["overlap_analysis"]
    )
    assert "private" not in json.dumps(work) and "secret_" not in json.dumps(work)
    assert "Overlap work (included)" in navigation_table(first)
    for packet in (warm, without):
        assert not _read(packet)["overlap_work"]
        assert "Overlap work" not in navigation_table(packet)


def test_failed_operation_is_charged_only_to_active_observer() -> None:
    with patch.object(
        costs, "perf_counter_ns", side_effect=(1, 11, 101, 108, 501, 521)
    ):
        with costs.observe_overlap_costs() as outer:
            with costs.operation("source"):
                pass
            with (
                pytest.raises(ValueError),
                costs.observe_overlap_costs() as inner,
                costs.operation("body_fallback"),
            ):
                raise ValueError
            with costs.operation("source"):
                pass
    assert outer.record() == {"source": {"calls": 2, "seconds": 30e-9}}
    assert inner.record() == {"body_fallback": {"calls": 1, "seconds": 7e-9}}


@pytest.mark.parametrize("explicit", [True, False])
def test_file_limit_reuses_only_an_identical_revalidated_sample(
    tmp_path: Path, explicit: bool
) -> None:
    _settings(tmp_path)
    for i in range(2):
        name = f"src/settings_{i}.py"
        path = tmp_path / name
        path.write_text(path.read_text() + "\ndef run(): return 1\n")
    targets = [f"src/settings_{i}.py::run" for i in range(2)] if explicit else None
    with _codemap(tmp_path) as cm:

        def measure(limit: int, cursor: str | None = None) -> dict[str, object]:
            return cm.structure.navigation_profile(
                targets,
                path=None if explicit else "src",
                overlap=True,
                overlap_file_limit=limit,
                overlap_cursor=cursor,
                result_mode="diagnostics",
            )

        first = measure(2)
        original = assert_object(first["profile"])
        cursor = _cursor(original)
        with patch.object(
            navigation_overlap, "_observe_file", wraps=navigation_overlap._observe_file
        ) as observe:
            second = measure(3)
            assert not observe.called
            assert _read(second)["overlap_reused"] is True
            assert not _read(second)["overlap_work"]
            assert "overlap_validation" in assert_object(_read(second)["phase_seconds"])
            assert assert_object(_read(second)["python_parsing"])["misses"] == 0
            new = assert_object(second["profile"])
            assert _cursor(new) != cursor
            assert assert_object(assert_object(new["overlap"])["bounds"])["files"] == 3
            with pytest.raises(ValueError, match="no longer matches"):
                measure(3, cursor)
            assert not observe.called
        cm.structure._navigation_overlap_snapshot = None
        assert measure(3)["profile"] == new
        smaller = measure(1)
        assert _read(smaller)["overlap_reused"] is False
        assert (
            assert_integer(
                assert_object(
                    assert_object(_read(smaller)["overlap_work"])["python_parse"]
                )["calls"]
            )
            == 1
        )
        assert measure(2)["profile"] == original
        _write(tmp_path, "src/settings_0.py", "def run(): return 2\n")
        changed = measure(3)
        assert _read(changed)["overlap_reused"] is False
        assert changed["profile"] != new


def test_one_page_reuse_revalidates_and_can_later_bind_a_cursor(tmp_path: Path) -> None:
    text = "".join(f"OPTION_{i:02} = {i}\n" for i in range(10))
    for path in ("a.py", "b.py"):
        _write(tmp_path, path, text)
    with _codemap(tmp_path) as cm:

        def profile(wide: bool) -> dict[str, object]:
            return cm.structure.navigation_profile(
                overlap=True,
                overlap_preview="wide" if wide else None,
                result_mode="diagnostics",
            )

        first = profile(True)
        assert "cursor_prefix" not in assert_object(
            assert_object(first["profile"])["overlap"]
        )
        assert _read(profile(True))["overlap_reused"] is True
        narrow = profile(False)
        assert _read(narrow)["overlap_reused"] is True
        assert _cursor(assert_object(narrow["profile"]))
        cm.structure._navigation_overlap_snapshot = None
        assert profile(False)["profile"] == narrow["profile"]
        _write(tmp_path, "a.py", text.replace(" = 0", " = 9"))
        changed = profile(True)
        assert _read(changed)["overlap_reused"] is False
        assert changed["profile"] != first["profile"]


def test_one_page_observation_still_obeys_byte_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for path in ("a.py", "b.py"):
        _write(tmp_path, path, "SETTING = 1\n")
    monkeypatch.setattr(navigation_overlap, "_REUSE_MAX_DERIVED_BYTES", 1)
    with _codemap(tmp_path) as cm:
        for _ in range(2):
            report = cm.structure.navigation_profile(
                overlap=True, result_mode="diagnostics"
            )
            assert cm.structure._navigation_overlap_snapshot is None
            assert _read(report)["overlap_reused"] is False
