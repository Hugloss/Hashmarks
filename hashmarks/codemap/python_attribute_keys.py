"""Possible composed getattr keys from admitted source and indexed imports."""

from __future__ import annotations

import ast
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from hashmarks.python_ast_cache import parse_python_ast

from .python_bindings import PythonBindings
from .source_line_correspondence import source_context_excerpt

if TYPE_CHECKING:
    from .structural_locality import RepositoryStructure
    from .structural_locality_model import LocalityNode

_TokenKinds = Mapping[int, Sequence[tuple[int, int, str]]]


def _column(line: str, offset: int) -> int:
    """AST columns count UTF-8 bytes. Physical locators count code points."""
    return len(line.encode("utf-8")[:offset].decode("utf-8")) + 1


def _composed(key: ast.expr, lines: list[str], tokens: _TokenKinds) -> bool:
    if isinstance(key, ast.BinOp):
        # The binding owner can also follow values assigned to names. Here
        # only literal operands authored directly in the argument qualify.
        return all(
            isinstance(part, (ast.Constant, ast.BinOp, ast.Add))
            for part in ast.walk(key)
        )
    if not isinstance(key, ast.Constant) or key.end_col_offset is None:
        return False
    # Python folds adjacent string tokens into a single Constant. Distinguish
    # those from a single authored literal, including an escaped spelling.
    line = lines[key.lineno - 1]
    left = _column(line, key.col_offset) - 1
    return any(
        kind == "string-literal"
        and start == left
        and (
            key.end_lineno != key.lineno or end < _column(line, key.end_col_offset) - 1
        )
        for start, end, kind in tokens.get(key.lineno, ())
    )


def _excerpt(lines: list[str], line: int, column: int) -> dict[str, object]:
    row = next(
        item
        for item in source_context_excerpt(
            lines, line=line, column=column, literal_length=0
        )
        if item["role"] == "match"
    )
    return {
        "line": line,
        "text": row["text"],
        **(
            {"truncated_left": True, "start_column": row["start_column"]}
            if row["truncated_left"]
            else {}
        ),
        **({"truncated_right": True} if row["truncated_right"] else {}),
    }


def _location(
    call: ast.Call, lines: list[str], member: Mapping[str, object], *, context: bool
) -> dict[str, object]:
    line = call.func.lineno
    column = _column(lines[line - 1], call.func.col_offset)
    row: dict[str, object] = {
        "kind": "composed-attribute-key",
        "path": member["path"],
        "line": line,
        "column": column,
    }
    if context:
        key = call.args[1]
        end = key.end_lineno or key.lineno
        anchors = {line: column}
        anchors.setdefault(key.lineno, _column(lines[key.lineno - 1], key.col_offset))
        anchors.setdefault(end, _column(lines[end - 1], key.end_col_offset or 0))
        omitted = end - line + 1 - len(anchors)
        row["line_context"] = {
            "member_revision": member["member_revision"],
            "lines": [
                _excerpt(lines, number, start) for number, start in anchors.items()
            ],
            **({"omitted_line_count": omitted} if omitted else {}),
        }
    return row


@dataclass(slots=True)
class PythonAttributeKeys:
    """A positive-only syntax sample. Never contributes to literal counts."""

    module: str
    name: str
    sites: dict[str, Counter[int]]
    context: bool
    limit: int
    bounded: bool
    additional: set[str] = field(default_factory=set)
    shown: list[dict[str, object]] = field(default_factory=list)
    omitted: int = 0

    def _matches(self, bindings: PythonBindings, call: ast.Call) -> bool:
        scope = bindings.syntax.owners[call]
        receiver, key = call.args[:2]
        if not isinstance(receiver, (ast.Name, ast.Attribute)):
            return False
        origin = bindings.resolve(receiver, scope)
        imported = origin.qualified_absolute_import
        if not imported or not isinstance(origin.binding, ast.alias):
            return False
        return (
            ".".join((imported[0], *imported[1])) == self.module
            and (
                origin.binding.name == self.module
                or (
                    isinstance(receiver, ast.Name)
                    and origin.imported_declaration() == self.module
                )
            )
            and bindings.builtin_path(call.func) == ("getattr",)
            and bindings.resolve(key, scope).literal == self.name
            and bindings.import_member_write(self.module, (self.name,)) is None
        )

    def observe(
        self, member: Mapping[str, object], raw: bytes, text: str, tokens: _TokenKinds
    ) -> None:
        path = str(member["path"])
        if (
            path not in self.sites
            or member.get("index_state") != "indexed"
            or raw.count(b"\r") != raw.count(b"\r\n")
        ):
            return
        try:
            bindings = PythonBindings(parse_python_ast(raw, filename=path), raw)
        except (RecursionError, SyntaxError, UnicodeError, ValueError):
            # Includes the syntax owner's binding observation bound.
            return
        lines = text.split("\n")
        for call in bindings.syntax.nodes:
            if not (
                isinstance(call, ast.Call)
                and isinstance(call.func, ast.Name)
                and call.func.id == "getattr"
                and self.sites[path][call.func.lineno] > 0
                and len(call.args) in (2, 3)
                and not isinstance(call.args[-1], ast.Starred)
                and not call.keywords
            ):
                continue
            # A line can have multiple calls. One index nomination never
            # licenses unbounded extra expressions on that physical line.
            self.sites[path][call.func.lineno] -= 1
            if _composed(call.args[1], lines, tokens) and self._matches(bindings, call):
                if len(self.shown) < self.limit:
                    self.shown.append(
                        _location(call, lines, member, context=self.context)
                    )
                else:
                    self.omitted += 1

    def group(self) -> dict[str, object]:
        return {
            "basis": "literal composition in getattr on an imported module, runtime binding unknown",
            "shown": self.shown,
            "omitted": self.omitted,
            "candidate_bound_reached": self.bounded,
            "unobserved_match_count": "unknown",
        }


def attribute_key_candidates(
    structure: RepositoryStructure,
    node: LocalityNode,
    ref_limit: int,
    *,
    context: bool,
    limit: int,
) -> PythonAttributeKeys | None:
    """Intersect bounded module imports and getattr calls before reading source."""
    path = node["path"]
    if not path.endswith(".py") or node["name"] != node["qualname"]:
        return None
    target = structure.reads.file_row(path)
    module = str(target.get("module_name") or "") if target else ""
    if not module:
        return None
    refs = structure.reads.refs_many([module], limit_per_target=ref_limit + 1)[module]
    imports = {
        str(row["path"])
        for row in refs[:ref_limit]
        if row["kind"] == "import"
        and row["target"] == module
        and row["evidence_visibility"] == "source"
        and str(row["path"]).endswith(".py")
    }
    if not imports or structure.reads.module_paths(module) != [path]:
        return None
    calls = structure.store.refs_many_for_paths(
        ["getattr"], imports, limit_per_target=ref_limit + 1
    )["getattr"]
    sites: dict[str, Counter[int]] = {}
    for row in calls[:ref_limit]:
        if (
            row["kind"] == "call"
            and row["target"] == "getattr"
            and row["evidence_visibility"] == "source"
        ):
            sites.setdefault(str(row["path"]), Counter())[int(row["line"])] += 1
    if not sites:
        return None
    return PythonAttributeKeys(
        module,
        node["name"],
        sites,
        context,
        limit,
        max(len(refs), len(calls)) > ref_limit,
    )
