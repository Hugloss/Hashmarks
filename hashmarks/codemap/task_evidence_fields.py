"""Task-local disclosure of already qualified Python field declarations."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from hashmarks.records import EvidenceVisibility

from .model import symbol_occurrence_parts
from .query_primitives import _TASK_STOPWORDS, _WORD_RE, _query_terms
from .repository_declaration_provider import RepositoryDeclarationProviderError
from .static_python_backend_declarations import StaticPythonBackendDeclarations

if TYPE_CHECKING:
    from .repository_tasks import RepositoryTasks
    from .task_evidence_types import TaskEvidenceDraft


@dataclass(frozen=True)
class _FieldTarget:
    selector: str
    path: str
    class_line: int
    field: str
    supporting_paths: tuple[str, ...]


def _unavailable_field(selector: str, reason: str) -> dict[str, object]:
    return {
        "state": "unavailable",
        "scope": "qualified-python-class-declared-fields",
        "selector": selector,
        "reason": reason,
        "coverage": "incomplete",
        "ownership_authority": False,
        "negative_evidence_admissible": False,
    }


def _field_groups(discovery: Mapping[str, object]) -> list[dict[str, object]]:
    declarations = cast("Mapping[str, object]", discovery["declarations"])
    groups = cast("list[dict[str, object]]", declarations["groups"])
    rows = []
    for group in groups:
        for declaration in cast("list[dict[str, object]]", group["declarations"]):
            value = cast("Mapping[str, object]", declaration["value"])
            if not value.get("fields"):
                continue
            rows.append(
                {
                    "scope": group["scope"],
                    "coverage": group["coverage"],
                    "correspondence": group["correspondence"],
                    "absence": group["absence"],
                    "value": value,
                    "value_state": declaration["value_state"],
                    "semantic_value_authority": declaration["semantic_value_authority"],
                    "evidence_state": declaration["evidence_state"],
                    "producer": declaration["producer"],
                }
            )
    return sorted(
        rows,
        key=lambda row: cast("Mapping[str, int]", row["scope"])["class_line"],
    )


def _qualified_field_query(task: str) -> tuple[set[str], str]:
    """Separate whole dotted Python spellings from independently requested words."""
    words = "".join(
        ch if ch == "." or ("_" + ch).isidentifier() else " " for ch in task
    ).split()
    dotted: set[str] = set()
    bare: list[str] = []
    for word in words:
        # A trailing period may end a sentence. A leading dot can instead
        # continue a computed receiver, as in items[0].Client.timeout.
        word = word.rstrip(".")
        if "." in word and all(part.isidentifier() for part in word.split(".")):
            dotted.add(unicodedata.normalize("NFKC", word))
        else:
            bare.append(word)
    return dotted, " ".join(bare)


def _lexical_field_matches(
    fields: list[tuple[int, int, str]], task: str
) -> list[tuple[int, int]]:
    terms = set(_query_terms(task)) - _TASK_STOPWORDS
    literal_names = set(_WORD_RE.findall(task)) - _TASK_STOPWORDS
    exact: list[tuple[int, int]] = []
    partial: list[tuple[int, int]] = []
    for group, index, name in fields:
        if name in literal_names:
            exact.append((group, index))
        elif terms.intersection(_query_terms(name)):
            partial.append((group, index))
    return exact + partial


def _field_positions(groups: list[dict[str, object]]) -> list[tuple[int, int, str]]:
    return [
        (group_index, field_index, str(field["name"]))
        for group_index, group in enumerate(groups)
        for field_index, field in enumerate(
            cast(
                "list[dict[str, object]]",
                cast("Mapping[str, object]", group["value"])["fields"],
            )
        )
    ]


def _qualified_field_matches(
    groups: list[dict[str, object]],
    fields: list[tuple[int, int, str]],
    symbols: Sequence[Mapping[str, object]],
    dotted: set[str],
) -> list[tuple[int, int]]:
    classes = {
        (row["name"], row["start_line"]): symbol_occurrence_parts(str(row["qualname"]))[
            0
        ]
        for row in symbols
        if row["kind"] == "class"
    }
    scopes = [cast("Mapping[str, object]", group["scope"]) for group in groups]
    owners = [
        classes.get((scope["class_name_syntax"], scope["class_line"]))
        for scope in scopes
    ]
    return [
        (group, index)
        for group, index, name in fields
        if owners[group] is not None and f"{owners[group]}.{name}" in dotted
    ]


def _select_field_groups(
    groups: list[dict[str, object]],
    fields: list[tuple[int, int, str]],
    task: str,
    qualified: list[tuple[int, int]],
) -> tuple[list[dict[str, object]], dict[str, object]]:
    """Match declarations before applying the group and field display limits."""
    matches = list(dict.fromkeys([*qualified, *_lexical_field_matches(fields, task)]))
    ordered_groups = dict.fromkeys(group for group, _ in matches)
    if not qualified:
        ordered_groups.update(dict.fromkeys(range(len(groups))))
    group_indexes = sorted(list(ordered_groups)[:3])
    retained = [groups[i] for i in group_indexes]
    projected_group = {original: index for index, original in enumerate(group_indexes)}
    selected = matches or [(group, index) for group, index, _ in fields]
    return retained, {
        "basis": "qualified-class-field-then-literal-field-name-and-terms"
        if qualified
        else "literal-field-name-then-terms-else-source-order",
        "selection_authority": False,
        "bound": 3,
        "matched": len(matches),
        "fields": [
            [projected_group[group], index] for group, index in sorted(selected[:3])
        ],
    }


class TaskEvidenceFieldsMixin:
    def _field_visible(self, path: str) -> bool:
        if TYPE_CHECKING:
            self = cast("RepositoryTasks", self)
        return (
            path.endswith(".py")
            and self._task_evidence_visibility(path) is EvidenceVisibility.SOURCE
            and self.files.decide(path).evidence_visibility is EvidenceVisibility.SOURCE
            and self.index.is_current(path)
        )

    def _field_selector_origin(
        self, path: str, selector: str, owner: str
    ) -> _FieldTarget | None:
        """Only one qualified class occurrence may identify a declaration group."""
        if TYPE_CHECKING:
            self = cast("RepositoryTasks", self)
        field = selector.rpartition(".")[2]
        origin = self.imports.python_class_field_origin(path, owner, field)
        if origin is None:
            return None
        member, qualname, supporting = origin
        row = self.store.symbol_at(member, qualname)
        if row is None or row.get("kind") != "class":
            return None
        return _FieldTarget(selector, member, int(row["start_line"]), field, supporting)

    def _nonlocal_field_owner(self, path: str, selector: str) -> str | None:
        """Preserve ordinary lexical disclosure unless a qualified binding is needed."""
        if TYPE_CHECKING:
            self = cast("RepositoryTasks", self)
        owner = selector.rpartition(".")[0]
        member = self.reads.file_row(path)
        if member and (module := member["module_name"]):
            owner = owner.removeprefix(f"{module}.")
        root = owner.split(".")[0]
        binding = self.imports._python_export_observation(path, root)
        if binding.declaration is not None:
            return None
        if binding.kind == "unknown" and "." not in owner:
            return None
        return owner

    def _supporting_field_members(
        self, target: _FieldTarget, revision: object
    ) -> list[dict[str, object]] | None:
        if TYPE_CHECKING:
            self = cast("RepositoryTasks", self)
        members = []
        for witness in target.supporting_paths:
            member, _ = self.source.member(witness, verify_indexed_revision=True)
            if (
                member.get("state") != "known-present"
                or member.get("evidence_visibility") != "source"
                or member.get("index_state") != "indexed"
                or (witness == target.path and member["member_revision"] != revision)
            ):
                return None
            members.append(member)
        return members

    def _qualified_field_context(
        self, path: str, selector: str, owner: str, *, explicit: bool
    ) -> dict[str, object] | None:
        target = self._field_selector_origin(path, selector, owner)
        if target is None or not self._field_visible(target.path):
            return (
                _unavailable_field(selector, "unqualified-class-binding")
                if explicit
                else None
            )
        context = self._task_evidence_field_declarations(
            target.path, selector, target=target
        )
        if not context:
            return (
                _unavailable_field(selector, "field-not-established")
                if explicit
                else None
            )
        if context["state"] != "observed":
            return _unavailable_field(selector, str(context["reason"]))
        members = self._supporting_field_members(target, context["source_revision"])
        if members is None:
            return _unavailable_field(selector, "unqualified-import-evidence")
        return {
            **context,
            "scope": "imported-python-class-declared-fields"
            if target.path != path
            else "module-qualified-python-class-declared-fields",
            "declaration_path": target.path,
            "selector": target.selector,
            "supporting_source_members": members,
        }

    def _task_evidence_field_declarations(
        self, path: str, task: str, *, target: _FieldTarget | None = None
    ) -> dict[str, object] | None:
        """Reuse the declaration owner; do not parse or interpret field syntax."""
        if TYPE_CHECKING:
            self = cast("RepositoryTasks", self)
        qualification: dict[str, object] = {
            "scope": "explicit-python-file-declared-fields",
            "ownership_authority": False,
            "negative_evidence_admissible": False,
            "coverage": "incomplete",
            "bound": 3,
        }
        provider = StaticPythonBackendDeclarations(
            paths=(path,),
            include_model_fields=False,
            include_environment_reads=False,
            include_class_fields=True,
        )
        try:
            discovery = self.declarations.discover([provider])
        except RepositoryDeclarationProviderError:
            # Optional disclosure cannot turn a provider failure into absence.
            # No partial groups or exception text enter the task packet.
            return {
                **qualification,
                "state": "unavailable",
                "reason": "declaration-provider-failed",
            }
        providers = cast("list[dict[str, object]]", discovery["providers"])
        inputs = cast("list[dict[str, object]]", providers[0]["inputs"])
        groups = _field_groups(discovery)
        if not groups:
            return None
        if target is not None:
            fields = _field_positions(groups)
            qualified = [
                (g, i)
                for g, i, name in fields
                if name == target.field
                and cast("Mapping[str, object]", groups[g]["scope"])["class_line"]
                == target.class_line
            ]
            if not qualified:
                return None
            retained, selection = _select_field_groups(groups, fields, "", qualified)
        else:
            retained, selection = self._task_evidence_select_fields(
                path, task, groups, inputs[0]["member_revision"]
            )
        return {
            **qualification,
            "state": "observed",
            "repository": discovery["repository"],
            "source_revision": inputs[0]["member_revision"],
            "provider": providers[0]["provenance"],
            "discovery_identity": discovery["observation_identity"],
            "observed": len(groups),
            "returned": len(retained),
            "omitted": len(groups) - len(retained),
            "groups": retained,
            "initial_field_selection": selection,
        }

    def _task_evidence_select_fields(
        self, path: str, task: str, groups: list[dict[str, object]], revision: object
    ) -> tuple[list[dict[str, object]], dict[str, object]]:
        """Use an indexed class spelling only for the same revision as the declaration."""
        if TYPE_CHECKING:
            self = cast("RepositoryTasks", self)
        query = self._field_query(path, task)
        fields = _field_positions(groups)
        qualified = []
        dotted, bare = _qualified_field_query(query) if "." in query else (set(), query)
        if dotted:
            member = self.reads.file_row(path)
            if member is not None and member["file_digest"] == revision:
                if module := member["module_name"]:
                    prefix = f"{module}."
                    dotted |= {
                        name.removeprefix(prefix)
                        for name in dotted
                        if name.startswith(prefix)
                    }
                qualified = _qualified_field_matches(
                    groups, fields, self.reads.symbols_for_path(path), dotted
                )
        return _select_field_groups(
            groups, fields, bare if qualified else query, qualified
        )

    def _field_query(self, path: str, task: str) -> str:
        if TYPE_CHECKING:
            self = cast("RepositoryTasks", self)
        return re.sub(
            rf"(?<![\w.]){re.escape(path)}(?!\w|\.\w)",
            " ",
            self._task_evidence_retrieval_query(task),
        )

    def _explicit_field_context(self, path: str, task: str) -> dict[str, object] | None:
        if TYPE_CHECKING:
            self = cast("RepositoryTasks", self)
        query = self._field_query(path, task)
        dotted, _ = _qualified_field_query(query)
        if len(dotted) > 1:
            # Local lexical requests share the existing provider and its bounds.
            # Never collapse a mix of files to arbitrary same-name local fields.
            local = {
                symbol_occurrence_parts(str(row["qualname"]))[0]
                for row in self.reads.symbols_for_path(path)
                if row["kind"] == "class"
            }
            member = self.reads.file_row(path)
            if member and (module := member["module_name"]):
                local |= {f"{module}.{name}" for name in local}
            for selector in sorted(dotted):
                if selector.rpartition(".")[0] not in local:
                    return _unavailable_field(selector, "mixed-field-scopes")
        elif dotted:
            selector = next(iter(dotted))
            if owner := self._nonlocal_field_owner(path, selector):
                return self._qualified_field_context(
                    path, selector, owner, explicit=True
                )
        return self._task_evidence_field_declarations(path, task)

    def _task_evidence_attach_field_declarations(
        self, packet: TaskEvidenceDraft
    ) -> None:
        if TYPE_CHECKING:
            self = cast("RepositoryTasks", self)
        target = packet["explicit_target"]
        path = target["path"]
        scoped: tuple[str, str] | None = None
        rows = packet["retrieval"]["results"]
        if target["basis"] != "literal-path":
            if "." not in packet["task"]:
                return
            dotted, _ = _qualified_field_query(
                self._task_evidence_retrieval_query(packet["task"])
            )
            if len(dotted) != 1 or (selector := next(iter(dotted))).count(".") < 2:
                return
            module, owner, _ = selector.rsplit(".", 2)
            paths = self.reads.module_paths(module)
            path = paths[0] if len(paths) == 1 else None
            scoped = selector, owner
            rows = rows[:3]
        row = next((row for row in rows if row["path"] == path), None)
        if row is None or not path or not self._field_visible(path):
            return
        context = (
            self._explicit_field_context(path, packet["task"])
            if scoped is None
            else self._qualified_field_context(path, *scoped, explicit=False)
        )
        if context is not None and self.index.is_current(path):
            row["field_declarations"] = context
