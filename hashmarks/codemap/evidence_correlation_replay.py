from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from typing import cast

from hashmarks.operation_contract import operation_schema
from hashmarks.paths import normalize_relative_path

from .evidence_correlation_model import CorrelationValues
from .model import symbol_occurrence_parts
from .providers import source_grammar
from .repository_evidence_binding_validation import (
    python_symbol_line_interval,
    validate_bindings_packet,
)
from .repository_evidence_bindings import RepositoryBindings
from .repository_observation import packet_digest

_MAX_TOTAL_ANCHORS = 256
CORRELATION_REQUEST_MAX_BYTES = 1_048_576
CORRELATION_PACKET_MAX_BYTES = 1_048_576
_CORRELATION_SCHEMA = operation_schema("correlate_evidence")
_DEFINITION_DOMAIN = "hashmarks.evidence-correlation-definition.v2"
_DELTA_SCHEMA = "hashmarks.evidence-correlation-delta.v2"
_SHA256 = re.compile(r"^sha256:[0-9a-f]{64}$")


def _json_equal(left: object, right: object) -> bool:
    return json.dumps(
        left, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ) == json.dumps(right, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _json_size(value: object, *, label: str) -> int:
    try:
        encoded = json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must contain JSON-compatible values") from exc
    return len(encoded)


def validate_previous_correlation_size(packet: Mapping[str, object]) -> None:
    size = _json_size(packet, label="previous correlation")
    if size > CORRELATION_PACKET_MAX_BYTES:
        raise ValueError(
            f"previous correlation exceeds {CORRELATION_PACKET_MAX_BYTES} encoded bytes"
        )


def validate_correlation_packet(packet: Mapping[str, object], *, label: str) -> None:
    """Validate retained correlation integrity without constructing repository services.

    This establishes the packet's internal contract, not present-day freshness
    or the authenticity of an external producer's claims.
    """
    validate_previous_correlation_size(packet)
    if packet.get("schema") != _CORRELATION_SCHEMA:
        raise ValueError(f"{label} must be a {_CORRELATION_SCHEMA} packet")
    repository = packet.get("repository_evidence")
    if not isinstance(repository, Mapping):
        raise ValueError(f"{label} must contain repository_evidence")
    validate_bindings_packet(repository, name=f"{label} repository")
    identity = packet.get("correlation_identity")
    if not isinstance(identity, str) or not _SHA256.fullmatch(identity):
        raise ValueError(
            f"{label} correlation_identity must use sha256:<64 lowercase hex characters>"
        )
    expected = "sha256:" + packet_digest(
        _CORRELATION_SCHEMA,
        {
            key: value
            for key, value in packet.items()
            if key not in {"correlation_identity", "delta_from_previous"}
        },
    )
    if packet.get("correlation_identity") != expected:
        raise ValueError(f"{label} correlation_identity does not match packet content")
    CorrelationPacketValidation()._validate_correlation_projections(packet, label=label)


class CorrelationPacketValidation(CorrelationValues):
    def _validate_correlation_projections(
        self, packet: Mapping[str, object], *, label: str
    ) -> None:
        self._validate_correlation_contract(packet, label=label)
        bundles = packet.get("bundles")
        mappings = packet.get("path_mappings")
        if not isinstance(bundles, list) or any(
            not isinstance(bundle, Mapping) for bundle in bundles
        ):
            raise ValueError(f"{label} correlation bundles are invalid")
        if not isinstance(mappings, list) or any(
            not isinstance(mapping, Mapping) for mapping in mappings
        ):
            raise ValueError(f"{label} correlation path mappings are invalid")
        bundles = cast("list[Mapping[str, object]]", bundles)
        mappings = cast("list[Mapping[str, str]]", mappings)
        include, limit = self._validated_correlation_options(packet, label=label)
        definition = self._definition(
            bundles,
            mappings=mappings,
            include_relationships=include,
            relationship_limit_per_path=limit or 100,
        )
        expected_definition = "sha256:" + packet_digest(_DEFINITION_DOMAIN, definition)
        if packet.get("evidence_definition_identity") != expected_definition:
            raise ValueError(f"{label} evidence_definition_identity mismatch")
        if not _json_equal(
            packet.get("completeness"), self._overall_completeness(bundles)
        ):
            raise ValueError(f"{label} correlation completeness mismatch")
        repository_evidence = packet["repository_evidence"]
        assert isinstance(repository_evidence, Mapping)
        self._validate_correlation_anchors(
            bundles, repository_evidence, include=include, limit=limit, label=label
        )
        if not _json_equal(
            packet.get("correspondence"), self._cross_bundle_correspondence(bundles)
        ):
            raise ValueError(f"{label} correlation correspondence mismatch")

    @staticmethod
    def _validate_correlation_contract(
        packet: Mapping[str, object], *, label: str
    ) -> None:
        expected_fields = {
            "schema",
            "evidence_definition_identity",
            "definition_options",
            "path_mappings",
            "bundles",
            "repository_evidence",
            "completeness",
            "storage",
            "authority",
            "external_claims_authority",
            "interpretation_authority",
            "causation",
            "execution_effect",
            "bounds",
            "correspondence",
            "correlation_identity",
        }
        if set(packet) - {"delta_from_previous"} != expected_fields:
            raise ValueError(f"{label} correlation fields mismatch")
        fixed = {
            "storage": "request-scoped-not-persisted",
            "authority": "repository-intelligence-only",
            "external_claims_authority": "untrusted-unless-correlated",
            "interpretation_authority": "consumer-owned",
            "causation": "not-inferred",
            "execution_effect": "none",
            "bounds": {
                "request_max_bytes": CORRELATION_REQUEST_MAX_BYTES,
                "packet_max_bytes": CORRELATION_PACKET_MAX_BYTES,
                "max_anchors": _MAX_TOTAL_ANCHORS,
            },
        }
        if any(not _json_equal(packet.get(key), value) for key, value in fixed.items()):
            raise ValueError(f"{label} correlation authority or bounds mismatch")

    @staticmethod
    def _validated_correlation_options(
        packet: Mapping[str, object], *, label: str
    ) -> tuple[bool, int | None]:
        options = packet.get("definition_options")
        if not isinstance(options, Mapping):
            raise ValueError(f"{label} correlation definition inputs are invalid")
        if set(options) != {"include_relationships", "relationship_limit_per_path"}:
            raise ValueError(f"{label} correlation definition inputs are invalid")
        include = options["include_relationships"]
        limit = options["relationship_limit_per_path"]
        if type(include) is not bool:
            raise ValueError(f"{label} correlation definition options are invalid")
        if include and (type(limit) is not int or not 1 <= limit <= 1000):
            raise ValueError(f"{label} correlation definition options are invalid")
        if not include and limit is not None:
            raise ValueError(f"{label} correlation definition options are invalid")
        return cast("bool", include), cast("int | None", limit)

    def _validate_correlation_anchors(
        self,
        bundles: Sequence[Mapping[str, object]],
        repository_evidence: Mapping[str, object],
        *,
        include: bool,
        limit: int | None,
        label: str,
    ) -> None:
        rows = self._correlation_binding_rows(repository_evidence)
        referenced: set[str] = set()
        for bundle in bundles:
            anchors = bundle.get("anchors")
            if not isinstance(anchors, list) or any(
                not isinstance(anchor, Mapping) for anchor in anchors
            ):
                raise ValueError(f"{label} correlation anchors are invalid")
            for anchor in anchors:
                assert isinstance(anchor, Mapping)
                binding_id = self._validate_correlation_anchor(
                    anchor, rows, include=include, limit=limit, label=label
                )
                referenced.add(binding_id)
        if referenced != set(rows):
            raise ValueError(f"{label} correlation binding set mismatch")

    def _validate_correlation_anchor(
        self,
        anchor: Mapping[str, object],
        rows: Mapping[str, Mapping[str, object]],
        *,
        include: bool,
        limit: int | None,
        label: str,
    ) -> str:
        binding_id = anchor.get("repository_evidence_binding_id")
        if not isinstance(binding_id, str) or binding_id not in rows:
            raise ValueError(f"{label} correlation anchor binding mismatch")
        binding = rows[binding_id]
        expected_reference = {
            "binding_id": binding_id,
            "binding_definition_identity": binding.get("binding_definition_identity"),
            "binding_observation_identity": binding.get("binding_observation_identity"),
        }
        if not _json_equal(anchor.get("repository_evidence"), expected_reference):
            raise ValueError(f"{label} correlation anchor evidence mismatch")
        self._validate_anchor_references(anchor, binding, label=label)
        if self._unqualified_line(anchor, binding) is not None:
            raise ValueError(
                f"{label} correlation line resolution contradicts its binding"
            )
        if not _json_equal(
            anchor.get("source_equivalence"),
            self._equivalence(anchor, binding),
        ):
            raise ValueError(f"{label} correlation source equivalence mismatch")
        self._validate_correlation_relationships(
            binding, include=include, limit=limit, label=label
        )
        return binding_id

    @staticmethod
    def _validate_anchor_references(
        anchor: Mapping[str, object],
        binding: Mapping[str, object],
        *,
        label: str,
    ) -> None:
        claims = anchor.get("claims")
        resolution = anchor.get("resolution")
        evidence = binding.get("evidence")
        if not isinstance(claims, Mapping) or not isinstance(resolution, Mapping):
            raise ValueError(f"{label} correlation anchor resolution is invalid")
        if not isinstance(evidence, list) or any(
            not isinstance(row, Mapping) for row in evidence
        ):
            raise ValueError(f"{label} correlation binding evidence is invalid")
        expected = CorrelationPacketValidation._anchor_reference_definitions(
            claims, resolution, label=label
        )
        actual = [
            {
                key: row[key]
                for key in ("scope", "path", "start_line", "end_line")
                if key in row
            }
            for row in evidence
        ]
        if not _json_equal(actual, expected):
            raise ValueError(f"{label} correlation anchor binding references mismatch")
        CorrelationPacketValidation._validate_selected_python_symbol(
            claims, resolution, label
        )
        path = resolution.get("repository_path")
        if (
            claims.get("line") is not None
            and isinstance(path, str)
            and source_grammar(path) == "python"
        ):
            CorrelationPacketValidation._validate_python_line_resolution(
                claims, resolution, evidence[0], label
            )

    @staticmethod
    def _validate_selected_python_symbol(
        claims: Mapping[str, object], resolution: Mapping[str, object], label: str
    ) -> None:
        claim = claims.get("symbol")
        symbol = resolution.get("symbol")
        if not isinstance(claim, str) or not isinstance(symbol, Mapping):
            return
        path, separator, qualname = claim.partition("::")
        if separator:
            if source_grammar(path) == "python" and (
                normalize_relative_path(path, allow_root=False) != symbol.get("path")
                or qualname != symbol.get("qualname")
            ):
                raise ValueError(
                    f"{label} correlation symbol differs from its exact ID"
                )
            return
        if source_grammar(str(symbol.get("path", ""))) != "python":
            return
        name, selected = symbol.get("name"), symbol.get("qualname")
        if claim in (name, selected):
            return

        # A qualifier can identify an enclosing occurrence, while the
        # declaration itself carries a separate occurrence suffix.
        def lexical_parts(value: str) -> list[str]:
            return [symbol_occurrence_parts(part)[0] for part in value.split(".")]

        if (
            not isinstance(selected, str)
            or claim.rsplit(".", 1)[-1] != name
            or lexical_parts(claim) != lexical_parts(selected)
        ):
            raise ValueError(
                f"{label} correlation selected Python symbol differs from its claim"
            )

    @staticmethod
    def _validate_python_line_resolution(
        claims: Mapping[str, object],
        resolution: Mapping[str, object],
        row: Mapping[str, object],
        label: str,
    ) -> None:
        interval = python_symbol_line_interval(row)
        state = resolution.get("state")
        reason = resolution.get("reason")
        if reason in (
            "claimed-line-not-observed",
            "physical-line-spans-python-syntax-lines",
        ):
            expected_reason = None
            if interval is None:
                expected_reason = "claimed-line-not-observed"
            elif interval[0] != interval[1]:
                expected_reason = "physical-line-spans-python-syntax-lines"
            if (
                reason != expected_reason
                or state != "unresolved"
                or resolution.get("candidate_completeness") != "unknown"
                or resolution.get("symbol") is not None
                or resolution.get("candidates") != []
            ):
                raise ValueError(f"{label} correlation Python line mapping mismatch")
            return
        line_conflict = reason == "symbol-does-not-contain-claimed-line"
        if state not in ("resolved-unique", "resolved-ambiguous") and not line_conflict:
            return
        if interval is None or interval[0] != interval[1]:
            raise ValueError(
                f"{label} correlation line resolution contradicts its binding: "
                "missing or ambiguous Python line mapping"
            )
        CorrelationPacketValidation._validate_mapped_symbols(
            claims, resolution, interval[0], label
        )

    @staticmethod
    def _validate_mapped_symbols(
        claims: Mapping[str, object],
        resolution: Mapping[str, object],
        line: int,
        label: str,
    ) -> None:
        symbol = resolution.get("symbol")
        candidates = resolution.get("candidates")
        if not isinstance(candidates, list):
            raise ValueError(
                f"{label} correlation Python symbol candidates are invalid"
            )
        if resolution.get("state") == "resolved-unique":
            if symbol is None and claims.get("symbol") is None and candidates == []:
                return  # A valid physical line can have no containing declaration.
            if not isinstance(symbol, Mapping) or not _json_equal(candidates, [symbol]):
                raise ValueError(f"{label} correlation selected Python symbol mismatch")
        # A saturated symbol-name probe is deliberately checked before filtering
        # by line. Its retained candidates need not all contain the mapped line.
        if (
            resolution.get("state") == "resolved-ambiguous"
            and resolution.get("reason") == "symbol-match-bound-exhausted"
        ):
            return
        conflict = resolution.get("state") == "claim-conflict"
        if not candidates or any(
            CorrelationPacketValidation._symbol_contains(
                candidate, resolution.get("repository_path"), line, label
            )
            == conflict
            for candidate in candidates
        ):
            raise ValueError(
                f"{label} correlation symbol contradicts the mapped Python line"
            )

    @staticmethod
    def _symbol_contains(
        candidate: object, path: object, line: int, label: str
    ) -> bool:
        ref = CorrelationPacketValidation._symbol_reference_definition(
            candidate, label=label
        )
        if ref["path"] != path:
            raise ValueError(f"{label} correlation symbol belongs to another member")
        return cast(int, ref["start_line"]) <= line <= cast(int, ref["end_line"])

    @staticmethod
    def _anchor_reference_definitions(
        claims: Mapping[str, object],
        resolution: Mapping[str, object],
        *,
        label: str,
    ) -> list[dict[str, object]]:
        path, line = CorrelationPacketValidation._anchor_path_line(
            claims, resolution, label=label
        )
        if path is not None and line is not None:
            return [
                {"scope": "lines", "path": path, "start_line": line, "end_line": line}
            ]
        symbol = resolution.get("symbol")
        candidates = resolution.get("candidates")
        modules = resolution.get("module_candidates")
        if path is not None and isinstance(symbol, Mapping):
            return [
                CorrelationPacketValidation._symbol_reference_definition(
                    symbol, label=label
                )
            ]
        if isinstance(candidates, list) and candidates:
            references = [
                CorrelationPacketValidation._symbol_reference_definition(
                    row, label=label
                )
                for row in candidates
            ]
            # Candidate ranking and binding order can differ across scopes
            # or when an exact qualname precedes a short-name match.
            return [
                RepositoryBindings._reference_definition(ref)
                for ref in RepositoryBindings._binding_references(references)
            ]
        if isinstance(modules, list) and modules:
            if any(not isinstance(module, str) for module in modules):
                raise ValueError(f"{label} correlation module candidates are invalid")
            return [{"scope": "member", "path": module} for module in modules]
        if path is not None:
            return [{"scope": "member", "path": path}]
        return []

    @staticmethod
    def _anchor_path_line(
        claims: Mapping[str, object],
        resolution: Mapping[str, object],
        *,
        label: str,
    ) -> tuple[str | None, int | None]:
        path = resolution.get("repository_path")
        line = claims.get("line")
        if path is not None and not isinstance(path, str):
            raise ValueError(f"{label} correlation anchor path is invalid")
        if line is not None and (type(line) is not int or line < 1):
            raise ValueError(f"{label} correlation anchor line is invalid")
        return path, line

    @staticmethod
    def _symbol_reference_definition(row: object, *, label: str) -> dict[str, object]:
        if not isinstance(row, Mapping):
            raise ValueError(f"{label} correlation symbol reference is invalid")
        path = row.get("path")
        start = row.get("start_line")
        end = row.get("end_line")
        if not isinstance(path, str) or not path:
            raise ValueError(f"{label} correlation symbol reference is invalid")
        if type(start) is not int or type(end) is not int or not 1 <= start <= end:
            raise ValueError(f"{label} correlation symbol reference is invalid")
        return {
            "scope": "python-symbol-lines"
            if source_grammar(path) == "python"
            else "lines",
            "path": path,
            "start_line": start,
            "end_line": end,
        }

    @staticmethod
    def _validate_correlation_relationships(
        binding: Mapping[str, object],
        *,
        include: bool,
        limit: int | None,
        label: str,
    ) -> None:
        relationships = binding.get("relationships")
        if not isinstance(relationships, Mapping):
            raise ValueError(f"{label} correlation relationships are invalid")
        if include:
            bounds = relationships.get("bounds")
            if not isinstance(bounds, Mapping) or not _json_equal(
                bounds.get("limit_per_path"), limit
            ):
                raise ValueError(f"{label} correlation relationship limit mismatch")
            if relationships.get("state") == "not-requested":
                raise ValueError(f"{label} correlation relationship mode mismatch")
        elif relationships.get("state") != "not-requested":
            raise ValueError(f"{label} correlation relationship mode mismatch")
