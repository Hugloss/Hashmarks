"""Validate native CLI observation-request JSON fields before querying."""

from __future__ import annotations

from .errors import RepositoryCliError


def _request_mapping(value: object, name: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise RepositoryCliError(f"{name} must be a JSON object")
    return value


def _request_previous(value: object, name: str) -> dict[str, object] | None:
    return None if value is None else _request_mapping(value, name)


def _request_text(value: object, name: str) -> str:
    if not isinstance(value, str):
        raise RepositoryCliError(f"{name} must be a string")
    return value


def _request_optional_text(value: object, name: str) -> str | None:
    return None if value is None else _request_text(value, name)


def _request_paths(value: object) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise RepositoryCliError("changed_paths must be a JSON array")
    return [_request_text(path, "changed_paths member") for path in value]


def _request_queries(value: object) -> list[dict[str, object]]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise RepositoryCliError("queries must be a JSON array")
    return [_request_mapping(row, "query") for row in value]


def _request_mappings(value: object, name: str) -> list[dict[str, object]]:
    if not isinstance(value, list):
        raise RepositoryCliError(f"{name} must be a JSON array")
    return [_request_mapping(row, f"{name} member") for row in value]
