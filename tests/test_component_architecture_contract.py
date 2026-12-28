"""Closed, test-only checks for component direction and state ownership.

The controls attack the same checks used on production source. This inventory
has no runtime role and grants no repository or execution authority.
"""

from __future__ import annotations

import ast
import importlib.util
import os
from pathlib import Path

import pytest

from hashmarks.python_ast_cache import parse_python_ast, read_python_ast

ROOT = Path(__file__).resolve().parents[1]
CODEMAP = ROOT / "hashmarks/codemap"

# Exact constructor edges. Other imported component types may only be lower
# owners reachable through these edges, or the importing component itself.
COMPONENTS: dict[str, tuple[str, frozenset[str]]] = {
    "RepositoryFiles": ("repository_file_discovery", frozenset()),
    "RepositoryObservationSource": ("repository_observation", frozenset()),
    "RepositoryIndex": (
        "indexing_lifecycle",
        frozenset({"RepositoryFiles", "RepositoryObservationSource"}),
    ),
    "DecisionScope": ("decision_session", frozenset({"RepositoryIndex"})),
    "RepositorySource": (
        "repository_source",
        frozenset({"RepositoryIndex", "DecisionScope"}),
    ),
    "RepositoryImports": ("import_resolution", frozenset({"RepositorySource"})),
    "RepositoryNativeEvidence": ("native_evidence", frozenset({"RepositorySource"})),
    "RepositoryRelationships": (
        "evidence_graph",
        frozenset({"RepositoryImports", "RepositoryNativeEvidence"}),
    ),
    "RepositoryStructure": (
        "structural_locality",
        frozenset(
            {
                "RepositorySource",
                "RepositoryImports",
                "RepositoryNativeEvidence",
                "RepositoryRelationships",
            }
        ),
    ),
    "RepositorySearch": ("find_engine", frozenset({"RepositoryNativeEvidence"})),
    "RepositoryContext": (
        "repository_context",
        frozenset({"RepositorySource", "RepositorySearch", "RepositoryStructure"}),
    ),
    "RepositoryOwnership": (
        "ownership_graph",
        frozenset(
            {
                "RepositorySource",
                "RepositoryImports",
                "RepositoryStructure",
                "RepositorySearch",
            }
        ),
    ),
    "RepositoryVerification": (
        "evidence_verification",
        # Supplied membership binds through the existing Correlation owner.
        frozenset(
            {"RepositoryImports", "RepositoryCorrelation", "RepositoryNativeEvidence"}
        ),
    ),
    "RepositoryTasks": (
        "repository_tasks",
        frozenset(
            {
                "RepositorySearch",
                "RepositoryOwnership",
                "RepositoryVerification",
                "RepositoryRelationships",
                "RepositoryContext",
                "RepositoryDeclarations",
            }
        ),
    ),
    "RepositoryBindings": (
        "repository_evidence_bindings",
        frozenset({"RepositorySource"}),
    ),
    "RepositoryCorrelation": (
        "evidence_correlation",
        frozenset({"RepositoryBindings"}),
    ),
    "RepositoryDeclarations": (
        "repository_declarations",
        frozenset({"RepositoryBindings"}),
    ),
    "RepositoryDependencies": (
        "repository_dependencies",
        frozenset(
            {
                "RepositorySource",
                "RepositoryImports",
                "RepositoryCorrelation",
                "RepositoryRelationships",
                "RepositoryVerification",
            }
        ),
    ),
    "RepositoryChanges": (
        "repository_changes",
        frozenset({"RepositoryTasks", "RepositoryRelationships"}),
    ),
    "RepositoryCrossRepository": (
        "cross_repository_evidence",
        frozenset({"RepositoryChanges"}),
    ),
    "RepositoryEconomics": ("intelligence_economics", frozenset({"RepositoryChanges"})),
    "RepositoryViews": (
        "repository_intelligence_query",
        frozenset(
            {
                "RepositoryChanges",
                "RepositoryCrossRepository",
                "RepositoryEconomics",
                "RepositoryStructure",
            }
        ),
    ),
    "WorktreeOverlay": (
        "worktree_overlay",
        frozenset({"RepositoryIndex", "RepositorySearch", "DecisionScope"}),
    ),
}
QUALIFIED_COMPONENTS = {
    f"hashmarks.codemap.{module}.{name}": name
    for name, (module, _) in COMPONENTS.items()
}
ROOT_SYMBOLS = {
    "hashmarks.CodeMap",
    "hashmarks.codemap.CodeMap",
    "hashmarks.codemap.engine.CodeMap",
}
ROOT_IMPORT_SITES = {"engine.py", "service.py", "worktree_overlay.py", "__init__.py"}
INTERNAL_COMPONENTS = {
    "RepositoryObservationSource",
    "RepositoryImports",
    "WorktreeOverlay",
}

CACHE_OWNERS = {
    "_snapshot_reuse": "RepositoryChanges",
    "_impact_owner_reuse": "RepositoryChanges",
    "_ownership_import_reuse": "RepositoryOwnership",
    "_reverse_file_graph_cache": "RepositoryRelationships",
    "_context_flight": "RepositoryContext",
    "_find_flight": "RepositorySearch",
    "_task_result_cache": "RepositorySearch",
    "_task_recent_retrieval_paths": "RepositorySearch",
    "_task_authority_paths_cache": "RepositoryTasks",
    "_task_recent_authority_paths": "RepositoryTasks",
    "_task_action_reuse": "RepositoryTasks",
    "_task_observation_reuse": "RepositoryTasks",
    **{
        name: "DecisionScope"
        for name in (
            "_symbols_cache",
            "_file_row_cache",
            "_module_paths_cache",
            "_python_import_root_cache",
            "_exact_symbols_cache",
            "_refs_cache",
            "_edges_from_cache",
            "_edges_for_path_cache",
            "_df_cache",
            "_candidates_cache",
            "_repository_identity_cache",
        )
    },
}
FAMILY_MODULES = {
    "navigation_profile": "RepositoryStructure",
    "navigation_overlap": "RepositoryStructure",
    **{module: name for name, (module, _) in COMPONENTS.items()},
    **{
        module: "RepositoryChanges"
        for module in (
            "repository_delta",
            "change_impact",
            "post_change",
            "change_intelligence",
            "freshness_map",
        )
    },
    **{
        module: "RepositorySearch"
        for module in (
            "task_retrieval",
            "retrieval_diagnostics",
        )
    },
    **{
        module: "RepositoryTasks"
        for module in (
            "task_freshness",
            "task_action_projection",
            "task_entry_points",
            "task_verification",
            "task_receipts",
            "relationships",
            "evidence_packet",
            "evidence_decision_packet",
            "task_evidence_retrieval",
            "task_evidence_scoped_method",
            "task_evidence_fields",
            "task_evidence_source_context",
            "configuration_evidence",
        )
    },
    **{
        module: "RepositoryOwnership"
        for module in (
            "ownership_analysis",
            "ownership_candidates",
            "ownership_candidate_evidence",
            "ownership_candidate_resolution",
            "ownership_nomination",
        )
    },
    "work_context": "RepositoryContext",
}


def _imports(tree: ast.Module, package: str = "hashmarks.codemap") -> dict[str, str]:
    result: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            module = (
                importlib.util.resolve_name(
                    "." * node.level + (node.module or ""), package
                )
                if node.level
                else node.module or ""
            )
            result.update(
                {
                    alias.asname or alias.name: f"{module}.{alias.name}"
                    for alias in node.names
                }
            )
        elif isinstance(node, ast.Import):
            result.update(
                {
                    alias.asname or alias.name.split(".")[0]: alias.name
                    if alias.asname
                    else alias.name.split(".")[0]
                    for alias in node.names
                }
            )
    return result


def _qualified(node: ast.AST, imports: dict[str, str]) -> str:
    if isinstance(node, ast.Name):
        return imports.get(node.id, node.id)
    if isinstance(node, ast.Attribute):
        return _qualified(node.value, imports) + "." + node.attr
    return ""


def _constructor_edges(tree: ast.Module, name: str) -> frozenset[str]:
    owner = next(
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == name
    )
    constructor = next(
        node
        for node in owner.body
        if isinstance(node, ast.FunctionDef) and node.name == "__init__"
    )
    imports = _imports(tree)
    arguments = [
        *constructor.args.posonlyargs,
        *constructor.args.args,
        *constructor.args.kwonlyargs,
    ]
    edges: set[str] = set()
    for argument in arguments:
        if argument.annotation is None:
            assert argument.arg == "self", (
                name,
                argument.arg,
                "untyped constructor input",
            )
            continue
        annotation = argument.annotation
        if isinstance(annotation, ast.Constant) and isinstance(annotation.value, str):
            annotation = ast.parse(annotation.value, mode="eval").body
        edges.update(
            QUALIFIED_COMPONENTS[value]
            for node in ast.walk(annotation)
            if (value := _qualified(node, imports)) in QUALIFIED_COMPONENTS
        )
    return frozenset(edges)


def _lower_owners(
    name: str, edges: dict[str, frozenset[str]], trail: tuple[str, ...] = ()
) -> set[str]:
    if name in trail:
        raise AssertionError("component cycle: " + " -> ".join((*trail, name)))
    lower: set[str] = set()
    for child in edges[name]:
        lower.add(child)
        lower.update(_lower_owners(child, edges, (*trail, name)))
    return lower


def _root_imports(tree: ast.Module, package: str = "hashmarks.codemap") -> set[str]:
    imports = _imports(tree, package)
    found = set(imports.values()) & ROOT_SYMBOLS
    found.update(
        value
        for node in ast.walk(tree)
        if (value := _qualified(node, imports)) in ROOT_SYMBOLS
    )
    return found


def _cache_writes(tree: ast.Module, module: str) -> list[str]:
    mutations = {
        "clear",
        "update",
        "setdefault",
        "pop",
        "popitem",
        "append",
        "extend",
        "add",
        "discard",
        "remove",
        "__setitem__",
    }
    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store):
            target: ast.AST = node
        elif isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store):
            target = node.value
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in mutations
        ):
            target = node.func.value
        else:
            continue
        slots = {
            child.attr
            for child in ast.walk(target)
            if isinstance(child, ast.Attribute) and child.attr in CACHE_OWNERS
        }
        violations.extend(
            f"{module}:{node.lineno}:{slot}"
            for slot in sorted(slots)
            if FAMILY_MODULES.get(module) != CACHE_OWNERS[slot]
        )
    return violations


def _root_callbacks(
    owner: ast.ClassDef, imports: dict[str, str], methods: set[str]
) -> list[str]:
    problems: list[str] = []
    for node in ast.walk(owner):
        if (
            not isinstance(node, ast.Call)
            or _qualified(node.func, imports) not in QUALIFIED_COMPONENTS
        ):
            continue
        for argument in [*node.args, *(keyword.value for keyword in node.keywords)]:
            if isinstance(argument, ast.Name) and argument.id == "self":
                problems.append("borrowed root")
            if any(
                isinstance(child, ast.Lambda)
                and any(
                    isinstance(value, ast.Name) and value.id == "self"
                    for value in ast.walk(child)
                )
                for child in ast.walk(argument)
            ):
                problems.append("root callback")
            if (
                isinstance(argument, ast.Attribute)
                and isinstance(argument.value, ast.Name)
                and argument.value.id == "self"
                and argument.attr in methods
            ):
                problems.append("bound root callback")
    return problems


def _root_contract(tree: ast.Module) -> list[str]:
    owner = next(
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "CodeMap"
    )
    methods = {node.name for node in owner.body if isinstance(node, ast.FunctionDef)}
    imports = _imports(tree)
    properties = {
        node.name: node
        for node in owner.body
        if isinstance(node, ast.FunctionDef)
        and any(
            isinstance(decorator, ast.Name) and decorator.id == "property"
            for decorator in node.decorator_list
        )
    }
    allowed = {
        "__init__",
        "ephemeral",  # A context-managed constructor with disposable storage.
        "_open_resources",
        "_compose_components",
        "__enter__",
        "__exit__",
        "close",
        *properties,
    }
    problems = [f"root method:{name}" for name in sorted(methods - allowed)]
    if owner.bases:
        problems.append("root domain inheritance")
    if any(isinstance(node, (ast.Assign, ast.AnnAssign)) for node in owner.body):
        problems.append("root class alias")
    exposed = {
        QUALIFIED_COMPONENTS.get(_qualified(node.returns, imports), "")
        for node in properties.values()
        if node.returns is not None
    }
    if exposed != set(COMPONENTS) - INTERNAL_COMPONENTS:
        problems.append("root component property inventory")
    problems.extend(_root_callbacks(owner, imports, methods - properties.keys()))
    return problems


def _missing_family_modules(modules: dict[str, str]) -> list[str]:
    return sorted(
        module for module in modules if not (CODEMAP / f"{module}.py").is_file()
    )


def test_component_family_inventory_resolves_current_source_modules() -> None:
    assert _missing_family_modules(FAMILY_MODULES) == []


def test_nonexistent_family_control_is_rejected_by_the_same_inventory_check() -> None:
    assert _missing_family_modules(
        {**FAMILY_MODULES, "_missing_component_family": "RepositorySearch"}
    ) == ["_missing_component_family"]


def test_real_component_constructor_and_import_directions_are_closed() -> None:
    trees = {
        name: read_python_ast(CODEMAP / f"{module}.py").tree
        for name, (module, _) in COMPONENTS.items()
    }
    edges = {name: _constructor_edges(tree, name) for name, tree in trees.items()}
    assert edges == {name: expected for name, (_, expected) in COMPONENTS.items()}
    for name, tree in trees.items():
        lower = _lower_owners(name, edges) | {name}
        imported = set(_imports(tree).values()) & QUALIFIED_COMPONENTS.keys()
        assert {QUALIFIED_COMPONENTS[value] for value in imported} <= lower, name


def test_domain_modules_do_not_import_or_cast_the_composition_root() -> None:
    violations: list[str] = []
    for path in sorted(CODEMAP.rglob("*.py")):
        if path.parent == CODEMAP and path.name in ROOT_IMPORT_SITES:
            continue
        package = "hashmarks." + ".".join(
            path.parent.relative_to(ROOT / "hashmarks").parts
        )
        if _root_imports(read_python_ast(path).tree, package):
            violations.append(path.relative_to(ROOT).as_posix())
    assert violations == []


def test_reserved_cache_writes_belong_to_one_component() -> None:
    violations = [
        finding
        for path in sorted(CODEMAP.glob("*.py"))
        for finding in _cache_writes(read_python_ast(path).tree, path.stem)
    ]
    assert violations == []


def test_construction_root_exposes_only_named_component_and_lifetime_operations() -> (
    None
):
    assert _root_contract(read_python_ast(CODEMAP / "engine.py").tree) == []


def test_root_back_reference_control_resolves_alias_and_type_only_import() -> None:
    tree = ast.parse(
        "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n from .engine import CodeMap as Root\nclass Fake:\n def __init__(self, root: Root): self.codemap = root\n"
    )
    assert _root_imports(tree) == {"hashmarks.codemap.engine.CodeMap"}


@pytest.mark.parametrize(
    "statement",
    [
        "self._snapshot_reuse = {}",
        "self.changes._snapshot_reuse.entries.clear()",
        "self._snapshot_reuse.entries[key] = value",
        "self._snapshot_reuse.entries |= other",
    ],
)
def test_wrong_owner_write_controls_use_the_real_state_guard(statement: str) -> None:
    tree = ast.parse(
        "class RepositoryTasks:\n def mutate(self):\n  " + statement + "\n"
    )
    assert _cache_writes(tree, "repository_tasks")
    assert _cache_writes(tree, "repository_changes") == []


def test_dependency_cycle_control_is_rejected_by_the_real_graph_check() -> None:
    edges = {name: expected for name, (_, expected) in COMPONENTS.items()}
    edges["RepositorySource"] |= {"RepositoryTasks"}
    with pytest.raises(AssertionError, match="component cycle"):
        _lower_owners("RepositoryTasks", edges)


@pytest.mark.parametrize(
    "argument,reason",
    [
        ("self", "borrowed root"),
        ("lambda: self.source", "root callback"),
        ("self._compose_components", "bound root callback"),
    ],
)
def test_root_callback_controls_use_the_same_construction_guard(
    argument: str, reason: str
) -> None:
    real = read_python_ast(CODEMAP / "engine.py").source
    tree = ast.parse(
        real.replace(
            "RepositoryBindings(self.source)", f"RepositoryBindings({argument})"
        )
    )
    assert reason in _root_contract(tree)


def test_retired_alias_control_is_rejected_by_the_same_root_guard() -> None:
    real = read_python_ast(CODEMAP / "engine.py").source
    tree = ast.parse(
        real.replace(
            "class CodeMap:",
            "class CodeMap:\n    task_evidence = RepositoryTasks.evidence",
        )
    )
    assert "root class alias" in _root_contract(tree)


# --- Runtime import-cycle inventory (test-only; no runtime role) ----------
#
# Frozen at the parent of the cycle-breaking work. Any addition, removal or
# split must be reviewed in the same change that moves the import: the guard
# fails on a new group, a genuine self-loop, a new internal cyclic edge or a
# stale exception. Edges are matched by resolved module and imported name,
# never by line number. A package importing a child is not a self-loop.


class _IncompleteGraphError(ValueError):
    """Raised when a module cannot be parsed, so no empty graph is claimed."""


KNOWN_CYCLE_INVENTORY = {
    frozenset(
        {
            "hashmarks",
            "hashmarks.codemap.decision_session",
            "hashmarks.codemap.diagnostic_observation",
            "hashmarks.codemap.diagnostic_path_delta",
            "hashmarks.codemap.diagnostic_source_revision",
            "hashmarks.codemap.evidence_correlation_model",
            "hashmarks.codemap.evidence_correlation_replay",
            "hashmarks.codemap.parsers",
            "hashmarks.codemap.providers",
            "hashmarks.codemap.python_ast",
            "hashmarks.codemap.query_primitives",
            "hashmarks.codemap.repository_evidence_binding_delta",
            "hashmarks.codemap.repository_evidence_binding_validation",
            "hashmarks.codemap.repository_evidence_bindings",
            "hashmarks.codemap.repository_evidence_coverage",
            "hashmarks.codemap.repository_source",
            "hashmarks.codemap.signature_preview",
            "hashmarks.codemap.source_bindings",
            "hashmarks.codemap.source_ecmascript",
            "hashmarks.codemap.source_line_correspondence",
            "hashmarks.consumer_conformance",
            "hashmarks.repository_intelligence_validation",
            "hashmarks.verification_collection_observation",
        }
    ): frozenset(
        {
            ("hashmarks", "hashmarks.consumer_conformance", "NativeVerificationMember"),
            (
                "hashmarks",
                "hashmarks.consumer_conformance",
                "NativeVerificationSelectionProjection",
            ),
            (
                "hashmarks",
                "hashmarks.consumer_conformance",
                "validate_native_consumer_bundle",
            ),
            (
                "hashmarks",
                "hashmarks.repository_intelligence_validation",
                "validate_repository_intelligence_evidence",
            ),
            (
                "hashmarks.codemap.decision_session",
                "hashmarks.codemap.providers",
                "syntax_session",
            ),
            (
                "hashmarks.codemap.diagnostic_observation",
                "hashmarks.codemap.diagnostic_path_delta",
                "_canonical_path",
            ),
            (
                "hashmarks.codemap.diagnostic_observation",
                "hashmarks.codemap.diagnostic_path_delta",
                "diagnostic_path_deltas",
            ),
            (
                "hashmarks.codemap.diagnostic_observation",
                "hashmarks.codemap.diagnostic_source_revision",
                "EXTERNAL_DIAGNOSTIC_OBSERVATION_SCHEMA",
            ),
            (
                "hashmarks.codemap.diagnostic_observation",
                "hashmarks.codemap.diagnostic_source_revision",
                "diagnostic_identity",
            ),
            (
                "hashmarks.codemap.diagnostic_observation",
                "hashmarks.codemap.diagnostic_source_revision",
                "diagnostic_revision_delta",
            ),
            (
                "hashmarks.codemap.diagnostic_observation",
                "hashmarks.codemap.diagnostic_source_revision",
                "normalize_source_revision_claims",
            ),
            (
                "hashmarks.codemap.diagnostic_observation",
                "hashmarks.codemap.source_line_correspondence",
                "diagnostic_line_correspondence",
            ),
            (
                "hashmarks.codemap.diagnostic_path_delta",
                "hashmarks.codemap.evidence_correlation_replay",
                "CorrelationPacketValidation",
            ),
            (
                "hashmarks.codemap.diagnostic_path_delta",
                "hashmarks.codemap.evidence_correlation_replay",
                "validate_previous_correlation_size",
            ),
            (
                "hashmarks.codemap.diagnostic_path_delta",
                "hashmarks.codemap.repository_evidence_binding_validation",
                "validate_bindings_packet",
            ),
            (
                "hashmarks.codemap.diagnostic_source_revision",
                "hashmarks.codemap.diagnostic_observation",
                "validated_diagnostic_endpoint",
            ),
            (
                "hashmarks.codemap.evidence_correlation_model",
                "hashmarks.codemap.providers",
                "source_grammar",
            ),
            (
                "hashmarks.codemap.evidence_correlation_replay",
                "hashmarks.codemap.evidence_correlation_model",
                "CorrelationValues",
            ),
            (
                "hashmarks.codemap.evidence_correlation_replay",
                "hashmarks.codemap.providers",
                "source_grammar",
            ),
            (
                "hashmarks.codemap.evidence_correlation_replay",
                "hashmarks.codemap.repository_evidence_binding_validation",
                "python_symbol_line_interval",
            ),
            (
                "hashmarks.codemap.evidence_correlation_replay",
                "hashmarks.codemap.repository_evidence_binding_validation",
                "validate_bindings_packet",
            ),
            (
                "hashmarks.codemap.evidence_correlation_replay",
                "hashmarks.codemap.repository_evidence_bindings",
                "RepositoryBindings",
            ),
            (
                "hashmarks.codemap.parsers",
                "hashmarks.codemap.providers",
                "ECMASCRIPT_GRAMMARS",
            ),
            (
                "hashmarks.codemap.parsers",
                "hashmarks.codemap.providers",
                "source_grammar",
            ),
            (
                "hashmarks.codemap.parsers",
                "hashmarks.codemap.python_ast",
                "PYTHON_PARSER",
            ),
            (
                "hashmarks.codemap.parsers",
                "hashmarks.codemap.python_ast",
                "estimate_tokens",
            ),
            (
                "hashmarks.codemap.parsers",
                "hashmarks.codemap.python_ast",
                "lexical_records",
            ),
            (
                "hashmarks.codemap.parsers",
                "hashmarks.codemap.python_ast",
                "parse_python",
            ),
            (
                "hashmarks.codemap.parsers",
                "hashmarks.codemap.python_ast",
                "python_parser_signature",
            ),
            (
                "hashmarks.codemap.providers",
                "hashmarks.codemap.python_ast",
                "estimate_tokens",
            ),
            ("hashmarks.codemap.python_ast", "hashmarks", "python_ast_cache"),
            (
                "hashmarks.codemap.query_primitives",
                "hashmarks.codemap.python_ast",
                "identifier_terms",
            ),
            (
                "hashmarks.codemap.repository_evidence_binding_delta",
                "hashmarks.codemap.repository_evidence_binding_validation",
                "validate_bindings_packet",
            ),
            (
                "hashmarks.codemap.repository_evidence_binding_validation",
                "hashmarks.codemap.providers",
                "source_grammar",
            ),
            (
                "hashmarks.codemap.repository_evidence_bindings",
                "hashmarks.codemap.decision_session",
                "ReadScopeOwner",
            ),
            (
                "hashmarks.codemap.repository_evidence_bindings",
                "hashmarks.codemap.decision_session",
                "decision_scoped",
            ),
            (
                "hashmarks.codemap.repository_evidence_bindings",
                "hashmarks.codemap.repository_evidence_binding_delta",
                "RepositoryEvidenceBindingDeltaMixin",
            ),
            (
                "hashmarks.codemap.repository_evidence_bindings",
                "hashmarks.codemap.repository_evidence_coverage",
                "RepositoryEvidenceCoverageMixin",
            ),
            (
                "hashmarks.codemap.repository_evidence_bindings",
                "hashmarks.codemap.repository_source",
                "indexed_line_count",
            ),
            (
                "hashmarks.codemap.repository_evidence_bindings",
                "hashmarks.codemap.repository_source",
                "indexed_python_line_basis",
            ),
            (
                "hashmarks.codemap.repository_evidence_coverage",
                "hashmarks.codemap.repository_evidence_binding_validation",
                "validate_bindings_packet",
            ),
            (
                "hashmarks.codemap.repository_source",
                "hashmarks.codemap.decision_session",
                "DecisionRefreshRequired",
            ),
            (
                "hashmarks.codemap.repository_source",
                "hashmarks.codemap.decision_session",
                "DecisionScope",
            ),
            (
                "hashmarks.codemap.repository_source",
                "hashmarks.codemap.decision_session",
                "ReadScopeOwner",
            ),
            (
                "hashmarks.codemap.repository_source",
                "hashmarks.codemap.decision_session",
                "decision_scoped",
            ),
            (
                "hashmarks.codemap.repository_source",
                "hashmarks.codemap.parsers",
                "artifact_key_for",
            ),
            (
                "hashmarks.codemap.repository_source",
                "hashmarks.codemap.providers",
                "source_grammar",
            ),
            (
                "hashmarks.codemap.repository_source",
                "hashmarks.codemap.python_ast",
                "estimate_tokens",
            ),
            (
                "hashmarks.codemap.repository_source",
                "hashmarks.codemap.python_ast",
                "python_source_byte_lines",
            ),
            (
                "hashmarks.codemap.repository_source",
                "hashmarks.codemap.python_ast",
                "python_symbol_bytes",
            ),
            (
                "hashmarks.codemap.repository_source",
                "hashmarks.codemap.query_primitives",
                "_WORD_RE",
            ),
            (
                "hashmarks.codemap.repository_source",
                "hashmarks.codemap.signature_preview",
                "outline_disclosure",
            ),
            (
                "hashmarks.codemap.repository_source",
                "hashmarks.codemap.signature_preview",
                "share_source_signature_budget",
            ),
            (
                "hashmarks.codemap.repository_source",
                "hashmarks.codemap.signature_preview",
                "signature_disclosure",
            ),
            (
                "hashmarks.codemap.repository_source",
                "hashmarks.codemap.source_bindings",
                "SourceBindingsMixin",
            ),
            (
                "hashmarks.codemap.repository_source",
                "hashmarks.codemap.source_ecmascript",
                "SourceEcmascriptMixin",
            ),
            (
                "hashmarks.codemap.repository_source",
                "hashmarks.codemap.source_line_correspondence",
                "source_line_anchors",
            ),
            (
                "hashmarks.codemap.repository_source",
                "hashmarks.codemap.source_line_correspondence",
                "source_shape",
            ),
            (
                "hashmarks.codemap.repository_source",
                "hashmarks.codemap.source_line_correspondence",
                "validated_source_lines",
            ),
            (
                "hashmarks.codemap.signature_preview",
                "hashmarks.codemap.python_ast",
                "estimate_tokens",
            ),
            ("hashmarks.codemap.source_bindings", "hashmarks", "python_ast_cache"),
            (
                "hashmarks.codemap.source_bindings",
                "hashmarks.codemap.providers",
                "SourceSyntaxError",
            ),
            (
                "hashmarks.codemap.source_bindings",
                "hashmarks.codemap.providers",
                "SourceSyntaxProvider",
            ),
            (
                "hashmarks.codemap.source_bindings",
                "hashmarks.codemap.providers",
                "source_grammar",
            ),
            (
                "hashmarks.codemap.source_bindings",
                "hashmarks.codemap.providers",
                "syntax_session",
            ),
            (
                "hashmarks.codemap.source_ecmascript",
                "hashmarks.codemap.providers",
                "SourceSyntaxError",
            ),
            (
                "hashmarks.codemap.source_ecmascript",
                "hashmarks.codemap.providers",
                "SourceSyntaxProvider",
            ),
            (
                "hashmarks.codemap.source_ecmascript",
                "hashmarks.codemap.providers",
                "source_grammar",
            ),
            (
                "hashmarks.codemap.source_ecmascript",
                "hashmarks.codemap.providers",
                "syntax_session",
            ),
            (
                "hashmarks.codemap.source_line_correspondence",
                "hashmarks.codemap.diagnostic_source_revision",
                "diagnostic_revision_claim_reason",
            ),
            (
                "hashmarks.consumer_conformance",
                "hashmarks.verification_collection_observation",
                "validate_membership_observation",
            ),
            (
                "hashmarks.repository_intelligence_validation",
                "hashmarks.codemap.diagnostic_observation",
                "validated_diagnostic_delta",
            ),
            (
                "hashmarks.repository_intelligence_validation",
                "hashmarks.codemap.diagnostic_observation",
                "validated_diagnostic_endpoint",
            ),
            (
                "hashmarks.repository_intelligence_validation",
                "hashmarks.codemap.diagnostic_source_revision",
                "DIAGNOSTIC_SOURCE_REVISION_EVIDENCE_SCHEMA",
            ),
            (
                "hashmarks.repository_intelligence_validation",
                "hashmarks.codemap.diagnostic_source_revision",
                "EXTERNAL_DIAGNOSTIC_OBSERVATION_SCHEMA",
            ),
            (
                "hashmarks.repository_intelligence_validation",
                "hashmarks.codemap.diagnostic_source_revision",
                "normalize_source_revision_claims",
            ),
            (
                "hashmarks.repository_intelligence_validation",
                "hashmarks.codemap.diagnostic_source_revision",
                "validated_diagnostic_source_revision_evidence",
            ),
            (
                "hashmarks.verification_collection_observation",
                "hashmarks.codemap.evidence_correlation_replay",
                "validate_correlation_packet",
            ),
        }
    ),
    frozenset(
        {
            "hashmarks._development.test_shards",
            "hashmarks.qualification_classification",
            "hashmarks.test_shards",
        }
    ): frozenset(
        {
            (
                "hashmarks._development.test_shards",
                "hashmarks.qualification_classification",
                "classification_map",
            ),
            (
                "hashmarks.qualification_classification",
                "hashmarks._development.test_shards",
                "EXPENSIVE_BENCHMARK_NODEIDS",
            ),
            (
                "hashmarks.qualification_classification",
                "hashmarks._development.test_shards",
                "PROCESS_SENSITIVE_NODEIDS",
            ),
            (
                "hashmarks.qualification_classification",
                "hashmarks.test_shards",
                "repository_content_identity",
            ),
            (
                "hashmarks.test_shards",
                "hashmarks._development.test_shards",
                "ENVELOPE_SCHEMA",
            ),
            (
                "hashmarks.test_shards",
                "hashmarks._development.test_shards",
                "EXECUTION_LAYER_AUTHORITIES",
            ),
            (
                "hashmarks.test_shards",
                "hashmarks._development.test_shards",
                "HASHMARKS_AUTHORITIES",
            ),
            (
                "hashmarks.test_shards",
                "hashmarks._development.test_shards",
                "ISOLATED_NODEIDS",
            ),
            (
                "hashmarks.test_shards",
                "hashmarks._development.test_shards",
                "MEMBERSHIP_SCHEMA",
            ),
            (
                "hashmarks.test_shards",
                "hashmarks._development.test_shards",
                "PROCESS_SENSITIVE_NODEIDS",
            ),
            ("hashmarks.test_shards", "hashmarks._development.test_shards", "SCHEMA"),
            (
                "hashmarks.test_shards",
                "hashmarks._development.test_shards",
                "SELECTION_INPUT_SCHEMA",
            ),
            (
                "hashmarks.test_shards",
                "hashmarks._development.test_shards",
                "SHARD_ALGORITHM",
            ),
            ("hashmarks.test_shards", "hashmarks._development.test_shards", "__all__"),
            (
                "hashmarks.test_shards",
                "hashmarks._development.test_shards",
                "_balanced_shard_buckets",
            ),
            ("hashmarks.test_shards", "hashmarks._development.test_shards", "_nodeids"),
            (
                "hashmarks.test_shards",
                "hashmarks._development.test_shards",
                "_packet_identity",
            ),
            (
                "hashmarks.test_shards",
                "hashmarks._development.test_shards",
                "developer_selection_source_identity",
            ),
            ("hashmarks.test_shards", "hashmarks._development.test_shards", "main"),
            (
                "hashmarks.test_shards",
                "hashmarks._development.test_shards",
                "node_membership_identity",
            ),
            ("hashmarks.test_shards", "hashmarks._development.test_shards", "os"),
            ("hashmarks.test_shards", "hashmarks._development.test_shards", "plan"),
            (
                "hashmarks.test_shards",
                "hashmarks._development.test_shards",
                "release_correctness_nodeids",
            ),
            (
                "hashmarks.test_shards",
                "hashmarks._development.test_shards",
                "repository_content_identity",
            ),
            ("hashmarks.test_shards", "hashmarks._development.test_shards", "select"),
            (
                "hashmarks.test_shards",
                "hashmarks._development.test_shards",
                "selection_input_identity",
            ),
            (
                "hashmarks.test_shards",
                "hashmarks._development.test_shards",
                "selection_membership_identity",
            ),
            (
                "hashmarks.test_shards",
                "hashmarks._development.test_shards",
                "validate_test_shard_plan",
            ),
            (
                "hashmarks.test_shards",
                "hashmarks._development.test_shards",
                "validate_work_selection_envelope",
            ),
            (
                "hashmarks.test_shards",
                "hashmarks._development.test_shards",
                "validate_work_selection_repository_binding",
            ),
            (
                "hashmarks.test_shards",
                "hashmarks._development.test_shards",
                "work_selection_envelope",
            ),
        }
    ),
    frozenset(
        {
            "hashmarks.codemap.lsp_hover_capture",
            "hashmarks.codemap.semantic_relationship_model",
        }
    ): frozenset(
        {
            (
                "hashmarks.codemap.lsp_hover_capture",
                "hashmarks.codemap.semantic_relationship_model",
                "validated_range",
            ),
            (
                "hashmarks.codemap.semantic_relationship_model",
                "hashmarks.codemap.lsp_hover_capture",
                "validate_hover_observation",
            ),
        }
    ),
    frozenset(
        {
            "hashmarks.codemap.make_shell_declarations",
            "hashmarks.codemap.make_shell_static_bindings",
        }
    ): frozenset(
        {
            (
                "hashmarks.codemap.make_shell_declarations",
                "hashmarks.codemap.make_shell_static_bindings",
                "add_static_binding_observations",
            ),
            (
                "hashmarks.codemap.make_shell_static_bindings",
                "hashmarks.codemap.make_shell_declarations",
                "MAX_STATEMENT_WORDS",
            ),
            (
                "hashmarks.codemap.make_shell_static_bindings",
                "hashmarks.codemap.make_shell_declarations",
                "_NAME",
            ),
            (
                "hashmarks.codemap.make_shell_static_bindings",
                "hashmarks.codemap.make_shell_declarations",
                "_word",
            ),
        }
    ),
    frozenset(
        {
            "hashmarks.codemap.navigation_body_shape",
            "hashmarks.codemap.navigation_overlap",
            "hashmarks.codemap.navigation_profile",
            "hashmarks.codemap.structural_locality",
        }
    ): frozenset(
        {
            (
                "hashmarks.codemap.navigation_body_shape",
                "hashmarks.codemap.structural_locality",
                "_body_without_docstring",
            ),
            (
                "hashmarks.codemap.navigation_overlap",
                "hashmarks.codemap.navigation_body_shape",
                "BodySyntaxObservation",
            ),
            (
                "hashmarks.codemap.navigation_overlap",
                "hashmarks.codemap.navigation_body_shape",
                "observe_python_body",
            ),
            (
                "hashmarks.codemap.navigation_overlap",
                "hashmarks.codemap.structural_locality",
                "_symbol_id",
            ),
            (
                "hashmarks.codemap.navigation_profile",
                "hashmarks.codemap.navigation_overlap",
                "navigation_overlap",
            ),
            (
                "hashmarks.codemap.navigation_profile",
                "hashmarks.codemap.navigation_overlap",
                "validate_overlap_file_limit",
            ),
            (
                "hashmarks.codemap.navigation_profile",
                "hashmarks.codemap.navigation_overlap",
                "validate_overlap_preview",
            ),
            (
                "hashmarks.codemap.structural_locality",
                "hashmarks.codemap.navigation_profile",
                "navigation_profile",
            ),
        }
    ),
    frozenset(
        {
            "hashmarks.codemap.repository_intelligence_query",
            "hashmarks.evidence_presentation",
        }
    ): frozenset(
        {
            (
                "hashmarks.codemap.repository_intelligence_query",
                "hashmarks.evidence_presentation",
                "present_repository_evidence",
            ),
            (
                "hashmarks.codemap.repository_intelligence_query",
                "hashmarks.evidence_presentation",
                "validate_presentation",
            ),
            (
                "hashmarks.evidence_presentation",
                "hashmarks.codemap.repository_intelligence_query",
                "repository_query_response",
            ),
        }
    ),
    frozenset(
        {
            "hashmarks.codemap.task_evidence_contract",
            "hashmarks.codemap.task_evidence_initial",
        }
    ): frozenset(
        {
            (
                "hashmarks.codemap.task_evidence_contract",
                "hashmarks.codemap.task_evidence_initial",
                "decode_initial_collection",
            ),
            (
                "hashmarks.codemap.task_evidence_initial",
                "hashmarks.codemap.task_evidence_contract",
                "read_initial_projection",
            ),
        }
    ),
    frozenset(
        {"hashmarks.evidence_context", "hashmarks.evidence_reacquisition_integrity"}
    ): frozenset(
        {
            (
                "hashmarks.evidence_context",
                "hashmarks.evidence_reacquisition_integrity",
                "descriptor_identity",
            ),
            (
                "hashmarks.evidence_reacquisition_integrity",
                "hashmarks.evidence_context",
                "_reacquisition_dependencies",
            ),
            (
                "hashmarks.evidence_reacquisition_integrity",
                "hashmarks.evidence_context",
                "_reacquisition_relationships",
            ),
            (
                "hashmarks.evidence_reacquisition_integrity",
                "hashmarks.evidence_context",
                "_reacquisition_scopes",
            ),
        }
    ),
    frozenset(
        {
            "hashmarks.mcp_contract",
            "hashmarks.mcp_sdk_server",
            "hashmarks.mcp_server",
            "hashmarks.mcp_surface",
        }
    ): frozenset(
        {
            ("hashmarks.mcp_contract", "hashmarks.mcp_sdk_server", "close_sdk_server"),
            ("hashmarks.mcp_contract", "hashmarks.mcp_server", "build_server"),
            (
                "hashmarks.mcp_sdk_server",
                "hashmarks.mcp_surface",
                "HashmarksMcpSurface",
            ),
            (
                "hashmarks.mcp_server",
                "hashmarks.mcp_contract",
                "MCP_READ_ONLY_ANNOTATIONS",
            ),
            (
                "hashmarks.mcp_server",
                "hashmarks.mcp_contract",
                "MCP_SERVER_DESCRIPTION",
            ),
            (
                "hashmarks.mcp_server",
                "hashmarks.mcp_contract",
                "MCP_SERVER_INSTRUCTIONS",
            ),
            ("hashmarks.mcp_server", "hashmarks.mcp_contract", "MCP_SERVER_NAME"),
            ("hashmarks.mcp_server", "hashmarks.mcp_contract", "MCP_TOOL_NAMES"),
            ("hashmarks.mcp_server", "hashmarks.mcp_contract", "McpToolContract"),
            (
                "hashmarks.mcp_server",
                "hashmarks.mcp_contract",
                "_projection_instructions",
            ),
            ("hashmarks.mcp_server", "hashmarks.mcp_contract", "_projection_selection"),
            ("hashmarks.mcp_server", "hashmarks.mcp_contract", "tool_contract"),
            ("hashmarks.mcp_server", "hashmarks.mcp_sdk_server", "McpServerBinding"),
            ("hashmarks.mcp_server", "hashmarks.mcp_sdk_server", "create_sdk_server"),
            ("hashmarks.mcp_server", "hashmarks.mcp_surface", "HashmarksMcpSurface"),
            ("hashmarks.mcp_server", "hashmarks.mcp_surface", "McpSurfaceError"),
            ("hashmarks.mcp_surface", "hashmarks.mcp_contract", "MCP_ERROR_REASONS"),
            (
                "hashmarks.mcp_surface",
                "hashmarks.mcp_contract",
                "MCP_ERROR_RECOVERY_AUTHORITY",
            ),
            ("hashmarks.mcp_surface", "hashmarks.mcp_contract", "MCP_ERROR_SCHEMA"),
        }
    ),
}


def _package_module_name(path: Path) -> str:
    parts = list(path.relative_to(ROOT).with_suffix("").parts)
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def _type_guards(tree: ast.Module) -> dict[str, int]:
    """Recognize unconditional typing imports, giving up on rebound names."""
    bindings = {
        guard: node.lineno for node in tree.body for guard in _typing_imports(node)
    }
    for node in ast.walk(tree):
        name = _rebound_name(node)
        if name:
            bindings.pop(name, None)
            bindings.pop(f"{name}.TYPE_CHECKING", None)
    return bindings


def _typing_imports(node: ast.stmt) -> list[str]:
    if isinstance(node, ast.ImportFrom) and not node.level and node.module == "typing":
        return [
            alias.asname or alias.name
            for alias in node.names
            if alias.name == "TYPE_CHECKING"
        ]
    if isinstance(node, ast.Import):
        return [
            f"{alias.asname or alias.name}.TYPE_CHECKING"
            for alias in node.names
            if alias.name == "typing"
        ]
    return []


def _rebound_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
        return node.id
    if isinstance(node, ast.arg):
        return node.arg
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return node.name
    return None


def _runtime_import_nodes(tree: ast.Module) -> list[ast.Import | ast.ImportFrom]:
    """Skip only a known type-only arm, including inside nested guards."""
    found: list[ast.Import | ast.ImportFrom] = []
    guards = _type_guards(tree)

    def visit(node: ast.AST) -> None:
        if isinstance(node, ast.If):
            test = node.test
            negated = isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not)
            if isinstance(test, ast.UnaryOp) and negated:
                test = test.operand
            if (
                isinstance(test, (ast.Name, ast.Attribute))
                and guards.get(ast.unparse(test), node.lineno) < node.lineno
            ):
                for child in node.body if negated else node.orelse:
                    visit(child)
                return
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            found.append(node)
        for child in ast.iter_child_nodes(node):
            visit(child)

    visit(tree)
    return found


def _resolve_import(
    node: ast.Import | ast.ImportFrom,
    package: str,
    modules: dict[str, ast.Module],
    *,
    source: str,
) -> list[tuple[str, str]]:
    """Resolved internal (target, imported name) pairs for one import node."""
    targets: list[tuple[str, str]] = []
    if isinstance(node, ast.Import):
        for alias in node.names:
            target = alias.name
            while target and target not in modules:
                target = target.rpartition(".")[0]
            if target:
                targets.append((target, alias.name))
        return targets
    base = (
        importlib.util.resolve_name("." * node.level + (node.module or ""), package)
        if node.level
        else node.module or ""
    )
    for alias in node.names:
        target = f"{base}.{alias.name}" if base else alias.name
        # "from . import child" in __init__ imports the child, not itself.
        if base in modules and not (base == source == package and target in modules):
            targets.append((base, alias.name))
        if target in modules:
            targets.append((target, alias.name))
    return targets


def _runtime_graph(
    modules: dict[str, ast.Module],
) -> tuple[dict[str, set[str]], dict[tuple[str, str], set[str]]]:
    edges: dict[str, set[str]] = {name: set() for name in modules}
    names: dict[tuple[str, str], set[str]] = {}
    for name, tree in modules.items():
        # A package's own __init__ resolves relatives against itself; a
        # submodule resolves them against its containing package.
        package = name if _is_package_module(modules, name) else name.rpartition(".")[0]
        for node in _runtime_import_nodes(tree):
            for target, imported in _resolve_import(
                node, package, modules, source=name
            ):
                edges[name].add(target)
                names.setdefault((name, target), set()).add(imported)
    return edges, names


def _is_package_module(modules: dict[str, ast.Module], name: str) -> bool:
    return any(other != name and other.startswith(name + ".") for other in modules)


def _pop_component(stack: list[str], on_stack: set[str], root: str) -> frozenset[str]:
    component = []
    while True:
        member = stack.pop()
        on_stack.discard(member)
        component.append(member)
        if member == root:
            break
    return frozenset(component)


def _strongly_connected_components(
    edges: dict[str, set[str]],
) -> list[frozenset[str]]:
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    components: list[frozenset[str]] = []
    counter = 0

    def connect(node: str) -> None:
        nonlocal counter
        index[node] = low[node] = counter
        counter += 1
        stack.append(node)
        on_stack.add(node)
        for target in sorted(edges.get(node, ())):
            if target not in index:
                connect(target)
                low[node] = min(low[node], low[target])
            elif target in on_stack:
                low[node] = min(low[node], index[target])
        if low[node] == index[node]:
            components.append(_pop_component(stack, on_stack, node))

    for node in sorted(edges):
        if node not in index:
            connect(node)
    return components


def _cycle_inventory(
    modules: dict[str, ast.Module],
) -> dict[frozenset[str], frozenset[tuple[str, str, str]]]:
    edges, names = _runtime_graph(modules)
    inventory: dict[frozenset[str], frozenset[tuple[str, str, str]]] = {}
    for component in _strongly_connected_components(edges):
        if len(component) == 1:
            only = next(iter(component))
            if only not in edges.get(only, ()):
                continue  # A genuine self-loop only; package->child is not one.
        inventory[component] = frozenset(
            (source, target, imported)
            for (source, target), imported_names in names.items()
            if source in component and target in component
            for imported in imported_names
        )
    return inventory


def _assert_cycle_inventory(
    modules: dict[str, ast.Module],
    expected: dict[frozenset[str], frozenset[tuple[str, str, str]]],
) -> None:
    actual = _cycle_inventory(modules)
    if actual == expected:
        return
    added = sorted(set(actual) - set(expected), key=repr)
    stale = sorted(set(expected) - set(actual), key=repr)
    changed = sorted(
        (
            group
            for group in set(actual) & set(expected)
            if actual[group] != expected[group]
        ),
        key=repr,
    )
    new_edges = {e for edges in actual.values() for e in edges} - {
        e for edges in expected.values() for e in edges
    }
    locations = []
    for name in sorted({edge[0] for edge in new_edges}):
        package = name if _is_package_module(modules, name) else name.rpartition(".")[0]
        for node in _runtime_import_nodes(modules[name]):
            for target, imported in _resolve_import(
                node, package, modules, source=name
            ):
                if (name, target, imported) in new_edges:
                    locations.append(f"{name}:{node.lineno} -> {target} ({imported})")
    raise AssertionError(
        f"runtime import cycle inventory changed: new groups={added} "
        f"stale groups={stale} changed groups={changed} new imports={locations}"
    )


_REQUIRED_MODULES = {
    "hashmarks",
    "hashmarks.store",
    "hashmarks.store._map_store",
    "hashmarks.store._artifacts",
    "hashmarks.store._queries",
    "hashmarks.store._decode_reuse",
    "hashmarks.records",
    "hashmarks.codemap",
    "hashmarks.codemap.git_observation",
    "hashmarks.codemap.cache_locations",
    "hashmarks.test_shards",
    "hashmarks._development.test_shards",
}


def _real_package_modules() -> dict[str, ast.Module]:
    modules: dict[str, ast.Module] = {}

    def unreadable(error: OSError) -> None:
        raise _IncompleteGraphError(f"unreadable package directory: {error}") from error

    for directory, _, filenames in os.walk(ROOT / "hashmarks", onerror=unreadable):
        for filename in sorted(filenames):
            if not filename.endswith(".py"):
                continue
            path = Path(directory) / filename
            name = _package_module_name(path)
            if name in modules:
                raise _IncompleteGraphError(f"duplicate package module: {name}")
            try:
                modules[name] = read_python_ast(path).tree
            except (OSError, SyntaxError, UnicodeError) as exc:
                raise _IncompleteGraphError(
                    f"unparsed package module {name}: {exc}"
                ) from exc
    if missing := _REQUIRED_MODULES.difference(modules):
        raise _IncompleteGraphError(f"missing package modules: {sorted(missing)}")
    return modules


def _modules_from_sources(sources: dict[str, str]) -> dict[str, ast.Module]:
    modules: dict[str, ast.Module] = {}
    for name, source in sources.items():
        try:
            modules[name] = parse_python_ast(source, filename=name)
        except SyntaxError as exc:
            raise _IncompleteGraphError(f"unparsed module {name}: {exc}") from exc
    return modules


def test_runtime_import_cycle_inventory_is_pinned() -> None:
    _assert_cycle_inventory(_real_package_modules(), KNOWN_CYCLE_INVENTORY)


def test_relative_and_function_local_imports_form_a_cycle() -> None:
    modules = _modules_from_sources(
        {
            "pkg.a": "from .b import B\n",
            "pkg.b": "def load():\n    from .a import A\n",
        }
    )
    assert _cycle_inventory(modules) == {
        frozenset({"pkg.a", "pkg.b"}): frozenset(
            {("pkg.a", "pkg.b", "B"), ("pkg.b", "pkg.a", "A")}
        )
    }


def test_type_only_imports_do_not_form_a_cycle() -> None:
    modules = _modules_from_sources(
        {
            "pkg.a": "from .b import B\n",
            "pkg.b": "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from .a import A\n",
        }
    )
    assert _cycle_inventory(modules) == {}


def test_type_guard_runtime_else_import_is_retained() -> None:
    modules = _modules_from_sources(
        {
            "pkg.a": "from .b import B\n",
            "pkg.b": (
                "from typing import TYPE_CHECKING\n"
                "if TYPE_CHECKING:\n    from .a import A\n"
                "else:\n    from .a import runtime_fn\n"
            ),
        }
    )
    assert _cycle_inventory(modules) == {
        frozenset({"pkg.a", "pkg.b"}): frozenset(
            {("pkg.a", "pkg.b", "B"), ("pkg.b", "pkg.a", "runtime_fn")}
        )
    }


def test_acyclic_chain_and_package_child_import_have_no_cycle() -> None:
    modules = _modules_from_sources(
        {
            "pkg": "from .child import VALUE\n",
            "pkg.child": "from .leaf import LEAF\n",
            "pkg.leaf": "LEAF = 1\n",
        }
    )
    assert _cycle_inventory(modules) == {}


def test_new_internal_back_edge_and_self_loop_are_rejected() -> None:
    pinned = {
        frozenset({"pkg.a", "pkg.b"}): frozenset(
            {("pkg.a", "pkg.b", "B"), ("pkg.b", "pkg.a", "A")}
        )
    }
    widened = _modules_from_sources(
        {
            "pkg.a": "from .b import B, EXTRA\n",
            "pkg.b": "from .a import A\n",
        }
    )
    with pytest.raises(AssertionError, match="cycle inventory changed"):
        _assert_cycle_inventory(widened, pinned)
    self_loop = _modules_from_sources({"pkg.a": "import pkg.a\n"})
    with pytest.raises(AssertionError, match="cycle inventory changed"):
        _assert_cycle_inventory(self_loop, {})


def test_broken_parse_is_incomplete_not_an_empty_graph() -> None:
    with pytest.raises(_IncompleteGraphError, match="unparsed module"):
        _modules_from_sources({"pkg.a": "def broken(:\n"})


# --- Storage / records import boundary (test-only) -------------------------
#
# Outside production callers use the hashmarks.store facade only; storage
# never imports CodeMap, Git observation or subprocess; records never imports
# storage or CodeMap. Typing-only imports count: the boundary is about module
# ownership, not runtime evaluation order.


def _all_import_targets(tree: ast.Module, package: str) -> list[tuple[str, str, str]]:
    """(kind, target, imported name) for every import, including TYPE_CHECKING."""
    targets: list[tuple[str, str, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            targets.extend(("import", alias.name, alias.name) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = (
                importlib.util.resolve_name(
                    "." * node.level + (node.module or ""), package
                )
                if node.level
                else node.module or ""
            )
            for alias in node.names:
                targets.append(("from-base", base, alias.name))
                targets.append(
                    (
                        "from-submodule",
                        f"{base}.{alias.name}" if base else alias.name,
                        alias.name,
                    )
                )
    return targets


def _import_violations(modules: dict[str, ast.Module]) -> list[str]:
    violations: list[str] = []
    for name, tree in modules.items():
        package = name if _is_package_module(modules, name) else name.rpartition(".")[0]
        inside_store = name == "hashmarks.store" or name.startswith("hashmarks.store.")
        for kind, target, imported in _all_import_targets(tree, package):
            if (
                not inside_store
                and kind in {"import", "from-base"}
                and (
                    target.startswith("hashmarks.store.")
                    or (target == "hashmarks.store" and imported.startswith("_"))
                )
            ):
                violations.append(f"{name}: private store import {target}:{imported}")
            if inside_store and (
                (
                    target == "hashmarks.codemap"
                    or target.startswith("hashmarks.codemap.")
                )
                or target == "subprocess"
            ):
                violations.append(f"{name}: storage imports {target}")
            if name == "hashmarks.records" and (
                (target == "hashmarks.store" or target.startswith("hashmarks.store."))
                or (
                    target == "hashmarks.codemap"
                    or target.startswith("hashmarks.codemap.")
                )
            ):
                violations.append(f"hashmarks.records: imports {target}")
    return sorted(violations)


def test_storage_import_boundary_holds_for_the_real_package() -> None:
    assert _import_violations(_real_package_modules()) == []


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (
            "def local():\n    from ..store import _queries as queries",
            "private store import hashmarks.store:_queries",
        ),
        (
            "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    import hashmarks.store._artifacts as artifacts",
            "private store import hashmarks.store._artifacts",
        ),
        (
            "from hashmarks.store import _queries",
            "private store import hashmarks.store:_queries",
        ),
        (
            "from hashmarks.store._queries import WorkspaceMapQueryMixin",
            "private store import hashmarks.store._queries",
        ),
        (
            "import hashmarks.store._map_store",
            "private store import hashmarks.store._map_store",
        ),
    ],
)
def test_outside_private_store_access_is_rejected(source: str, expected: str) -> None:
    violations = _import_violations(
        _modules_from_sources({"hashmarks.codemap.engine": source + "\n"})
    )
    assert any(expected in violation for violation in violations)


@pytest.mark.parametrize(
    "source",
    [
        "from hashmarks.codemap import CodeMap",
        "from hashmarks.codemap.git_observation import git_base_identity",
        "import subprocess",
        "def local():\n    from .. import codemap as cm",
        "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from subprocess import run as invoke",
    ],
)
def test_storage_cannot_import_codemap_git_or_subprocess(source: str) -> None:
    violations = _import_violations(
        _modules_from_sources({"hashmarks.store._map_store": source + "\n"})
    )
    assert violations


def test_records_cannot_import_storage_or_codemap_even_for_typing() -> None:
    modules = _modules_from_sources(
        {
            "hashmarks.records": (
                "from typing import TYPE_CHECKING\n"
                "if TYPE_CHECKING:\n    from hashmarks.codemap.model import SearchHit\n"
            )
        }
    )
    assert _import_violations(modules)
    modules = _modules_from_sources(
        {"hashmarks.records": "from hashmarks.store import WorkspaceMapStore\n"}
    )
    assert _import_violations(modules)


def test_facade_and_internal_relative_imports_are_legal_controls() -> None:
    modules = _modules_from_sources(
        {
            "hashmarks.codemap.engine": "from hashmarks.store import WorkspaceMapStore\n",
            "hashmarks.store._map_store": "from ._queries import WorkspaceMapQueryMixin\n",
            "hashmarks.records": "from dataclasses import dataclass\n",
        }
    )
    assert _import_violations(modules) == []


def test_package_relative_child_is_not_a_self_loop() -> None:
    modules = _modules_from_sources({"pkg": "from . import child", "pkg.child": ""})
    assert _cycle_inventory(modules) == {}
    assert _runtime_graph(modules)[0]["pkg"] == {"pkg.child"}


@pytest.mark.parametrize(
    "guard", ["from typing import TYPE_CHECKING as T", "import typing as t"]
)
def test_nested_type_only_else_does_not_restore_runtime_edges(guard: str) -> None:
    name = "T" if guard.startswith("from") else "t.TYPE_CHECKING"
    modules = _modules_from_sources(
        {"pkg.a": f"{guard}\nif {name}:\n    if {name}: pass\n    else: import pkg.a\n"}
    )
    assert _cycle_inventory(modules) == {}


def test_shadowed_guard_and_stale_exception_are_rejected() -> None:
    modules = _modules_from_sources(
        {
            "pkg.a": "from typing import TYPE_CHECKING\nTYPE_CHECKING = True\nif TYPE_CHECKING: import pkg.a",
        }
    )
    with pytest.raises(AssertionError, match=r"pkg\.a:3 -> pkg\.a"):
        _assert_cycle_inventory(modules, {})
    with pytest.raises(AssertionError, match="stale groups"):
        _assert_cycle_inventory(
            _modules_from_sources({"pkg.a": ""}), _cycle_inventory(modules)
        )


def test_store_prefix_does_not_grant_private_access() -> None:
    modules = _modules_from_sources(
        {"hashmarks.storefront": "from .store import _queries"}
    )
    assert _import_violations(modules)


def test_missing_package_members_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(globals(), "ROOT", tmp_path)
    (tmp_path / "hashmarks").mkdir()
    with pytest.raises(_IncompleteGraphError, match="missing package modules"):
        _real_package_modules()
