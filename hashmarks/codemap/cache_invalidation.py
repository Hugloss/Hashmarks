"""Static cache invalidation ownership evidence.

This module parses repository Python only. It never imports repository modules,
executes invalidators, clears cache state, or grants runtime mutation authority.
"""

from __future__ import annotations

import ast
from collections import ChainMap
from dataclasses import dataclass
from typing import TYPE_CHECKING

from hashmarks.python_ast_cache import parse_python_ast

from .dotted_name import dotted_name

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

_INVALIDATION_METHODS = {"cache_clear", "clear", "invalidate", "invalidate_all"}


def _resolve_relative_module(
    current_package: str | None, module: str | None, level: int
) -> str | None:
    if level == 0:
        return module
    if not current_package:
        return None
    parts = current_package.split(".") if current_package else []
    # level=1 means current package, level=2 means its parent, etc.
    up = level - 1
    if up > len(parts):
        return None
    base = parts[: len(parts) - up] if up else parts
    if module:
        base.extend(module.split("."))
    return ".".join(base) if base else None


@dataclass(frozen=True)
class CacheInvalidator:
    path: str
    line: int
    invalidator: str
    method: str
    target_module: str
    target_owner: str
    confidence: str

    def as_dict(self) -> dict[str, object]:
        return {
            "path": self.path,
            "line": self.line,
            "invalidator": self.invalidator,
            "method": self.method,
            "target_module": self.target_module,
            "target_owner": self.target_owner,
            "confidence": self.confidence,
            "reason": (
                f"{self.invalidator} calls {self.method} on cache owner "
                f"{self.target_module}.{self.target_owner} using repository-visible import/alias evidence."
            ),
        }


_Target = tuple[str, str, str]
# A name has one visible binding. A module import maps the explicitly
# imported suffixes of its local name to their full module names.
_Binding = _Target | dict[str, str] | None


class _Visitor(ast.NodeVisitor):
    def __init__(
        self,
        *,
        path: str,
        current_module: str | None,
        current_package: str | None,
        owner_keys: set[tuple[str, str]],
    ) -> None:
        self.path = path
        self.current_module = current_module
        self.current_package = current_package
        self.owner_keys = owner_keys
        self.bindings: ChainMap[str, _Binding] = ChainMap()
        self.enclosing = self.bindings
        self.stack: list[str] = []
        self.findings: list[CacheInvalidator] = []

    @property
    def current_owner(self) -> str:
        return ".".join(self.stack) if self.stack else "<module>"

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module = _resolve_relative_module(
            self.current_package, node.module, int(node.level or 0)
        )
        for alias in node.names:
            if alias.name == "*":
                continue
            self.bindings[alias.asname or alias.name] = (
                (module, alias.name, "qualified-symbol-import")
                if module and (module, alias.name) in self.owner_keys
                else None
            )

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.asname:
                self.bindings[alias.asname] = {"": alias.name}
                continue
            root, _, suffix = alias.name.partition(".")
            previous = self.bindings.get(root)
            # Bare imports of siblings bind the same package root.
            modules = dict(previous) if isinstance(previous, dict) else {}
            if modules.get("", root) != root:
                modules.clear()
            modules[suffix] = alias.name
            self.bindings[root] = modules

    def _local_target(self, name: str) -> _Target | None:
        if self.current_module and (self.current_module, name) in self.owner_keys:
            return self.current_module, name, "local-owner"
        return None

    def _record_assignment(self, target: ast.expr, value: ast.expr) -> None:
        if not isinstance(target, ast.Name):
            return
        if isinstance(value, ast.Name):
            # Capture the binding at assignment, before either name can change.
            self.bindings[target.id] = self.bindings.get(
                value.id, self._local_target(value.id)
            )
        else:
            self.bindings[target.id] = (
                None if self.stack else self._local_target(target.id)
            )

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        self.generic_visit(node)
        if node.value is not None:
            self._record_assignment(node.target, node.value)

    def visit_Assign(self, node: ast.Assign) -> None:
        self.generic_visit(node)
        for target in node.targets:
            self._record_assignment(target, node.value)

    @staticmethod
    def _argument_names(
        node: ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda,
    ) -> set[str]:
        args = node.args
        values = [*args.posonlyargs, *args.args, *args.kwonlyargs]
        names = {arg.arg for arg in values}
        if args.vararg:
            names.add(args.vararg.arg)
        if args.kwarg:
            names.add(args.kwarg.arg)
        return names

    def _visit_scope(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef | ast.Lambda
    ) -> None:
        if not isinstance(node, ast.Lambda):
            self.bindings[node.name] = (
                None if self.stack else self._local_target(node.name)
            )
            self.stack.append(node.name)
        previous, enclosing = self.bindings, self.enclosing
        self.bindings = enclosing.new_child()
        # A class namespace does not enclose methods defined in it.
        if not isinstance(node, ast.ClassDef):
            self.enclosing = self.bindings
            for name in self._argument_names(node):
                self.bindings[name] = None
        self.generic_visit(node)
        self.bindings, self.enclosing = previous, enclosing
        if not isinstance(node, ast.Lambda):
            self.stack.pop()

    visit_FunctionDef = _visit_scope
    visit_AsyncFunctionDef = _visit_scope
    visit_ClassDef = _visit_scope
    visit_Lambda = _visit_scope

    def _target(self, node: ast.AST) -> _Target | None:
        dotted = dotted_name(node)
        if not dotted:
            return None
        root, _, rest = dotted.partition(".")
        binding = self.bindings.get(root, self._local_target(root))
        if not rest:
            return binding if isinstance(binding, tuple) else None
        if not isinstance(binding, dict):
            return None
        suffix, _, owner = rest.rpartition(".")
        module = binding.get(suffix)
        if module and (module, owner) in self.owner_keys:
            return module, owner, "qualified-module-import"
        return None

    def visit_Call(self, node: ast.Call) -> None:
        if (
            isinstance(node.func, ast.Attribute)
            and node.func.attr in _INVALIDATION_METHODS
        ):
            target = self._target(node.func.value)
            if target:
                module, owner, confidence = target
                self.findings.append(
                    CacheInvalidator(
                        path=self.path,
                        line=int(getattr(node, "lineno", 0) or 0),
                        invalidator=self.current_owner,
                        method=node.func.attr,
                        target_module=module,
                        target_owner=owner,
                        confidence=confidence,
                    )
                )
        self.generic_visit(node)


def analyze_python_cache_invalidators(
    *,
    path: str,
    source: str,
    current_module: str | None,
    current_package: str | None,
    cache_owners: Iterable[Mapping[str, object]],
    tree: ast.Module | None = None,
) -> tuple[CacheInvalidator, ...]:
    if tree is None:
        try:
            tree = parse_python_ast(source)
        except (SyntaxError, ValueError):
            return ()
    owner_keys = {
        (str(owner["module"]), str(owner["owner"]))
        for owner in cache_owners
        if owner.get("module") and owner.get("owner")
    }
    visitor = _Visitor(
        path=path,
        current_module=current_module,
        current_package=current_package,
        owner_keys=owner_keys,
    )
    visitor.visit(tree)
    # Stable unique evidence: repeated syntactic visitation should not create
    # duplicate authority edges.
    unique: dict[tuple[object, ...], CacheInvalidator] = {}
    for item in visitor.findings:
        key = (
            item.path,
            item.line,
            item.invalidator,
            item.method,
            item.target_module,
            item.target_owner,
        )
        unique[key] = item
    return tuple(unique[key] for key in sorted(unique))
