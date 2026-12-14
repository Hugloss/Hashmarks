from __future__ import annotations

from copy import deepcopy
from pathlib import Path

import pytest
from contract_assertions import assert_array, assert_object

from hashmarks import (
    CodeMap,
    native_producer_implementation_identity,
    validate_repository_intelligence_evidence,
)


def _sha(char: str) -> str:
    return "sha256:" + char * 64


def _decision_packet() -> dict[str, object]:
    return {
        "schema": "hashmarks.task-decision-packet.v2",
        "task": "repair admission",
        "edit": {"path": "src/owner.py"},
        "verify": {"path": "tests/test_owner.py"},
        "discrimination": {"needed": False, "reason": ""},
        "identity": {
            "schema": "hashmarks.worker-packet-identity.v1",
            "repository_identity": "repo:one",
            "codemap_generation": 7,
            "identity_generation": 7,
            "stale": False,
            "codemap_complete": True,
            "task_identity": _sha("1"),
            "decision_generation": _sha("2"),
        },
        "canonical_generation": 7,
        "authority": "repository-observation-only",
    }


def test_public_validator_binds_current_decision_to_loaded_producer() -> None:
    checked = validate_repository_intelligence_evidence(
        _decision_packet(), require_fresh=True
    )
    assert checked["valid"] is True
    normalized = assert_object(checked["normalized"])
    assert normalized["evidence_kind"] == "decision"
    assert normalized["repository_identity"] == "repo:one"
    assert normalized["codemap_generation"] == 7
    assert normalized["stale"] is False
    assert (
        normalized["producer_implementation_identity"]
        == native_producer_implementation_identity()
    )
    assert checked["execution_authority"] == "external"
    assert checked["result_authority"] == "external"
    assert checked["certification_authority"] == "external"


def test_public_validator_rejects_stale_or_inconsistent_decision() -> None:
    stale = _decision_packet()
    assert_object(stale["identity"])["stale"] = True
    checked = validate_repository_intelligence_evidence(stale, require_fresh=True)
    assert checked["valid"] is False
    assert "fresh-evidence-required" in assert_array(checked["reasons"])

    inconsistent = _decision_packet()
    inconsistent["canonical_generation"] = 8
    checked = validate_repository_intelligence_evidence(inconsistent)
    assert checked["valid"] is False
    assert "canonical-generation-mismatch" in assert_array(checked["reasons"])


def test_public_validator_owns_current_schema_registry_without_legacy_aliases() -> None:
    for schema in (
        "hashmarks.agent-change-impact.v1",
        "hashmarks.task-recovery-brief.v1",
        "hashmarks.recovery-delta.v1",
    ):
        checked = validate_repository_intelligence_evidence({"schema": schema})
        assert checked["valid"] is False
        assert "unsupported-evidence-schema" in assert_array(checked["reasons"])

    checked = validate_repository_intelligence_evidence(
        {
            "schema": "hashmarks.task-change-impact.v1",
            "generation": 3,
            "changed": [],
            "changed_evidence": {
                "reported": 0,
                "accounted_for": 0,
                "complete": True,
                "states": {},
            },
            "surfaces": {},
            "bounds": {"depth": 1, "per_surface": 1, "project_impact": 1},
            "authority": "advisory",
            "owner": "external",
            "completeness": "not-claimed",
        }
    )
    assert checked["valid"] is True
    assert assert_object(checked["normalized"])["evidence_kind"] == "impact"


def test_public_validator_treats_action_map_as_evidence_not_execution() -> None:
    checked = validate_repository_intelligence_evidence(
        {
            "schema": "hashmarks.task-action-map.v1",
            "ownership_authority": {
                "schema": "hashmarks.ownership-authority.v1",
                "status": "resolved",
                "owner_resolved": True,
                "resolved_owner": "src/owner.py",
                "candidate_owner": "src/owner.py",
                "reason": "unique-owner-established",
                "authority": "repository-ownership-only",
                "consumer_action": "external",
                "proof_complete": True,
                "proof_scope": {},
                "proof_scope_complete": True,
                "authority_proof_identity": _sha("3"),
                "evidence_state": {},
            },
        }
    )
    assert checked["valid"] is True
    assert assert_object(checked["normalized"])["evidence_kind"] == "action-map"
    assert checked["execution_authority"] == "external"

    tampered = deepcopy(checked)
    assert assert_object(tampered["normalized"])["evidence_kind"] == "action-map"


def test_public_validator_requires_executable_shape_only_for_available_verification() -> (
    None
):
    checked = validate_repository_intelligence_evidence(
        {
            "schema": "hashmarks.verification-plan.v1",
            "path": "tests/test_x.py",
            "available": True,
            "runner": "pytest",
            "argv": ["python", "-m", "pytest", "-q", "tests/test_x.py"],
            "working_directory": ".",
            "confidence": "high",
            "evidence": "python-test-domain",
        }
    )
    assert checked["valid"] is True
    assert assert_object(checked["normalized"])["evidence_kind"] == "verification"
    assert assert_object(checked["normalized"])["available"] is True

    invalid = validate_repository_intelligence_evidence(
        {
            "schema": "hashmarks.verification-plan.v1",
            "path": "tests/test_x.py",
            "available": True,
            "argv": [],
            "working_directory": ".",
        }
    )
    assert invalid["valid"] is False
    assert "invalid-verification-argv" in assert_array(invalid["reasons"])


@pytest.fixture(scope="module")
def produced_plans(
    tmp_path_factory: pytest.TempPathFactory,
) -> dict[str, dict[str, object]]:
    root = tmp_path_factory.mktemp("verification-plans")
    (root / "tests").mkdir()
    path = "tests/test_widget.py"
    (root / path).write_text("def test_widget(): pass\n", encoding="utf-8")
    (root / "tests/widget_test.go").write_text("package tests\n", encoding="utf-8")
    (root / "go.mod").write_text("module example.org/widget\n", encoding="utf-8")
    (root / "tsconfig.json").write_text("{}\n", encoding="utf-8")
    (root / "tests/widget.test.ts").write_text(
        "export const widget = 1\n", encoding="utf-8"
    )
    (root / "widget.py").write_text("x = 1\n", encoding="utf-8")
    with CodeMap(root) as cm:
        cm.index.sync()
        return {
            "node": dict(cm.verification.plan(path, symbol="test_widget")),
            "file": dict(cm.verification.plan(path)),
            "package": dict(cm.verification.plan("tests/widget_test.go")),
            "project": dict(cm.verification.plan("tests/widget.test.ts")),
            "unavailable": dict(cm.verification.plan("widget.py")),
        }


def test_verification_plan_accepts_current_and_legacy_projections(
    produced_plans: dict[str, dict[str, object]],
) -> None:
    optional = {
        "command_intent_authority",
        "execution_authority",
        "verification_target",
    }
    for kind, packet in produced_plans.items():
        assert packet["available"] is (kind != "unavailable")
        legacy = {key: value for key, value in packet.items() if key not in optional}
        for projection in (packet, legacy):
            checked = validate_repository_intelligence_evidence(projection)
            assert checked["valid"] is True
            assert (
                assert_object(checked["normalized"])["available"] is packet["available"]
            )
            assert checked["execution_authority"] == "external"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("execution_authority", "hashmarks"),
        ("execution_authority", None),
        ("execution_authority", True),
        ("command_intent_authority", "required"),
        ("command_intent_authority", None),
        ("command_intent_authority", ["advisory-only"]),
    ],
)
def test_verification_plan_rejects_conflicting_authority_when_supplied(
    produced_plans: dict[str, dict[str, object]],
    field: str,
    value: object,
) -> None:
    for packet in produced_plans.values():
        checked = validate_repository_intelligence_evidence({**packet, field: value})
        assert checked["valid"] is False
        assert field.replace("_", "-") + "-mismatch" in assert_array(checked["reasons"])
        assert checked["normalized"] is None
        assert checked["execution_authority"] == "external"


@pytest.mark.parametrize(
    "target",
    [
        None,
        [],
        {},
        {"path": "tests/test_widget.py"},
        {"test_symbol": "test_widget"},
        {"path": "tests/other.py", "test_symbol": "test_widget"},
        {"path": "tests/test_widget.py", "test_symbol": "test_other"},
        {"path": "tests/test_widget.py", "test_symbol": None},
        {"path": "tests/test_widget.py", "test_symbol": "test_widget", "argv": []},
    ],
)
def test_verification_plan_rejects_malformed_or_conflicting_target(
    produced_plans: dict[str, dict[str, object]],
    target: object,
) -> None:
    packet = {**produced_plans["node"], "verification_target": target}
    checked = validate_repository_intelligence_evidence(packet)
    assert checked["valid"] is False
    assert "invalid-verification-target" in assert_array(checked["reasons"])
    assert checked["normalized"] is None


def test_verification_target_cannot_add_a_symbol_or_strengthen_an_unavailable_plan(
    produced_plans: dict[str, dict[str, object]],
) -> None:
    for kind in ("file", "package", "unavailable"):
        plan = produced_plans[kind]
        target = {
            "path": plan["path"],
            "test_symbol": "test_other" if kind != "unavailable" else None,
        }
        checked = validate_repository_intelligence_evidence(
            {**plan, "verification_target": target}
        )
        assert checked["valid"] is False
    for invalid in ("", " ", True, 7):
        plan = produced_plans["node"]
        target = {"path": plan["path"], "test_symbol": invalid}
        checked = validate_repository_intelligence_evidence(
            {**plan, "test_symbol": invalid, "verification_target": target}
        )
        assert checked["valid"] is False


def test_task_without_verification_surface_emits_valid_pathless_plan(
    tmp_path: Path,
) -> None:
    (tmp_path / "widget.py").write_text("def widget(): return 1\n", encoding="utf-8")
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        packet = cm.tasks.evidence("Change widget implementation")
    plan = packet["verification"]["plan"]
    assert plan["available"] is False
    assert "path" not in plan
    assert plan.get("reason") == "no-verification-surface"
    checked = validate_repository_intelligence_evidence(plan)
    assert checked["valid"] is True
    assert assert_object(checked["normalized"])["available"] is False
    assert checked["execution_authority"] == "external"
    for path in (None, "", " ", 0):
        malformed = validate_repository_intelligence_evidence({**plan, "path": path})
        assert "invalid-verification-path" in assert_array(malformed["reasons"])


def test_only_no_surface_plan_can_omit_its_path(
    produced_plans: dict[str, dict[str, object]],
) -> None:
    for source in produced_plans.values():
        packet = dict(source)
        del packet["path"]
        checked = validate_repository_intelligence_evidence(packet)
        assert "invalid-verification-path" in assert_array(checked["reasons"])
        assert checked["normalized"] is None


def test_unavailable_verification_plan_requires_a_nonblank_reason(
    produced_plans: dict[str, dict[str, object]],
) -> None:
    packet = dict(produced_plans["unavailable"])
    del packet["reason"]
    for change in ({}, {"reason": None}, {"reason": "  "}, {"reason": 7}):
        checked = validate_repository_intelligence_evidence({**packet, **change})
        assert "invalid-verification-reason" in assert_array(checked["reasons"])
        assert checked["normalized"] is None


@pytest.mark.parametrize("kind", ["file", "node", "package", "project"])
def test_consistent_symbol_copies_must_still_match_verification_scope(
    produced_plans: dict[str, dict[str, object]],
    kind: str,
) -> None:
    packet = deepcopy(produced_plans[kind])
    replacement = None if kind == "node" else "test_unrelated"
    assert packet.get("test_symbol") != replacement
    packet["test_symbol"] = replacement
    assert_object(packet["verification_target"])["test_symbol"] = replacement
    legacy = dict(packet)
    del legacy["verification_target"]
    for projection in (packet, legacy):
        checked = validate_repository_intelligence_evidence(projection)
        assert "verification-scope-symbol-mismatch" in assert_array(checked["reasons"])
        assert checked["normalized"] is None
        assert checked["execution_authority"] == "external"


def test_explicit_malformed_verification_scope_is_not_a_legacy_omission(
    produced_plans: dict[str, dict[str, object]],
) -> None:
    for scope in (None, "", [], "unknown"):
        packet = {**produced_plans["file"], "scope": scope}
        checked = validate_repository_intelligence_evidence(packet)
        assert "invalid-verification-scope" in assert_array(checked["reasons"])
        assert checked["normalized"] is None


@pytest.mark.parametrize("kind", ["package", "project"])
def test_package_and_project_plans_cannot_be_relabelled_as_nodes(
    produced_plans: dict[str, dict[str, object]],
    kind: str,
) -> None:
    packet = deepcopy(produced_plans[kind])
    packet.pop("scope", None)
    assert validate_repository_intelligence_evidence(packet)["valid"] is True
    packet["test_symbol"] = "test_unrelated"
    assert_object(packet["verification_target"])["test_symbol"] = "test_unrelated"
    for projection in (packet, {**packet, "scope": "test-node"}):
        checked = validate_repository_intelligence_evidence(projection)
        assert "verification-scope-symbol-mismatch" in assert_array(checked["reasons"])
        assert checked["execution_authority"] == "external"


def test_legacy_available_plan_with_omitted_scope_ignores_advisory_argv(
    produced_plans: dict[str, dict[str, object]],
) -> None:
    plan = dict(produced_plans["node"])
    for key in (
        "scope",
        "verification_target",
        "execution_authority",
        "command_intent_authority",
    ):
        del plan[key]
    plan["argv"] = ["historical-runner"]
    checked = validate_repository_intelligence_evidence(plan)
    assert checked["valid"] is True
    assert checked["execution_authority"] == "external"


def test_public_validator_checks_snapshot_and_delta_observer_authority() -> None:
    snapshot = {
        "schema": "hashmarks.repository-intelligence-snapshot.v1",
        "observer": {
            "schema": "hashmarks.repository-observer.v1",
            "identity": _sha("4"),
        },
        "repository": {
            "repository_identity": "repo:one",
            "codemap_generation": 11,
            "stale": False,
        },
        "authority": "repository-intelligence-only",
        "execution_effect": "none",
        "snapshot_identity": _sha("5"),
    }
    checked = validate_repository_intelligence_evidence(snapshot, require_fresh=True)
    assert checked["valid"] is True
    assert assert_object(checked["normalized"])["repository_identity"] == "repo:one"
    assert assert_object(checked["normalized"])["codemap_generation"] == 11

    delta = {
        "schema": "hashmarks.repository-intelligence-delta.v1",
        "repository_identity": "repo:one",
        "from": {"snapshot_identity": _sha("5"), "codemap_generation": 10},
        "to": {"snapshot_identity": _sha("6"), "codemap_generation": 11},
        "authority": "repository-intelligence-only",
        "execution_effect": "none",
        "delta_identity": _sha("7"),
    }
    checked = validate_repository_intelligence_evidence(delta)
    assert checked["valid"] is True
    assert assert_object(checked["normalized"])["codemap_generation"] == 11


def test_public_validator_rejects_nonportable_payload() -> None:
    checked = validate_repository_intelligence_evidence(
        {
            "schema": "hashmarks.task-context-plan.v1",
            "task": "x",
            "query": "x",
            "token_budget": 128,
            "disclosure": "outline",
            "limit": 20,
            "reasons": [float("nan")],
            "ranking_effect": "none",
        }
    )
    assert checked["valid"] is False
    assert "nonportable-evidence-payload" in assert_array(checked["reasons"])
    assert checked["normalized"] is None


def test_impact_reverse_depth_must_be_observed_separately_and_in_bounds() -> None:
    row: dict[str, object] = {
        "path": "tests/test_owner.py",
        "via": "task-owner-path",
        "depth": 2,
        "relation": "imports",
        "reverse_depth": 1,
    }
    packet = {
        "schema": "hashmarks.task-change-impact.v1",
        "generation": 1,
        "authority": "advisory",
        "owner": "external",
        "completeness": "not-claimed",
        "bounds": {"depth": 1},
        "surfaces": {"verification": [row]},
    }
    assert validate_repository_intelligence_evidence(packet)["valid"] is True
    for invalid in (None, 0, -1, True, 2, "1"):
        row["reverse_depth"] = invalid
        checked = validate_repository_intelligence_evidence(packet)
        assert checked["valid"] is False
        assert "invalid-impact-reverse-depth" in assert_array(checked["reasons"])
    row.update(via="task-selected-verification", reverse_depth=1)
    assert validate_repository_intelligence_evidence(packet)["valid"] is False
    del row["reverse_depth"]
    assert validate_repository_intelligence_evidence(packet)["valid"] is True
