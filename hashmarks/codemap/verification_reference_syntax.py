"""Python verifier references over one caller-qualified AST snapshot."""

from __future__ import annotations

import ast
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from types import MappingProxyType
from typing import TYPE_CHECKING, TypeVar
from weakref import ReferenceType, ref

from hashmarks.python_ast_cache import PythonSourceSnapshot

from .python_ast import _target_name
from .python_binding_scope import (
    PythonBindingSource,
    PythonReferenceVisitor,
    annotated_assignment_expressions,
    annotations_are_deferred,
    definition_time_expressions,
    unfiltered_literal_comprehension,
    visit_discarded_value,
)
from .python_bindings import PythonBindings
from .python_exports import python_reference_line
from .source_binding_contract import MAX_BINDING_EXPRESSION_DEPTH

if TYPE_CHECKING:
    from hashmarks.python_ast_cache import PythonAstSnapshot

    from .verification_reference_cache import ReferenceIndexDiskCache

MAX_KEYWORD_IDENTIFIER_CHARS = 128
_MAX_RETAINED_MEMBER_BYTES = 128 * 1024
_Key = TypeVar("_Key")
_Value = TypeVar("_Value")


def is_pytest_fixture(
    node: ast.FunctionDef | ast.AsyncFunctionDef, bindings: PythonBindings
) -> bool:
    """Recognize a fixture only through its authored import binding at the decorator."""
    return any(
        bindings.references_import_member(
            decorator.func if isinstance(decorator, ast.Call) else decorator,
            "pytest",
            "fixture",
        )
        for decorator in node.decorator_list
    )


def _flagged_declarations(bindings: PythonBindings) -> set[ast.AST]:
    """Keep an individual flag write local to its declaration or bound alias."""
    syntax = bindings.syntax
    targets: set[ast.AST] = set()
    for node in syntax.nodes:
        if (
            isinstance(node, ast.Attribute)
            and node.attr == "__test__"
            and isinstance(node.ctx, (ast.Store, ast.Del))
            and node not in syntax.annotation_only_targets
        ):
            receiver = bindings.resolve(node.value, syntax.owners[node])
            targets.update(receiver.support)
    return targets


def python_flat_tests(bindings: PythonBindings) -> set[str]:
    """Only an unambiguous module declaration can witness a file::function node."""
    syntax = bindings.syntax
    if "__test__" in syntax.root.bindings or "__test__" in syntax.root.external_writes:
        return set()
    flagged = _flagged_declarations(bindings)
    return {
        name
        for name, binding in syntax.root.bindings.items()
        if name.startswith("test")
        and binding.kind == "declaration"
        and isinstance(binding.node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and binding.node not in flagged
        and syntax.lookup(name, syntax.root) is binding
        and not is_pytest_fixture(binding.node, bindings)
    }


def python_test_declarations(
    tree: ast.Module, raw: bytes | None, *, include_methods: bool
) -> Iterator[ast.FunctionDef | ast.AsyncFunctionDef]:
    """Yield source-declared pytest candidates within the requested structural scope."""
    bindings = None
    for statement in tree.body:
        suite = (
            statement.body
            if include_methods
            and isinstance(statement, ast.ClassDef)
            and statement.name.startswith("Test")
            else (statement,)
        )
        for node in suite:
            if not isinstance(
                node, (ast.FunctionDef, ast.AsyncFunctionDef)
            ) or not node.name.startswith("test"):
                continue
            if node.decorator_list:
                if raw is None:
                    continue
                if bindings is None:
                    bindings = PythonBindings(tree, raw)
                if is_pytest_fixture(node, bindings):
                    continue
            yield node


def _unnegated_test(test: ast.expr) -> tuple[ast.expr, bool]:
    negated = False
    while isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
        negated = not negated
        test = test.operand
    return test, negated


def literal_truth(test: ast.expr, *, depth: int = 0) -> bool | None:
    """Identify truth established by scalar literals and a decisive literal prefix."""
    operand, negated = _unnegated_test(test)
    if isinstance(operand, ast.Constant):
        return bool(operand.value) != negated
    if isinstance(operand, ast.BoolOp) and depth < MAX_BINDING_EXPRESSION_DEPTH:
        decisive = isinstance(operand.op, ast.Or)
        for item in operand.values:
            truth = literal_truth(item, depth=depth + 1)
            if truth is None:
                return None
            if truth == decisive:
                return truth != negated
        return decisive == negated
    return None


def assertion_message_unreachable(test: ast.expr) -> bool:
    """Neither ordinary nor optimized execution uses the message of a true assertion."""
    return (
        isinstance(test, (ast.Lambda, ast.GeneratorExp)) or literal_truth(test) is True
    )


def _empty_literal_iterable(node: ast.expr) -> bool:
    match node:
        case ast.List(elts=[]) | ast.Tuple(elts=[]) | ast.Dict(keys=[]):
            return True
        case ast.Constant(value="" | b""):
            return True
    return False


def empty_literal_loop(node: ast.For | ast.While) -> bool:
    """Only literal inputs whose syntax guarantees zero iterations."""
    if isinstance(node, ast.While):
        return literal_truth(node.test) is False
    return _empty_literal_iterable(node.iter)


def possible_comprehension_inputs(
    node: ast.ListComp | ast.SetComp | ast.DictComp | ast.GeneratorExp,
) -> Iterator[ast.expr]:
    """Yield possible source uses in comprehension evaluation order."""
    for clause in node.generators:
        yield clause.iter
        if not clause.is_async and _empty_literal_iterable(clause.iter):
            return
        yield clause.target
        for condition in clause.ifs:
            yield condition
            if literal_truth(condition) is False:
                return
    if isinstance(node, ast.DictComp):
        yield node.key
        yield node.value
    else:
        yield node.elt


def _suite_exits(statements: list[ast.stmt]) -> bool:
    return any(statement_exits_suite(statement) for statement in statements)


def statement_exits_suite(statement: ast.stmt) -> bool:
    """Prove lack of fallthrough only when every possible arm exits this suite."""
    if isinstance(statement, ast.Assert):
        return literal_truth(statement.test) is False
    if isinstance(statement, ast.If):
        truth = literal_truth(statement.test)
        return (truth is False or _suite_exits(statement.body)) and (
            truth is True or _suite_exits(statement.orelse)
        )
    if isinstance(statement, (ast.Try, ast.TryStar)):
        return _suite_exits(statement.finalbody) or (
            (_suite_exits(statement.body) or _suite_exits(statement.orelse))
            and all(_suite_exits(handler.body) for handler in statement.handlers)
        )
    if isinstance(statement, (ast.For, ast.While)):
        return empty_literal_loop(statement) and _suite_exits(statement.orelse)
    return isinstance(statement, (ast.Return, ast.Raise, ast.Break, ast.Continue))


def visit_suite_fields(
    node: ast.AST,
    visit: Callable[[ast.AST], object],
    visit_suite: Callable[[list[ast.stmt]], None],
) -> None:
    """Traverse sibling statement lists independently, including exception and final suites."""
    for field, value in ast.iter_fields(node):
        if isinstance(value, list):
            if (
                field == "orelse"
                and isinstance(node, (ast.Try, ast.TryStar))
                and _suite_exits(node.body)
            ):
                continue
            if field in {"body", "orelse", "finalbody"}:
                visit_suite(value)
            else:
                for child in value:
                    if isinstance(child, ast.AST):
                        visit(child)
        elif isinstance(value, ast.AST):
            visit(value)


def possible_boolean_operands(node: ast.BoolOp) -> Iterator[ast.expr]:
    """Yield possibly evaluated operands up to and including a decisive literal."""
    stop_if_true = isinstance(node.op, ast.Or)
    for operand in node.values:
        yield operand
        if literal_truth(operand) is stop_if_true:
            break


def _freeze_groups(groups: dict[_Key, set[_Value]]) -> Mapping[_Key, frozenset[_Value]]:
    return MappingProxyType({key: frozenset(values) for key, values in groups.items()})


@dataclass(frozen=True, slots=True)
class AttributeUse:
    imported: str
    suffix: str
    test: str | None
    module_scope_receiver: str | None


@dataclass(frozen=True, slots=True)
class VerificationReferenceIndex:
    """Immutable syntax only. Paths and repository qualification stay with the caller."""

    guards: Mapping[str, frozenset[str | None]]
    uncertain_imports: frozenset[str]
    name_uses: Mapping[str, frozenset[str | None]]
    attributes: Mapping[tuple[str, int], frozenset[AttributeUse]]
    bare_calls: Mapping[tuple[str, int], frozenset[str | None]]
    unresolved_attribute_calls: frozenset[tuple[str, int]]
    flat_tests: frozenset[str]
    used_typing_guard: bool
    keyword_arguments: tuple[tuple[str, int, int], ...]

    @staticmethod
    def strength(guards: set[str | None], used: bool) -> dict[str, object]:
        if used:
            strength = "reachable-symbol-use"
        elif None in guards:
            strength = "reachable-import"
        elif "type-checking-only" in guards:
            strength = "type-checking-only"
        elif guards:
            strength = "statically-dead"
        else:
            return {"syntactic_reference": True, "reference_strength": "syntactic"}
        return {
            "syntactic_reference": True,
            "reachable_import": used or None in guards,
            "reachable_symbol_use": used,
            "reference_strength": strength,
        }

    def imported_attribute(self, target: str, line: int) -> AttributeUse | None:
        """Retain the lexical binding at the indexed reference site."""
        uses = self.attributes.get((target, line), ())
        return next(iter(uses)) if len(uses) == 1 else None


class _VerificationReferenceIndexVisitor(PythonReferenceVisitor):
    def __init__(
        self,
        bindings: PythonBindings,
        typing_guards: bool,
        *,
        deferred_annotations: bool,
    ) -> None:
        self.deferred_annotations = deferred_annotations
        self.bindings = bindings
        self.typing_guards = typing_guards
        self.used_typing_guard = False
        self.guard: str | None = None
        self.imports: dict[ast.alias, str] = {}
        self.by_name: dict[str, set[str]] = {}
        self.guards: dict[str, set[str | None]] = {}
        self.uncertain_imports: set[str] = set()
        self.loads: list[ast.Name | ast.Attribute] = []
        self.callees: set[ast.expr] = set()
        self.bare_calls: dict[tuple[str, int], set[str | None]] = {}
        self.unresolved_attribute_calls: set[tuple[str, int]] = set()
        self.keyword_arguments: dict[str, tuple[int, int]] = {}
        self.flat_tests = python_flat_tests(bindings)

        self.eager_test_scopes = {
            scope
            for scope in bindings.syntax.scopes
            if unfiltered_literal_comprehension(scope.node, simple_targets=True)
            or (
                isinstance(scope.node, ast.ClassDef)
                and not scope.node.bases
                and not scope.node.keywords
            )
        }

    def _visit_suite(self, statements: list[ast.stmt]) -> None:
        """Keep direct exits local to this suite, including their evaluated operands."""
        previous = self.guard
        for statement in statements:
            self.visit(statement)
            if statement_exits_suite(statement):
                self.guard = self.guard or "statically-dead"
        self.guard = previous

    def generic_visit(self, node: ast.AST) -> None:
        visit_suite_fields(node, self.visit, self._visit_suite)

    def _operand_guards(
        self, test: ast.expr, *, allow_typing_guard: bool = True
    ) -> tuple[str | None, str | None]:
        truth = literal_truth(test)
        reason = "statically-dead"
        if truth is None:
            operand, negated = _unnegated_test(test)
            if (
                not allow_typing_guard
                or not self.typing_guards
                or not self.bindings.references_import_member(
                    operand, "typing", "TYPE_CHECKING"
                )
            ):
                return None, None
            reason = "type-checking-only"
            truth = negated
        return (None, reason) if truth else (reason, None)

    def _visit_boolean_guard(self, node: ast.BoolOp) -> tuple[str | None, str | None]:
        """Observe a flat guard in order; only a qualified prefix can decide its arms."""
        stop_if_true = isinstance(node.op, ast.Or)
        prefix_reason: str | None = "statically-dead"
        for operand in possible_boolean_operands(node):
            self.visit(operand)
            if prefix_reason is None:
                continue
            body, otherwise = self._operand_guards(operand)
            stop_reason = otherwise if stop_if_true else body
            if stop_reason is not None:
                return body, otherwise
            next_reason = body if stop_if_true else otherwise
            if next_reason is None or next_reason == "type-checking-only":
                prefix_reason = next_reason
        return (prefix_reason, None) if stop_if_true else (None, prefix_reason)

    def _visit_guard(
        self, test: ast.expr, *, allow_typing_guard: bool = True
    ) -> tuple[str | None, str | None]:
        operand, negated = _unnegated_test(test)
        if allow_typing_guard and isinstance(operand, ast.BoolOp):
            body, otherwise = self._visit_boolean_guard(operand)
            if negated:
                body, otherwise = otherwise, body
        else:
            self.visit(test)
            body, otherwise = self._operand_guards(
                test, allow_typing_guard=allow_typing_guard
            )
        if "type-checking-only" in (body, otherwise):
            self.used_typing_guard = True
        return body, otherwise

    def visit_Assert(self, node: ast.Assert) -> None:
        visit_discarded_value(node.test, self.visit)
        if node.msg is not None and not assertion_message_unreachable(node.test):
            visit_discarded_value(node.msg, self.visit)

    def visit_BoolOp(self, node: ast.BoolOp) -> None:
        for operand in possible_boolean_operands(node):
            self.visit(operand)

    def _visit_comprehension(
        self, node: ast.ListComp | ast.SetComp | ast.DictComp | ast.GeneratorExp
    ) -> None:
        for expression in possible_comprehension_inputs(node):
            self.visit(expression)

    visit_ListComp = _visit_comprehension
    visit_SetComp = _visit_comprehension
    visit_DictComp = _visit_comprehension
    visit_GeneratorExp = _visit_comprehension

    def visit_For(self, node: ast.For) -> None:
        self.visit(node.iter)
        previous = self.guard
        if empty_literal_loop(node):
            self.guard = previous or "statically-dead"
        self.visit(node.target)
        self._visit_suite(node.body)
        self.guard = previous
        self._visit_suite(node.orelse)

    def visit_IfExp(self, node: ast.IfExp) -> None:
        body_guard, else_guard = self._visit_guard(node.test)
        if body_guard is None:
            self.visit(node.body)
        if else_guard is None:
            self.visit(node.orelse)

    def _visit_guarded_suites(self, node: ast.If | ast.While) -> None:
        previous = self.guard
        # Only a literal has fixed truth across every loop-condition check.
        body, otherwise = self._visit_guard(
            node.test, allow_typing_guard=isinstance(node, ast.If)
        )
        self.guard = previous or body
        self._visit_suite(node.body)
        self.guard = previous or otherwise
        self._visit_suite(node.orelse)
        self.guard = previous
        # A qualified type-only arm cannot resume ordinary execution after
        # the runtime arm exits. A shadowed or unqualified flag cannot prove this.
        if (body == "type-checking-only" and _suite_exits(node.orelse)) or (
            otherwise == "type-checking-only" and _suite_exits(node.body)
        ):
            self.guard = previous or "type-checking-only"

    visit_If = _visit_guarded_suites
    visit_While = _visit_guarded_suites

    def _import(self, node: ast.Import | ast.ImportFrom, prefix: str) -> None:
        syntax = self.bindings.syntax
        for alias in node.names:
            target = prefix + alias.name
            self.guards.setdefault(target, set()).add(self.guard)
            if self.guard is not None:
                continue
            self.imports[alias] = target
            bound = alias.asname or alias.name.split(".")[0]
            self.by_name.setdefault(bound, set()).add(target)
            binding = syntax.lookup(bound, syntax.owners[node])
            if binding is None or binding.node is not alias:
                self.uncertain_imports.add(target)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module = node.module + "." if node.module else ""
        self._import(node, "." * node.level + module)

    def visit_Import(self, node: ast.Import) -> None:
        self._import(node, "")

    def _visit_definition(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef
    ) -> None:
        for expression in definition_time_expressions(
            node, deferred=self.deferred_annotations
        ):
            self.visit(expression)
        self._visit_suite(node.body)

    visit_FunctionDef = _visit_definition
    visit_AsyncFunctionDef = _visit_definition
    visit_ClassDef = _visit_definition

    def visit_TypeAlias(self, node: ast.stmt) -> None:
        # The parameters and RHS of a type statement are lazy source expressions.
        return

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        scope = self.bindings.syntax.owners.get(node)
        for expression in annotated_assignment_expressions(
            node, scope.node if scope else None, deferred=self.deferred_annotations
        ):
            self.visit(expression)

    def visit_keyword(self, node: ast.keyword) -> None:
        if (
            self.guard is None
            and node.arg is not None
            and len(node.arg) <= MAX_KEYWORD_IDENTIFIER_CHARS
        ):
            self.keyword_arguments.setdefault(
                node.arg, (node.lineno, node.end_lineno or node.lineno)
            )
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        if self.guard is None:
            self.callees.add(node.func)
        self.generic_visit(node)

    def visit_Name(self, node: ast.Name) -> None:
        if self.guard is None and isinstance(node.ctx, ast.Load):
            self.loads.append(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if self.guard is None and isinstance(node.ctx, ast.Load):
            self.loads.append(node)
        self.generic_visit(node)

    def _test(self, node: ast.AST, *, qualified_use: bool = False) -> str | None:
        scope = self.bindings.syntax.owners.get(node)
        # A qualified import use can carry its test identity through an eager
        # comprehension or plain class suite, including method headers.
        # Crossing a function body would lose that witness.
        while qualified_use and scope is not None and scope in self.eager_test_scopes:
            scope = scope.defining
        if (
            scope is not None
            and scope.defining is self.bindings.syntax.root
            and scope.name in self.flat_tests
        ):
            return scope.name
        return None

    @staticmethod
    def _attribute(
        node: ast.Attribute, alias: ast.alias, imported: str
    ) -> tuple[str, str] | None:
        parts: list[str] = []
        value: ast.expr = node
        while isinstance(value, ast.Attribute):
            parts.append(value.attr)
            value = value.value
        if not isinstance(value, ast.Name):
            return None
        suffix = ".".join(reversed(parts))
        target = f"{value.id}.{suffix}"
        if imported.startswith(value.id + ".") and not alias.asname:
            if not target.startswith(imported + "."):
                return None
            suffix = target[len(imported) + 1 :]
        return target, suffix

    def _unresolved_use(self, node: ast.Name | ast.Attribute) -> None:
        if node in self.callees and isinstance(node, ast.Attribute):
            target = _target_name(node)
            if target:
                self.unresolved_attribute_calls.add(
                    (target, python_reference_line(node))
                )
        if isinstance(node, ast.Name) and self._test(node) is not None:
            self.uncertain_imports.update(self.by_name.get(node.id, ()))

    def _bare_call(self, node: ast.Name, alias: ast.alias | None) -> None:
        # A line can have multiple calls with the same spelling in different
        # scopes. A known local declaration contributes no import or uncertainty.
        targets = self.bare_calls.setdefault(
            (node.id, python_reference_line(node)), set()
        )
        if alias is not None and alias in self.imports:
            targets.add(self.imports[alias])
            return
        scope = self.bindings.syntax.owners[node]
        value = self.bindings.resolve(node, scope)
        if value.qualification != "qualified" or value.declaration is None:
            targets.add(None)

    def _module_scope_receiver(self, target: str, alias: ast.alias) -> str | None:
        """Only the same import can witness a receiver through module exports."""
        receiver = target.rpartition(".")[0]
        syntax = self.bindings.syntax
        root = syntax.lookup(receiver.partition(".")[0], syntax.root)
        return receiver if root is not None and root.node is alias else None

    def index(self) -> VerificationReferenceIndex:
        names: dict[str, set[str | None]] = {}
        attributes: dict[tuple[str, int], set[AttributeUse]] = {}
        for node in self.loads:
            alias = self.bindings.imported_alias(node)
            if node in self.callees and isinstance(node, ast.Name):
                self._bare_call(node, alias)
            if alias is None or alias not in self.imports:
                self._unresolved_use(node)
                continue
            imported = self.imports[alias]
            test = self._test(node, qualified_use=True)
            if isinstance(node, ast.Name):
                names.setdefault(imported, set()).add(test)
            elif pair := self._attribute(node, alias, imported):
                target, suffix = pair
                attributes.setdefault((target, python_reference_line(node)), set()).add(
                    AttributeUse(
                        imported,
                        suffix,
                        test,
                        self._module_scope_receiver(target, alias),
                    )
                )
        return VerificationReferenceIndex(
            _freeze_groups(self.guards),
            frozenset(self.uncertain_imports),
            _freeze_groups(names),
            _freeze_groups(attributes),
            _freeze_groups(self.bare_calls),
            frozenset(self.unresolved_attribute_calls),
            frozenset(self.flat_tests),
            self.used_typing_guard,
            tuple(
                (name, start, end)
                for name, (start, end) in self.keyword_arguments.items()
            ),
        )


@dataclass(frozen=True, slots=True)
class _ReferenceRequest:
    source: PythonBindingSource
    typing_guards: bool
    # A store is only borrowed on a memory miss. It neither qualifies the
    # syntax nor extends the lifetime of the CodeMap that owns the connection.
    cache: ReferenceType[ReferenceIndexDiskCache] | None = field(compare=False)


def verification_reference_index(
    snapshot: PythonAstSnapshot | PythonSourceSnapshot,
    *,
    typing_guards: bool = True,
    disk_cache: ReferenceIndexDiskCache | None = None,
) -> VerificationReferenceIndex:
    """Reuse only detached facts. Oversized or unkeyed inputs still get a full scan."""
    source = PythonBindingSource.from_snapshot(snapshot)
    if source is None or snapshot.size_bytes > _MAX_RETAINED_MEMBER_BYTES:
        return _observe_references(snapshot, typing_guards)
    return _reference_facts(
        _ReferenceRequest(
            source, typing_guards, ref(disk_cache) if disk_cache else None
        )
    )


@lru_cache(maxsize=1024)
def _reference_facts(request: _ReferenceRequest) -> VerificationReferenceIndex:
    snapshot = request.source.snapshot()
    assert snapshot is not None
    cache = request.cache() if request.cache else None
    if cache is None:
        return _observe_references(snapshot, request.typing_guards)
    key = cache.key(request.source, request.typing_guards)
    cached = cache.get(key)
    if cached is not None:
        return cached
    index = _observe_references(snapshot, request.typing_guards)
    cache.put(key, index)
    return index


def _observe_references(
    snapshot: PythonAstSnapshot | PythonSourceSnapshot, typing_guards: bool
) -> VerificationReferenceIndex:
    if isinstance(snapshot, PythonSourceSnapshot):
        snapshot = snapshot.parsed
    tree = snapshot.tree
    visitor = _VerificationReferenceIndexVisitor(
        PythonBindings(tree, snapshot.source.encode("utf-8")),
        typing_guards,
        deferred_annotations=annotations_are_deferred(tree),
    )
    visitor.visit(tree)
    return visitor.index()
