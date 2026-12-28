"""Response composition: validated native results plus optional projections.

This composition layer owns `presentation_response`, which may compose the
repository-intelligence query producer. The pure presentation and validation
owners in `evidence_presentation` never import this module.
"""

from __future__ import annotations

from collections.abc import Mapping

from hashmarks.evidence_presentation import (
    present_repository_evidence,
    validate_presentation,
)
from hashmarks.operation_contract import (
    operation_default_mode,
    operation_schema,
    validate_operation_response,
)


def presentation_response(
    operation: str,
    result: object,
    *,
    format: str = "none",
    result_mode: str | None = None,
) -> dict[str, object]:
    """Keep the validated native response alongside an optional projection."""
    validate_presentation(format)
    # Single validation boundary: strict dict type and mode-specific schema.
    result = validate_operation_response(operation, result, mode=result_mode)
    if format == "none":
        return result
    if operation == "repository_intelligence_query":
        from hashmarks.codemap.repository_intelligence_query import (
            repository_query_response,
        )

        producer = result.get("result")
        if not isinstance(producer, Mapping):
            raise ValueError("malformed query producer result")
        return repository_query_response(
            str(result["surface"]), producer, presentation=format
        )
    envelope: dict[str, object] = {
        "schema": operation_schema("evidence_presentation", "envelope"),
        "operation": operation,
        "result_mode": result_mode or operation_default_mode(operation),
        "result": result,
        "presentation": present_repository_evidence(result, format=format),
        "authority": "descriptive-only",
        "execution_effect": "none",
    }
    if operation == "task_evidence" and envelope["result_mode"] == "default":
        # Long-form readers get the supported shorter requests, once.
        envelope["shorter_request"] = (
            "CLI: --result-mode initial; MCP: view=first_look; "
            "or --presentation compact for shorter text."
        )
    return envelope
