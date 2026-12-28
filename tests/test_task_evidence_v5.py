from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from hashmarks.codemap import CodeMap

if TYPE_CHECKING:
    from pathlib import Path

    from hashmarks.codemap.task_evidence_types import TaskActionMap


def _codemap(root: Path) -> CodeMap:
    state = root / ".hashmarks"
    return CodeMap(root, state_dir=state, artifact_db=state / "artifacts.sqlite3")


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_named_class_scopes_method_evidence_without_resolving_class_as_method(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "src/surface.py",
        "class WidgetSurface:\n"
        "    def task_evidence(self, task, limit=20):\n"
        "        if limit < 1:\n"
        "            raise ValueError(limit)\n"
        "        return {'task': task}\n"
        "\n"
        "    def other(self):\n"
        "        return None\n",
    )
    task = (
        "Identify the consumer-facing WidgetSurface semantic method that "
        "validates bounded input and returns task evidence."
    )
    with _codemap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.tasks.evidence(task)
        exact = codemap.tasks.evidence("Change WidgetSurface.task_evidence method")

    assert packet["ownership"]["status"] != "resolved"
    assert packet["ownership"]["owner"] is None
    assert packet["explicit_target"]["status"] == "not-explicit"
    assert any(
        row.get("symbol") == "WidgetSurface.task_evidence"
        for row in packet["retrieval"]["results"]
    )
    assert exact["ownership"]["status"] == "resolved"
    assert exact["ownership"]["owner"] is not None
    assert "qualname" in exact["ownership"]["owner"]
    assert exact["ownership"]["owner"]["qualname"] == "WidgetSurface.task_evidence"


def test_task_evidence_v5_separates_retrieval_ownership_and_freshness(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "src/owner.py",
        "def target_impl(value: int) -> int:\n    return value + 1\n",
    )
    _write(
        tmp_path,
        "tests/test_owner.py",
        "from src.owner import target_impl\n\n"
        "def test_target_impl():\n"
        "    assert target_impl(1) == 2\n",
    )

    with _codemap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.tasks.evidence("change target_impl behavior", token_budget=256)

    assert packet["schema"] == "hashmarks.task-evidence.v5"
    assert "status" not in packet
    assert packet["retrieval"]["ownership_authority"] is False
    assert packet["retrieval"]["bounds"]["canonical_completeness"] == "complete"
    assert packet["retrieval"]["bounds"]["canonical_truncation"] == "complete"
    assert packet["ownership"]["status"] == "resolved"
    assert packet["ownership"]["owner"] is not None
    assert packet["ownership"]["owner"]["path"] == "src/owner.py"
    assert packet["ownership"]["basis"] in {"unique-exact-symbol", "exact-symbol"}
    assert packet["ownership"]["authority"] == "repository-ownership-only"
    assert packet["verification"]["selected"] is not None
    assert packet["verification"]["selected"]["path"] == "tests/test_owner.py"
    assert packet["freshness"]["state"] in {"unknown", "current", "stale"}
    assert packet["consumer_action"] == "external"


def test_task_evidence_v5_retrieval_is_compact_non_authoritative_projection(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "src/owner.py",
        "def target_impl(value: int) -> int:\n    return value + 1\n",
    )
    _write(
        tmp_path,
        "src/helper.py",
        "def helper(value: int) -> int:\n    return value\n",
    )
    task = "locate target_impl behavior"

    with _codemap(tmp_path) as codemap:
        codemap.index.sync()
        action = codemap.tasks.action_map(task, limit=20)
        packet = codemap.tasks.evidence(task, limit=20, token_budget=256)

    retrieval = packet["retrieval"]
    assert retrieval["presentation"] == "compact-locators-v1"
    assert retrieval["ownership_authority"] is False
    assert retrieval["results"]
    projected = retrieval["results"][0]
    internal = action["canonical"][0]
    assert projected["path"] == internal["path"]
    assert projected.get("rank") == 1
    assert projected.get("symbol") == (internal.get("qualname") or internal.get("name"))
    assert projected.get("roles") == internal.get("roles")
    assert projected.get("evidence_visibility") == internal.get("evidence_visibility")
    assert projected.get("start_line") == internal.get("start_line")
    assert projected.get("end_line") == internal.get("end_line")
    for internal_only in (
        "canonical_rank",
        "canonical_score",
        "domains",
        "name",
        "qualname",
        "signature",
    ):
        assert internal_only not in projected


def test_task_evidence_v5_consumes_canonical_admitted_edit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _write(
        tmp_path,
        "src/owner.py",
        "def target_impl(value: int) -> int:\n    return value + 1\n",
    )
    _write(
        tmp_path,
        "tests/test_owner.py",
        "from src.owner import target_impl\n\n"
        "def test_target_impl():\n"
        "    assert target_impl(1) == 2\n",
    )
    task = "change target_impl behavior"

    with _codemap(tmp_path) as codemap:
        codemap.index.sync()
        action = codemap.tasks.action_map(task)
        assert action["ownership_authority"]["owner_resolved"] is True
        assert action["edit"] is not None
        assert action["edit"]["path"] == "src/owner.py"
        assert action["admitted_edit"] is not None
        assert action["admitted_edit"]["path"] == "src/owner.py"

        action["admitted_edit"] = None

        def action_without_admitted_edit(
            task: str, *, limit: int = 20, per_role: int = 3
        ) -> TaskActionMap:
            return action

        monkeypatch.setattr(codemap.tasks, "action_map", action_without_admitted_edit)
        packet = codemap.tasks.evidence(task, token_budget=256)

    assert packet["ownership"]["candidate"] is not None
    assert packet["ownership"]["candidate"]["path"] == "src/owner.py"
    assert packet["ownership"]["owner"] is None
    assert packet["ownership"]["basis"] is None
    assert packet["explicit_target"]["path"] == "src/owner.py"


def test_task_evidence_v5_unknown_freshness_names_reason_and_evidence(
    tmp_path: Path,
) -> None:
    (tmp_path / "a.py").write_text("def alpha():\n    return 1\n")
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.tasks.evidence("fix alpha")
    assert packet["freshness"]["state"] == "unknown"
    assert packet["freshness"]["reason"] == "filesystem-continuity-unproven"
    assert packet["freshness"].get("evidence_needed")


def test_task_evidence_v5_keeps_ambiguity_independent_from_freshness(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "src/a.py", "def calculate_value():\n    return 1\n")
    _write(tmp_path, "src/b.py", "def calculate_value():\n    return 2\n")

    task = "fix calculate_value"
    with _codemap(tmp_path) as codemap:
        codemap.index.sync()
        action = codemap.tasks.action_map(task)
        packet = codemap.tasks.evidence(task, token_budget=256)

    ownership = packet["ownership"]
    assert ownership["status"] == "ambiguous"
    assert ownership["owner"] is None
    assert ownership["ambiguity"]["ambiguous"] is True
    assert ownership["source_evidence"] is None
    assert (
        ownership["authority_proof_identity"]
        == action["ownership_authority"]["authority_proof_identity"]
    )
    assert ownership["next_read"] is None
    assert packet["freshness"]["state"] in {"unknown", "current", "stale"}


def test_task_evidence_v5_prefers_complete_unique_structural_owner_for_discrimination(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "src/ranked.py",
        "def ranked_candidate():\n    return 'ranked'\n",
    )
    _write(
        tmp_path,
        "src/structural.py",
        "def structural_owner():\n    return 'owner'\n",
    )
    action = {
        "ambiguity": {
            "ambiguous": True,
            "reason": "competing-action-roles",
            "candidates": [
                {
                    "path": "src/ranked.py",
                    "name": "ranked_candidate",
                    "start_line": 1,
                    "end_line": 2,
                    "discriminator": "inspect ranked candidate",
                },
                {
                    "path": "src/structural.py",
                    "name": "structural_owner",
                    "start_line": 1,
                    "end_line": 2,
                },
            ],
        },
        "structural_starts": {
            "status": "observed",
            "observation_complete": True,
            "observed_owners": ["src/structural.py"],
        },
        "canonical": [],
    }

    with _codemap(tmp_path) as codemap:
        codemap.index.sync()
        next_read = codemap.tasks._task_evidence_discrimination_next_read(action)

    assert next_read is not None
    assert next_read["path"] == "src/structural.py"
    assert next_read["selection_basis"] == "unique-complete-structural-owner"
    assert next_read["authority"] == "non-authoritative-discrimination"
    assert "discriminator" in next_read
    assert "ownership remains unadmitted" in next_read["discriminator"]


def test_task_evidence_v5_structural_discrimination_fails_closed_on_incomplete_observation(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "src/ranked.py",
        "def ranked_candidate():\n    return 'ranked'\n",
    )
    _write(
        tmp_path,
        "src/structural.py",
        "def structural_owner():\n    return 'owner'\n",
    )
    action = {
        "ambiguity": {
            "ambiguous": True,
            "reason": "structural-start-observation-incomplete",
            "candidates": [
                {
                    "path": "src/ranked.py",
                    "name": "ranked_candidate",
                    "start_line": 1,
                    "end_line": 2,
                    "discriminator": "inspect ranked candidate",
                },
                {
                    "path": "src/structural.py",
                    "name": "structural_owner",
                    "start_line": 1,
                    "end_line": 2,
                },
            ],
        },
        "structural_starts": {
            "status": "observed",
            "observation_complete": False,
            "observed_owners": ["src/structural.py"],
        },
        "canonical": [],
    }

    with _codemap(tmp_path) as codemap:
        codemap.index.sync()
        next_read = codemap.tasks._task_evidence_discrimination_next_read(action)

    assert next_read is None


def test_task_evidence_v5_structural_discrimination_fails_closed_on_multiple_owners(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "src/a.py", "def owner_a():\n    return 'a'\n")
    _write(tmp_path, "src/b.py", "def owner_b():\n    return 'b'\n")
    action = {
        "ambiguity": {
            "ambiguous": True,
            "reason": "multiple-task-local-structural-owners",
            "candidates": [
                {"path": "src/a.py", "name": "owner_a", "start_line": 1, "end_line": 2},
                {"path": "src/b.py", "name": "owner_b", "start_line": 1, "end_line": 2},
            ],
        },
        "structural_starts": {
            "status": "observed",
            "observation_complete": True,
            "observed_owners": ["src/a.py", "src/b.py"],
        },
        "canonical": [],
    }

    with _codemap(tmp_path) as codemap:
        codemap.index.sync()
        next_read = codemap.tasks._task_evidence_discrimination_next_read(action)

    assert next_read is None


def test_task_evidence_v5_owner_is_invariant_to_bounded_retrieval(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "backend/runtime/executor_pool.py",
        "def cancel_queued_admission(*, expected_sequence: int) -> None:\n"
        "    del expected_sequence\n",
    )
    for index in range(8):
        _write(
            tmp_path,
            f"frontend/src/client_{index}.ts",
            "export function cancelQueuedAdmission(expected_sequence: number) {\n"
            "  return { action: 'cancel_queued_admission', expected_sequence };\n"
            "}\n"
            "// cancel_queued_admission expected_sequence consumer\n",
        )

    task = "cancel_queued_admission expected_sequence"
    with _codemap(tmp_path) as codemap:
        codemap.index.sync()
        narrow = codemap.tasks.evidence(task, limit=1, per_role=1, token_budget=256)
        wide = codemap.tasks.evidence(task, limit=20, per_role=3, token_budget=256)

    assert narrow["ownership"]["status"] == "resolved"
    assert wide["ownership"]["status"] == "resolved"
    assert narrow["ownership"]["owner"] is not None
    assert narrow["ownership"]["owner"]["path"] == "backend/runtime/executor_pool.py"
    assert wide["ownership"]["owner"] is not None
    assert wide["ownership"]["owner"]["path"] == "backend/runtime/executor_pool.py"
    assert narrow["ownership"]["basis"] in {"exact-symbol", "unique-exact-symbol"}
    assert wide["ownership"]["basis"] in {"exact-symbol", "unique-exact-symbol"}


def test_task_evidence_v5_keeps_dependency_as_related_evidence_not_owner(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "src/publish.py", "def publish_result(value):\n    return value\n")
    _write(
        tmp_path,
        "src/authority.py",
        "class AuthorityReceipt:\n"
        "    def canonical_identity(self):\n"
        "        return 'canonical'\n",
    )
    task = "Fix publish_result so it uses AuthorityReceipt.canonical_identity"

    with _codemap(tmp_path) as codemap:
        codemap.index.sync()
        action = codemap.tasks.action_map(task, limit=20)
        packet = codemap.tasks.evidence(task, limit=20, token_budget=256)

    assert packet["ownership"]["status"] == "resolved"
    assert packet["ownership"]["owner"] is not None
    assert packet["ownership"]["owner"]["path"] == "src/publish.py"
    assert packet["ownership"]["candidate"] is not None
    assert packet["ownership"]["candidate"]["path"] == "src/publish.py"
    assert packet["explicit_target"]["path"] == "src/publish.py"
    assert packet["ownership"]["ambiguity"]["ambiguous"] is False

    retrieval_paths = {row["path"] for row in packet["retrieval"]["results"]}
    canonical_paths = {row["path"] for row in action["canonical"]}
    assert "src/authority.py" in canonical_paths
    assert "src/authority.py" in retrieval_paths
    assert packet["related"]["candidates"] == action["related"]


def test_natural_language_prefix_path_owner_does_not_drift_to_query_neighbor(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "hashmarks/codemap/repository_index_store.py",
        "class WorkspaceMapStore:\n"
        "    def paths_under(self, prefix: str) -> list[str]:\n"
        "        return [path for path in self.paths if path.startswith(prefix)]\n",
    )
    _write(
        tmp_path,
        "hashmarks/codemap/store_queries.py",
        "def query_paths_for_prefix(store, prefix: str) -> list[str]:\n"
        "    return store.paths_under(prefix)\n",
    )
    _write(
        tmp_path,
        "tests/test_store.py",
        "from hashmarks.codemap.repository_index_store import WorkspaceMapStore\n"
        "# verifies indexed repository paths under a requested prefix\n",
    )

    task = (
        "Change the behavior that enumerates indexed repository paths underneath "
        "a requested prefix."
    )
    with _codemap(tmp_path) as codemap:
        codemap.index.sync()
        action = codemap.tasks.action_map(task, limit=20, per_role=3)

    assert action["ambiguity"]["ambiguous"] is False
    assert action["edit"] is not None
    assert action["edit"]["path"] == "hashmarks/codemap/repository_index_store.py"
    assert "qualname" in action["edit"]
    qualname = action["edit"]["qualname"]
    assert isinstance(qualname, str)
    assert qualname.endswith("WorkspaceMapStore.paths_under")


def test_behavioral_test_shaped_source_requires_production_reference(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "pkg/test_support.py",
        "def runtime_probe_state():\n    return 'ready'\n",
    )
    with _codemap(tmp_path) as codemap:
        codemap.index.sync()
        action = codemap.tasks.action_map(
            "Change the behavior that reports runtime probe state."
        )

    assert action["edit"] is None
    assert action["ambiguity"]["ambiguous"] is True
    assert action["ownership_authority"]["owner_resolved"] is False


def test_behavioral_owner_discovery_stays_on_semantic_owner(tmp_path: Path) -> None:
    cases = [
        (
            "stale",
            "Change the behavior that removes stale indexed paths during a full CodeMap sync.",
            "hashmarks/codemap/indexing_lifecycle.py",
            {
                "hashmarks/codemap/indexing_lifecycle.py": (
                    "def _sync_remove_stale_paths(store, live_paths):\n"
                    "    stale = store.paths() - live_paths\n"
                    "    return store.delete_paths(stale)\n"
                ),
                "hashmarks/codemap/service.py": (
                    "from hashmarks.codemap.indexing_lifecycle import _sync_remove_stale_paths\n"
                    "def full_sync(store, live_paths):\n"
                    "    return _sync_remove_stale_paths(store, live_paths)\n"
                ),
            },
        ),
        (
            "prune",
            "Change the behavior that prunes directory names before repository file discovery descends into them.",
            "hashmarks/codemap/repository_file_discovery.py",
            {
                "hashmarks/codemap/repository_file_discovery.py": (
                    "def _prune_discovery_dirs(names):\n"
                    "    names[:] = [name for name in names if not name.startswith('.')]\n"
                ),
                "hashmarks/codemap/service.py": (
                    "from hashmarks.codemap.repository_file_discovery import _prune_discovery_dirs\n"
                    "def discover(names):\n"
                    "    _prune_discovery_dirs(names)\n"
                ),
            },
        ),
        (
            "mcp",
            "Change the MCP surface behavior that returns task evidence to a consumer.",
            "hashmarks/mcp_surface.py",
            {
                "hashmarks/mcp_surface.py": (
                    "class HashmarksMcpSurface:\n"
                    "    def task_evidence(self, task):\n"
                    "        return {'task': task}\n"
                ),
                "hashmarks/mcp_server.py": (
                    "from hashmarks.mcp_surface import HashmarksMcpSurface\n"
                    "def serve_task(surface: HashmarksMcpSurface, task):\n"
                    "    return surface.task_evidence(task)\n"
                ),
            },
        ),
        (
            "identity",
            (
                "Change the function used by the test-selection work-selection "
                "envelope and its repository-binding validation to compute "
                "extraction-stable repository content identity from repository bytes."
            ),
            "hashmarks/test_shards.py",
            {
                "hashmarks/test_shards.py": (
                    "def repository_content_identity(root):\n"
                    "    return 'content-bytes'\n\n"
                    "def work_selection_envelope(root):\n"
                    "    return {'repository': repository_content_identity(root)}\n\n"
                    "def validate_work_selection_repository_binding(root, expected):\n"
                    "    return repository_content_identity(root) == expected\n"
                ),
                "hashmarks/engine.py": (
                    "class IdentityEngine:\n"
                    "    def repository_identity(self, root):\n"
                    "        return 'merkle-identity'\n"
                ),
                "scripts/repository_probe.py": (
                    "from hashmarks.test_shards import repository_content_identity\n"
                    "def observe_repository(root):\n"
                    "    return repository_content_identity(root)\n"
                ),
            },
        ),
    ]

    for case_id, task, expected_path, files in cases:
        root = tmp_path / case_id
        root.mkdir()
        for rel, content in files.items():
            _write(root, rel, content)
        with _codemap(root) as codemap:
            codemap.index.sync()
            action = codemap.tasks.action_map(task, limit=20, per_role=3)
        assert action["ambiguity"]["ambiguous"] is False, case_id
        assert action["edit"] is not None
        assert action["edit"]["path"] == expected_path, case_id


def test_task_evidence_projects_same_authority_proof_across_bounds(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "src/owner.py", "def unique_owner(value):\n    return value\n")
    task = "Refactor owner.unique_owner without changing behavior"
    with _codemap(tmp_path) as codemap:
        codemap.index.sync()
        action = codemap.tasks.action_map(task, limit=1, per_role=1)
        narrow = codemap.tasks.evidence(task, limit=1, per_role=1, token_budget=64)
        wide = codemap.tasks.evidence(task, limit=20, per_role=3, token_budget=256)

    proof = action["ownership_authority"]["authority_proof_identity"]
    assert narrow["ownership"]["authority_proof_identity"] == proof
    assert wide["ownership"]["authority_proof_identity"] == proof
    assert narrow["ownership"]["owner"] is not None
    assert narrow["ownership"]["owner"]["path"] == "src/owner.py"
    assert wide["ownership"]["owner"] is not None
    assert wide["ownership"]["owner"]["path"] == "src/owner.py"
    assert narrow["ownership"]["proof_scope_complete"] is True
    assert wide["ownership"]["proof_scope_complete"] is True


def test_task_evidence_preserves_dense_natural_language_owner_candidates(
    tmp_path: Path,
) -> None:
    cases = (
        (
            "prefix",
            (
                "Without editing files, identify the single function that enumerates "
                "indexed repository paths underneath a requested prefix."
            ),
            "hashmarks/codemap/repository_index_store.py",
            "paths_under",
            (
                "class WorkspaceMapStore:\n"
                "    def paths_under(self, prefix: str) -> list[str]:\n"
                "        return [path for path in self.paths if path.startswith(prefix)]\n"
            ),
            (
                "def enumerate_indexed_repository_paths_{index}():\n"
                "    # indexed repository paths requested by repository callers\n"
                "    return []\n"
            ),
        ),
        (
            "prune",
            (
                "Without editing files, identify the function that prunes directory "
                "names before repository file discovery descends into them."
            ),
            "hashmarks/codemap/repository_file_discovery.py",
            "_prune_discovery_dirs",
            (
                "def _prune_discovery_dirs(names: list[str]) -> None:\n"
                "    names[:] = [name for name in names if not name.startswith('.')]\n"
            ),
            (
                "def repository_file_discovery_{index}(names):\n"
                "    # directory names repository file discovery descends here\n"
                "    return names\n"
            ),
        ),
        (
            "identity",
            (
                "Without editing files, identify the function used by the test-selection "
                "work-selection envelope and its repository-binding validation to compute "
                "the extraction-stable repository content identity from repository bytes."
            ),
            "hashmarks/test_shards.py",
            "repository_content_identity",
            (
                "def repository_content_identity(root):\n"
                "    return 'content-bytes'\n\n"
                "def work_selection_envelope(root):\n"
                "    return {'repository': repository_content_identity(root)}\n\n"
                "def validate_work_selection_repository_binding(root, expected):\n"
                "    return repository_content_identity(root) == expected\n"
            ),
            (
                "def repository_identity_{index}(value):\n"
                "    # repository content identity bytes validation\n"
                "    return value\n"
            ),
        ),
    )

    for (
        case_id,
        task,
        expected_path,
        expected_symbol,
        owner_source,
        decoy_source,
    ) in cases:
        root = tmp_path / case_id
        root.mkdir()
        _write(root, expected_path, owner_source)
        for index in range(32):
            _write(
                root,
                f"hashmarks/codemap/decoy_{index:02d}.py",
                decoy_source.format(index=index),
            )

        with _codemap(root) as codemap:
            codemap.index.sync()
            for query in (
                task,
                task + " Return exactly one JSON object with keys path and symbol, "
                "and nothing else.",
            ):
                packet = codemap.tasks.evidence(query, limit=20, token_budget=256)
                retrieval = packet["retrieval"]["results"]
                assert any(
                    row["path"] == expected_path
                    and str(row.get("symbol") or "").rsplit(".", 1)[-1]
                    == expected_symbol
                    for row in retrieval
                ), (case_id, query)
                assert packet["retrieval"]["ownership_authority"] is False


def test_task_evidence_natural_supplements_respect_deny_visibility(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "hidden/engine.py",
        "def cobalt_owner() -> str:\n    return 'implementation-secret'\n",
    )
    _write(
        tmp_path,
        "src/route.py",
        "from hidden.engine import cobalt_owner\n\n"
        "def cobalt_route() -> str:\n    return cobalt_owner()\n",
    )
    _write(
        tmp_path,
        "tests/test_route.py",
        "from src.route import cobalt_route\n\n"
        "def test_cobalt_route():\n    assert cobalt_route() == 'new'\n",
    )
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern = "hidden/**"\nvisibility = "deny"\n',
    )

    with _codemap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.tasks.evidence(
            "Change cobalt route behavior and verify it",
            limit=20,
            token_budget=256,
        )

    retrieval = packet["retrieval"]["results"]
    assert all(row.get("path") != "hidden/engine.py" for row in retrieval)
    assert all(
        str(row.get("symbol") or "").rsplit(".", 1)[-1] != "cobalt_owner"
        for row in retrieval
    )


def _dense_prefix_repository(root: Path) -> tuple[Path, str]:
    owner = root / "hashmarks/codemap/repository_index_store.py"
    _write(
        root,
        "hashmarks/codemap/repository_index_store.py",
        "class WorkspaceMapStore:\n"
        "    def paths_under(self, prefix: str) -> list[str]:\n"
        "        return [path for path in self.paths if path.startswith(prefix)]\n",
    )
    for index in range(32):
        _write(
            root,
            f"hashmarks/codemap/decoy_{index:02d}.py",
            f"def enumerate_indexed_repository_paths_{index}():\n"
            "    # indexed repository paths requested by repository callers\n"
            "    return []\n",
        )
    task = (
        "Without editing files, identify the single function that enumerates "
        "indexed repository paths underneath a requested prefix."
    )
    return owner, task


def test_named_method_remains_visible_when_retrieval_prefers_its_class(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "backend.py",
        "class Subscriber:\n    def process_message(self):\n        return 1\n    def start(self):\n        return 0\n",
    )
    _write(
        tmp_path,
        "route.py",
        "from backend import Subscriber\ndef handle():\n    return Subscriber().process_message()\n",
    )
    _write(
        tmp_path,
        "tests/test_route.py",
        "from route import handle\ndef test_message():\n    assert handle() == 1\n",
    )
    task = "Fix Subscriber.start blocking other subscribers from shutting down when one stops slowly."
    with _codemap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.tasks.evidence(task)
        candidate = packet["ownership"]["candidate"]
        rows = packet["retrieval"]["results"]
        assert any(row.get("symbol") == "Subscriber" for row in rows)
        assert any(
            row.get("symbol") == "Subscriber.start"
            and row.get("path") == "backend.py"
            and row.get("start_line") == 4
            and row.get("end_line") == 5
            for row in rows
        )
        assert packet["retrieval"]["ownership_authority"] is False
        assert candidate is not None
        assert candidate["path"] == "backend.py"
        (tmp_path / "backend.py").write_text("class Subscriber:\n    pass\n")
        stale = codemap.tasks.evidence(task)
        assert not any(
            row.get("symbol") == "Subscriber.start"
            for row in stale["retrieval"]["results"]
        )


def test_task_evidence_v5_compact_retrieval_is_materially_smaller_than_internal_rows(
    tmp_path: Path,
) -> None:
    _owner, task = _dense_prefix_repository(tmp_path)
    with _codemap(tmp_path) as codemap:
        codemap.index.sync()
        action = codemap.tasks.action_map(task, limit=9)
        packet = codemap.tasks.evidence(task, limit=9, token_budget=256)

    internal = json.dumps(
        action["canonical"],
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    projected = json.dumps(
        packet["retrieval"]["results"],
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")

    assert len(packet["retrieval"]["results"]) == len(action["canonical"])
    assert len(projected) < len(internal) * 0.8


def test_task_evidence_supplements_account_for_displaced_canonical_hits(
    tmp_path: Path,
) -> None:
    owner, task = _dense_prefix_repository(tmp_path)
    with _codemap(tmp_path) as codemap:
        codemap.index.sync()
        action = codemap.tasks.action_map(task, limit=20)
        packet = codemap.tasks.evidence(task, limit=20, token_budget=256)
        tight = codemap.tasks.evidence(task, limit=9, token_budget=256)
        delta = codemap.changes.task_delta(
            task, [owner.relative_to(tmp_path)], previous_evidence=packet
        )

    retrieval = packet["retrieval"]
    results = retrieval["results"]
    supplements = [row for row in results if row.get("supplement")]
    assert retrieval["presentation"] == "compact-locators-v1"
    assert 1 <= len(supplements) <= 2
    assert len(results) <= 20
    canonical_prefix = [row for row in results if not row.get("supplement")]
    for rank, (projected, internal) in enumerate(
        zip(
            canonical_prefix,
            action["canonical"][: len(canonical_prefix)],
            strict=True,
        ),
        1,
    ):
        assert projected["path"] == internal["path"]
        assert projected.get("rank") == rank
        assert projected.get("symbol") == (
            internal.get("qualname") or internal.get("name")
        )
        assert projected.get("roles") == internal.get("roles")
        assert projected.get("evidence_visibility") == internal.get(
            "evidence_visibility"
        )
        assert projected.get("start_line") == internal.get("start_line")
        assert projected.get("end_line") == internal.get("end_line")
        assert "signature" not in projected
        assert "canonical_score" not in projected
        assert "domains" not in projected
    assert (
        retrieval.get("canonical_omitted_results")
        == len(action["canonical"]) - len(canonical_prefix)
        > 0
    )
    assert retrieval.get("supplemental_results") == len(supplements)
    assert retrieval.get("supplemental_authority") is False
    assert retrieval["ordering"] == ("natural-source-matches-then-canonical-retrieval")
    assert retrieval["bounds"]["canonical_completeness"] == "incomplete"
    assert retrieval["bounds"]["canonical_truncation"] == "truncated"
    assert "task-result-limit" in retrieval["bounds"]["bound_reasons"]
    assert "canonical_omitted_results" not in retrieval["bounds"]
    assert any(
        str(row.get("symbol") or "").rsplit(".", 1)[-1] == "paths_under"
        for row in supplements
    )
    assert all(
        row.get("supplement") == "bounded-declaration-context" for row in supplements
    )
    # The requested prefix is declared in the method signature. Its context
    # qualification remains visible even when name retrieval found it too.
    assert (
        supplements[0].get("symbol"),
        supplements[0].get("start_line"),
        supplements[0].get("end_line"),
    ) == ("WorkspaceMapStore.paths_under", 2, 3)
    assert all(row.get("evidence_visibility") == "source" for row in supplements)
    assert all(not row.get("supplement") for row in tight["retrieval"]["results"])
    assert "canonical_omitted_results" not in tight["retrieval"]
    assert (
        packet["ownership"]["candidate"] is not None
        and action["edit"] is not None
        and packet["ownership"]["candidate"]["path"] == action["edit"]["path"]
    )
    assert delta["schema"] == "hashmarks.task-post-change-delta.v2"


@pytest.mark.parametrize("mutation", ("rewrite", "delete"))
def test_task_evidence_supplement_excludes_unsignaled_stale_symbol(
    tmp_path: Path,
    mutation: str,
) -> None:
    owner, task = _dense_prefix_repository(tmp_path)
    with _codemap(tmp_path) as codemap:
        codemap.index.sync()
        before = codemap.tasks.evidence(task, limit=20, token_budget=256)
        assert any(
            row.get("supplement")
            and str(row.get("symbol") or "").rsplit(".", 1)[-1] == "paths_under"
            for row in before["retrieval"]["results"]
        )
        if mutation == "rewrite":
            owner.write_text(
                "class WorkspaceMapStore:\n"
                "    def unrelated(self):\n"
                "        return 0\n",
                encoding="utf-8",
            )
        else:
            owner.unlink()
        after = codemap.tasks.evidence(task, limit=20, token_budget=256)

    assert all(
        str(row.get("symbol") or "").rsplit(".", 1)[-1] != "paths_under"
        for row in after["retrieval"]["results"]
    )


def test_task_evidence_supplement_preserves_outline_visibility(
    tmp_path: Path,
) -> None:
    owner, task = _dense_prefix_repository(tmp_path)
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern = "hashmarks/codemap/repository_index_store.py"\n'
        'visibility = "outline"\n',
    )
    with _codemap(tmp_path) as codemap:
        codemap.index.sync()
        packet = codemap.tasks.evidence(task, limit=20, token_budget=256)

    supplements = [
        row
        for row in packet["retrieval"]["results"]
        if row.get("supplement")
        and row["path"] == owner.relative_to(tmp_path).as_posix()
    ]
    assert supplements
    assert all(row.get("evidence_visibility") == "outline" for row in supplements)


def test_task_freshness_uses_one_qualified_watcher_state(tmp_path: Path) -> None:
    from dataclasses import replace

    from hashmarks.codemap.index_watch import _IndexWatchSession
    from hashmarks.codemap.task_evidence_initial import (
        decode_initial_packet,
        initial_response,
    )
    from hashmarks.codemap.watch_continuity import WATCH_CONTINUITY_META

    (tmp_path / "item.py").write_text("def total(): return 1\n")
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        session = _IndexWatchSession(cm.index, None)
        session.acquire()
        assert session.tracker.mark_reconciled(expected_generation=0)
        session.publish()
        clean = cm.index.watch_continuity()
        assert clean is not None
        for record, reason in [
            (clean, None),
            (replace(clean, active=False), "watcher-inactive"),
            (replace(clean, heartbeat_unix=0), "watcher-lease-unproven"),
            (
                replace(
                    clean, observation=replace(clean.observation, paths_complete=False)
                ),
                "watcher-observation-incomplete",
            ),
            (
                replace(clean, codemap_generation=clean.codemap_generation + 1),
                "watcher-generation-uncovered",
            ),
        ]:
            cm.store.set_meta(WATCH_CONTINUITY_META, record.to_json())
            full = cm.tasks.evidence("fix total")
            short = decode_initial_packet(initial_response(full))
            assert full["freshness"] == short["freshness"]
            assert full["freshness"]["state"] == (
                "current" if reason is None else "unknown"
            )
            assert full["freshness"]["reason"] == reason
            assert ("evidence_needed" in full["freshness"]) == bool(reason)
        session.tracker.mark_unknown("test-private-transport-diagnostic")
        session.publish()
        interrupted = cm.tasks.evidence("fix total")
        assert interrupted["freshness"]["reason"] == "watcher-continuity-interrupted"
        assert "test-private-transport-diagnostic" not in json.dumps(interrupted)
        session.release()
