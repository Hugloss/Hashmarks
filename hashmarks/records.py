"""Shared persistence records below CodeMap and storage.

These values are the single defining owner for the data both sides exchange.
They carry no parsing, derivation, resolution or storage behavior, and they
never import CodeMap or storage modules.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

CODEMAP_SCHEMA = "hashmarks.codemap.v1"
DERIVED_GRAPH_SCHEMA = "hashmarks.codemap-derived-graph.v1"
DERIVED_NODE_SCHEMA = "hashmarks.codemap-derived-node.v1"
DERIVED_PRODUCER = "hashmarks.codemap-derived.v1"


def qualified_symbol_span(
    start: object, end: object, *, line_count: int | None = None
) -> tuple[int, int] | None:
    """Require native, ordered line numbers. Unknown file length supplies no EOF proof."""
    if type(start) is not int or type(end) is not int or not 1 <= start <= end:
        return None
    if line_count is not None and end > line_count:
        return None
    return start, end


class EvidenceVisibility(str, Enum):
    DENY = "deny"
    OUTLINE = "outline"
    SOURCE = "source"


@dataclass(frozen=True)
class SymbolRecord:
    name: str
    qualname: str
    kind: str
    signature: str
    start_line: int
    end_line: int
    signature_tokens: int
    body_tokens: int
    parent: str | None = None
    start_byte_column: int | None = None
    end_byte_column: int | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "qualname": self.qualname,
            "kind": self.kind,
            "signature": self.signature,
            "lines": [self.start_line, self.end_line],
            "signature_tokens": self.signature_tokens,
            "body_tokens": self.body_tokens,
            "parent": self.parent,
            **(
                {
                    "start_byte_column": self.start_byte_column,
                    "end_byte_column": self.end_byte_column,
                }
                if self.start_byte_column is not None
                or self.end_byte_column is not None
                else {}
            ),
        }


@dataclass(frozen=True)
class EdgeRecord:
    source: str | None
    kind: str
    target: str
    line: int | None = None
    confidence: str = "static"

    def as_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "kind": self.kind,
            "target": self.target,
            "line": self.line,
            "confidence": self.confidence,
        }


@dataclass(frozen=True, slots=True)
class LexicalRecord:
    token: str
    line: int

    def as_dict(self) -> dict[str, Any]:
        return {"token": self.token, "line": self.line}


@dataclass(frozen=True, slots=True)
class ArtifactBinding:
    """Identity fields from an existing decode, insufficient for publication."""

    artifact_key: str
    file_digest: str
    language: str
    parser: str

    def payload_chars(self) -> int:
        return (
            len(self.artifact_key)
            + len(self.file_digest)
            + len(self.language)
            + len(self.parser)
        )


@dataclass(frozen=True)
class ParsedArtifact:
    artifact_key: str
    file_digest: str
    language: str
    parser: str
    full_tokens: int
    outline: str
    symbols: tuple[SymbolRecord, ...] = ()
    edges: tuple[EdgeRecord, ...] = ()
    lexical: tuple[LexicalRecord, ...] = ()
    parse_error: str | None = None

    def binding(self) -> ArtifactBinding:
        return ArtifactBinding(
            self.artifact_key, self.file_digest, self.language, self.parser
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema": CODEMAP_SCHEMA,
            "artifact_key": self.artifact_key,
            "file_digest": self.file_digest,
            "language": self.language,
            "parser": self.parser,
            "full_tokens": self.full_tokens,
            "outline": self.outline,
            "symbols": [value.as_dict() for value in self.symbols],
            "edges": [value.as_dict() for value in self.edges],
            "lexical": [value.as_dict() for value in self.lexical],
            "parse_error": self.parse_error,
        }


@dataclass(frozen=True)
class DerivedNode:
    path: str
    kind: str
    identity: str
    dependencies: tuple[str, ...]
    input_identities: tuple[str, ...]
    producer: str = DERIVED_PRODUCER

    @property
    def node_id(self) -> str:
        return f"{self.path}::{self.kind}"

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema": DERIVED_NODE_SCHEMA,
            "node_id": self.node_id,
            "path": self.path,
            "kind": self.kind,
            "identity": self.identity,
            "dependencies": list(self.dependencies),
            "input_identities": list(self.input_identities),
            "producer": self.producer,
        }


@dataclass(frozen=True, slots=True)
class SymbolPublicationBasis:
    """Prior source address under the current parser, not a reuse decision."""

    artifact_key: str
    content_identity: str


@dataclass(frozen=True, slots=True)
class DerivedFileNodes:
    """Keep the exact input with its projections until publication, never on disk."""

    artifact: ParsedArtifact
    values: tuple[DerivedNode, DerivedNode, DerivedNode, DerivedNode, DerivedNode]
    symbol_basis: SymbolPublicationBasis | None = None

    def __iter__(self) -> Iterator[DerivedNode]:
        return iter(self.values)


@dataclass(frozen=True)
class ProjectNode:
    project_id: str
    kind: str
    root: str
    manifest: str
    producer: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ProjectEdge:
    source: str
    target: str
    kind: str
    confidence: str
    producer: str


@dataclass(frozen=True)
class NativeFileEdge:
    source: str
    target: str
    kind: str
    confidence: str
    producer: str
    specifier: str | None = None
