"""A rejected spelling leaves ownership unknown and both live reads intact."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_integer, assert_object
from test_structural_locality import _codemap, _write

from hashmarks.codemap import store_queries
from hashmarks.codemap.python_exports import PythonExportBindings, observe_export_costs
from hashmarks.navigation_table import navigation_table
from hashmarks.python_ast_cache import clear_ast_cache, python_ast_session

_FACADE = "pkg/__init__.py"


def _read(report: dict[str, object]) -> dict[str, object]:
    return assert_object(assert_object(report["diagnostics"])["accepted_read"])


def test_filtered_profile_preserves_evidence_and_store_reads(tmp_path: Path) -> None:
    _write(tmp_path, "src/owner.py", "def publish(value): return value\n")
    _write(tmp_path, _FACADE, "MARKER = 42\n" + "# padding\n" * 560)
    _write(
        tmp_path,
        "pkg/client.py",
        "from pkg import publish\ndef run(): return publish(42)\n",
    )
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        clear_ast_cache()
        profile = cm.structure.navigation_profile
        actual = profile(path="src", limit=1, result_mode="diagnostics")
        warm = profile(path="src", limit=1, result_mode="diagnostics")
        assert _read(warm)["targets_reused"] is True
        assert warm["profile"] == actual["profile"]
    clear_ast_cache()
    with (
        _codemap(tmp_path) as cm,
        patch.object(cm.store, "retained_python_artifact", return_value=None),
        patch.object(PythonExportBindings, "may_reexport", return_value=True),
    ):
        expected = cm.structure.navigation_profile(
            path="src", limit=1, result_mode="diagnostics"
        )
    assert actual["profile"] == expected["profile"]
    new, old = _read(actual), _read(expected)
    assert new["store_reads"] == old["store_reads"]
    fast, full = (assert_object(x["python_exports"]) for x in (new, old))
    probes = assert_integer(full["reexport_scans"])
    assert probes > 1 and fast["reexport_scans"] == 0
    assert fast["reexport_filters"] == fast["source_filters"] == probes
    assert f"{probes} re-export scans skipped" in navigation_table(actual)
    left, right = (assert_object(x["source_detail"]) for x in (fast, full))
    assert left["parse_misses"] == 0 and right["parse_misses"] == 1
    for key in ("lookups", "metadata_checks", "forced_lookups", "bytes_read"):
        assert left[key] == right[key]
    assert (
        assert_integer(assert_object(new["python_parsing"])["misses"])
        == assert_integer(assert_object(old["python_parsing"])["misses"]) - 1
    )


@pytest.mark.parametrize(
    ("source", "kind", "targets"),
    [
        ("from .impl import *", "star", [".impl.K"]),
        ("from .impl import K", "reexport", [".impl.K"]),
        ("from .impl import run as K", "reexport", [".impl.run"]),
        (
            "from .impl import K\nfrom .other import K",
            "ambiguous",
            [".impl.K", ".other.K"],
        ),
        ("def (", "unknown", []),
        ("# coding: no-such-codec\nvalue = 1", "unknown", []),
        ("K = 3", "local", []),
    ],
)
def test_uncertain_or_possible_spelling_keeps_parser(
    tmp_path: Path, source: str, kind: str, targets: list[str]
) -> None:
    _write(tmp_path, _FACADE, source + "\n")
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        clear_ast_cache()
        imports = cm.structure.imports
        with (
            cm.store.reconciliation_snapshot(track_python=True),
            imports._observe_call_inputs() as inputs,
            observe_export_costs() as costs,
        ):
            assert imports._python_export_binding(_FACADE, "K") == (kind, targets)
            assert imports._python_reexport_targets(_FACADE, "K") == targets
            assert costs.source_filters == costs.reexport_filters == 0
            assert costs.source.failures == (kind == "unknown")
            assert inputs.reusable is (kind != "unknown")


def test_second_probe_rechecks_exact_input_and_later_queries_can_parse(
    tmp_path: Path,
) -> None:
    original = "from .impl import other\n"
    _write(tmp_path, _FACADE, original)
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        clear_ast_cache()
        imports = cm.structure.imports
        with (
            cm.store.reconciliation_snapshot(track_python=True),
            imports._observe_call_inputs() as inputs,
            observe_export_costs() as costs,
            python_ast_session(),
        ):
            assert imports._python_export_binding(_FACADE, "serve") == ("unknown", [])
            assert costs.source_filters == 1 and costs.source.parse_misses == 0
            assert _FACADE in inputs.keys
            assert imports._python_export_binding(_FACADE, "other") == (
                "reexport",
                [".impl.other"],
            )
            assert costs.source.parse_misses == 1
            _write(tmp_path, _FACADE, original.replace("other", "serve"))
            assert imports._python_reexport_targets(_FACADE, "serve") == [".impl.serve"]
            assert not inputs.reusable
        assert cm.store.retained_python_artifact(_FACADE) is None


@pytest.mark.parametrize(
    "reason", ["budget", "different-bytes", "different-parser", "no-opt-in"]
)
def test_unqualified_artifact_cannot_filter_by_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reason: str
) -> None:
    _write(tmp_path, _FACADE, "MARKER = 1\n")
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        clear_ast_cache()
        imports = cm.structure.imports
        if reason == "budget":
            monkeypatch.setattr(store_queries, "_MAX_RECONCILIATION_ROWS", 0)
        with (
            cm.store.reconciliation_snapshot(track_python=reason != "no-opt-in"),
            imports._observe_call_inputs() as inputs,
            observe_export_costs() as costs,
        ):
            assert imports._python_export_binding(_FACADE, "serve") == ("unknown", [])
            if reason == "different-bytes":
                _write(tmp_path, _FACADE, "MARKER = 2\n")
            if reason == "different-parser":
                monkeypatch.setattr(
                    cm.store, "retained_python_artifact", lambda _: "wrong"
                )
            assert imports._python_reexport_targets(_FACADE, "serve") == []
            assert costs.reexport_filters == 0
            assert costs.reexport_index_filters == (reason in {"budget", "no-opt-in"})
            assert costs.reexport_scans + costs.reexport_index_filters == 1
            assert inputs.reusable is (reason != "different-bytes")


def test_overlap_keeps_tree_and_only_skips_scan_for_same_snapshot(
    tmp_path: Path,
) -> None:
    original = "from .impl import other\n"
    _write(tmp_path, _FACADE, original)
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        clear_ast_cache()
        imports = cm.structure.imports
        with (
            cm.store.reconciliation_snapshot(),
            imports._observe_call_inputs() as inputs,
            observe_export_costs() as costs,
        ):
            assert imports._python_export_binding(_FACADE, "serve") == ("unknown", [])
            assert imports._python_reexport_targets(_FACADE, "serve") == []
            assert costs.reexport_index_filters == 1 and costs.reexport_scans == 0
            _write(tmp_path, _FACADE, original.replace("other", "serve"))
            assert imports._python_reexport_targets(_FACADE, "serve") == [".impl.serve"]
            assert costs.reexport_scans == 1 and not inputs.reusable


def test_overlap_reports_unique_trees_separately_from_scans(tmp_path: Path) -> None:
    _write(tmp_path, "owner.py", "def publish(value): return value\n")
    _write(tmp_path, _FACADE, "MARKER = 42\n")
    _write(
        tmp_path,
        "pkg/client.py",
        "from pkg import publish\ndef run(): return publish(42)\n",
    )
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        clear_ast_cache()
        report = cm.structure.navigation_profile(
            limit=16, overlap=True, result_mode="diagnostics"
        )
    read = _read(report)
    costs = assert_object(read["python_exports"])
    assert (
        costs["source_filters"]
        == costs["reexport_filters"]
        == costs["reexport_scans"]
        == 0
    )
    assert assert_integer(costs["reexport_index_filters"]) > 1
    inputs = assert_object(assert_object(read["python_parsing"])["inputs"])
    trees = assert_object(assert_object(inputs["exports"])["tree_use"])
    assert trees["overlap"] == 1 and trees["reexport_targets"] == 0
    assert "skipped by binding index" in navigation_table(report)
