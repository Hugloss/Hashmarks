"""Local receiver checks over bounded indexed function spans."""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal
from weakref import ref

from hashmarks.python_ast_cache import (
    note_receiver,
    note_receiver_group,
    observe_parse_origin,
    parse_python_ast,
)
from hashmarks.python_parse_inputs import ReceiverFallback

from .python_exports import _arguments_bind, _binding_writes, python_body_call_scope
from .structural_locality_model import locality_coordinate

if TYPE_CHECKING:
    from hashmarks.python_ast_cache import PythonSourceSnapshot

    from .import_resolution import RepositoryImports


def note_module_receiver(kind: str, *, local: bool = False) -> None:
    if kind == "module":
        note_receiver("imported_module")
    elif kind == "reexport":
        note_receiver("imported_member")
    elif kind == "local":
        note_receiver("module_binding")
    elif kind in {"star", "ambiguous"}:
        note_receiver("ambiguous")
    else:
        note_receiver("local_binding" if local else "unresolved")


def note_scope(target: str, scope: str) -> None:
    root, sep, _ = target.partition(".")
    if not sep:
        note_receiver("bare")
    elif root == "self":
        note_receiver("self")
    elif root == "cls":
        note_receiver("cls")
    elif scope == "local":
        note_receiver("expression_local")
    elif scope == "uncertain":
        note_receiver("ambiguous")


_Call = tuple[str, str, int]
_Kind = Literal["local_binding", "parameter"]
_Function = ast.FunctionDef | ast.AsyncFunctionDef
_MAX_CALLS = 8
# For larger groups require the half-file budget to fit the 16 KiB
# window. Avoid speculative syntax on large, repeatedly queried modules.
_MAX_LARGE_GROUP_BYTES = 2 * 16384


@dataclass
class ReceiverGroup:
    """One path in the selected caller prefix. Never retain a tree or a file."""

    calls: list[_Call] = field(default_factory=list)
    disjoint: bool = False
    reason: ReceiverFallback = "reference_limit"
    snapshot: ref[PythonSourceSnapshot] | None = None
    proofs: dict[_Call, _Kind] = field(default_factory=dict)

    @property
    def large(self) -> bool:
        return len(self.calls) > 4


def receiver_groups(refs: list[dict[str, object]]) -> dict[str, ReceiverGroup]:
    groups: dict[str, ReceiverGroup] = {}
    for row in refs:
        path = str(row["path"])
        if path not in groups:
            groups[path] = ReceiverGroup()
        calls = groups[path].calls
        if len(calls) <= _MAX_CALLS:
            calls.append(
                (
                    str(row.get("source") or ""),
                    str(row.get("target") or "").strip(),
                    locality_coordinate(row.get("line") or 0),
                )
            )
    return groups


def local_receiver(
    imports: RepositoryImports,
    path: str,
    source: PythonSourceSnapshot,
    call: _Call,
    group: ReceiverGroup,
) -> _Kind | None:
    if not group.calls or len(group.calls) > _MAX_CALLS:
        return None
    if not path.endswith(".py") or not imports._indexed_python_source(path, source):
        group.reason = "indexed_source"
        return None
    if group.snapshot is None:
        reason = _prepare_group(imports, path, source, group)
        if reason is not None:
            group.reason = reason
            return None
    if group.snapshot is not None:
        if group.snapshot() is source:
            return group.proofs.get(call)
        group.reason = "source_changed"
    return None


def _prepare_group(
    imports: RepositoryImports,
    path: str,
    source: PythonSourceSnapshot,
    group: ReceiverGroup,
) -> ReceiverFallback | None:
    reason: ReceiverFallback | None
    if group.large and source.size_bytes > _MAX_LARGE_GROUP_BYTES:
        reason = "large_group_source"
    else:
        reason = _prepare(imports, path, source, group)
    if group.large:
        note_receiver_group(
            reason,
            len(group.calls),
            len({item[0] for item in group.calls}),
            source.size_bytes,
        )
    return reason


def _prepare(
    imports: RepositoryImports,
    path: str,
    source: PythonSourceSnapshot,
    group: ReceiverGroup,
) -> ReceiverFallback | None:
    spans: dict[str, tuple[int, int]] = {}
    for owner, target, _ in group.calls:
        root, sep, _ = target.partition(".")
        if (
            not sep
            or not owner.isidentifier()
            or root in {"self", "cls"}
            or not root.isidentifier()
        ):
            return "unsupported_owner"
    owners = list(dict.fromkeys(call[0] for call in group.calls))
    candidates = imports.store.visible_owner_candidates(path, owners)
    for owner in owners:
        rows = candidates[owner]
        if (
            len(rows) != 1
            or rows[0]["qualname"] != owner
            or rows[0]["kind"] != "function"
        ):
            return "owner_lookup"
        spans[owner] = rows[0]["start_line"], rows[0]["end_line"]
    for owner, _, line in group.calls:
        start, end = spans[owner]
        if not start <= line <= end:
            return "owner_lookup"
    return _slice(source, group, spans)


def _slice(
    source: PythonSourceSnapshot,
    group: ReceiverGroup,
    spans: dict[str, tuple[int, int]],
) -> ReceiverFallback | None:
    parts, reason = source.function_sources(sorted(spans.values()), share=group.large)
    if reason:
        return reason
    proofs: dict[_Call, _Kind] = {}
    separate = len(parts) > 1
    for start, end, text in parts:
        calls = [call for call in group.calls if start <= call[2] <= end]
        if not text.startswith(("def ", "async def ")):
            return "function_shape"
        if any(text.count(target.partition(".")[0]) < 2 for _, target, _ in calls):
            return "receiver_spelling"
        failure = _prove(calls, spans, start, text, separate, proofs)
        if failure:
            return failure
    # Publish only after every requested occurrence has qualified.
    if not all(call in proofs for call in group.calls):
        return "binding_unproven"
    group.proofs = proofs
    group.disjoint = separate
    group.snapshot = ref(source)
    return None


def _prove(
    calls: list[_Call],
    spans: dict[str, tuple[int, int]],
    start: int,
    text: str,
    separate: bool,
    proofs: dict[_Call, _Kind],
) -> ReceiverFallback | None:
    try:
        with observe_parse_origin(
            "receiver_disjoint" if separate else "receiver_function"
        ):
            tree = parse_python_ast(text, retain_on_miss=False)
    except (SyntaxError, ValueError, RecursionError):
        return "function_shape"
    functions = {
        fn.name: fn
        for fn in tree.body
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
        and fn.end_lineno
        and spans.get(fn.name) == (start + fn.lineno - 1, start + fn.end_lineno - 1)
    }
    for call in calls:
        owner, target, line = call
        fn = functions.get(owner)
        if fn is None:
            return "function_shape"
        root = target.partition(".")[0]
        if _import_may_bind(fn, root):
            return "import_binding"
        if python_body_call_scope(fn.body, root, line - start + 1) != "outer":
            return "expression_scope"
        if _arguments_bind(fn.args, root):
            proofs[call] = "parameter"
        elif any(root in _binding_writes(stmt) for stmt in fn.body):
            proofs[call] = "local_binding"
        else:
            return "binding_unproven"
    return None


def _import_may_bind(fn: _Function, root: str) -> bool:
    # The full resolver only inspects imports when a direct import exists.
    # In that case also check conditional and nested aliases conservatively.
    if not any(isinstance(n, (ast.Import, ast.ImportFrom)) for n in fn.body):
        return False
    return any(
        alias.name == "*" or (alias.asname or alias.name.split(".")[0]) == root
        for node in ast.walk(fn)
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in node.names
    )
