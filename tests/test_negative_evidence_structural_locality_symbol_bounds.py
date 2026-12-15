from __future__ import annotations

from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks.codemap import CodeMap
from hashmarks.evidence_inspection import call_view
from hashmarks.navigation_table import navigation_table

_SYMBOL_LIMIT = 64


def _write(root: Path, rel: str, content: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _codemap(root: Path) -> CodeMap:
    return CodeMap(
        root,
        state_dir=root / ".hashmarks-test-state",
        artifact_db=root / ".hashmarks-test-artifacts.sqlite3",
    )


def _install_hidden_same_name_candidate(
    codemap: CodeMap, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = codemap.store.visible_symbol_candidates
    actual = [dict(row) for row in original("helper", limit=10)]
    assert len(actual) >= 2
    first, hidden = actual[:2]
    noise = [
        {
            **first,
            "path": f"archive/noise_{index:04d}.py",
            "evidence_visibility": "source",
        }
        for index in range(_SYMBOL_LIMIT - 1)
    ]
    probe = [first, *noise, hidden]
    assert len(probe) == _SYMBOL_LIMIT + 1

    def symbols_named(name: str, *, limit: int) -> list[dict[str, object]]:
        if name == "helper" and limit == _SYMBOL_LIMIT + 1:
            return probe[:limit]
        return original(name, limit=limit)

    monkeypatch.setattr(codemap.store, "visible_symbol_candidates", symbols_named)


def test_structural_locality_bound_cannot_manufacture_unique_call_target(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _write(tmp_path, "pkg/__init__.py", "")
    _write(
        tmp_path,
        "pkg/core.py",
        """
def helper(value):
    return value + 1


class Alternate:
    def helper(self, value):
        return value - 1


def authority(value):
    return helper(value)
""".lstrip(),
    )

    with _codemap(tmp_path) as codemap:
        codemap.index.sync()
        _install_hidden_same_name_candidate(codemap, monkeypatch)
        packet = codemap.structure.locality(
            "pkg/core.py::authority",
            max_depth=2,
            refresh=False,
        )
        helper = codemap.structure.locality(
            "pkg/core.py::helper",
            max_depth=0,
            refresh=False,
        )

    assert [row["symbol_id"] for row in assert_records(packet["nodes"])] == [
        "pkg/core.py::authority"
    ]
    assert assert_object(packet["dimensions"])["unresolved_call_count"] == 1
    unresolved = assert_records(packet["unresolved_calls"])[0]
    assert unresolved["target_text"] == "helper"
    assert unresolved["resolved_symbol_id"] is None
    assert unresolved["candidate_search"] == {
        "completeness": "incomplete",
        "truncation": "truncated",
        "negative_evidence_admissible": False,
        "uniqueness_admissible": False,
    }
    target = assert_records(helper["nodes"])[0]
    assert target["exact_caller_count"] == 0
    assert assert_records(target["unresolved_caller_candidates"])[0][
        "candidate_search"
    ] == {
        "completeness": "incomplete",
        "truncation": "truncated",
        "negative_evidence_admissible": False,
        "uniqueness_admissible": False,
    }


def test_structural_locality_complete_symbol_search_still_resolves_exact_call(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "pkg/__init__.py", "")
    _write(
        tmp_path,
        "pkg/core.py",
        """
def helper(value):
    return value + 1


def authority(value):
    return helper(value)
""".lstrip(),
    )

    with _codemap(tmp_path) as codemap:
        packet = codemap.structure.locality(
            "pkg/core.py::authority",
            max_depth=2,
        )

    assert {row["symbol_id"] for row in assert_records(packet["nodes"])} == {
        "pkg/core.py::authority",
        "pkg/core.py::helper",
    }
    helper_edge = next(
        row for row in assert_records(packet["edges"]) if row["target_text"] == "helper"
    )
    assert helper_edge["resolved_symbol_id"] == "pkg/core.py::helper"
    assert helper_edge["candidate_search"] == {
        "completeness": "complete",
        "truncation": "complete",
        "negative_evidence_admissible": True,
        "uniqueness_admissible": True,
    }


def test_structural_locality_bound_cannot_prove_qualified_root_absence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _write(tmp_path, "pkg/__init__.py", "")
    _write(
        tmp_path,
        "pkg/worker.py",
        """
class Worker:
    @staticmethod
    def helper(value):
        return value + 1

# There is no unique declaration binding for the import to qualify first.
if runtime_flag:
    Worker = unknown
""".lstrip(),
    )
    _write(
        tmp_path,
        "pkg/core.py",
        """
from pkg.worker import Worker as W


def authority(value):
    return W.helper(value)
""".lstrip(),
    )

    with _codemap(tmp_path) as codemap:
        codemap.index.sync()
        original = codemap.store.visible_symbol_candidates
        worker_rows = [
            dict(row) for row in original("Worker", limit=10) if row["kind"] == "class"
        ]
        assert len(worker_rows) == 1
        worker = worker_rows[0]
        noise = [
            {
                **worker,
                "path": f"archive/worker_noise_{index:04d}.py",
                "evidence_visibility": "source",
            }
            for index in range(_SYMBOL_LIMIT)
        ]
        probe = [*noise, worker]
        assert len(probe) == _SYMBOL_LIMIT + 1

        def symbols_named(name: str, *, limit: int) -> list[dict[str, object]]:
            if name == "Worker" and limit == _SYMBOL_LIMIT + 1:
                return probe[:limit]
            return original(name, limit=limit)

        monkeypatch.setattr(codemap.store, "visible_symbol_candidates", symbols_named)
        packet = codemap.structure.locality(
            "pkg/core.py::authority",
            max_depth=2,
            refresh=False,
        )

    assert [row["symbol_id"] for row in assert_records(packet["nodes"])] == [
        "pkg/core.py::authority"
    ]
    assert assert_object(packet["dimensions"])["unresolved_call_count"] == 1
    assert assert_object(packet["dimensions"])["external_or_unindexed_call_count"] == 0
    unresolved = assert_records(packet["unresolved_calls"])[0]
    assert unresolved["target_text"] == "W.helper"
    assert assert_object(unresolved["candidate_search"])["completeness"] == "incomplete"
    assert (
        assert_object(unresolved["candidate_search"])["negative_evidence_admissible"]
        is False
    )


@pytest.mark.parametrize("count", [1, _SYMBOL_LIMIT, _SYMBOL_LIMIT + 1])
def test_unqualified_imported_receiver_is_independent_of_candidate_truncation(
    tmp_path: Path, count: int
) -> None:
    _write(tmp_path, "pkg/__init__.py", "")
    _write(tmp_path, "pkg/worker.py", "def execute(): pass\n")
    _write(
        tmp_path, "caller.py", "from pkg import worker\ndef run(): worker.execute()\n"
    )
    _write(
        tmp_path,
        "neighbors.py",
        "".join(
            f"class C{i}:\n    def execute(self): pass\n" for i in range(count - 1)
        ),
    )
    targets = ["caller.py::run", "pkg/worker.py::execute"]
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile(targets)
        forward = cm.structure.locality(targets[0], max_depth=1, refresh=False)
        reverse = cm.structure.locality(targets[1], max_depth=0, refresh=False)
    bounded = count > _SYMBOL_LIMIT
    expected = {
        "completeness": "incomplete",
        "truncation": "truncated" if bounded else "complete",
        "negative_evidence_admissible": False,
        "uniqueness_admissible": False,
    }
    (edge,) = assert_records(forward["unresolved_calls"])
    assert edge["resolved_symbol_id"] is None
    assert edge["candidate_search"] == expected
    (owner,) = assert_records(reverse["nodes"])
    assert owner["exact_callers"] == []
    (incoming,) = assert_records(owner["unresolved_caller_candidates"])
    assert incoming["candidate_search"] == expected
    assert incoming["source"] == "run"
    for detail, category in (
        (forward, "calls"),
        (reverse, "unresolved_caller_candidates"),
    ):
        (shown,) = assert_records(assert_object(call_view(detail)[category])["shown"])
        assert shown["candidate_search"] == {
            "completeness": "incomplete",
            "truncation": expected["truncation"],
        }
    rows = assert_records(profile["targets"])
    assert assert_object(rows[0]["dimensions"])["unresolved_call_count"] == 1
    assert assert_object(rows[1]["coverage"])["unresolved_caller_candidates"] == 1
    for row in rows:
        coverage = assert_object(row["coverage"])
        assert coverage["candidate_search_bounded"] is bounded
        assert coverage["caller_reference_bound_complete"] is True
    assert navigation_table(profile).count("[limited: candidates]") == (
        2 if bounded else 0
    )
