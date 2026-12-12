from __future__ import annotations

from pathlib import Path

from contract_assertions import assert_object
from pytest import MonkeyPatch

from hashmarks.codemap import CodeMap
from hashmarks.codemap.model import SearchHit
from hashmarks.codemap.ownership_relation_types import OwnershipRelationGraph
from hashmarks.codemap.task_retrieval import _TaskRetrievalResult


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _duplicate_imports(root: Path, *, both_tests: bool = True) -> None:
    for module in ("formatting", "formatting_alt"):
        _write(
            root / f"src/{module}.py",
            "def normalize_value(value: str) -> str:\n    return value.strip()\n",
        )
        if both_tests or module == "formatting":
            _write(
                root / f"tests/test_{module}.py",
                f"from src.{module} import normalize_value\n\n"
                "def test_normalize_value():\n    assert normalize_value(' a ') == 'a'\n",
            )


def test_one_returned_test_import_cannot_settle_duplicate_definitions(
    tmp_path: Path,
) -> None:
    _duplicate_imports(tmp_path)
    task = "Inspect normalize_value behavior and its tests"
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        narrow = codemap.tasks.evidence(task, limit=1, per_role=1)
        brief = codemap.tasks.decision_brief(task, limit=1, per_role=1)
        wide = codemap.tasks.evidence(task)

    assert narrow["retrieval"]["bounds"]["canonical_truncation"] == "truncated"
    assert len(narrow["retrieval"]["results"]) == 1
    for packet in (narrow, wide):
        ownership = packet["ownership"]
        assert ownership["ambiguity"]["task_local_structural_owners"] == [
            "src/formatting.py",
            "src/formatting_alt.py",
        ]
        assert ownership["status"] == "ambiguous"
        assert ownership["owner"] is None
        assert ownership["source_evidence"] is None
        assert ownership["next_read"] is None
    assert narrow["ownership"]["candidate"] is not None
    assert narrow["ownership"]["basis"] is None
    assert narrow["ownership"]["proof_scope_complete"] is False
    assert narrow["verification"]["relevance"]["selection_reason"] == "no-edit-owner"
    assert (
        narrow["ownership"]["authority_proof_identity"]
        == wide["ownership"]["authority_proof_identity"]
    )
    assert brief["edit"] is None
    assert assert_object(brief["discrimination"])["needed"] is True


def test_upstream_bound_cannot_be_repaired_by_an_import_from_one_hit(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    _duplicate_imports(tmp_path)
    task = "Inspect normalize_value behavior and its tests"
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        observed = cm.search.observe_task(task, limit=1)
        assert observed.hits[0].path == "tests/test_formatting.py"
        monkeypatch.setattr(
            cm.search,
            "observe_task",
            lambda _task, *, limit: _TaskRetrievalResult.project(
                observed.hits + observed.omitted_hits, limit, {"task-view-result-limit"}
            ),
        )
        packet = cm.tasks.evidence(task, limit=1)
    assert packet["ownership"]["owner"] is None
    assert packet["ownership"]["next_read"] is None
    assert packet["ownership"]["proof_scope_complete"] is False


def test_independent_explicit_identity_survives_a_bounded_import_observation(
    tmp_path: Path,
) -> None:
    _duplicate_imports(tmp_path)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        for task, basis in (
            ("Inspect src.formatting_alt.normalize_value behavior", "qualified-symbol"),
            ("Inspect normalize_value in src/formatting_alt.py", "literal-path"),
        ):
            packet = codemap.tasks.evidence(task, limit=1, per_role=1)
            assert packet["retrieval"]["bounds"]["canonical_truncation"] == "truncated"
            ownership = packet["ownership"]
            assert ownership["status"] == "resolved"
            assert ownership["basis"] == basis
            assert ownership["owner"] is not None
            assert ownership["owner"]["path"] == "src/formatting_alt.py"


def test_complete_task_scope_can_discriminate_duplicates_by_exact_import(
    tmp_path: Path,
) -> None:
    _duplicate_imports(tmp_path, both_tests=False)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.tasks.evidence(
            "Inspect normalize_value behavior and its tests"
        )

    assert packet["retrieval"]["bounds"]["canonical_completeness"] == "complete"
    assert packet["ownership"]["basis"] == "exact-import-owner"
    owner = packet["ownership"]["owner"]
    assert owner is not None and owner["path"] == "src/formatting.py"


def _fixture(root: Path) -> tuple[str, tuple[SearchHit, ...]]:
    _write(root / "src/__init__.py", "")
    _write(root / "src/owner_a.py", "def owner_a():\n    return 1\n")
    _write(root / "src/owner_b.py", "def owner_b():\n    return 2\n")
    hits = []
    terms = []
    for index in range(1, 10):
        term = f"anchor{index:02d}"
        path = f"src/route_{index:02d}.py"
        _write(root / path, f"def process_{term}():\n    return {index}\n")
        hits.append(
            SearchHit(
                path=path,
                score=float(10 - index),
                kind="symbol",
                name=f"process_{term}",
                qualname=f"process_{term}",
            )
        )
        terms.append(term)
    return "Fix behavior " + " ".join(terms), tuple(hits)


def _graph(
    task: str, start_path: str, *, max_depth: int = 2, incomplete: bool = False
) -> OwnershipRelationGraph:
    owner = "src/owner_b.py" if start_path.endswith("09.py") else "src/owner_a.py"
    selected = None if incomplete and start_path.endswith("09.py") else owner
    complete = not (incomplete and selected is None)
    return {
        "schema": "hashmarks.ownership-relation-graph.v1",
        "task": task,
        "start_path": start_path,
        "max_depth": max_depth,
        "nodes": [],
        "edges": [],
        "selection_reason": "test-fixture",
        "negative_evidence_admissible": complete,
        "uniqueness_admissible": complete,
        "truncation": "complete" if complete else "truncated",
        "bounds": {
            "max_depth": max_depth,
            "edges_per_path": 100,
            "node_symbols": 12,
            "symbols_per_alias": 12,
            "symbol_candidates": 5000,
        },
        "cycle_policy": "bounded-ancestor-cycle-cutoff-plus-revisit-deduplication",
        "relation_authority": "imports-and-calls-are-evidence-not-ownership-truth",
        "secret_knowledge_used": False,
        "selected": selected,
        "candidates": (
            [
                {
                    "path": selected,
                    "depth": 1,
                    "corroboration": ["task-locality"],
                    "relations": ["imports"],
                    "exact_edges": 1,
                    "task_locality_terms": [],
                }
            ]
            if selected
            else []
        ),
        "owner_path": (
            [{"from": start_path, "to": selected, "relation": "imports"}]
            if selected
            else []
        ),
        "completeness": "complete" if complete else "incomplete",
        "search_bound_reasons": ([] if complete else ["edge-per-path-limit"]),
        "cycle_count": 0,
        "revisit_count": 0,
    }


def test_ninth_source_start_changes_observed_structural_ambiguity(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    task, hits = _fixture(tmp_path)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        monkeypatch.setattr(
            codemap.search,
            "observe_task",
            lambda _task, *, limit=20: _TaskRetrievalResult(
                hits[:limit], ("fixture-observation-scope-unknown",)
            ),
        )
        monkeypatch.setattr(
            codemap.ownership,
            "relations",
            _graph,
        )
        first_eight = codemap.tasks.action_map(task, limit=8, per_role=1)
        all_nine = codemap.tasks.action_map(task, limit=9, per_role=1)
        wider_display = codemap.tasks.action_map(task, limit=9, per_role=4)
        packet = codemap.tasks.decision_packet(task, limit=9, per_role=1)

    assert first_eight["structural_starts"]["observed_owners"] == ["src/owner_a.py"]
    assert first_eight["structural_starts"]["limit_reached"] is True
    assert first_eight["ownership_authority"]["owner_resolved"] is False
    starts = all_nine["structural_starts"]
    assert [row["start_path"] for row in starts["candidates"]] == [
        hit.path for hit in hits
    ]
    assert starts["observed_owners"] == ["src/owner_a.py", "src/owner_b.py"]
    assert starts["retrieval_completeness"] == "unknown"
    assert all_nine["ambiguity"]["reason"] == "multiple-task-local-structural-owners"
    assert wider_display["structural_starts"] == starts
    assert packet["edit"] is None
    assert assert_object(packet["structural_start_summary"])["candidate_count"] == 9


def test_unselected_graph_bound_and_stale_competitor_remain_visible(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    task, hits = _fixture(tmp_path)
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        monkeypatch.setattr(
            codemap.search,
            "observe_task",
            lambda _task, *, limit=20: _TaskRetrievalResult(
                hits[:limit], ("fixture-observation-scope-unknown",)
            ),
        )
        monkeypatch.setattr(
            codemap.ownership,
            "relations",
            lambda task, start_path, *, max_depth=2: _graph(
                task, start_path, max_depth=max_depth, incomplete=True
            ),
        )
        bounded = codemap.tasks.action_map(task, limit=9)
        last = bounded["structural_starts"]["candidates"][-1]
        assert last["status"] == "graph-incomplete"
        assert last["graph_bound_reasons"] == ["edge-per-path-limit"]
        assert (
            bounded["ambiguity"]["reason"] == "structural-start-observation-incomplete"
        )

        monkeypatch.setattr(
            codemap.ownership,
            "relations",
            _graph,
        )
        codemap.index.sync(["src/route_09.py"])
        before = codemap.tasks.action_map(task, limit=9)
        assert before["structural_starts"]["observed_owners"] == [
            "src/owner_a.py",
            "src/owner_b.py",
        ]
        generation = codemap.store.generation()
        (tmp_path / "src/owner_b.py").unlink()
        after = codemap.tasks.action_map(task, limit=9)
        after_generation = codemap.store.generation()

    assert after_generation > generation
    assert after["structural_starts"]["observed_owners"] == ["src/owner_a.py"]
    assert after["structural_starts"]["candidates"][-1]["status"] == "stale"
    assert after["ambiguity"]["reason"] == "structural-start-observation-incomplete"
