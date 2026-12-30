from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING

from hashmarks.records import DerivedFileNodes, DerivedNode

if TYPE_CHECKING:
    from hashmarks.records import ParsedArtifact, SymbolPublicationBasis


def _identity(domain: str, value: object) -> str:
    payload = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return (
        "sha256:" + hashlib.sha256(domain.encode("utf-8") + b"\0" + payload).hexdigest()
    )


def content_identity(file_digest: str, language: str, parser: str) -> str:
    return _identity(
        "hashmarks.codemap-derived.content.v1",
        {"file_digest": file_digest, "language": language, "parser": parser},
    )


def derive_file_nodes(
    path: str,
    artifact: ParsedArtifact,
    *,
    symbol_basis: SymbolPublicationBasis | None = None,
) -> DerivedFileNodes:
    """Derive stable semantic surfaces without changing retrieval behavior.

    A node identity represents the *derived value*, while input_identities record
    which upstream values were consumed to compute it.  Keeping those separate
    is intentional: an invalidation shield can compare semantic identity after source-byte
    changes; a downstream consumer must still qualify its complete inputs.
    """
    content_id = content_identity(
        artifact.file_digest, artifact.language, artifact.parser
    )
    content = DerivedNode(path, "content", content_id, (), ())

    symbol_value = [
        {
            "name": s.name,
            "qualname": s.qualname,
            "kind": s.kind,
            "signature": s.signature,
            "parent": s.parent,
        }
        for s in artifact.symbols
    ]
    symbol_id = _identity("hashmarks.codemap-derived.symbol-surface.v1", symbol_value)
    symbols = DerivedNode(
        path, "symbol_surface", symbol_id, (content.node_id,), (content.identity,)
    )

    relationship_value = [
        {
            "source": e.source,
            "kind": e.kind,
            "target": e.target,
            "confidence": e.confidence,
        }
        for e in artifact.edges
    ]
    relationship_id = _identity(
        "hashmarks.codemap-derived.relationship-surface.v1", relationship_value
    )
    relationships = DerivedNode(
        path,
        "relationship_surface",
        relationship_id,
        (content.node_id, symbols.node_id),
        (content.identity, symbols.identity),
    )

    outline = DerivedNode(
        path,
        "outline_surface",
        _identity("hashmarks.codemap-derived.outline-surface.v1", artifact.outline),
        (symbols.node_id,),
        (symbols.identity,),
    )

    lexical_value = [
        {"token": item.token, "line": item.line} for item in artifact.lexical
    ]
    lexical_id = _identity(
        "hashmarks.codemap-derived.lexical-surface.v1", lexical_value
    )
    lexical = DerivedNode(
        path, "lexical_surface", lexical_id, (content.node_id,), (content.identity,)
    )
    return DerivedFileNodes(
        artifact, (content, symbols, relationships, outline, lexical), symbol_basis
    )
