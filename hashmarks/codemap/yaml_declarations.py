"""Selected YAML syntax declarations; never a YAML interpretation authority.

The provider reads explicit ``.yml``/``.yaml`` paths and reports scalar
values at caller-selected dotted key paths, document by document. It does
not evaluate anchors, merges, tags, or expressions, and it never chooses
which of two declarations of the same fact is authoritative. Consumers
compare groups across artifacts themselves.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from hashmarks.paths import normalize_relative_path

from .repository_declaration_contract import MAX_GROUPS
from .repository_declaration_provider import (
    RepositoryDeclarationProviderContext,
    RepositoryDeclarationProviderError,
    RepositoryDeclarationProviderResult,
)

if TYPE_CHECKING:
    from yaml.events import Event

MAX_YAML_PATHS = 16
MAX_YAML_BYTES = 256 * 1024
MAX_YAML_FIELDS = 16
_MAX_YAML_DEPTH = 64


def _node(event: Event, stream: Iterator[Event], depth: int) -> object:
    from yaml import events

    if depth > _MAX_YAML_DEPTH:
        raise ValueError("YAML nesting exceeds the syntax bound")
    if (
        getattr(event, "anchor", None) is not None
        or getattr(event, "tag", None) is not None
    ):
        raise ValueError("YAML anchors, aliases and explicit tags are unsupported")
    if isinstance(event, events.ScalarEvent):
        # The parser decodes YAML quoting, but no implicit resolver turns
        # authored identifiers, dates or yes/no words into native values.
        return event.value
    if isinstance(event, events.MappingStartEvent):
        return _mapping(stream, depth)
    if isinstance(event, events.SequenceStartEvent):
        items = []
        while not isinstance(item := next(stream), events.SequenceEndEvent):
            items.append(_node(item, stream, depth + 1))
        return items
    raise ValueError("unsupported YAML syntax")


def _mapping(stream: Iterator[Event], depth: int) -> dict[str, object]:
    from yaml import events

    mapping: dict[str, object] = {}
    while not isinstance(item := next(stream), events.MappingEndEvent):
        key = _node(item, stream, depth + 1)
        if not isinstance(key, str) or key == "<<" or key in mapping:
            raise ValueError("YAML requires unique scalar keys without merges")
        mapping[key] = _node(next(stream), stream, depth + 1)
    return mapping


def _documents(raw: bytes) -> Iterator[object]:
    try:
        import yaml
    except ImportError as exc:
        raise RepositoryDeclarationProviderError(
            "yaml provider requires PyYAML (install the 'yaml' extra)"
        ) from exc
    try:
        stream = yaml.parse(raw.decode("utf-8"), Loader=yaml.BaseLoader)
        for event in stream:
            if isinstance(event, yaml.events.DocumentStartEvent):
                yield _node(next(stream), stream, 0)
    except (UnicodeError, yaml.YAMLError, RecursionError, OverflowError):
        # Keep parser-provided source excerpts out of errors and tracebacks.
        raise ValueError("yaml manifest is not parseable") from None


def _lookup(document: Mapping[str, object], field: str) -> str | list[str] | None:
    current: object = document
    for part in field.split("."):
        if not isinstance(current, Mapping) or part not in current:
            return None
        current = current[part]
    if isinstance(current, str):
        return current
    if isinstance(current, list) and all(isinstance(item, str) for item in current):
        return list(current)
    return None


def _group(
    path: str, index: int, fields: dict[str, object], *, provider: str
) -> dict[str, object]:
    scope = {
        "manifest_path": path,
        "project_directory": PurePosixPath(path).parent.as_posix(),
        "document_index": index,
    }
    return {
        "group_id": f"{path}#{index}",
        "concept": {"kind": "yaml-declarations"},
        "scope": scope,
        "correspondence": {
            "state": "unresolved",
            "basis": {"producer": provider, "reason": "authored-syntax-only"},
        },
        "declarations": [
            {
                "declaration_id": f"yaml-document-{index}",
                "semantic_role": {"kind": "manifest-declaration"},
                "value_state": "resolved",
                "value": {
                    "document_index": index,
                    "fields": fields,
                    "authority": "authored-yaml-syntax",
                    "native_interpretation": "not-established",
                    "execution": "not-established",
                    "negative_evidence_admissible": False,
                },
                "producer": {"provider": provider, "parser": "pyyaml"},
                "evidence": [{"scope": "member", "path": path}],
            }
        ],
        "coverage": {
            "state": "incomplete",
            "truncation": "complete",
            "expected_declaration_ids": [],
            "scope": scope,
            "provenance": {
                "producer": provider,
                "reason": "selected-supported-fields-only",
            },
        },
    }


@dataclass(frozen=True, slots=True)
class YamlDeclarations:
    """Observe selected scalar text and flat scalar lists in UTF-8 YAML.

    Each dotted field descends mapping keys. Empty selection discloses only
    the document scopes. Unsupported syntax fails the entire observation.
    """

    paths: tuple[str, ...]
    name: str = "yaml-declarations"
    fields: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if (
            not isinstance(self.paths, tuple)
            or not 1 <= len(self.paths) <= MAX_YAML_PATHS
        ):
            raise ValueError("yaml provider requires 1..16 unique exact paths")
        if any(
            not isinstance(path, str)
            or path != path.strip()  # The group ID must survive normalization.
            or normalize_relative_path(path, allow_root=False) != path
            or PurePosixPath(path).suffix not in {".yml", ".yaml"}
            for path in self.paths
        ):
            raise ValueError("yaml provider requires canonical .yml/.yaml paths")
        if len(set(self.paths)) != len(self.paths):
            raise ValueError("yaml provider requires 1..16 unique exact paths")
        if not isinstance(self.fields, tuple) or len(self.fields) > MAX_YAML_FIELDS:
            raise ValueError("yaml selected fields must be unique and bounded")
        if any(
            not isinstance(field, str)
            or any(not part.strip() for part in field.split("."))
            for field in self.fields
        ):
            raise ValueError("yaml selected fields require non-empty dotted names")
        if len(set(self.fields)) != len(self.fields):
            raise ValueError("yaml selected fields must be unique and bounded")

    def detect(self, context: RepositoryDeclarationProviderContext) -> bool:
        return True

    def discover(
        self, context: RepositoryDeclarationProviderContext
    ) -> RepositoryDeclarationProviderResult:
        groups: list[dict[str, object]] = []
        missing: list[str] = []
        documents = 0
        for path in sorted(self.paths):
            if not context.exists(path):
                missing.append(path)
                continue
            raw = context.read_bytes(path, max_bytes=MAX_YAML_BYTES)
            if len(raw) > MAX_YAML_BYTES:
                raise ValueError("yaml manifest exceeds bounded YAML input")
            for index, document in enumerate(_documents(raw)):
                documents += 1
                if documents > MAX_GROUPS:
                    raise ValueError(
                        "YAML document count exceeds the declaration bound"
                    )
                if not isinstance(document, Mapping):
                    continue
                fields: dict[str, object] = {
                    field: value
                    for field in self.fields
                    if (value := _lookup(document, field)) is not None
                }
                groups.append(_group(path, index, fields, provider=self.name))
        return RepositoryDeclarationProviderResult(
            groups=tuple(groups),
            provenance={
                "provider": self.name,
                "semantics": "hashmarks.yaml-syntax.v1",
                "parser": "pyyaml",
                "scalar_representation": "text",
                "file_scope": sorted(self.paths),
                "selected_fields": list(self.fields),
                "missing_selected_paths": missing,
                "coverage": "selected-supported-fields-only",
                "semantic_coverage": "incomplete",
                "native_interpretation": "not-established",
                "execution": "not-performed",
                "negative_evidence_admissible": False,
            },
        )


__all__ = ["MAX_YAML_BYTES", "MAX_YAML_FIELDS", "MAX_YAML_PATHS", "YamlDeclarations"]
