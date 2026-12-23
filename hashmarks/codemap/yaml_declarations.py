"""Selected YAML syntax declarations; never a YAML interpretation authority.

The provider reads explicit ``.yml``/``.yaml`` paths and reports scalar
values at caller-selected dotted key paths, document by document. It does
not evaluate anchors, merges, tags, or expressions, and it never chooses
which of two declarations of the same fact is authoritative. Consumers
compare groups across artifacts themselves.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from hashmarks.paths import normalize_relative_path

from .repository_declaration_provider import (
    RepositoryDeclarationProviderContext,
    RepositoryDeclarationProviderError,
    RepositoryDeclarationProviderResult,
)

MAX_YAML_PATHS = 16
MAX_YAML_BYTES = 256 * 1024
MAX_YAML_FIELDS = 16


def _is_scalar(value: object) -> bool:
    return value is None or isinstance(value, (str, int, float, bool))


def _lookup(document: Mapping[str, Any], field: str) -> tuple[bool, object]:
    current: object = document
    for part in field.split("."):
        if not isinstance(current, Mapping) or part not in current:
            return False, None
        current = current[part]
    if _is_scalar(current):
        return True, current
    if isinstance(current, list) and all(_is_scalar(item) for item in current):
        return True, list(current)
    return False, None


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


@dataclass(frozen=True)
class YamlDeclarations:
    """Read explicit YAML source fields; never choose a provider or policy."""

    paths: tuple[str, ...]
    name: str = "yaml-declarations"
    fields: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not 1 <= len(self.paths) <= MAX_YAML_PATHS or len(set(self.paths)) != len(
            self.paths
        ):
            raise ValueError("yaml provider requires 1..16 unique exact paths")
        if any(
            not isinstance(path, str)
            or normalize_relative_path(path, allow_root=False) != path
            or PurePosixPath(path).suffix not in {".yml", ".yaml"}
            for path in self.paths
        ):
            raise ValueError("yaml provider requires canonical .yml/.yaml paths")
        if len(self.fields) > MAX_YAML_FIELDS or len(set(self.fields)) != len(
            self.fields
        ):
            raise ValueError("yaml selected fields must be unique and bounded")
        if any(
            not isinstance(field, str)
            or not field
            or field.startswith(".")
            or field.endswith(".")
            or ".." in field
            for field in self.fields
        ):
            raise ValueError("yaml selected fields require non-empty dotted names")

    def detect(self, context: RepositoryDeclarationProviderContext) -> bool:
        return True

    def _documents(
        self, context: RepositoryDeclarationProviderContext, path: str
    ) -> list:
        try:
            import yaml
        except ImportError as exc:
            raise RepositoryDeclarationProviderError(
                "yaml provider requires PyYAML (install the 'yaml' extra)"
            ) from exc
        raw = context.read_bytes(path, max_bytes=MAX_YAML_BYTES)
        if len(raw) > MAX_YAML_BYTES:
            raise ValueError("yaml manifest exceeds bounded YAML input")
        try:
            return list(yaml.safe_load_all(raw.decode("utf-8")))
        except (UnicodeDecodeError, yaml.YAMLError) as exc:
            raise ValueError(f"yaml manifest is not parseable: {path}") from exc

    def discover(
        self, context: RepositoryDeclarationProviderContext
    ) -> RepositoryDeclarationProviderResult:
        groups: list[dict[str, object]] = []
        missing: list[str] = []
        for path in sorted(self.paths):
            if not context.exists(path):
                missing.append(path)
                continue
            for index, document in enumerate(self._documents(context, path)):
                if not isinstance(document, Mapping):
                    continue
                fields: dict[str, object] = {}
                for field in self.fields:
                    found, value = _lookup(document, field)
                    if found:
                        fields[field] = value
                groups.append(_group(path, index, fields, provider=self.name))
        return RepositoryDeclarationProviderResult(
            groups=tuple(groups),
            provenance={
                "provider": self.name,
                "semantics": "hashmarks.yaml-syntax.v1",
                "parser": "pyyaml",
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
