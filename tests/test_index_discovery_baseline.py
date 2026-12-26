"""Member-only publication cannot establish the repository's verification scope."""

from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks import CodeMap
from hashmarks.mcp_surface import HashmarksMcpSurface

_TASK = "change widget behavior and verify widget test"


def _repo(root: Path) -> None:
    root.mkdir()
    (root / "owner.py").write_text("def widget(): return 42\n")
    (root / "helper.py").write_text("def helper(): pass\n")
    (root / "test_owner.py").write_text(
        "from owner import widget\ndef test_widget(): assert widget() == 42\n"
    )


def _check_incremental_discovery(cm: CodeMap, root: Path) -> None:
    """The full walk must leave a usable baseline for the next new member."""
    assert cm.index.has_discovery_baseline()
    (root / "added.py").write_text("def added(): pass\n")
    cm.index.reconcile_new_files()
    assert "added.py" in cm.store.paths()


@pytest.mark.parametrize("reopen", [False, True])
@pytest.mark.parametrize("first_query", ["verification-explanation", "task-evidence"])
def test_scoped_source_then_repository_query_finds_the_existing_verifier(
    tmp_path: Path, reopen: bool, first_query: str
) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    _repo(root)
    surface = HashmarksMcpSurface(str(root), state_dir=str(state))
    try:
        surface.source_observation(["owner.py"], literal="widget")
        assert surface._map.store.paths() == {"owner.py"}
        if reopen:
            surface.close()
            surface = HashmarksMcpSurface(str(root), state_dir=str(state))
        cm = surface._map
        with patch.object(cm.index, "_discover", wraps=cm.index._discover) as discover:
            surface.source_observation(
                ["helper.py"], result_mode="scope", literal="helper"
            )
            discover.assert_not_called()
            assert cm.store.paths() == {"owner.py", "helper.py"}
            if first_query == "verification-explanation":
                response = surface.repository_intelligence_query(
                    first_query, _TASK, member_path="test_owner.py", presentation="none"
                )
                assert assert_object(response["result"])["status"] == "selected"
            evidence = surface.task_evidence(_TASK)
            relevance = assert_object(
                assert_object(evidence["verification"])["relevance"]
            )
            assert relevance["candidate_count"] == 1
            assert assert_object(relevance["selected"])["path"] == "test_owner.py"
            _check_incremental_discovery(cm, root)
            discover.assert_called_once()
    finally:
        surface.close()


def test_full_then_partial_sync_survives_reopen_but_clean_resets_discovery(
    tmp_path: Path,
) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    _repo(root)
    with CodeMap(root, state_dir=state) as cm:
        cm.index.sync()
        (root / "owner.py").write_text("def widget(): return 24\n")
        assert cm.index.sync(["owner.py"]).discovered == 1
    with CodeMap(root, state_dir=state) as cm:
        with patch.object(cm.index, "_discover", wraps=cm.index._discover) as discover:
            assert (
                cm.tasks.explain_verification_selection(_TASK, "test_owner.py")[
                    "status"
                ]
                == "selected"
            )
            discover.assert_not_called()
            cm.index.clean()
            assert cm.index.sync(["owner.py"]).discovered == 1
            assert cm.store.paths() == {"owner.py"}
            assert (
                cm.tasks.explain_verification_selection(_TASK, "test_owner.py")[
                    "status"
                ]
                == "selected"
            )
            _check_incremental_discovery(cm, root)
            discover.assert_called_once()


def test_pinned_partial_scope_cannot_prove_absence_or_change_the_generation(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    _repo(root)
    with CodeMap(root, state_dir=tmp_path / "state") as cm:
        partial = cm.index.sync(["owner.py"])
        with cm.reads.session(expected_generation=partial.generation):
            relevance = cm.tasks.verification_relevance(_TASK)
            assert relevance["selected"] is None
            assert relevance.get("negative_evidence_admissible") is False
            assert relevance.get("search_bound_reasons") == [
                "repository-discovery-incomplete"
            ]
            assert relevance.get("completeness") == "incomplete"
            assert relevance.get("truncation") == "complete"
            ownership = cm.tasks.verification_ownership_graph(_TASK)
            assert assert_object(ownership["summary"])["unowned"] is None
            changed = cm.verification.changed_set(["owner.py"])
            assert changed["completeness"] == "incomplete"
            # The changed-set producer independently bounds literal file readers.
            (change,) = assert_records(changed["changes"])
            assert assert_object(change["relevance"])["search_bound_reasons"] == [
                "literal-file-reader-syntax-scope",
                "repository-discovery-incomplete",
            ]
            assert changed["truncated"] is True
            impact = cm.changes.task_impact(_TASK, ["owner.py"])
            assert impact["generation"] == partial.generation
            assert cm.store.paths() == {"owner.py"}
        restored = cm.tasks.verification_relevance(_TASK)
        assert assert_object(restored["selected"])["path"] == "test_owner.py"


def test_change_impact_establishes_discovery_before_incremental_publication(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    _repo(root)
    with CodeMap(root, state_dir=tmp_path / "state") as cm:
        cm.index.sync(["owner.py"])
        impact = cm.changes.task_impact(_TASK, ["owner.py"])
        assert impact["generation"] == cm.store.generation()
        (verifier,) = assert_records(assert_object(impact["surfaces"])["verification"])
        assert verifier["path"] == "test_owner.py"
        assert verifier["selected"] is True


def test_full_discovery_invalidates_a_partial_reader_even_with_identical_rows(
    tmp_path: Path,
) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    root.mkdir()
    (root / "owner.py").write_text("def widget(): return 42\n")
    with (
        CodeMap(root, state_dir=state) as reader,
        CodeMap(root, state_dir=state) as writer,
    ):
        partial = reader.index.sync(["owner.py"])
        full = None
        with pytest.raises(
            RuntimeError, match="generation changed during decision session"
        ):
            with reader.reads.session(expected_generation=partial.generation):
                full = writer.index.sync()
        assert full is not None
        assert full.workspace_fingerprint == partial.workspace_fingerprint
        assert full.generation > partial.generation
        assert writer.index.sync().generation == full.generation
