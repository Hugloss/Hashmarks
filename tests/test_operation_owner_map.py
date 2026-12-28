"""One implementation owner per operation, cross-checked against live surfaces.

The maintained table below is the census: every registered operation maps to
the module that produces it. Producer discovery uses the
``@operation_response`` decorator; operations without one are produced by
the named component handler. Multi-producer operations record every
producer module so a new entry point requires a reviewed table change.
"""

from __future__ import annotations

import ast
from pathlib import Path

from hashmarks.mcp_contract import MCP_TOOL_CONTRACTS
from hashmarks.operation_contract import registered_operations

ROOT = Path(__file__).resolve().parents[1]

# operation -> producer module(s). Singletons are the one owner; tuples are
# intentional, reviewed multi-entry operations.
OPERATION_OWNERS: dict[str, str | tuple[str, ...]] = {
    "evidence_presentation": "hashmarks.evidence_presentation_response",
    "repository_context": "hashmarks.codemap.repository_context",
    "find": "hashmarks.codemap.find_engine",
    "task_evidence": "hashmarks.codemap.repository_tasks",
    "change_impact": "hashmarks.codemap.repository_changes",
    "correlate_evidence": "hashmarks.codemap.evidence_correlation",
    "dependency_codemap": "hashmarks.codemap.repository_dependencies",
    "dependency_consumers": "hashmarks.codemap.dependency_consumers",
    "dependency_projection": "hashmarks.codemap.dependency_projection",
    "dependency_verification": "hashmarks.codemap.dependency_verification",
    "repository_declarations": "hashmarks.codemap.repository_declarations",
    "post_change": "hashmarks.codemap.post_change",
    "source_observation": "hashmarks.codemap.repository_source",
    "repository_evidence": "hashmarks.codemap.repository_evidence_bindings",
    "source_range_receipt": "hashmarks.codemap.repository_source",
    "source_ecmascript": "hashmarks.codemap.source_ecmascript",
    "source_bindings": "hashmarks.codemap.source_bindings",
    "verification_membership": "hashmarks.codemap.verification_membership",
    "verification_nomination": "hashmarks.codemap.verification_plan",
    "changed_set_verification": "hashmarks.codemap.verification_changes",
    "verification_nomination_binding": "hashmarks.codemap.verification_membership",
    "evidence_comparison": "hashmarks.mcp_surface",
    "projects": "hashmarks.codemap.evidence_graph",
    "outline": "hashmarks.codemap.repository_source",
    "grep": "hashmarks.codemap.repository_source",
    "structural": "hashmarks.codemap.structural_locality",
    "symbol": "hashmarks.codemap.repository_source",
    "source": "hashmarks.codemap.repository_source",
    "affected": "hashmarks.codemap.evidence_graph",
    "tests": "hashmarks.codemap.evidence_graph",
    "structural_locality": "hashmarks.codemap.structural_locality",
    "navigation_profile": "hashmarks.codemap.navigation_profile",
    "structural_locality_delta": "hashmarks.codemap.structural_locality_delta",
    "context": "hashmarks.codemap.model",
    "repository_findings": "hashmarks.codemap.ownership_analysis",
    "import_ownership": "hashmarks.codemap.ownership_analysis",
    "concurrency_risk": "hashmarks.codemap.ownership_analysis",
    "verification_ownership": (
        "hashmarks.codemap.task_verification",
        "hashmarks.codemap.verification_ownership",
    ),
    "repository_ownership": "hashmarks.codemap.ownership_analysis",
    "cache_ownership": "hashmarks.codemap.ownership_analysis",
    "cache_invalidation_ownership": "hashmarks.codemap.ownership_analysis",
    "task_action_map": "hashmarks.codemap.task_action_projection",
    "verification_relevance": (
        "hashmarks.codemap.evidence_verification",
        "hashmarks.codemap.task_verification",
    ),
    "ownership_relation_graph": "hashmarks.codemap.ownership_graph",
    "task_decision_packet": "hashmarks.codemap.evidence_decision_packet",
    "task_decision_brief": "hashmarks.codemap.evidence_packet",
    "task_action_brief": "hashmarks.codemap.evidence_packet",
    "task_decision_brief_budget_sweep": "hashmarks.codemap.evidence_packet",
    "repository_intelligence_query": "hashmarks.codemap.repository_intelligence_query",
    "refresh_after_change_delta": "hashmarks.codemap.post_change",
    "refresh_after_change_brief": "hashmarks.codemap.post_change",
    "refresh_after_change": "hashmarks.codemap.post_change",
}


def _module_for(path: Path) -> str:
    parts = list(path.relative_to(ROOT).with_suffix("").parts)
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def _producer_modules() -> dict[str, set[str]]:
    producers: dict[str, set[str]] = {}
    for path in sorted((ROOT / "hashmarks").rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for decorator in node.decorator_list:
                if (
                    isinstance(decorator, ast.Call)
                    and getattr(decorator.func, "id", "") == "operation_response"
                    and decorator.args
                    and isinstance(decorator.args[0], ast.Constant)
                ):
                    producers.setdefault(decorator.args[0].value, set()).add(
                        _module_for(path)
                    )
    return producers


def _cli_operations() -> set[str]:
    tree = ast.parse((ROOT / "hashmarks" / "repository_cli.py").read_text())
    operations = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and getattr(node.func, "id", "") == "_print_operation"
            and node.args
            and isinstance(node.args[0], ast.Constant)
        ):
            operations.add(node.args[0].value)
    return operations


def test_owner_table_covers_every_registered_operation() -> None:
    assert set(OPERATION_OWNERS) == set(registered_operations())


def test_owner_modules_exist() -> None:
    for owners in OPERATION_OWNERS.values():
        for module in (owners,) if isinstance(owners, str) else owners:
            parts = module.split(".")
            path = ROOT.joinpath(*parts).with_suffix(".py")
            assert path.is_file() or (ROOT.joinpath(*parts, "__init__.py")).is_file(), (
                module
            )


def test_decorated_producers_match_the_owner_table() -> None:
    producers = _producer_modules()
    for operation, modules in producers.items():
        assert operation in OPERATION_OWNERS, operation
        expected = (
            {OPERATION_OWNERS[operation]}
            if isinstance(OPERATION_OWNERS[operation], str)
            else set(OPERATION_OWNERS[operation])
        )
        assert modules == expected, (operation, modules, expected)


def test_cli_and_mcp_operations_are_registered() -> None:
    registered = set(registered_operations())
    assert _cli_operations() <= registered
    assert {tool.operation for tool in MCP_TOOL_CONTRACTS} <= registered
