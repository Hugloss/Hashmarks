"""Qualified, source-local Python bindings from the canonical supplied AST.

Targets describe authored origins and lexical relationships, never runtime
objects or unconditional call targets. Defaults and one-edge helper inputs are
separate conditional observations; neither can resolve a parameter use.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, replace
from typing import cast

from .python_binding_scope import (
    FunctionNode,
    PythonBinding,
    PythonScope,
    PythonScopes,
    function_defaults,
    function_parameters,
)
from .python_exports import BodyWrites, python_reference_line
from .source_binding_contract import (
    MAX_ALIAS_DEPTH,
    MAX_BINDING_DETAILS,
    MAX_BINDING_EXPRESSION_DEPTH,
    MAX_BINDING_RESULTS,
    MAX_BINDING_SUPPORTING_RANGES,
    MAX_LITERAL_BYTES,
    BindingObservationBound,
)

_ImportKey = tuple[str, str | None, int, tuple[str, ...]]
_ImportWrite = tuple[int, tuple[str, ...]]
_ImportWrites = dict[_ImportWrite, ast.AST]
_SymbolicKey = tuple[ast.AST, tuple[str, ...]]
_ATTRIBUTE_WRITERS = {
    ("setattr",),
    ("delattr",),
    ("object", "__setattr__"),
    ("object", "__delattr__"),
}
_WRITER_NAMES = frozenset(path[-1] for path in _ATTRIBUTE_WRITERS)
_BOUND_WRITERS = {"__setattr__": 2, "__delattr__": 1}
_CONTAINER_WRITERS = {
    "update",
    "clear",
    "pop",
    "popitem",
    "setdefault",
    "__setitem__",
    "__delitem__",
    "__ior__",
}


@dataclass(frozen=True, slots=True)
class _PropertyWrite:
    node: ast.AST
    target: ast.expr
    name: str | None = None
    container: bool = False
    builtin: tuple[str, ...] | None = None


@dataclass(frozen=True, slots=True)
class _SymbolicReference:
    root: PythonBinding
    properties: tuple[str, ...] = ()
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class _Value:
    target: dict[str, object] | None = None
    literal: str | None = None
    binding: ast.AST | None = None
    support: tuple[ast.AST, ...] = ()
    reasons: tuple[str, ...] = ()
    conditions: tuple[str, ...] = ()
    declaration: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef | None = None
    symbolic: _SymbolicReference | None = None

    @property
    def qualification(self) -> str:
        if self.target is None and self.literal is None:
            return "unknown"
        return "conditional" if self.conditions else "qualified"

    @property
    def qualified_absolute_import(self) -> tuple[str, tuple[str, ...]] | None:
        key = _import_key(self.target)
        if self.qualification != "qualified" or key is None or key[2]:
            return None
        return key[0], key[3]

    def same_class_origin(self, other: _Value) -> bool:
        """A shared declaration or imported spelling, without guessing by name."""
        if self.qualification != "qualified" or other.qualification != "qualified":
            return False
        if isinstance(self.declaration, ast.ClassDef):
            return self.declaration is other.declaration
        key = _import_key(self.target)
        return key is not None and key == _import_key(other.target)

    def imported_declaration(self) -> str | None:
        """Name one imported declaration without inferring submodule loads."""
        key = _import_key(self.target)
        if self.qualification != "qualified" or key is None or not key[3]:
            return None
        module, _, level, parts = key
        if self.target and self.target.get("name") is not None:
            if len(parts) != 1:
                return None
            return "." * level + (module + "." if module else "") + parts[0]
        # A dotted reference must name the module that the import loaded.
        receiver = ".".join((module, *parts[:-1]))
        loaded = (node.name for node in self.support if isinstance(node, ast.alias))
        return f"{receiver}.{parts[-1]}" if receiver in loaded else None


def _require_complete_mutation(value: _Value) -> None:
    for reason in value.reasons:
        if reason in {
            "alias-depth-bound",
            "expression-depth-bound",
            "supporting-range-bound",
        }:
            raise BindingObservationBound(f"mutation-{reason}")


def _import_target(binding: PythonBinding) -> dict[str, object]:
    alias = cast(ast.alias, binding.node)
    imported = binding.imported
    origin = imported if isinstance(imported, ast.ImportFrom) else None
    module = alias.name if alias.asname else alias.name.split(".")[0]
    return {
        "kind": "import",
        "module": (origin.module or "") if origin else module,
        "name": alias.name if origin else None,
        "level": origin.level if origin else 0,
        "properties": [],
        "module_resolution": "not-performed",
    }


def _position(node: ast.AST) -> tuple[int, int]:
    return (getattr(node, "lineno", 0), getattr(node, "col_offset", 0))


def _argument_parts(node: ast.AST) -> tuple[str, str | None, ast.AST]:
    if isinstance(node, ast.keyword):
        return (
            "keyword-spread" if node.arg is None else "keyword",
            node.arg,
            node.value,
        )
    if isinstance(node, ast.Starred):
        return "spread", None, node.value
    return "positional", None, node


def _line_offsets(raw: bytes) -> list[int]:
    """Python coordinates use UTF-8 columns and universal physical newlines."""
    return [0, *(match.end() for match in re.finditer(rb"\r\n?|\n", raw))]


def _import_key(target: dict[str, object] | None) -> _ImportKey | None:
    if target is None or target.get("kind") != "import":
        return None
    name = cast(str | None, target["name"])
    properties = tuple(cast(list[str], target["properties"]))
    parts = properties if name is None else (name, *properties)
    return str(target["module"]), None, int(cast(int, target["level"])), parts


def _import_path(module: str, properties: tuple[str, ...]) -> tuple[str, ...]:
    """Compare authored import paths without treating the import form as identity."""
    return (*module.split("."), *properties) if module else properties


class PythonBindings:
    def __init__(
        self, tree: ast.Module, raw: bytes, *, collector: BodyWrites | None = None
    ) -> None:
        self.raw = raw
        self.lines = _line_offsets(raw)
        self.syntax = PythonScopes(tree, collector=collector)
        self.rows: list[dict[str, object]] = []
        self._parameter_calls: dict[ast.AST, list[tuple[ast.Call, _Value]]] = {}
        self._property_mutations: _ImportWrites = {}
        self._write_depths: tuple[int, ...] = ()
        self._symbolic_mutations: dict[_SymbolicKey, ast.AST] = {}
        self._custom_builtins = self._has_custom_builtins()
        # A previous binding can witness a write, never an ordinary call or
        # source fact. All reads after this construction keep whole-scope rules.
        self._observing_writes = True
        self.syntax.qualify_dynamic_namespace_writes(
            self.builtin_path, namespace_builtin_path=self._mutation_builtin_path
        )
        self._observe_property_writes()
        self._observing_writes = False

    def range(self, node: ast.AST) -> dict[str, int]:
        if isinstance(node, ast.Module):
            return {"start_byte": 0, "end_byte": len(self.raw)}
        start = self.lines[int(getattr(node, "lineno", 1)) - 1]
        end = self.lines[int(getattr(node, "end_lineno", 1)) - 1]
        return {
            "start_byte": start + int(getattr(node, "col_offset", 0)),
            "end_byte": end + int(getattr(node, "end_col_offset", 0)),
        }

    def scope(self, scope: PythonScope) -> dict[str, object]:
        return {"kind": scope.kind, "range": self.range(scope.node), "name": scope.name}

    def expression(self, node: ast.AST) -> dict[str, object]:
        span = self.range(node)
        raw = self.raw[span["start_byte"] : span["end_byte"]]
        return {
            "syntax_type": type(node).__name__,
            "name": node.id
            if isinstance(node, ast.Name)
            else node.attr
            if isinstance(node, ast.Attribute)
            else None,
            "range": span,
            "text": raw[:MAX_LITERAL_BYTES].decode("utf-8", errors="replace"),
            "text_truncated": len(raw) > MAX_LITERAL_BYTES,
        }

    def _declaration_target(self, node: ast.AST, name: str) -> dict[str, object]:
        return {
            "kind": "declaration",
            "name": name,
            "range": self.range(node),
            "properties": [],
        }

    def _unknown(self, reason: str, binding: PythonBinding | None = None) -> _Value:
        return _Value(
            binding=None if binding is None else binding.node,
            reasons=(reason,),
            support=() if binding is None else (binding.node,),
        )

    def _supported(self, value: _Value, *groups: tuple[ast.AST, ...]) -> _Value:
        nodes = tuple(dict.fromkeys(node for group in groups for node in group))
        if len(nodes) > MAX_BINDING_SUPPORTING_RANGES:
            return self._unknown("supporting-range-bound")
        return replace(value, support=nodes)

    def _name(
        self,
        node: ast.Name,
        scope: PythonScope,
        trail: tuple[PythonBinding, ...],
        depth: int = 0,
    ) -> _Value:
        binding = self.syntax.read_binding(node, scope, mutation=self._observing_writes)
        if binding is None:
            return _Value(
                reasons=("unresolved-lexical-name",),
                support=(node,),
                symbolic=_SymbolicReference(
                    PythonBinding(node.id, node, scope, "unresolved-name")
                ),
            )
        if binding.kind == "unknown":
            return self._unknown(binding.reason or "unknown-binding", binding)
        if binding.published_after(node, scope):
            return self._unknown("read-before-binding", binding)
        return self._bound_value(binding, trail, depth)

    def _bound_value(
        self, binding: PythonBinding, trail: tuple[PythonBinding, ...], depth: int
    ) -> _Value:
        if binding.kind == "parameter":
            return self._checked_symbolic(
                replace(
                    self._unknown("parameter-value-unknown", binding),
                    symbolic=_SymbolicReference(binding),
                )
            )
        if binding.kind == "import":
            return self._checked_property(
                _Value(
                    target=_import_target(binding),
                    binding=binding.node,
                    support=(binding.node,),
                )
            )
        if binding.kind in {"declaration", "type-alias"}:
            return self._declaration_value(binding)
        if binding in trail:
            return self._unknown("alias-cycle", binding)
        if len(trail) >= MAX_ALIAS_DEPTH:
            return self._unknown("alias-depth-bound", binding)
        value = self.resolve(binding.value, binding.scope, (*trail, binding), depth + 1)
        return self._supported(
            replace(value, binding=binding.node),
            value.support,
            (
                binding.node,
                *((binding.value,) if binding.value is not None else ()),
            ),
        )

    def _declaration_value(self, binding: PythonBinding) -> _Value:
        if binding.kind == "type-alias":
            return _Value(
                target=self._declaration_target(binding.node, binding.name),
                binding=binding.node,
                support=(binding.node,),
            )
        node = cast(ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef, binding.node)
        if node.decorator_list:
            return self._unknown("decorated-declaration", binding)
        return _Value(
            target=self._declaration_target(node, binding.name),
            binding=node,
            support=(node,),
            declaration=node,
        )

    def _property(self, base: _Value, name: str) -> _Value:
        if base.symbolic is not None:
            base = self._checked_symbolic(
                replace(
                    base,
                    symbolic=replace(
                        base.symbolic,
                        properties=(*base.symbolic.properties, name),
                    ),
                )
            )
        if base.target is None:
            return (
                base
                if base.literal is None
                else self._unknown("literal-property-unresolved")
            )
        if base.target["kind"] == "declaration":
            return self._unknown("declaration-property-unresolved")
        properties = cast(list[str], base.target["properties"])
        target = {**base.target, "properties": [*properties, name]}
        return self._checked_property(replace(base, target=target))

    def _checked_property(self, value: _Value) -> _Value:
        key = _import_key(value.target)
        if key is None:
            return value
        module, _, level, properties = key
        mutation = self.import_member_write(module, properties, level=level)
        if mutation is not None:
            return self._supported(
                self._unknown("property-binding-may-be-mutated"),
                value.support,
                (mutation,),
            )
        return value

    def import_member_write(
        self, module: str, properties: tuple[str, ...], *, level: int = 0
    ) -> ast.AST | None:
        """Return a source write to an imported property path or one of its prefixes."""
        if not self._property_mutations:
            return None
        path = _import_path(module, properties)
        # A long dotted import is a single AST alias. Only probe lengths
        # actually written instead of slicing every possible module prefix.
        for depth in self._write_depths:
            if depth > len(path):
                break
            mutation = self._property_mutations.get((level, path[:depth]))
            if mutation is not None:
                return mutation
        return None

    def _checked_symbolic(self, value: _Value) -> _Value:
        symbolic = value.symbolic
        if symbolic is None:
            return value
        mutation = next(
            (
                self._symbolic_mutations[
                    symbolic.root.node, symbolic.properties[:depth]
                ]
                for depth in range(len(symbolic.properties) + 1)
                if (symbolic.root.node, symbolic.properties[:depth])
                in self._symbolic_mutations
            ),
            None,
        )
        if mutation is None:
            return value
        return self._supported(
            replace(
                value,
                symbolic=replace(
                    symbolic, reasons=("property-binding-may-be-mutated",)
                ),
            ),
            value.support,
            (mutation,),
        )

    def _literal(self, value: str, node: ast.AST) -> _Value:
        try:
            size = len(value.encode("utf-8"))
        except UnicodeEncodeError:
            return self._unknown("literal-not-utf8")
        if size > MAX_LITERAL_BYTES:
            return self._unknown("literal-byte-bound")
        return _Value(literal=value, support=(node,))

    def _concatenation(
        self,
        node: ast.BinOp,
        scope: PythonScope,
        trail: tuple[PythonBinding, ...],
        depth: int,
    ) -> _Value:
        if not isinstance(node.op, ast.Add):
            return self._unknown("unsupported-expression")
        left = self.resolve(node.left, scope, trail, depth + 1)
        right = self.resolve(node.right, scope, trail, depth + 1)
        if left.literal is None or right.literal is None:
            return _Value(
                reasons=tuple(
                    dict.fromkeys(
                        (*left.reasons, *right.reasons, "nonliteral-concatenation")
                    )
                )
            )
        value = self._literal(left.literal + right.literal, node)
        return self._supported(
            replace(
                value,
                conditions=tuple(dict.fromkeys((*left.conditions, *right.conditions))),
            ),
            left.support,
            right.support,
            (node,),
        )

    def _getattr_attribute(
        self,
        node: ast.Call,
        scope: PythonScope,
        trail: tuple[PythonBinding, ...],
        depth: int,
    ) -> _Value:
        if not (
            isinstance(node.func, ast.Name)
            and node.func.id == "getattr"
            and self.syntax.lookup("getattr", scope) is None
            and not self._custom_builtins
            and self.import_member_write("builtins", ("getattr",)) is None
        ):
            return self._unknown("unsupported-call-expression")
        if len(node.args) != 2 or node.keywords:
            return self._unknown("unsupported-getattr-arguments")
        attribute = self.resolve(node.args[1], scope, trail, depth + 1)
        if attribute.literal is None or not attribute.literal.isidentifier():
            return _Value(
                reasons=tuple(
                    dict.fromkeys((*attribute.reasons, "nonliteral-getattr-attribute"))
                )
            )
        return attribute

    def _getattr(
        self,
        node: ast.Call,
        scope: PythonScope,
        trail: tuple[PythonBinding, ...],
        depth: int,
    ) -> _Value:
        attribute = self._getattr_attribute(node, scope, trail, depth)
        if attribute.literal is None:
            return attribute
        base = self.resolve(node.args[0], scope, trail, depth + 1)
        value = self._property(base, attribute.literal)
        return self._supported(
            replace(
                value,
                conditions=(
                    *value.conditions,
                    *attribute.conditions,
                    "unshadowed-builtin-getattr",
                ),
            ),
            value.support,
            attribute.support,
            (node,),
        )

    def resolve(
        self,
        node: ast.AST | None,
        scope: PythonScope,
        trail: tuple[PythonBinding, ...] = (),
        depth: int = 0,
    ) -> _Value:
        if depth >= MAX_BINDING_EXPRESSION_DEPTH:
            return self._unknown("expression-depth-bound")
        return self._resolve_expression(node, scope, trail, depth)

    def references_import_member(
        self, node: ast.expr, module: str, member: str
    ) -> bool:
        """Match a qualified source-local use of an absolute imported member."""
        scope = self.syntax.owners.get(node)
        if scope is None or not isinstance(node, (ast.Name, ast.Attribute)):
            return False
        value = self.resolve(node, scope)
        return value.qualified_absolute_import == (module, (member,))

    def _has_custom_builtins(self) -> bool:
        return self.syntax.lookup("__builtins__", self.syntax.root) is not None or any(
            isinstance(root, ast.Name) and root.id == "__builtins__"
            for root, _ in self._symbolic_mutations
        )

    def builtin_path(
        self, node: ast.expr, *, mutation: bool = False
    ) -> tuple[str, ...] | None:
        """Observe a source-local builtin lookup, including qualified aliases."""
        eligible = not self._custom_builtins and isinstance(
            node, (ast.Name, ast.Attribute)
        )
        if not (eligible or mutation):
            return None
        value = self.resolve(node, self.syntax.owners[node])
        if mutation:
            _require_complete_mutation(value)
            if not eligible:
                return None
        origin = value.qualified_absolute_import
        if origin and origin[0] == "builtins":
            return origin[1]
        ref = value.symbolic
        if (
            ref is None
            or ref.root.kind != "unresolved-name"
            or ref.reasons
            or value.conditions
        ):
            return None
        # Normal Python builtin lookup is eligible only when the source leaves
        # the lexical name unbound and contains no competing builtin write.
        path = (ref.root.name, *ref.properties)
        return path if self.import_member_write("builtins", path) is None else None

    def imported_member_writes(self) -> frozenset[tuple[int, tuple[str, ...]]]:
        return frozenset(self._property_mutations)

    def _mutation_builtin_path(self, node: ast.expr) -> tuple[str, ...] | None:
        return self.builtin_path(node, mutation=True)

    def module_name_writes(self) -> frozenset[str] | None:
        """A module write can invalidate a lookup without changing import syntax."""
        root = self.syntax.root
        if root.dynamic_namespace:
            return None
        # Declaration order and global redirects are qualified by the export
        # and caller scopes. A global statement in another deferred body does
        # not execute when that body's declaration is constructed.
        names: set[str] = set()
        if self._property_mutations:
            names.update(
                name
                for name, binding in root.bindings.items()
                if binding.kind == "import"
                and self._bound_value(binding, (), 0).target is None
            )
        return frozenset(names)

    def _attribute_writer(self, call: ast.Call) -> bool:
        # A dotted use retains its final member name. Bare calls may use
        # arbitrary local aliases, so their spelling alone cannot exclude them.
        if len(call.args) < 2:
            return False
        if isinstance(call.func, ast.Attribute) and call.func.attr not in _WRITER_NAMES:
            return False
        return self._mutation_builtin_path(call.func) in _ATTRIBUTE_WRITERS

    def passes_instance(
        self, method: ast.FunctionDef | ast.AsyncFunctionDef, argument: ast.expr
    ) -> bool:
        """Match a method's first positional parameter, including a direct alias."""
        positional = method.args.posonlyargs or method.args.args
        value = self.resolve(argument, self.syntax.owners[argument])
        ref = value.symbolic
        return bool(
            positional
            and ref is not None
            and ref.root.node is positional[0]
            and not ref.properties
            and not value.conditions
        )

    def current_super(
        self, method: ast.FunctionDef | ast.AsyncFunctionDef, target: ast.Call
    ) -> bool:
        """Qualify super() or super(the declaring class, the instance)."""
        if target.keywords or self.builtin_path(target.func) != ("super",):
            return False
        if not target.args:
            return True
        if len(target.args) != 2 or not self.passes_instance(method, target.args[1]):
            return False
        cls = target.args[0]
        scope = self.syntax.owners[target]
        if isinstance(cls, ast.Name) and cls.id == "__class__":
            # The compiler supplies this cell for a method unless the method
            # explicitly redirects or rebinds the name.
            return (
                cls.id not in scope.bindings
                and cls.id not in scope.globals
                and cls.id not in scope.nonlocals
            )
        return self.resolve(cls, scope).declaration is self.syntax.owners[method].node

    def _bound_writer_key(self, call: ast.Call) -> _SymbolicKey | None:
        """Observe possible receiver changes, without choosing a runtime setter."""
        func = call.func
        if not isinstance(func, ast.Attribute) or _BOUND_WRITERS.get(func.attr) != len(
            call.args
        ):
            return None
        scope = self.syntax.owners[call]
        method = scope.node
        if (
            not isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef))
            or method.decorator_list
        ):
            return None
        positional = method.args.posonlyargs or method.args.args
        if not positional or not isinstance(
            self.syntax.owners[method].node, ast.ClassDef
        ):
            return None
        target = func.value
        if isinstance(target, ast.Call):
            if not self.current_super(method, target):
                return None
        elif not self.passes_instance(method, target):
            return None
        name = self.resolve(call.args[0], scope).literal
        return positional[0], () if name in (None, "__dict__") else (name,)

    def qualified_receiver_call(
        self, call: ast.Call
    ) -> tuple[ast.AST, int, str] | None:
        """Identify a direct parameter member use that retains its symbolic binding."""
        callee = call.func
        if not isinstance(callee, ast.Attribute) or not isinstance(
            callee.value, ast.Name
        ):
            return None
        if callee.value.id not in {"self", "cls"}:
            return None
        value = self.resolve(callee, self.syntax.owners[callee])
        reference = value.symbolic
        if reference is None or reference.reasons or value.conditions:
            return None
        if reference.root.kind != "parameter" or reference.root.name != callee.value.id:
            return None
        return reference.root.scope.node, python_reference_line(callee), callee.attr

    def direct_nested_declaration(
        self, callee: ast.Name
    ) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
        scope = self.syntax.owners[callee]
        candidate = scope.bindings.get(callee.id)
        if (
            scope.kind != "function"
            or candidate is None
            or candidate.kind != "declaration"
        ):
            return None
        value = self.resolve(callee, scope)
        if (
            value.qualification == "qualified"
            and isinstance(value.declaration, (ast.FunctionDef, ast.AsyncFunctionDef))
            and value.declaration is candidate.node
        ):
            return value.declaration
        return None

    def imported_alias(self, node: ast.Name | ast.Attribute) -> ast.alias | None:
        """The exact import supplying this source use, when lexically qualified."""
        scope = self.syntax.owners.get(node)
        if scope is None:
            return None
        value = self.resolve(node, scope)
        if value.qualification == "qualified" and isinstance(value.binding, ast.alias):
            return value.binding
        return None

    def _resolve_expression(
        self,
        node: ast.AST | None,
        scope: PythonScope,
        trail: tuple[PythonBinding, ...],
        depth: int,
    ) -> _Value:
        if isinstance(node, ast.Name):
            return self._name(node, scope, trail, depth)
        if isinstance(node, ast.Attribute):
            return self._property(
                self.resolve(node.value, scope, trail, depth + 1), node.attr
            )
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return self._literal(node.value, node)
        if isinstance(node, ast.BinOp):
            return self._concatenation(node, scope, trail, depth)
        if isinstance(node, ast.Call):
            return self._getattr(node, scope, trail, depth)
        return self._unknown("unsupported-expression")

    def _namespace_receiver(
        self, target: ast.expr, depth: int = 0
    ) -> tuple[ast.expr, str | None] | None:
        """Keep namespace operations distinct from direct attribute access."""
        if isinstance(target, ast.Attribute) and target.attr == "__dict__":
            return target.value, None
        if (
            isinstance(target, ast.Call)
            and len(target.args) == 1
            and not target.keywords
            and self._mutation_builtin_path(target.func) == ("vars",)
        ):
            return target.args[0], "vars"
        if (
            isinstance(target, ast.Call)
            and isinstance(target.func, ast.Name)
            and target.func.id == "getattr"
        ):
            return target, "getattr"
        if isinstance(target, ast.Name) and depth < MAX_ALIAS_DEPTH:
            scope = self.syntax.owners[target]
            binding = self.syntax.read_binding(target, scope, mutation=True)
            if (
                binding is not None
                and binding.kind == "unknown"
                and binding.name in binding.scope.possible_namespace_aliases
                and (
                    depth or not self.syntax.branch_dictionary_receiver(target, binding)
                )
            ):
                # The alias could still refer to a namespace. An uncertain
                # receiver must never prove that a builtin was overwritten.
                return target, "uncertain"
            if (
                binding is not None
                and binding.kind == "alias"
                and isinstance(binding.value, ast.expr)
                and not binding.published_after(target, scope)
            ):
                return self._namespace_receiver(binding.value, depth + 1)
        return None

    def _namespace_keys(self, node: ast.Subscript | ast.Call) -> list[str | None]:
        """An unknown key may change any property of this receiver only."""

        def literal(key: ast.expr | None) -> str | None:
            if key is None:
                return None
            return self.resolve(key, self.syntax.owners[key]).literal

        if isinstance(node, ast.Subscript):
            return [literal(node.slice)]
        assert isinstance(node.func, ast.Attribute)
        if node.func.attr in {"update", "__ior__"}:
            keys = [item.arg for item in node.keywords]
            for arg in node.args:
                if not isinstance(arg, ast.Dict):
                    return [None]
                keys.extend(literal(key) for key in arg.keys)
            return keys
        return [literal(node.args[0]) if node.args else None]

    def _builtin_target(self, node: ast.expr, properties: tuple[str, ...] = ()) -> bool:
        if properties == ("__dict__",):
            namespace = self._namespace_receiver(node)
            if namespace is not None and namespace[1] == "vars":
                node, properties = namespace[0], ()
        value = self.resolve(node, self.syntax.owners[node])
        return _import_key(value.target) == ("builtins", None, 0, properties)

    def _container_writes(
        self,
        node: ast.Subscript | ast.Call,
        target: ast.expr,
        deferred: list[tuple[ast.Subscript | ast.Call, ast.expr]] | None = None,
    ) -> list[_PropertyWrite]:
        namespace = self._namespace_receiver(target)
        if namespace is None:
            return [_PropertyWrite(node, target, container=True)]
        receiver, operation = namespace
        if operation == "uncertain":
            self.uncertain_member_writes.update(self._namespace_keys(node))
            return [_PropertyWrite(node, target, container=True)]
        if deferred is not None and operation in {"getattr", "vars"}:
            deferred.append((node, target))
            return []
        if operation == "getattr":
            assert isinstance(receiver, ast.Call)
            attribute = self._getattr_attribute(
                receiver, self.syntax.owners[receiver], (), 0
            )
            if attribute.literal != "__dict__":
                return [_PropertyWrite(node, target, container=True)]
            # Keep the whole expression's alias and supporting-range budgets.
            _require_complete_mutation(self.resolve(target, self.syntax.owners[target]))
            receiver = receiver.args[0]
        builtin = (operation,) if operation else None
        return [
            _PropertyWrite(node, receiver, name, builtin=builtin)
            for name in self._namespace_keys(node)
        ]

    def _observe_property_writes(self) -> None:
        # Collect competing writes before qualifying calls to builtin writers.
        # Neither the source order nor a same-spelled local binding proves an alias.
        self.class_member_writes: set[tuple[ast.ClassDef, str | None]] = set()
        self.uncertain_member_writes: set[str | None] = set()
        self.initializer_member_writes: set[tuple[ast.FunctionDef, str | None]] = set()
        candidates: list[ast.Call] = []
        direct: list[_PropertyWrite] = []
        deferred: list[tuple[ast.Subscript | ast.Call, ast.expr]] = []
        for node in self.syntax.mutation_candidates:
            if node in self.syntax.annotation_only_targets:
                continue
            if isinstance(node, ast.Attribute):
                direct.append(_PropertyWrite(node, node.value, node.attr))
            elif isinstance(node, ast.Subscript):
                direct.extend(self._container_writes(node, node.value, deferred))
            elif (
                isinstance(node.func, ast.Attribute)
                and node.func.attr in _CONTAINER_WRITERS
            ):
                direct.extend(self._container_writes(node, node.func.value, deferred))
            elif node.args:
                candidates.append(node)
        self._record_property_writes(direct)
        writers = [call for call in candidates if self._attribute_writer(call)]
        # Observe self-rewrites, then vars namespaces, before builtin writers.
        builtin_writes = [
            self._attribute_write(call)
            for call in writers
            if self._builtin_target(call.args[0])
        ] + [
            write
            for node, target in deferred
            if self._builtin_target(target, ("__dict__",))
            for write in self._container_writes(node, target)
        ]
        self_rewriters = {
            write.node
            for write in builtin_writes
            if write.builtin and write.name in {None, write.builtin[0]}
        }
        for writes in (
            [write for write in builtin_writes if write.node in self_rewriters],
            [write for write in builtin_writes if write.builtin == ("vars",)],
            builtin_writes,
        ):
            self._record_property_writes(
                [
                    write
                    for write in writes
                    if not write.builtin
                    or self.import_member_write("builtins", write.builtin) is None
                ]
            )
        self._record_property_writes(
            [
                self._attribute_write(call)
                for call in writers
                if self._attribute_writer(call)
            ]
        )
        self._record_property_writes(
            [
                write
                for node, target in deferred
                for write in self._container_writes(node, target)
            ]
        )
        self._record_bound_writer_calls(candidates)

    def _attribute_write(self, call: ast.Call) -> _PropertyWrite:
        name = self.resolve(call.args[1], self.syntax.owners[call]).literal
        return _PropertyWrite(
            call, call.args[0], name, builtin=self._mutation_builtin_path(call.func)
        )

    def _record_bound_writer_calls(self, candidates: list[ast.Call]) -> None:
        for call in candidates:
            if key := self._bound_writer_key(call):
                self._symbolic_mutations[key] = call
                if site := self._initializer_member_write(call, key):
                    self.initializer_member_writes.add(site)

    def _record_member_write(
        self, write: _PropertyWrite, base: _Value, mutations: _ImportWrites
    ) -> None:
        key = _import_key(base.target)
        name = write.name
        if key is not None:
            path = _import_path(key[0], key[3])
            mutations[key[2], path if name is None else (*path, name)] = write.node
        elif isinstance(base.declaration, ast.ClassDef):
            self.class_member_writes.add((base.declaration, name))
        elif not {
            "competing-bindings",
            "conditional-or-unsupported-binding",
            "dynamic-or-external-binding-write",
        }.isdisjoint(base.reasons):
            self.uncertain_member_writes.add(name)

    def _record_property_writes(self, writes: list[_PropertyWrite]) -> None:
        mutations: _ImportWrites = {}
        symbolic: dict[_SymbolicKey, ast.AST] = {}
        for write in writes:
            node, target, name = write.node, write.target, write.name
            scope = self.syntax.owners[target]
            base = self.resolve(target, scope)
            if not write.container:
                self._record_member_write(write, base, mutations)
            source_key = self._symbolic_mutation_base(target, scope)
            # A bounded receiver is not evidence that an imported member was
            # untouched, even when the symbolic fallback found no source key.
            _require_complete_mutation(base)
            if source_key is None:
                continue
            if (
                name is not None
                and name != "__dict__"
                and base.symbolic is not None
                and "__dict__" not in base.symbolic.properties
            ):
                source_key = (source_key[0], (*source_key[1], name))
            symbolic[source_key] = node
            if (
                write_site := self._initializer_member_write(node, source_key)
            ) is not None:
                self.initializer_member_writes.add(write_site)
        self._property_mutations.update(mutations)
        self._write_depths = tuple(
            sorted({len(path) for _, path in self._property_mutations})
        )
        self._symbolic_mutations.update(symbolic)
        self._custom_builtins = self._has_custom_builtins()

    def _initializer_member_write(
        self, node: ast.AST, key: _SymbolicKey
    ) -> tuple[ast.FunctionDef, str | None] | None:
        """Keep writes bound to the instance parameter in the initializer's own body."""
        method = self.syntax.owners[node].node
        if (
            not isinstance(method, ast.FunctionDef)
            or method.name != "__init__"
            or method.decorator_list
        ):
            return None
        positional = method.args.posonlyargs or method.args.args
        root, properties = key
        if not positional or root is not positional[0] or len(properties) > 1:
            return None
        return method, properties[0] if properties else None

    def _symbolic_mutation_base(
        self, node: ast.AST, scope: PythonScope, depth: int = 0
    ) -> _SymbolicKey | None:
        if depth >= MAX_BINDING_EXPRESSION_DEPTH:
            raise BindingObservationBound("symbolic-mutation-depth-bound")
        value = self.resolve(node, scope)
        if value.symbolic is not None:
            reference = value.symbolic
            properties = reference.properties
            if "__dict__" in properties:
                properties = properties[: properties.index("__dict__")]
            return reference.root.node, properties
        if isinstance(node, (ast.Subscript, ast.Attribute)):
            return self._symbolic_mutation_base(node.value, scope, depth + 1)
        if isinstance(node, ast.Name):
            binding = self.syntax.read_binding(node, scope, mutation=True)
            if binding is not None and binding.kind == "alias" and binding.value:
                return self._symbolic_mutation_base(
                    binding.value, binding.scope, depth + 1
                )
        namespace = (
            self._namespace_receiver(node) if isinstance(node, ast.Call) else None
        )
        if namespace is not None and namespace[1] == "vars":
            return self._symbolic_mutation_base(namespace[0], scope, depth + 1)
        return None

    def row(
        self, kind: str, node: ast.AST, value: _Value, name: str | None = None
    ) -> dict[str, object]:
        supports = {tuple(self.range(item).values()) for item in value.support}
        conditions = [*value.conditions]
        if node in self.syntax.type_nodes:
            conditions.append("type-syntax")
        return {
            "kind": kind,
            "name": name,
            "range": self.range(node),
            "scope": self.scope(self.syntax.owners[node]),
            "expression": self.expression(node),
            "qualification": (
                "conditional"
                if conditions and value.qualification != "unknown"
                else value.qualification
            ),
            "target": value.target,
            "literal": value.literal,
            "binding_range": None
            if value.binding is None
            else self.range(value.binding),
            "supporting_ranges": [
                {"start_byte": start, "end_byte": end}
                for start, end in sorted(supports)
            ],
            "conditions": conditions,
            "reasons": list(value.reasons),
            "runtime_target": "not-established",
            "symbolic_reference": self._symbolic_reference(value, conditions),
        }

    def _symbolic_reference(
        self, value: _Value, conditions: list[str]
    ) -> dict[str, object] | None:
        symbolic = value.symbolic
        if symbolic is None:
            return None
        return {
            "root": {
                "kind": symbolic.root.kind,
                "name": symbolic.root.name,
                "range": self.range(symbolic.root.node),
                "scope": self.scope(symbolic.root.scope),
            },
            "properties": list(symbolic.properties),
            "qualification": "unknown"
            if symbolic.reasons
            else "conditional"
            if conditions
            else "qualified",
            "conditions": list(conditions),
            "reasons": list(symbolic.reasons),
            "supporting_ranges": [
                {"start_byte": start, "end_byte": end}
                for start, end in sorted(
                    {tuple(self.range(item).values()) for item in value.support}
                )
            ],
            "runtime_identity": "not-established",
        }

    def _import_rows(self, node: ast.Import | ast.ImportFrom) -> None:
        scope = self.syntax.owners[node]
        for alias in node.names:
            authored = {
                "module": node.module or ""
                if isinstance(node, ast.ImportFrom)
                else alias.name,
                "name": alias.name if isinstance(node, ast.ImportFrom) else None,
                "level": node.level if isinstance(node, ast.ImportFrom) else 0,
                "local_name": None
                if alias.name == "*"
                else alias.asname or alias.name.split(".")[0],
            }
            if alias.name == "*":
                row = self.row(
                    "import-binding", alias, self._unknown("star-import"), "*"
                )
                row["import_syntax"] = authored
                self.rows.append(row)
                continue
            name = alias.asname or alias.name.split(".")[0]
            binding = PythonBinding(name, alias, scope, "import", imported=node)
            value = _Value(
                target=_import_target(binding), binding=alias, support=(alias,)
            )
            active = self.syntax.lookup(name, scope)
            if active is None or active.node is not alias or active.reason is not None:
                value = replace(value, conditions=("binding-may-be-overwritten",))
            row = self.row("import-binding", alias, value, name)
            row["import_syntax"] = authored
            self.rows.append(row)

    def _assignment_rows(self, node: ast.Assign | ast.AnnAssign) -> None:
        if isinstance(node, ast.AnnAssign) and node.value is None:
            return
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        for target in targets:
            if not isinstance(target, ast.Name):
                continue
            value = self._name(target, self.syntax.owners[target], ())
            row = self.row(
                "literal-binding" if value.literal is not None else "alias-binding",
                target,
                value,
                target.id,
            )
            row["expression"] = (
                None if node.value is None else self.expression(node.value)
            )
            self.rows.append(row)

    def _reference_row(self, node: ast.Name | ast.Attribute) -> None:
        if not isinstance(node.ctx, ast.Load):
            if (
                isinstance(node, ast.Attribute)
                and node not in self.syntax.annotation_only_targets
            ):
                self._property_write_row(node)
            return
        value = self.resolve(node, self.syntax.owners[node])
        name = node.id if isinstance(node, ast.Name) else node.attr
        self.rows.append(self.row("reference", node, value, name))

    def _property_write_row(self, node: ast.Attribute) -> None:
        scope = self.syntax.owners[node]
        row = self.row("property-write", node, self.resolve(node, scope), node.attr)
        row.update(
            access_kind="attribute",
            property=node.attr,
            context="delete" if isinstance(node.ctx, ast.Del) else "store",
            receiver=self.row("receiver", node.value, self.resolve(node.value, scope)),
        )
        self.rows.append(row)

    def _call_row(self, node: ast.Call) -> None:
        value = self.resolve(node.func, self.syntax.owners[node])
        if value.target is None and value.literal is not None:
            value = self._unknown("literal-call-target")
        row = self.row("call-site", node, value)
        row["expression"] = self.expression(node.func)
        arguments = sorted((*node.args, *node.keywords), key=_position)
        row.update(
            arguments=[
                self._argument_detail(argument, index)
                for index, argument in enumerate(arguments[:MAX_BINDING_DETAILS])
            ],
            argument_count=len(arguments),
            arguments_completeness="incomplete"
            if len(arguments) > MAX_BINDING_DETAILS
            else "complete",
            arguments_truncation="truncated"
            if len(arguments) > MAX_BINDING_DETAILS
            else "not-truncated",
        )
        self.rows.append(row)
        self._remember_parameter_call(node, value)

    def _remember_parameter_call(self, node: ast.Call, value: _Value) -> None:
        symbolic = value.symbolic
        if symbolic is not None and symbolic.root.kind == "parameter":
            self._parameter_calls.setdefault(symbolic.root.node, []).append(
                (node, value)
            )

    def _conditional_call_rows(
        self, binding: dict[str, object], parameter: ast.arg, value: _Value
    ) -> None:
        if value.qualification != "conditional":
            return
        uses = self._parameter_calls.get(parameter, [])
        if len(uses) > MAX_BINDING_DETAILS:
            raise BindingObservationBound("conditional-parameter-call-use-bound")
        for call, use in uses:
            if len(self.rows) >= MAX_BINDING_RESULTS:
                raise BindingObservationBound("conditional-call-row-bound")
            row = self._conditional_call_row(binding, parameter, value, call, use)
            self.rows.append(row)

    def _conditional_call_value(self, value: _Value, use: _Value) -> _Value:
        symbolic = use.symbolic
        assert symbolic is not None
        if symbolic.reasons:
            return replace(
                self._unknown("conditional-parameter-use-unqualified"),
                reasons=symbolic.reasons,
            )
        candidate = value
        for property_name in symbolic.properties:
            candidate = self._property(candidate, property_name)
        return candidate

    def _conditional_call_row(
        self,
        binding: dict[str, object],
        parameter: ast.arg,
        value: _Value,
        call: ast.Call,
        use: _Value,
    ) -> dict[str, object]:
        candidate = self._conditional_call_value(value, use)
        conditions = tuple(
            dict.fromkeys(
                (
                    *value.conditions,
                    *use.conditions,
                    "conditional-parameter-input",
                    "external-callers-not-observed",
                    "call-site-execution-not-established",
                )
            )
        )
        candidate = self._supported(
            candidate,
            value.support,
            use.support,
            (parameter, call),
        )
        candidate = replace(candidate, conditions=conditions)
        row = self.row("conditional-call-binding", call, candidate)
        row.update(
            expression=self.expression(call.func),
            parameter=binding["parameter"],
            input_binding={
                key: binding[key]
                for key in (
                    "kind",
                    "range",
                    "scope",
                    "qualification",
                    "target",
                    "literal",
                    "conditions",
                    "reasons",
                    "runtime_target",
                )
            },
            input_call=binding.get("call"),
            parameter_use={
                "call_range": self.range(call),
                "callee_range": self.range(call.func),
                "qualification": use.qualification,
                "target": use.target,
                "symbolic_reference": self._symbolic_reference(
                    use, list(use.conditions)
                ),
                "conditions": list(use.conditions),
                "reasons": list(use.reasons),
                "runtime_target": "not-established",
            },
            helper_edges=1 if binding["kind"] == "argument-binding" else 0,
            semantic_coverage="incomplete",
            negative_evidence="not-admissible",
        )
        return row

    def _argument_detail(self, argument: ast.AST, index: int) -> dict[str, object]:
        kind, name, expression = _argument_parts(argument)
        value = self.resolve(expression, self.syntax.owners[expression])
        row = self.row(kind, argument, value, name)
        row.update(index=index, expression=self.expression(expression))
        return row

    def _literal_row(self, node: ast.Constant | ast.JoinedStr) -> None:
        if isinstance(node, ast.Constant) and (
            not isinstance(node.value, str)
            or node in self.syntax.formatted_string_parts
        ):
            return
        value = self.resolve(node, self.syntax.owners[node])
        row = self.row("literal-expression", node, value)
        argument_context = self.syntax.literal_arguments.get(node)
        row["call_argument"] = None
        if argument_context is not None:
            call, argument = argument_context
            kind, name, _expression = _argument_parts(argument)
            row["call_argument"] = {
                "call_range": self.range(call),
                "range": self.range(argument),
                "kind": kind,
                "name": name,
            }
        self.rows.append(row)
        if node in self.syntax.annotation_roots and isinstance(node, ast.Constant):
            self._forward_annotation_rows(node)

    def _forward_annotation_rows(self, node: ast.Constant) -> None:
        """Observe a separate decoded type expression without evaluating it."""
        assert isinstance(node.value, str)
        value = self._literal(node.value, node)
        if value.literal is None:
            self.rows.append(self._forward_annotation_row(node, None, value))
            return
        try:
            expression = ast.parse(value.literal, mode="eval")
        except (SyntaxError, ValueError, RecursionError):
            self.rows.append(
                self._forward_annotation_row(
                    node, None, self._unknown("invalid-forward-annotation")
                )
            )
            return
        nodes = list(ast.walk(expression))
        if len(nodes) > MAX_BINDING_DETAILS:
            raise BindingObservationBound("forward-annotation-node-bound")
        parsed = self._annotation_expressions(nodes, value.literal.encode("utf-8"))
        if len(self.rows) + len(parsed) > MAX_BINDING_RESULTS:
            raise BindingObservationBound("forward-annotation-result-bound")
        for reference, descriptor in parsed:
            self.locate_annotation_reference(reference, node)
            resolved = self.resolve(reference, self.syntax.owners[node])
            self.rows.append(self._forward_annotation_row(node, descriptor, resolved))

    def _annotation_expressions(
        self, nodes: list[ast.AST], raw: bytes
    ) -> list[tuple[ast.Name | ast.Attribute, dict[str, object]]]:
        lines = _line_offsets(raw)
        result: list[tuple[ast.Name | ast.Attribute, dict[str, object]]] = []
        for reference in nodes:
            if not isinstance(reference, (ast.Name, ast.Attribute)):
                continue
            start = lines[reference.lineno - 1] + reference.col_offset
            end = lines[cast(int, reference.end_lineno) - 1] + cast(
                int, reference.end_col_offset
            )
            result.append(
                (
                    reference,
                    {
                        "coordinate_system": "decoded-annotation-utf8-bytes",
                        "range": {"start_byte": start, "end_byte": end},
                        "syntax_type": type(reference).__name__,
                        "name": reference.id
                        if isinstance(reference, ast.Name)
                        else reference.attr,
                        "text": raw[start:end].decode("utf-8"),
                    },
                )
            )
        return result

    @staticmethod
    def locate_annotation_reference(
        reference: ast.AST, container: ast.Constant
    ) -> None:
        # Decoded offsets cannot be treated as source offsets: escapes, prefixes
        # and adjacent literals may change their physical representation.
        # Binding ordering and supporting ranges use the exact source container.
        for child in ast.walk(reference):
            if isinstance(child, ast.expr):
                child.lineno = container.lineno
                child.col_offset = container.col_offset
                child.end_lineno = container.end_lineno
                child.end_col_offset = container.end_col_offset

    def _forward_annotation_row(
        self,
        node: ast.Constant,
        parsed: dict[str, object] | None,
        value: _Value,
    ) -> dict[str, object]:
        value = self._supported(value, value.support, (node,))
        row = self.row("forward-annotation-reference", node, value)
        row.update(
            parsed_expression=parsed,
            annotation={
                "range": self.range(node),
                "decoded_text": self._literal(cast(str, node.value), node).literal,
                "parser": "python-ast-expression",
                "evaluation": "not-performed",
            },
        )
        return row

    def _declaration_row(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef
    ) -> None:
        value = _Value(
            target=self._declaration_target(node, node.name),
            binding=node,
            support=(node,),
        )
        row = self.row("declaration", node, value, node.name)
        row["expression"] = None
        row["declaration_kind"] = (
            "class" if isinstance(node, ast.ClassDef) else "function"
        )
        if isinstance(node, ast.ClassDef):
            bases = []
            for index, base in enumerate(node.bases[:MAX_BINDING_DETAILS]):
                evidence = self.row(
                    "base", base, self.resolve(base, self.syntax.owners[base])
                )
                evidence["index"] = index
                bases.append(evidence)
            row.update(
                bases=bases,
                base_count=len(node.bases),
                bases_completeness="incomplete"
                if len(node.bases) > MAX_BINDING_DETAILS
                else "complete",
                bases_truncation="truncated"
                if len(node.bases) > MAX_BINDING_DETAILS
                else "not-truncated",
            )
        self.rows.append(row)

    def _type_alias_row(self, node: ast.AST) -> None:
        name = getattr(node, "name", None)
        assert isinstance(name, ast.Name)
        value = _Value(
            target=self._declaration_target(node, name.id),
            binding=node,
            support=(node,),
        )
        row = self.row("declaration", node, value, name.id)
        row.update(expression=None, declaration_kind="type-alias")
        self.rows.append(row)

    def _parameter(self, argument: ast.arg, scope: PythonScope) -> dict[str, object]:
        return {
            "name": argument.arg,
            "range": self.range(argument),
            "scope": self.scope(scope),
        }

    def _function_rows(self, node: FunctionNode, scope: PythonScope) -> None:
        for argument in function_parameters(node):
            value = _Value(
                target=self._declaration_target(argument, argument.arg),
                binding=argument,
            )
            row = self.row("declaration", argument, value, argument.arg)
            row.update(
                scope=self.scope(scope),
                parameter=self._parameter(argument, scope),
                expression=None,
                declaration_kind="parameter",
            )
            self.rows.append(row)
        for argument, default in function_defaults(node):
            value = self.resolve(default, scope.defining or self.syntax.root)
            value = replace(value, conditions=(*value.conditions, "default-is-used"))
            row = self.row("default-binding", default, value, argument.arg)
            row.update(
                binding_range=self.range(argument),
                parameter=self._parameter(argument, scope),
            )
            self.rows.append(row)
            self._conditional_call_rows(row, argument, value)

    def _helper_calls(
        self,
    ) -> dict[ast.FunctionDef | ast.AsyncFunctionDef, list[ast.Call]]:
        calls: dict[ast.FunctionDef | ast.AsyncFunctionDef, list[ast.Call]] = {}
        for node in self.syntax.nodes:
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
                continue
            value = self.resolve(node.func, self.syntax.owners[node])
            declaration = value.declaration
            if (
                isinstance(declaration, (ast.FunctionDef, ast.AsyncFunctionDef))
                and self.syntax.owners[declaration] is self.syntax.root
                and value.target is not None
            ):
                calls.setdefault(declaration, []).append(node)
        return calls

    def _argument_rows(
        self,
        node: ast.Call,
        function: ast.FunctionDef | ast.AsyncFunctionDef,
        single: bool,
    ) -> None:
        arguments, reason = _supplied_arguments(node, function)
        scope = self.syntax.function_scopes[function]
        for parameter, expression in arguments:
            value = self.resolve(expression, self.syntax.owners[node])
            if reason is not None or not single:
                value = self._unknown(reason or "multiple-helper-call-sites")
            value = replace(
                value,
                conditions=(
                    *value.conditions,
                    "caller-supplied-value",
                    *(("single-observed-local-call",) if single else ()),
                    "external-callers-not-observed",
                ),
            )
            row = self.row("argument-binding", expression or node, value, parameter.arg)
            row.update(
                binding_range=self.range(parameter),
                parameter=self._parameter(parameter, scope),
                call={"range": self.range(node), "callee_range": self.range(node.func)},
            )
            if expression is None:
                row["expression"] = None
            self.rows.append(row)
            self._conditional_call_rows(row, parameter, value)

    def observe(self) -> list[dict[str, object]]:
        for node in self.syntax.nodes:
            self._node_rows(node)
        for function, scope in self.syntax.function_scopes.items():
            self._function_rows(function, scope)
        for function, calls in self._helper_calls().items():
            for call in calls:
                self._argument_rows(call, function, len(calls) == 1)
        return sorted(
            self.rows,
            key=lambda row: (
                cast(dict[str, int], row["range"])["start_byte"],
                str(row["kind"]),
            ),
        )

    def _node_rows(self, node: ast.AST) -> None:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            self._import_rows(node)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            self._assignment_rows(node)
        elif isinstance(node, (ast.Name, ast.Attribute)):
            self._reference_row(node)
        elif isinstance(node, ast.Call):
            self._call_row(node)
        elif isinstance(node, (ast.Constant, ast.JoinedStr)):
            self._literal_row(node)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            self._declaration_row(node)
        elif isinstance(node, getattr(ast, "TypeAlias", ())):
            self._type_alias_row(node)


def _supplied_arguments(
    call: ast.Call, function: ast.FunctionDef | ast.AsyncFunctionDef
) -> tuple[list[tuple[ast.arg, ast.expr | None]], str | None]:
    parameters = [
        *function.args.posonlyargs,
        *function.args.args,
        *function.args.kwonlyargs,
    ]
    if function.args.vararg is not None or function.args.kwarg is not None:
        return [
            (parameter, None) for parameter in parameters
        ], "variadic-helper-parameters"
    if any(isinstance(arg, ast.Starred) for arg in call.args) or any(
        keyword.arg is None for keyword in call.keywords
    ):
        return [
            (parameter, None) for parameter in parameters
        ], "dynamic-helper-arguments"
    positional = [*function.args.posonlyargs, *function.args.args]
    if len(call.args) > len(positional):
        return [
            (parameter, None) for parameter in parameters
        ], "invalid-helper-arguments"
    provided = {
        parameter.arg: value
        for parameter, value in zip(positional, call.args, strict=False)
    }
    allowed = {
        parameter.arg for parameter in (*function.args.args, *function.args.kwonlyargs)
    }
    keywords = [keyword.arg for keyword in call.keywords]
    if len(keywords) != len(set(keywords)) or any(
        name not in allowed or name in provided for name in keywords
    ):
        return [
            (parameter, None) for parameter in parameters
        ], "invalid-helper-arguments"
    provided.update((str(keyword.arg), keyword.value) for keyword in call.keywords)
    defaults = {parameter.arg for parameter, _value in function_defaults(function)}
    if any(
        parameter.arg not in provided and parameter.arg not in defaults
        for parameter in parameters
    ):
        return [
            (parameter, provided.get(parameter.arg)) for parameter in parameters
        ], "missing-helper-arguments"
    return [
        (parameter, provided[parameter.arg])
        for parameter in parameters
        if parameter.arg in provided
    ], None


def python_bindings(
    tree: ast.Module, raw: bytes, limit: int
) -> tuple[list[dict[str, object]], int]:
    """Qualify the entire bounded syntax scope before projecting result limits."""
    rows = PythonBindings(tree, raw).observe()
    return rows[:limit], len(rows)
