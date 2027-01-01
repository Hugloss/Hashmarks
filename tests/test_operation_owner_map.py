"""Cross-check live transports against the existing fixed-mode producer tests.

Only multi-mode routes need additional locators. A schema alias such as
the membership mode names the same implementation on both surfaces.
"""

from __future__ import annotations

import argparse
import ast
import inspect
from pathlib import Path

from test_operation_contract import (
    _CLI_NON_SEMANTIC_CODEMAP_HANDLERS,
    _FIXED_MODE_CORE_BOUNDARIES,
)

from hashmarks.mcp_contract import MCP_TOOL_CONTRACTS
from hashmarks.mcp_surface import HashmarksMcpSurface
from hashmarks.operation_contract import operation_modes, registered_operations
from hashmarks.python_ast_cache import read_python_ast
from hashmarks.repository_cli import add_repository_cli

ROOT = Path(__file__).resolve().parents[1]

# Names are relative to hashmarks.codemap unless fully qualified.
_MODE_OWNERS = {
    "repository_context": {
        "default": "repository_context:orient",
        "toc": "repository_context:orient",
    },
    "find": {
        "default": "find_engine:packet",
        "member-brief": "find_member_context:_projection",
        "source-tests": "find_member_context:_projection",
    },
    "evidence_presentation": {
        "projection": "hashmarks.evidence_presentation:present_repository_evidence",
        "envelope": "hashmarks.evidence_presentation_response:presentation_response",
    },
    "task_evidence": {
        "default": "evidence_packet:evidence",
        "initial": "task_evidence_initial:initial_response",
    },
    "dependency_codemap": {
        "observation": "dependency_resolution_evidence:codemap",
        "explain": "dependency_resolution_derivation:explain",
        "compare": "dependency_resolution_delta:delta",
    },
    "repository_declarations": {
        "observation": "repository_declarations:observe",
        "explain": "repository_declaration_derivation:explain",
        "discovery": "repository_declaration_discovery:discover",
    },
    "source_observation": {
        "member": "repository_source:observe",
        "scope": "repository_source:scoped_occurrences",
        "literals": "scoped_source_literals:scoped_literals",
        "anchors": "scoped_source_anchors:scoped_anchors",
        "range": "repository_source:range_receipt",
        "ecmascript": "source_ecmascript:ecmascript",
        "bindings": "source_bindings:bindings",
    },
    "repository_evidence": {
        "observation": "repository_evidence_bindings:observe",
        "coverage": "repository_evidence_coverage:coverage",
        "membership": "verification_membership:observe_membership",
    },
    "evidence_comparison": {
        "structural": "structural_locality_delta:structural_locality_delta",
        "bindings": "repository_evidence_binding_delta:delta",
        "diagnostics": "diagnostic_observation:diagnostic_observation_delta",
        "relationships": "semantic_relationship_delta:semantic_relationship_delta",
    },
    "tests": {
        "default": "evidence_graph:tests",
        "navigation": "evidence_graph:test_navigation",
    },
    "structural_locality": {
        "default": "structural_locality:locality",
        "relationships": "semantic_relationship_observation:semantic_relationship_observation",
        "dependents": "structural_dependents:structural_dependents",
        "dependents-context": "structural_dependents:structural_dependents",
        "dependents-witnesses": "structural_dependents:structural_dependents",
        "member": "structural_member:structural_member",
        "member-brief": "structural_member_brief:structural_member_brief",
        "source-tests": "structural_source_tests:structural_source_tests",
    },
    "navigation_profile": {
        "default": "navigation_profile:navigation_profile",
        "diagnostics": "navigation_diagnostics:diagnosed_profile",
    },
    "structural_locality_delta": {
        "default": "structural_locality_delta:structural_locality_delta",
        "relationships": "semantic_relationship_delta:semantic_relationship_delta",
    },
}


def _owner_routes() -> dict[str, dict[str, str]]:
    routes = {
        op: {"default": f"{path[:-3].replace('/', '.')}:{name}"}
        for op, (path, name) in _FIXED_MODE_CORE_BOUNDARIES.items()
    }
    for op, modes in _MODE_OWNERS.items():
        assert op not in routes
        routes[op] = {
            k: v if v.startswith("hashmarks.") else f"hashmarks.codemap.{v}"
            for k, v in modes.items()
        }
    return routes


def test_owner_table_covers_every_registered_operation() -> None:
    routes = _owner_routes()
    assert set(routes) == set(registered_operations())
    by_schema: dict[str, set[str]] = {}
    for operation, modes in routes.items():
        expected = operation_modes(operation)
        assert modes.keys() == expected.keys()
        for mode, locator in modes.items():
            by_schema.setdefault(expected[mode], set()).add(locator)
    assert all(len(owners) == 1 for owners in by_schema.values())


def test_owner_modules_exist() -> None:
    for modes in _owner_routes().values():
        for locator in modes.values():
            module, name = locator.split(":")
            path = ROOT.joinpath(*module.split(".")).with_suffix(".py")
            tree = read_python_ast(path).tree
            assert any(
                isinstance(node, ast.FunctionDef)
                and node.name == name.rsplit(".", 1)[-1]
                for node in ast.walk(tree)
            ), locator


def _decorated_producers() -> dict[str, set[str]]:
    producers: dict[str, set[str]] = {}
    for path in sorted((ROOT / "hashmarks").rglob("*.py")):
        module = ".".join(path.relative_to(ROOT).with_suffix("").parts)
        for node in ast.walk(read_python_ast(path).tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for decorator in node.decorator_list:
                if (
                    isinstance(decorator, ast.Call)
                    and getattr(decorator.func, "id", "") == "operation_response"
                ):
                    op = ast.literal_eval(decorator.args[0])
                    assert isinstance(op, str)
                    producers.setdefault(op, set()).add(module)
    return producers


def test_decorated_producers_match_the_owner_table() -> None:
    routes = _owner_routes()
    # These four fixed-mode producers perform their own explicit validation.
    direct = {"change_impact", "find", "repository_context", "correlate_evidence"}
    expected = {
        op: {routes[op]["default"].split(":")[0]}
        for op in _FIXED_MODE_CORE_BOUNDARIES.keys() - direct
    }
    expected["structural_locality_delta"] = {
        routes["structural_locality_delta"]["default"].split(":")[0]
    }
    expected["tests"] = {
        routes["tests"]["default"].split(":")[0],
        routes["tests"]["navigation"].split(":")[0],
    }
    for op in ("verification_ownership", "verification_relevance"):
        expected[op].add("hashmarks.codemap.task_verification")
    assert _decorated_producers() == expected


def _cli_operations() -> dict[str, str]:
    tree = read_python_ast(ROOT / "hashmarks/repository_cli.py").tree
    return {
        fn.name: ast.literal_eval(call.args[0])
        for fn in tree.body
        if isinstance(fn, ast.FunctionDef)
        for call in ast.walk(fn)
        if isinstance(call, ast.Call)
        and isinstance(call.func, ast.Name)
        and call.func.id in {"_print_operation", "validate_operation_response"}
    }


def _live_handlers() -> dict[str, str]:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers()
    add_repository_cli(commands, add_common_arguments=lambda *a, **kw: None)
    handlers = {}
    for name, command in commands.choices.items():
        if name != "map":
            handlers[name] = command.get_default("func").__name__
            continue
        for action in command._actions:
            if isinstance(action, argparse._SubParsersAction):
                for child, entry in action.choices.items():
                    handlers[f"map {child}"] = entry.get_default("func").__name__
    return handlers


def test_cli_and_mcp_operations_are_registered() -> None:
    routes = _owner_routes()
    handlers, operations = _live_handlers(), _cli_operations()
    assert (
        set(handlers.values()) == operations.keys() | _CLI_NON_SEMANTIC_CODEMAP_HANDLERS
    )
    aliases = {
        "orient": "repository_context",
        "map authority-ownership": "repository_ownership",
        "map findings": "repository_findings",
    }
    for command, handler in handlers.items():
        if handler in operations:
            expected = aliases.get(
                command, command.removeprefix("map ").replace("-", "_")
            )
            assert operations[handler] == expected and expected in routes
    for tool in MCP_TOOL_CONTRACTS:
        assert tool.name == tool.operation
        assert set(tool.response_modes) == routes[tool.operation].keys()
        params = inspect.signature(getattr(HashmarksMcpSurface, tool.name)).parameters
        if len(tool.response_modes) > 1:
            # The MCP catalog explicitly selects initial for task evidence.
            assert params["result_mode"].default == next(
                iter(operation_modes(tool.operation))
            )
