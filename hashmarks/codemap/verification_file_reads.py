"""Bounded structural observations of test inputs from repository-owned files.

Literal text only locates candidate sources. A qualified AST must prove an
unshadowed pathlib read or default shutil directory copy rooted at that source
file's repository location. This observes an input relationship, never test
sufficiency or execution.
"""

from __future__ import annotations

import ast
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, cast

from hashmarks.paths import normalize_relative_path
from hashmarks.python_ast_cache import read_python_ast
from hashmarks.records import EvidenceVisibility

from .python_binding_scope import (
    PythonScopes,
    annotated_assignment_expressions,
    annotations_are_deferred,
    unfiltered_literal_comprehension,
    visit_discarded_value,
)
from .python_bindings import _CONTAINER_WRITERS, _WRITER_NAMES, PythonBindings
from .source_binding_contract import BindingObservationBound
from .verification_defaults import VERIFICATION_RELEVANCE_DEFAULTS
from .verification_reference_syntax import (
    assertion_message_unreachable,
    empty_literal_loop,
    literal_truth,
    possible_boolean_operands,
    possible_comprehension_inputs,
    python_test_declarations,
    statement_exits_suite,
    visit_suite_fields,
)

if TYPE_CHECKING:
    from .evidence_verification import RepositoryVerification
    from .verification_relevance_model import _VerificationRelevanceState


def _binding_name(node: ast.AST) -> str | None:
    if isinstance(node, getattr(ast, "type_param", ())):
        name = getattr(node, "name", None)
        return name if isinstance(name, str) else None
    match node:
        case (
            ast.Name(id=name, ctx=ast.Store() | ast.Del())
            | ast.arg(arg=name)
            | ast.FunctionDef(name=name)
            | ast.AsyncFunctionDef(name=name)
            | ast.ClassDef(name=name)
            | ast.ExceptHandler(name=name)
            | ast.MatchAs(name=name)
            | ast.MatchStar(name=name)
            | ast.MatchMapping(rest=name)
        ):
            return name
        case (
            ast.Attribute(value=value, ctx=ast.Store() | ast.Del())
            | ast.Subscript(value=value, ctx=ast.Store() | ast.Del())
        ):
            while isinstance(value, (ast.Attribute, ast.Subscript)):
                value = value.value
            return value.id if isinstance(value, ast.Name) else None
    return None


def _name_uses(
    tree: ast.Module,
) -> tuple[Counter[str], Counter[str], Counter[str]]:
    counts: Counter[str] = Counter()
    loads: Counter[str] = Counter()
    iterations: Counter[str] = Counter()
    annotation_only: set[ast.AST] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.AnnAssign) and node.value is None:
            # A bare name can still shadow a local. An attribute annotation
            # evaluates its receiver without writing the property.
            if isinstance(node.target, (ast.Attribute, ast.Subscript)):
                annotation_only.add(node.target)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            counts.update(
                alias.asname or alias.name.split(".", 1)[0] for alias in node.names
            )
        elif node not in annotation_only and (name := _binding_name(node)) is not None:
            counts[name] += 1
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            loads[node.id] += 1
        elif isinstance(node, ast.For) and isinstance(node.iter, ast.Name):
            iterations[node.iter.id] += 1
    return counts, loads, iterations


def _path_imports(statement: ast.stmt, counts: Counter[str]) -> Iterator[str]:
    if isinstance(statement, ast.Import):
        for alias in statement.names:
            name = alias.asname or alias.name
            if alias.name == "pathlib" and counts[name] == 1:
                yield f"{name}.Path"
    elif (
        isinstance(statement, ast.ImportFrom)
        and statement.module == "pathlib"
        and not statement.level
    ):
        for alias in statement.names:
            name = alias.asname or alias.name
            if alias.name == "Path" and counts[name] == 1:
                yield name


def _requires_writer_qualification(
    node: ast.Call | ast.Attribute | ast.Subscript,
) -> bool:
    """With a bare AST, withhold possible writes that require source binding."""
    if not isinstance(node, ast.Call):
        return isinstance(node, ast.Subscript) or node.attr == "Path"
    if isinstance(node.func, ast.Attribute):
        return (
            node.func.attr in _CONTAINER_WRITERS
            or node.func.attr in _WRITER_NAMES
            or node.func.attr == "exec"
        )
    # A renamed setter or deleter needs at least the receiver and key.
    return len(node.args) >= 2 or (
        isinstance(node.func, ast.Name) and node.func.id == "exec"
    )


def _path_imports_qualified(tree: ast.Module, raw: bytes | None) -> bool:
    """Check all spellings of pathlib.Path in the same admitted member."""
    try:
        if raw is None:
            return not any(
                _requires_writer_qualification(node)
                for node in PythonScopes(tree).mutation_candidates
            )
        bindings = PythonBindings(tree, raw)
    except BindingObservationBound:
        return False
    return (
        not bindings.syntax.root.dynamic_namespace
        and bindings.import_member_write("pathlib", ("Path",)) is None
        and bindings.uncertain_member_writes.isdisjoint(("Path", None))
    )


def _copy_imports(
    tree: ast.Module, counts: Counter[str]
) -> tuple[frozenset[str], frozenset[str]]:
    modules: set[str] = set()
    functions: set[str] = set()
    for statement in tree.body:
        if isinstance(statement, ast.Import):
            modules.update(
                alias.asname or alias.name
                for alias in statement.names
                if alias.name == "shutil" and counts[alias.asname or alias.name] == 1
            )
        elif (
            isinstance(statement, ast.ImportFrom)
            and statement.module == "shutil"
            and not statement.level
        ):
            functions.update(
                alias.asname or alias.name
                for alias in statement.names
                if alias.name == "copytree" and counts[alias.asname or alias.name] == 1
            )
    return frozenset(modules), frozenset(functions)


def _is_call(node: ast.expr, names: set[str]) -> bool:
    if not isinstance(node, ast.Call) or len(node.args) != 1 or node.keywords:
        return False
    match node.func:
        case ast.Name(id=name):
            return name in names
        case ast.Attribute(value=ast.Name(id=module), attr="Path"):
            return f"{module}.Path" in names
    return False


def _module_file(node: ast.expr, names: set[str]) -> bool:
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        if node.func.attr == "resolve" and not node.args and not node.keywords:
            node = node.func.value
    return (
        _is_call(node, names)
        and isinstance(node, ast.Call)
        and isinstance(node.args[0], ast.Name)
        and node.args[0].id == "__file__"
    )


def _repository_ancestor(node: ast.expr, names: set[str], depth: int) -> bool:
    return (
        isinstance(node, ast.Subscript)
        and isinstance(node.slice, ast.Constant)
        and type(node.slice.value) is int
        and node.slice.value == depth
        and isinstance(node.value, ast.Attribute)
        and node.value.attr == "parents"
        and isinstance(node.value.value, ast.Call)
        and isinstance(node.value.value.func, ast.Attribute)
        and node.value.value.func.attr == "resolve"
        and _module_file(node.value.value, names)
    )


def _literal_parts(value: ast.expr) -> tuple[str, ...] | None:
    if not isinstance(value, ast.Constant) or not isinstance(value.value, str):
        return None
    if "\\" in value.value:
        return None
    try:
        normalized = normalize_relative_path(value.value, allow_root=False)
    except ValueError:
        return None
    return PurePosixPath(normalized).parts


def _module_relative_path(
    node: ast.expr, names: set[str], member: tuple[str, ...]
) -> tuple[str, ...] | None:
    match node:
        case ast.Call(
            func=ast.Attribute(value=receiver, attr="with_name"),
            args=[ast.Constant(value=str() as filename) as name],
            keywords=[],
        ):
            if _module_file(receiver, names) and _literal_parts(name) == (filename,):
                return (*member[:-1], filename)
            return None
    depth = 0
    while isinstance(node, ast.Attribute) and node.attr == "parent":
        depth += 1
        node = node.value
    if 0 < depth <= len(member) and _module_file(node, names):
        return member[:-depth]
    return None


def _literal_path(
    node: ast.expr,
    bindings: dict[str, tuple[str, ...]],
    names: set[str],
    member: tuple[str, ...] | None = None,
) -> tuple[str, ...] | None:
    if isinstance(node, ast.Name):
        return bindings.get(node.id)
    if _is_call(node, names) and isinstance(node, ast.Call):
        return _literal_path(node.args[0], bindings, names, member)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        parent = _literal_path(node.left, bindings, names, member)
        parts = _literal_parts(node.right)
        return (*parent, *parts) if parent is not None and parts is not None else None
    return _module_relative_path(node, names, member) if member is not None else None


def _unique_name_assignment(
    statement: ast.stmt, counts: Counter[str]
) -> tuple[str, ast.expr] | None:
    match statement:
        case (
            ast.Assign(targets=[ast.Name(id=name)], value=value)
            | ast.AnnAssign(target=ast.Name(id=name), value=ast.expr() as value)
        ) if counts[name] == 1:
            return name, value
    return None


def _has_loop_exit(node: ast.AST, *, nested_loop: bool = False) -> bool:
    if isinstance(
        node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)
    ):
        return False
    if isinstance(node, (ast.Return, ast.Raise)):
        return True
    if isinstance(node, (ast.Break, ast.Continue)):
        return not nested_loop
    if isinstance(node, ast.Assert):
        return statement_exits_suite(node)
    if isinstance(node, (ast.For, ast.AsyncFor, ast.While)):
        return any(
            _has_loop_exit(child, nested_loop=True) for child in node.body
        ) or any(
            _has_loop_exit(child, nested_loop=nested_loop) for child in node.orelse
        )
    return any(
        _has_loop_exit(child, nested_loop=nested_loop)
        for child in ast.iter_child_nodes(node)
    )


@dataclass(frozen=True)
class _ReadSyntaxScope:
    tests_only: bool
    test_functions: frozenset[ast.FunctionDef | ast.AsyncFunctionDef]
    copy_imports: tuple[frozenset[str], frozenset[str]]
    copy_inputs_only: bool


class _LiteralReadVisitor(ast.NodeVisitor):
    def __init__(
        self,
        reader_path: str,
        target: str,
        *,
        counts: Counter[str],
        iteration_only_names: frozenset[str],
        scope: _ReadSyntaxScope,
    ) -> None:
        self.member = PurePosixPath(reader_path).parts
        self.names: set[str] = set()
        self.paths: dict[str, tuple[str, ...]] = {}
        self.copy_roots: dict[str, tuple[str, ...]] = {}
        self.deferred_roots: dict[str, tuple[str, ...]] = {}
        self.deferred_names: set[str] = set()
        self.target = target
        self.counts = counts
        self.iteration_only_names = iteration_only_names
        self.collections: dict[str, tuple[tuple[str, ...], ...]] = {}
        self.iterated_targets: set[str] = set()
        self.tests_only = scope.tests_only
        self.test_functions = scope.test_functions
        self.copy_modules, self.copy_functions = scope.copy_imports
        self.copy_inputs_only = scope.copy_inputs_only
        self.declared_paths: list[dict[str, object]] | None = None
        self.copy_scope = True
        self.test: str | None = None
        self.in_function = False
        self.reads: list[dict[str, object]] = []

    def observe(self, tree: ast.Module, raw: bytes | None) -> bool:
        # Only candidate paths and reads warrant the full binding pass.
        self.visit(tree)
        return bool(self.reads or self.declared_paths) and _path_imports_qualified(
            tree, raw
        )

    def visit_Module(self, node: ast.Module) -> None:
        self.module = node
        self.deferred_annotations = annotations_are_deferred(node)
        # Function bodies can use repository roots established by module initialization.
        # All other path expressions retain the bindings visible at their source position.
        for statement in node.body:
            self.deferred_names.update(_path_imports(statement, self.counts))
            binding = _unique_name_assignment(statement, self.counts)
            if binding and _repository_ancestor(
                binding[1], self.deferred_names, len(self.member) - 1
            ):
                self.deferred_roots[binding[0]] = ()
            if statement_exits_suite(statement):
                break
        for statement in node.body:
            self.names.update(_path_imports(statement, self.counts))
            self.visit(statement)
            if binding := _unique_name_assignment(statement, self.counts):
                self._bind_path(*binding)
            if statement_exits_suite(statement):
                break

    def _bind_path(self, name: str, value: ast.expr) -> None:
        if name in self.deferred_roots:
            self.paths[name] = ()
            self.copy_roots[name] = ()
        elif (
            parts := _literal_path(value, self.paths, self.names, self.member)
        ) is not None:
            self.paths[name] = parts

    def _read_path(self, node: ast.expr) -> tuple[str, ...] | None:
        parts = _literal_path(node, self.paths, self.names, self.member)
        if parts is None and self.in_function and self.deferred_roots:
            return _literal_path(node, self.deferred_roots, self.deferred_names)
        return parts

    def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        if self.in_function:
            return
        self.in_function = True
        self.test = (
            node.name if not self.tests_only or node in self.test_functions else None
        )
        outer_collections = self.collections.copy()
        outer_targets = self.iterated_targets
        self.iterated_targets = set()
        self._visit_suite(node.body)
        self.test = None
        self.in_function = False
        self.collections = outer_collections
        self.iterated_targets = outer_targets

    def _observe_path_value(self, value: ast.expr | None) -> None:
        # Abstract path values are separate from proven read sites. A caller
        # can receive a repository-relative path without opening that member.
        if self.declared_paths is None or value is None:
            return
        if (
            len(self.declared_paths)
            > VERIFICATION_RELEVANCE_DEFAULTS.literal_file_read_sites
        ):
            return
        parts = self._read_path(value)
        if parts is not None and PurePosixPath(*parts).as_posix() == self.target:
            self.declared_paths.append(
                {
                    "source_path": self.target,
                    "line": value.lineno,
                    "end_line": value.end_lineno or value.lineno,
                    "start_byte_column": value.col_offset,
                    "end_byte_column": value.end_col_offset,
                }
            )

    def _observe_assigned_paths(self, value: ast.expr | None) -> None:
        if isinstance(value, (ast.List, ast.Tuple)):
            if (
                self.declared_paths is not None
                and len(value.elts)
                <= VERIFICATION_RELEVANCE_DEFAULTS.literal_file_read_sites
            ):
                for element in value.elts:
                    self._observe_path_value(element)
        else:
            self._observe_path_value(value)

    def visit_AugAssign(self, node: ast.AugAssign) -> None:
        if isinstance(node.op, ast.Add) and isinstance(
            node.value, (ast.Tuple, ast.List)
        ):
            self._observe_assigned_paths(node.value)
        self.generic_visit(node)

    def _visit_assignment(self, node: ast.Assign | ast.AnnAssign) -> None:
        self._observe_assigned_paths(node.value)
        if binding := _unique_name_assignment(node, self.counts):
            name, value = binding
            if name in self.iteration_only_names and (
                paths := self._finite_paths(value)
            ):
                self.collections[name] = paths
        if isinstance(node, ast.AnnAssign):
            for expression in annotated_assignment_expressions(
                node,
                None if self.in_function else self.module,
                deferred=self.deferred_annotations,
            ):
                self.visit(expression)
        else:
            self.generic_visit(node)

    visit_Assign = _visit_assignment
    visit_AnnAssign = _visit_assignment

    def _finite_paths(self, node: ast.expr) -> tuple[tuple[str, ...], ...] | None:
        if isinstance(node, ast.Name):
            return self.collections.get(node.id)
        if not isinstance(node, (ast.Tuple, ast.List)) or not (
            0
            < len(node.elts)
            <= VERIFICATION_RELEVANCE_DEFAULTS.literal_file_read_sites
        ):
            return None
        paths = tuple(self._read_path(item) for item in node.elts)
        return (
            tuple(path for path in paths if path is not None)
            if all(path is not None for path in paths)
            else None
        )

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        # Class-based/custom collection is outside this explicit syntax scope.
        return

    def visit_Lambda(self, node: ast.Lambda) -> None:
        return

    def _visit_comprehension(
        self, node: ast.ListComp | ast.SetComp | ast.DictComp
    ) -> None:
        outer_targets = self.iterated_targets
        self.iterated_targets = set()
        guard = (
            nullcontext()
            if unfiltered_literal_comprehension(node)
            else self._copy_guard()
        )
        with guard:
            for expression in possible_comprehension_inputs(node):
                self.visit(expression)
        self.iterated_targets = outer_targets

    visit_ListComp = _visit_comprehension
    visit_SetComp = _visit_comprehension
    visit_DictComp = _visit_comprehension

    def visit_GeneratorExp(self, node: ast.GeneratorExp) -> None:
        # Python eagerly evaluates only the outermost iterator expression.
        # Merely constructing a generator does not read its deferred body.
        self.visit(node.generators[0].iter)

    @contextmanager
    def _copy_guard(self) -> Iterator[None]:
        previous = self.copy_scope
        self.copy_scope = False
        try:
            yield
        finally:
            self.copy_scope = previous

    def _visit_copy_guarded(self, node: ast.AST) -> None:
        with self._copy_guard():
            self.generic_visit(node)

    def visit_BoolOp(self, node: ast.BoolOp) -> None:
        operands = possible_boolean_operands(node)
        self.visit(next(operands))
        with self._copy_guard():
            for operand in operands:
                self.visit(operand)

    def visit_IfExp(self, node: ast.IfExp) -> None:
        self.visit(node.test)
        truth = literal_truth(node.test)
        if truth is not None:
            self.visit(node.body if truth else node.orelse)
        else:
            with self._copy_guard():
                self.visit(node.body)
                self.visit(node.orelse)

    visit_Try = _visit_copy_guarded
    visit_TryStar = _visit_copy_guarded
    visit_Match = _visit_copy_guarded

    def generic_visit(self, node: ast.AST) -> None:
        visit_suite_fields(node, self.visit, self._visit_suite)

    def _visit_suite(self, statements: list[ast.stmt]) -> None:
        # Visit eager inputs before testing for fallthrough. A handler or
        # finally suite remains observable after a sibling exits.
        for child in statements:
            self.visit(child)
            if statement_exits_suite(child):
                break

    def visit_If(self, node: ast.If) -> None:
        # Dynamic guards, including typing-only aliases, remain unqualified.
        truth = literal_truth(node.test)
        if truth is None:
            return
        self._visit_suite(node.body if truth else node.orelse)

    def visit_Return(self, node: ast.Return) -> None:
        self._observe_path_value(node.value)
        self.generic_visit(node)

    def visit_Assert(self, node: ast.Assert) -> None:
        visit_discarded_value(node.test, self.visit)
        if node.msg is not None and not assertion_message_unreachable(node.test):
            # Unknown guards admit possible reads, but cannot prove an eager copy.
            with nullcontext() if statement_exits_suite(node) else self._copy_guard():
                visit_discarded_value(node.msg, self.visit)

    def visit_While(self, node: ast.While) -> None:
        if empty_literal_loop(node):
            self._visit_suite(node.orelse)

    def visit_For(self, node: ast.For) -> None:
        if empty_literal_loop(node):
            self._visit_suite(node.orelse)
            return
        paths = self._finite_paths(node.iter)
        if (
            paths is None
            or not isinstance(node.target, ast.Name)
            or self.counts[node.target.id] != 1
            or any(_has_loop_exit(child) for child in node.body)
        ):
            return
        outer_targets = self.iterated_targets.copy()
        if any(PurePosixPath(*parts).as_posix() == self.target for parts in paths):
            self.iterated_targets.add(node.target.id)
        self._visit_suite(node.body)
        self.iterated_targets = outer_targets

    def visit_AsyncFor(self, node: ast.AsyncFor) -> None:
        return

    def visit_Call(self, node: ast.Call) -> None:
        names = self.deferred_names if self.in_function else self.names
        if self.declared_paths is not None and not _is_call(node, names):
            for arg in node.args:
                self._observe_path_value(arg)
            for keyword in node.keywords:
                self._observe_path_value(keyword.value)
        reader_scope = (
            self.test is not None or not self.tests_only and not self.in_function
        )
        directory = self._copied_directory(node)
        observed_input = directory is not None or (
            not self.copy_inputs_only and self._reads_target(node)
        )
        if (
            reader_scope
            and len(self.reads)
            < VERIFICATION_RELEVANCE_DEFAULTS.literal_file_read_sites
            + int(self.declared_paths is not None)
            and observed_input
        ):
            self.reads.append(
                {
                    "source_path": self.target,
                    "test_symbol" if self.tests_only else "reader_symbol": self.test,
                    "line": node.lineno,
                    "end_line": node.end_lineno or node.lineno,
                    "basis": "unshadowed-shutil-copytree-input"
                    if directory is not None
                    else "unshadowed-pathlib-literal-read",
                    **(
                        {"source_directory": directory} if directory is not None else {}
                    ),
                    **(
                        {
                            "line": node.func.value.lineno,
                            "end_line": node.func.value.end_lineno,
                            "start_byte_column": node.func.value.col_offset,
                            "end_byte_column": node.func.value.end_col_offset,
                        }
                        if not self.tests_only and isinstance(node.func, ast.Attribute)
                        else {}
                    ),
                }
            )
        self.generic_visit(node)

    def _copied_directory(self, node: ast.Call) -> str | None:
        # Only the default copy operation establishes this positive input
        # relationship. Filters, custom copy functions and computed sources
        # remain outside the observed syntax; runtime success is not inferred.
        function = node.func
        qualified = (
            isinstance(function, ast.Name)
            and function.id in self.copy_functions
            or isinstance(function, ast.Attribute)
            and function.attr == "copytree"
            and isinstance(function.value, ast.Name)
            and function.value.id in self.copy_modules
        )
        if not self.copy_scope or not qualified or len(node.args) != 2 or node.keywords:
            return None
        roots = self.deferred_roots if self.in_function else self.copy_roots
        names = self.deferred_names if self.in_function else self.names
        parts = _literal_path(node.args[0], roots, names)
        if not parts:
            return None
        source = PurePosixPath(*parts)
        target = PurePosixPath(self.target)
        return source.as_posix() if source in target.parents else None

    def _reads_target(self, node: ast.Call) -> bool:
        if not isinstance(node.func, ast.Attribute) or node.func.attr not in {
            "read_text",
            "read_bytes",
        }:
            return False
        parts = self._read_path(node.func.value)
        if parts is not None:
            return PurePosixPath(*parts).as_posix() == self.target
        receiver = node.func.value
        names = self.deferred_names if self.in_function else self.names
        while _is_call(receiver, names) and isinstance(receiver, ast.Call):
            receiver = receiver.args[0]
        return isinstance(receiver, ast.Name) and receiver.id in self.iterated_targets


def _literal_reference_visitor(
    tree: ast.Module,
    reader_path: str,
    target: str,
    *,
    tests_only: bool = True,
    raw: bytes | None = None,
    include_directory_copies: bool = False,
) -> _LiteralReadVisitor | None:
    counts, collection_uses, iteration_uses = _name_uses(tree)
    if (
        counts["__file__"]
        or counts["*"]
        or not any(
            name for statement in tree.body for name in _path_imports(statement, counts)
        )
    ):
        return None
    try:
        test_functions = (
            frozenset(python_test_declarations(tree, raw, include_methods=False))
            if tests_only
            else frozenset()
        )
    except BindingObservationBound:
        return None
    return _LiteralReadVisitor(
        reader_path,
        target,
        counts=counts,
        iteration_only_names=frozenset(
            name
            for name, uses in collection_uses.items()
            if uses == iteration_uses[name]
        ),
        scope=_ReadSyntaxScope(
            tests_only=tests_only,
            test_functions=test_functions,
            copy_imports=_copy_imports(tree, counts)
            if include_directory_copies
            else (frozenset(), frozenset()),
            copy_inputs_only=tests_only
            and PurePosixPath(target).suffix in {".py", ".pyi"},
        ),
    )


def literal_repository_file_reads(
    tree: ast.Module,
    reader_path: str,
    target: str,
    *,
    tests_only: bool = True,
    raw: bytes | None = None,
    include_directory_copies: bool = False,
) -> list[dict[str, object]]:
    visitor = _literal_reference_visitor(
        tree,
        reader_path,
        target,
        tests_only=tests_only,
        raw=raw,
        include_directory_copies=include_directory_copies,
    )
    if visitor is None or not visitor.observe(tree, raw):
        return []
    return visitor.reads


def literal_asset_file_references(
    tree: ast.Module, reader_path: str, target: str, *, source: str | None = None
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """Observe confirmed file reads and authored path values in the same source visit."""
    raw = source.encode("utf-8") if source is not None else None
    visitor = _literal_reference_visitor(
        tree, reader_path, target, tests_only=False, raw=raw
    )
    if visitor is None:
        return [], []
    visitor.declared_paths = []
    if not visitor.observe(tree, raw):
        return [], []
    return visitor.reads, visitor.declared_paths


class VerificationFileReadsMixin:
    def _verification_file_read_evidence(
        self,
        path: str,
        target: str,
        target_revision: object,
        *,
        observe_fixture_inputs: bool,
    ) -> list[dict[str, object]]:
        if TYPE_CHECKING:
            self = cast("RepositoryVerification", self)
        self.source.ensure_current(path)
        imported, ambiguous = self.imports._resolve_import_owner_evidence(
            path, "pathlib.Path"
        )
        if imported or ambiguous:
            return []
        try:
            snapshot = read_python_ast(self.workspace / path)
        except (OSError, SyntaxError, UnicodeError):
            return []
        copy_import_qualified = False
        if observe_fixture_inputs:
            copied, ambiguous_copy = self.imports._resolve_import_owner_evidence(
                path, "shutil.copytree"
            )
            copy_import_qualified = not copied and not ambiguous_copy
        reads = literal_repository_file_reads(
            snapshot.tree,
            path,
            target,
            raw=snapshot.source.encode("utf-8"),
            include_directory_copies=copy_import_qualified,
        )
        self.source.ensure_current(path)
        member = self.reads.file_row(path)
        if member is None:
            return []
        for read in reads:
            read.update(
                reader_path=path,
                reader_revision=member.get("file_digest"),
                source_revision=target_revision,
            )
        return reads

    def _verification_collect_file_reads(
        self, state: _VerificationRelevanceState, *, observe_fixture_inputs: bool
    ) -> None:
        if TYPE_CHECKING:
            self = cast("RepositoryVerification", self)
        # Legacy task relevance observes Python symbol/import correspondence.
        # The changed-set operation separately opts into bounded fixture inputs;
        # their unknown scope must not silently redefine that older domain.
        if not observe_fixture_inputs and PurePosixPath(state.edit_path).suffix in {
            ".py",
            ".pyi",
        }:
            return
        # Bounded lexical discovery and deliberately limited syntax can establish
        # positive relationships, never complete absence of file readers.
        state.search_bound_reasons.add("literal-file-reader-syntax-scope")
        self.source.ensure_current(state.edit_path)
        target, _raw = self.source.member(state.edit_path)
        if target.get("state") != "known-present":
            return
        for row in self._verification_test_lexical_rows(state)[
            : VERIFICATION_RELEVANCE_DEFAULTS.literal_file_reader_paths
        ]:
            path = str(row["path"])
            if not path.endswith(".py") or not self._verification_ref_visible(row):
                continue
            if (
                self.files.decide(path).evidence_visibility
                is not EvidenceVisibility.SOURCE
            ):
                continue
            reads = self._verification_file_read_evidence(
                path,
                state.edit_path,
                target.get("member_revision"),
                observe_fixture_inputs=observe_fixture_inputs,
            )
            if reads:
                state.candidate_paths.add(path)
                state.file_read_references[path] = reads
        self.source.ensure_current(state.edit_path)
