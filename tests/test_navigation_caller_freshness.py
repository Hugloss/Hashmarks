"""Reverse callers depend on source beyond the measured declaration spans."""

from pathlib import Path
from typing import TYPE_CHECKING, cast
from unittest.mock import patch

import pytest
from contract_assertions import assert_object, assert_records
from test_structural_locality import _codemap, _write

from hashmarks.codemap import import_resolution
from hashmarks.codemap.python_exports import observe_export_costs
from hashmarks.python_ast_cache import (
    clear_ast_cache,
    current_source_costs,
    python_ast_session,
)

if TYPE_CHECKING:
    from collections.abc import Callable

_OWNER = "owner.py::publish"
_CALLER = "tests/test_owner.py"


@pytest.mark.parametrize(
    ("binding", "unavailable"),
    [
        ("from owner import publish", _CALLER),
        ("from owner import publish as send", _CALLER),
        ("from facade import send", "facade.py"),
    ],
)
def test_reverse_caller_rechecks_source_and_recovers_in_one_generation(
    tmp_path: Path, binding: str, unavailable: str
) -> None:
    _write(tmp_path, "owner.py", "def publish(): pass\n")
    if unavailable == "facade.py":
        _write(tmp_path, unavailable, "from owner import publish as send\n")
    name = binding.split()[-1]
    _write(tmp_path, _CALLER, f"{binding}\ndef test_it(): {name}()\n")
    original = cast("Callable[..., object]", Path.open)

    def blocked(path: Path, *args: object, **kwargs: object) -> object:
        if path == tmp_path / unavailable:
            raise PermissionError(path)
        return original(path, *args, **kwargs)

    with _codemap(tmp_path) as warm:
        first = warm.structure.navigation_profile([_OWNER])
        (before,) = assert_records(first["targets"])
        assert before["exact_test_caller_files"] == 1
        assert before["verification_path_reasons"] == [["file-impact", "exact-caller"]]

        # A second reader shares the durable index but has no retained target.
        with _codemap(tmp_path) as reopened:
            with patch.object(Path, "open", blocked):
                clear_ast_cache()
                unavailable_profile = warm.structure.navigation_profile([_OWNER])
                fresh = reopened.structure.navigation_profile([_OWNER])
                locality = warm.structure.locality(_OWNER, max_depth=1)
            clear_ast_cache()
            restored = reopened.structure.navigation_profile([_OWNER])

    (row,) = assert_records(fresh["targets"])
    coverage = assert_object(row["coverage"])
    assert coverage["caller_reference_bound_complete"] is False
    assert coverage["caller_reference_incomplete_reasons"] == ["source-unavailable"]
    assert row["exact_test_caller_files"] == 0
    assert row["verification_path_reasons"] == [["file-impact"]]
    assert row["dimensions"] == locality["dimensions"]
    assert fresh["freshness"] == first["freshness"]
    assert unavailable_profile == fresh
    assert restored == first


def test_identical_request_with_warm_syntax_in_a_held_read(tmp_path: Path) -> None:
    _write(tmp_path, "owner.py", "def publish(): pass\n")
    _write(
        tmp_path, _CALLER, "from owner import publish as send\ndef test_it(): send()\n"
    )
    original = cast("Callable[..., object]", Path.open)

    def blocked(path: Path, *args: object, **kwargs: object) -> object:
        if path == tmp_path / _CALLER:
            raise PermissionError(path)
        return original(path, *args, **kwargs)

    with _codemap(tmp_path) as cm:
        cm.index.sync()
        with cm.reads.session():
            earlier = cm.structure.navigation_profile([_OWNER])
            with patch.object(Path, "open", blocked):
                current = cm.structure.navigation_profile([_OWNER])
                locality = cm.structure.locality(_OWNER, max_depth=1)
            restored = cm.structure.navigation_profile([_OWNER])
    (row,) = assert_records(current["targets"])
    assert row["exact_test_caller_files"] == 0
    assert row["dimensions"] == locality["dimensions"]
    assert restored == earlier


def test_call_input_bound_only_disables_target_reuse(tmp_path: Path) -> None:
    _write(tmp_path, "owner.py", "def publish(): pass\n")
    _write(tmp_path, _CALLER, "from owner import publish\ndef test_it(): publish()\n")
    with _codemap(tmp_path) as cm:
        expected = cm.structure.navigation_profile([_OWNER])
        cm.structure._navigation_target_snapshot = None
        with patch.object(import_resolution, "_MAX_CACHED_CALL_INPUTS", 0):
            assert cm.structure.navigation_profile([_OWNER]) == expected
            assert cm.structure._navigation_target_snapshot is None


def test_export_reuse_still_checks_package_conflicts_and_readability(
    tmp_path: Path,
) -> None:
    path = "pkg/__init__.py"
    _write(tmp_path, path, "def publish(): pass\n")
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        imports = cm.structure.imports
        observe = imports._python_export_observation
        with (
            imports._observe_call_inputs(),
            patch.object(
                cm.source, "ensure_current", wraps=cm.source.ensure_current
            ) as check,
            patch.object(
                imports, "_loads_package_member", side_effect=[False, True, False]
            ) as conflicts,
        ):
            first = observe(path, "publish")
            assert first.kind == "local"
            assert observe(path, "publish").kind == "ambiguous"
            with patch.object(imports, "_read_python_ast", side_effect=PermissionError):
                assert observe(path, "publish").kind == "unknown"
            assert observe(path, "publish") is first
            assert conflicts.call_count == 3
            assert check.call_count == 4


@pytest.mark.parametrize("before_line", [None, 1, 2])
def test_repeated_export_after_same_size_edit_observes_new_target(
    tmp_path: Path,
    before_line: int | None,
) -> None:
    path = "facade.py"
    _write(tmp_path, path, "from left import publish\n")
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        imports = cm.structure.imports
        with imports._observe_call_inputs() as inputs:
            first = imports._python_export_observation(
                path, "publish", before_line=before_line
            )
            assert first.targets == ("left.publish",)
            assert (
                imports._python_export_observation(
                    path, "publish", before_line=before_line
                )
                is first
            )
            _write(tmp_path, path, "from west import publish\n")
            changed = imports._python_export_observation(
                path, "publish", before_line=before_line
            )
            assert changed.targets == ("west.publish",)
            assert not inputs.reusable


def test_export_source_costs_distinguish_snapshot_and_stable_source_reuse(
    tmp_path: Path,
) -> None:
    raw = b"def publish(): pass\r\n"
    (tmp_path / "lib.py").write_bytes(raw)
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        clear_ast_cache()
        imports = cm.structure.imports
        with (
            python_ast_session(),
            imports._observe_call_inputs(),
            observe_export_costs() as costs,
        ):
            first = imports._python_export_observation("lib.py", "publish")
            assert first.kind == "local"
            for _ in range(2):
                assert imports._python_export_observation("lib.py", "publish") is first
            # A memoized tree must not mask a newly failed source read.
            clear_ast_cache()
            with (
                observe_export_costs() as failed,
                patch.object(Path, "read_bytes", side_effect=PermissionError),
            ):
                assert (
                    imports._python_export_observation("lib.py", "publish").kind
                    == "unknown"
                )
            assert current_source_costs.get() is None

    detail = assert_object(costs.record()["source_detail"])
    assert detail["lookups"] == 3
    assert detail["forced_lookups"] == detail["source_cache_hits"] == 1
    assert detail["snapshot_reuses"] == detail["read_attempts"] == 2
    assert detail["bytes_read"] == 2 * len(raw)
    assert detail["metadata_checks"] == 5
    assert detail["parse_misses"] == 1 and detail["tree_hits"] == 0
    assert detail["longest_parse_seconds"] == detail["parse_seconds"]
    failure = assert_object(failed.record()["source_detail"])
    assert failure["failures"] == failure["read_attempts"] == 1
    assert failure["source_cache_hits"] == failure["bytes_read"] == 0
    assert failure["snapshot_reuses"] == failure["parse_misses"] == 0


def test_export_source_costs_include_unstable_reads_and_failed_parses(
    tmp_path: Path,
) -> None:
    path = tmp_path / "bad.py"
    raw = b"def ("
    path.write_bytes(raw)
    original = Path.read_bytes
    changed = False

    def change_during_read(member: Path) -> bytes:
        nonlocal changed
        data = original(member)
        if member == path and not changed:
            changed = True
            path.write_bytes(raw + b"\n")
        return data

    with _codemap(tmp_path) as cm:
        cm.index.sync()
        with (
            cm.structure.imports._observe_call_inputs(),
            observe_export_costs() as costs,
            patch.object(Path, "read_bytes", change_during_read),
        ):
            binding = cm.structure.imports._python_export_observation(
                "bad.py", "publish"
            )
        assert binding.kind == "unknown" and costs.requests == 0
        assert current_source_costs.get() is None
    detail = assert_object(costs.record()["source_detail"])
    assert detail["unstable_reads"] == detail["parse_misses"] == detail["failures"] == 1
    assert detail["forced_lookups"] == detail["read_attempts"] == 2
    assert detail["metadata_checks"] == 4
    assert detail["bytes_read"] == 2 * len(raw) + 1
    assert detail["source_cache_hits"] == 0
