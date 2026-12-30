"""Navigation profiles observe the existing locality scope in one generation."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_array, assert_object, assert_records
from test_structural_locality import _codemap, _write

from hashmarks.cli import main
from hashmarks.codemap.structural_locality_measurement import locality_file_metrics
from hashmarks.codemap.structural_locality_model import locality_identity
from hashmarks.evidence_inspection import call_view
from hashmarks.navigation_table import navigation_table


def test_profile_uses_one_sync_and_agrees_with_detail(tmp_path: Path) -> None:
    _write(tmp_path, "money.py", "def round_price(n):\n    return round(n, 2)\n")
    _write(
        tmp_path,
        "bill.py",
        "from money import round_price\n"
        "def price(n):\n    return round_price(n)\n"
        "def tax(n):\n    return round_price(n * 0.1)\n",
    )
    _write(
        tmp_path,
        "tests/test_bill.py",
        "from bill import price\ndef test_price(): assert price(2) == 2\n",
    )
    targets = ["bill.py::tax", "bill.py::price"]
    with _codemap(tmp_path) as cm:
        with patch.object(cm.index, "sync", wraps=cm.index.sync) as sync:
            profile = cm.structure.navigation_profile(targets)
            sync.assert_called_once_with(include_base_snapshot=False)
        rows = assert_records(profile["targets"])
        assert [row["target"] for row in rows] == targets
        for target, row in zip(targets, rows, strict=True):
            detail = cm.structure.locality(target, max_depth=1, refresh=False)
            assert profile["repository_identity"] == detail["repository_identity"]
            assert row["dimensions"] == detail["dimensions"]
            assert row["source_identity"] == detail["source_identity"]
            assert row["verification_paths"] == ["tests/test_bill.py"]
            assert row["span_lines"] == 2
            assert assert_object(row["dimensions"])["context_lines"] == 4
    assert profile["summary"] == {
        "symbol_count": 3,
        "file_count": 2,
        "context_lines": 6,
        "verifier_file_count": 1,
    }
    assert assert_object(profile["freshness"])["state"] == "current"
    assert profile["evidence_identity"] == locality_identity(
        {key: value for key, value in profile.items() if key != "evidence_identity"}
    )


def test_automatic_selection_refreshes_and_preserves_partial_scope(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "pkg/run.py", "def a(): pass\ndef b():\n    return 2\n")
    _write(tmp_path, "other.py", "def c():\n    value = 2\n    return value\n")
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(path="pkg/", limit=1)
        _write(tmp_path, "pkg/run.py", "def a():\n    return 1\ndef b(): pass\n")
        second = cm.structure.navigation_profile(path="pkg", limit=1)
        empty = cm.structure.navigation_profile(path="missing")
    assert first["selection"] == {
        "basis": "longest-indexed-callables",
        "path": "pkg",
        "limit": 1,
        "eligible_count": 2,
        "selected_count": 1,
        "omitted_count": 1,
    }
    assert assert_records(first["targets"])[0]["target"] == "pkg/run.py::b"
    assert assert_records(second["targets"])[0]["target"] == "pkg/run.py::a"
    assert first["repository_identity"] != second["repository_identity"]
    assert first["evidence_identity"] != second["evidence_identity"]
    assert empty["targets"] == []
    assert empty["negative_evidence_admissible"] is False


def test_nested_spans_and_verifier_previews_count_shared_evidence_once(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "billing.py",
        "class Invoice:\n    def total(self):\n        return 42\n",
    )
    for number in range(5):
        _write(
            tmp_path,
            f"tests/test_total_{number}.py",
            "from billing import Invoice\ndef test_total(): assert Invoice().total() == 42\n",
        )
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile(
            ["billing.py::Invoice", "billing.py::Invoice.total"]
        )
    summary = assert_object(profile["summary"])
    assert summary["context_lines"] == 3
    assert summary["symbol_count"] == 2
    assert summary["verifier_file_count"] == 5
    for target in assert_records(profile["targets"]):
        assert target["verification_paths"] == [
            f"tests/test_total_{i}.py" for i in range(3)
        ]
        assert target["verification_paths_omitted"] == 2


@pytest.mark.parametrize(
    ("first_call", "unresolved"),
    [("", 0), ("    helper()\n", 1)],
    ids=["external-only", "mixed"],
)
def test_truncated_calls_do_not_create_spurious_unresolved_calls(
    tmp_path: Path, first_call: str, unresolved: int
) -> None:
    calls = "".join(f"    handle_{n}()\n" for n in range(70))
    _write(
        tmp_path,
        "worker.py",
        "@decorate\ndef helper(): pass\ndef run():\n" + first_call + calls,
    )
    with _codemap(tmp_path) as cm:
        result = cm.structure.navigation_profile(["worker.py::run"])
        detail = cm.structure.locality("worker.py::run", max_depth=1, refresh=False)
    row = assert_records(result["targets"])[0]
    assert assert_object(row["coverage"])["call_limit_reached"] is True
    dimensions = assert_object(row["dimensions"])
    assert dimensions["unresolved_call_count"] == unresolved
    assert dimensions["external_or_unindexed_call_count"] == 64 - unresolved
    assert detail["dimensions"] == dimensions
    direct = call_view(detail)
    assert direct["unresolved_calls"] == unresolved
    assert direct["call_limits"] == [
        {
            "source_symbol_id": "worker.py::run",
            "reason": "call-limit-reached",
            "limit": 64,
            "truncated": 6 + bool(first_call),
        }
    ]
    assert assert_object(row["coverage"])["call_limit_truncated_rows"] == 6 + bool(
        first_call
    )


@pytest.mark.parametrize(("peers", "bounded"), [(63, False), (64, True)])
def test_candidate_bound_survives_both_directions_of_a_call(
    tmp_path: Path, peers: int, bounded: bool
) -> None:
    # Decoration keeps the binding unresolved even with a complete search.
    _write(
        tmp_path,
        "core.py",
        "@decorate\ndef helper(): return 1\ndef run(): return helper()\n",
    )
    _write(
        tmp_path,
        "peers.py",
        "".join(f"class C{i}:\n    def helper(self): pass\n" for i in range(peers)),
    )
    targets = ["core.py::helper", "core.py::run"]
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile(targets)
        detail = cm.structure.locality(targets[0], max_depth=1, refresh=False)

    root = assert_records(detail["nodes"])[0]
    (caller,) = assert_records(root["unresolved_caller_candidates"])
    search = assert_object(caller["candidate_search"])
    assert search["completeness"] == ("incomplete" if bounded else "complete")
    table = navigation_table(profile)
    for row in assert_records(profile["targets"]):
        coverage = assert_object(row["coverage"])
        assert coverage["candidate_search_bounded"] is bounded
        assert coverage["caller_reference_bound_complete"] is True
        assert coverage["call_limit_reached"] is False
        assert coverage["call_limit_truncated_rows"] == 0
        line = next(line for line in table.splitlines() if str(row["target"]) in line)
        assert ("[limited: candidates]" in line) is bounded
    helper = next(
        row for row in assert_records(profile["targets"]) if row["target"] == targets[0]
    )
    coverage = assert_object(helper["coverage"])
    assert coverage["unresolved_caller_candidates"] == 1
    (site,) = assert_records(coverage["unresolved_caller_candidate_sites"])
    assert site["path"] == "core.py"
    assert site["source"] == "run"
    ids = assert_array(site["candidate_symbol_ids"])
    assert "core.py::helper" in ids
    assert len(ids) == (peers if bounded else 1)
    assert assert_object(site["candidate_search"])["completeness"] == (
        "incomplete" if bounded else "complete"
    )
    assert coverage["unresolved_caller_candidates_omitted"] == 0


def test_no_competing_target_contributes_to_context(tmp_path: Path) -> None:
    for name in ("left", "right"):
        _write(tmp_path, f"{name}.py", "def cost(): return 1\n")
    _write(
        tmp_path,
        "bill.py",
        "from left import cost\nfrom right import cost\ndef total(): return cost()\n",
    )
    with _codemap(tmp_path) as cm:
        result = cm.structure.navigation_profile(["bill.py::total"])
    row = assert_records(result["targets"])[0]
    dimensions = assert_object(row["dimensions"])
    assert dimensions["unresolved_call_count"] == 1
    assert dimensions["context_lines"] == dimensions["file_count"] == 1


def test_profile_preserves_visibility(tmp_path: Path) -> None:
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern="outline.py"\nvisibility="outline"\n',
    )
    _write(tmp_path, "outline.py", "def run(): pass\n")
    with _codemap(tmp_path) as cm:
        assert cm.structure.navigation_profile()["targets"] == []
        with pytest.raises(PermissionError, match="source visibility"):
            cm.structure.navigation_profile(["outline.py::run"])
        with pytest.raises(KeyError, match="not found"):
            cm.structure.navigation_profile(["other.py::run"])


@pytest.mark.parametrize(
    ("targets", "path", "limit"),
    [
        ([], None, None),
        (["a.py::a"] * 17, None, None),
        (["a.py::a", "./a.py::a"], None, None),
        (["run"], None, None),
        ([" a.py::a"], None, None),
        (["a.py::a "], None, None),
        (["../x::f"], None, None),
        (None, "../src", None),
        (None, None, 0),
        (None, None, 17),
        (None, None, True),
        (["a.py::a"], "src", None),
        (["a.py::a"], None, 1),
    ],
)
def test_bad_request_fails_before_indexing(
    tmp_path: Path, targets: list[str] | None, path: str | None, limit: int | None
) -> None:
    with _codemap(tmp_path) as cm, patch.object(cm.index, "sync") as sync:
        with pytest.raises(ValueError):
            cm.structure.navigation_profile(targets, path=path, limit=limit)
        sync.assert_not_called()


def test_cli_native_and_table_views(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _write(tmp_path, "pkg/work.py", "def read(): pass\ndef run():\n    read()\n")
    args = ["--workspace", str(tmp_path), "navigation-profile"]
    assert main([*args, "--path", "pkg", "--limit", "1"]) == 0
    packet = json.loads(capsys.readouterr().out)
    assert packet["targets"][0]["target"] == "pkg/work.py::run"
    assert packet["targets"][0]["dimensions"]["context_lines"] == 3
    assert main([*args, "pkg/work.py::read", "pkg/work.py::run", "--table"]) == 0
    text = capsys.readouterr().out
    assert "2 of 2" in text
    assert text.index("pkg/work.py::read") < text.index("pkg/work.py::run")
    assert "3 distinct lines in 1 file " in text
    assert main([*args, "--path", "missing", "--table"]) == 0
    assert "No eligible indexed" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("header", "unresolved"),
    [
        ("from dataclasses import dataclass\n@dataclass(slots=True)", True),
        (
            "from dataclasses import dataclass\n@dataclass(frozen=True, slots=True)",
            True,
        ),
        ("from dataclasses import dataclass\n@dataclass", False),
        ("from dataclasses import dataclass\n@dataclass()", False),
        ("from dataclasses import dataclass\n@dataclass(frozen=True)", False),
        ("def dataclass(cls): return object\n@dataclass", True),
    ],
)
def test_cli_dataclass_candidate_keeps_identity_uncertain(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], header: str, unresolved: bool
) -> None:
    _write(
        tmp_path,
        "example.py",
        header + "\nclass Sample:\n    count: int\ndef read(): return Sample(1)\n",
    )
    target = "example.py::read"
    candidate = "example.py::Sample"
    workspace = ["--workspace", str(tmp_path)]
    args = [*workspace, "navigation-profile", target]
    assert main(args) == 0
    row = json.loads(capsys.readouterr().out)["targets"][0]
    assert main([*workspace, "structural-locality", target]) == 0
    detail = json.loads(capsys.readouterr().out)
    assert row["dimensions"] == detail["dimensions"]
    assert row["dimensions"]["symbol_count"] == (1 if unresolved else 2)
    assert row["dimensions"]["unresolved_call_count"] == int(unresolved)
    assert main([*args, "--table"]) == 0
    table = capsys.readouterr().out
    edge = detail["edges"][0]
    assert edge["resolved_symbol_id"] == (None if unresolved else candidate)
    assert edge["candidate_symbol_ids"] == [candidate]
    if unresolved:
        assert row["coverage"]["unresolved_call_sites"] == [edge]
        assert edge["binding_limitation"] == "decorated-class-identity-not-qualified"
        assert candidate in table
        assert f"example.py:{edge['line']}" in table
    else:
        assert row["coverage"]["unresolved_call_sites"] == []
        assert "binding_limitation" not in edge
        assert candidate not in table


def test_ambiguous_names_stay_candidate_only_in_table(tmp_path: Path) -> None:
    _write(tmp_path, "left.py", "class Sample: pass\n")
    _write(tmp_path, "right.py", "class Sample: pass\n")
    _write(
        tmp_path,
        "example.py",
        "from left import Sample\nfrom right import Sample\ndef read(): return Sample()\n",
    )
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile(["example.py::read"])
    row = assert_records(profile["targets"])[0]
    (site,) = assert_records(assert_object(row["coverage"])["unresolved_call_sites"])
    assert site["resolved_symbol_id"] is None
    assert "binding_limitation" not in site
    ids = assert_array(site["candidate_symbol_ids"])
    assert "left.py::Sample" in ids
    assert "right.py::Sample" in ids
    table = navigation_table(profile)
    assert "left.py::Sample" in table
    assert "right.py::Sample" in table


def test_outgoing_unresolved_preview_keeps_site_bound_and_counts(
    tmp_path: Path,
) -> None:
    declarations = "".join(f"@decorate\ndef call{i}(): pass\n" for i in range(10))
    calls = "".join(f"    call{i}()\n" for i in range(10))
    _write(tmp_path, "example.py", declarations + "def run():\n" + calls)
    target = "example.py::run"
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile([target])
        detail = cm.structure.locality(target, max_depth=1, refresh=False)
    row = assert_records(profile["targets"])[0]
    coverage = assert_object(row["coverage"])
    sites = assert_records(coverage["unresolved_call_sites"])
    assert len(sites) == 8
    assert coverage["unresolved_call_sites_omitted"] == 2
    assert assert_object(row["dimensions"])["unresolved_call_count"] == 10
    assert row["dimensions"] == detail["dimensions"]
    assert all(site["resolved_symbol_id"] is None for site in sites)
    table = navigation_table(profile)
    shown = [site["candidate_symbol_ids"] for site in sites]
    assert all(len(assert_array(ids)) == 1 for ids in shown)
    assert sum(f"example.py::call{i}" in table for i in range(10)) == 8


@pytest.mark.parametrize(
    ("raw", "expected_lines"),
    [
        pytest.param(b"value = 1\nvalue = 2\n", 2, id="lf"),
        pytest.param(b"value = 1\r\nvalue = 2\r\n", 2, id="crlf"),
        pytest.param(b"value = 1\rvalue = 2\r", 2, id="cr"),
        pytest.param(b"a = 1\r\nb = 2\rc = 3\n", 3, id="mixed"),
        pytest.param(b"value = 1\rvalue = 2", 2, id="unterminated-cr"),
        pytest.param(b"value = 1\nvalue = 2", 2, id="unterminated-lf"),
        pytest.param(b"", 0, id="empty"),
        pytest.param(b"\r\n\r\n", 2, id="blank-lines"),
        pytest.param(
            "# \v\f\x85\u2028\u2029\nvalue = 1".encode(),
            2,
            id="nonphysical-separators",
        ),
    ],
)
def test_file_metrics_counts_physical_newlines_without_rewriting_bytes(
    tmp_path: Path, raw: bytes, expected_lines: int
) -> None:
    path = tmp_path / "settings.py"
    path.write_bytes(raw)
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        metrics = locality_file_metrics(cm.structure, "settings.py")
    assert metrics == {"lines": expected_lines, "bytes": len(raw)}
    assert path.read_bytes() == raw


def test_profile_cr_only_file_lines_match_indexed_declaration_span(
    tmp_path: Path,
) -> None:
    raw = b"def example():\r    value = 2\r    return value\r"
    (tmp_path / "example.py").write_bytes(raw)
    with _codemap(tmp_path) as cm:
        packet = cm.structure.navigation_profile(["example.py::example"])
    row = assert_records(packet["targets"])[0]
    assert row["file"] == {"lines": 3, "bytes": len(raw)}
    assert row["lines"] == [1, 3]
    assert row["span_lines"] == 3
    assert assert_object(row["dimensions"])["context_lines"] == 3
