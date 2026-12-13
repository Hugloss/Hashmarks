"""Stateless bounded disclosure of already-observed navigation overlap groups."""

from __future__ import annotations

import base64
import binascii
import json
import re
from dataclasses import dataclass
from typing import cast

from .structural_locality_model import locality_identity

_FAMILIES = ("file_names", "symbol_names", "python_bodies", "python_defaults")
_CURSOR_FIELDS = {"v", "observation_identity", "family", "group_offset", "site_offset"}


@dataclass(frozen=True)
class OverlapCursor:
    observation_identity: str
    family: str
    group_offset: int
    site_offset: int | None = None

    def encode(self) -> str:
        raw = json.dumps(
            {
                "v": 1,
                "observation_identity": self.observation_identity,
                "family": self.family,
                "group_offset": self.group_offset,
                "site_offset": self.site_offset,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("ascii")
        return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _offset(value: object) -> bool:
    return type(value) is int and 0 <= value < 2**31


def _cursor_fields(payload: object) -> dict[str, object]:
    if not isinstance(payload, dict) or set(payload) != _CURSOR_FIELDS:
        raise ValueError("invalid overlap cursor fields")
    identity = payload["observation_identity"]
    if (
        type(payload["v"]) is not int
        or payload["v"] != 1
        or payload["family"] not in _FAMILIES
        or not isinstance(identity, str)
        or re.fullmatch(r"sha256:[0-9a-f]{64}", identity) is None
    ):
        raise ValueError("invalid overlap cursor identity or family")
    if not _offset(payload["group_offset"]) or (
        payload["site_offset"] is not None and not _offset(payload["site_offset"])
    ):
        raise ValueError("invalid overlap cursor offset")
    return payload


def parse_overlap_cursor(value: str | None) -> OverlapCursor | None:
    """Validate the transport before synchronizing or observing a repository."""
    if value is None:
        return None
    if (
        not isinstance(value, str)
        or not 1 <= len(value) <= 1024
        or re.fullmatch(r"[A-Za-z0-9_-]+", value) is None
    ):
        raise ValueError("overlap_cursor must be a valid bounded cursor string")
    try:
        raw = base64.b64decode(
            value + "=" * (-len(value) % 4), altchars=b"-_", validate=True
        )
        payload = _cursor_fields(json.loads(raw))
    except (binascii.Error, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("invalid overlap cursor encoding") from exc
    cursor = OverlapCursor(
        cast("str", payload["observation_identity"]),
        cast("str", payload["family"]),
        cast("int", payload["group_offset"]),
        cast("int | None", payload["site_offset"]),
    )
    # One encoding also rejects duplicate JSON keys and redundant transport forms.
    if cursor.encode() != value:
        raise ValueError("overlap cursor must use its original encoding")
    return cursor


@dataclass(frozen=True)
class _Projection:
    identity: str
    group_limit: int
    site_limit: int

    def group(
        self, group: dict[str, object], family: str, index: int, offset: int = 0
    ) -> dict[str, object]:
        sites = cast("list[dict[str, object]]", group["sites"])
        shown = sites[offset : offset + self.site_limit]
        next_offset = offset + len(shown)
        return {
            **group,
            "group_index": index,
            "site_offset": offset,
            "sites": shown,
            "sites_shown": len(shown),
            "sites_omitted": len(sites) - len(shown),
            "next_sites_cursor": (
                OverlapCursor(self.identity, family, index, next_offset).encode()
                if next_offset < len(sites)
                else None
            ),
        }

    def family(
        self,
        family: str,
        groups: list[dict[str, object]],
        cursor: OverlapCursor | None,
    ) -> dict[str, object]:
        offset = cursor.group_offset if cursor else 0
        site_offset = cursor.site_offset if cursor else None
        requested = cursor is None or cursor.family == family
        count = 1 if site_offset is not None else self.group_limit
        indexes = range(offset, min(offset + count, len(groups))) if requested else ()
        projected = [
            self.group(groups[index], family, index, site_offset or 0)
            for index in indexes
        ]
        next_offset = offset + len(projected)
        return {
            "observed_groups": len(groups),
            "group_offset": offset if requested else None,
            "groups_shown": len(projected),
            "groups_omitted": len(groups) - len(projected),
            "groups": projected,
            "next_cursor": (
                OverlapCursor(self.identity, family, next_offset).encode()
                if requested and site_offset is None and next_offset < len(groups)
                else None
            ),
        }

    def validate(
        self, families: dict[str, list[dict[str, object]]], cursor: OverlapCursor
    ) -> None:
        if cursor.observation_identity != self.identity:
            raise ValueError(
                "overlap cursor no longer matches this observation; request a new profile without a cursor"
            )
        groups = families[cursor.family]
        if cursor.group_offset >= len(groups):
            raise ValueError("overlap cursor group offset is outside the observation")
        if cursor.site_offset is None:
            valid = (
                cursor.group_offset > 0 and cursor.group_offset % self.group_limit == 0
            )
        else:
            sites = cast("list[object]", groups[cursor.group_offset]["sites"])
            valid = (
                0 < cursor.site_offset < len(sites)
                and cursor.site_offset % self.site_limit == 0
            )
        if not valid:
            raise ValueError("overlap cursor offset is not a continuation boundary")


def project_overlap(
    families: dict[str, list[dict[str, object]]],
    binding: dict[str, object],
    cursor: OverlapCursor | None,
    *,
    group_limit: int,
    site_limit: int,
) -> dict[str, object]:
    """Project one page without persisting cursors or widening source observation."""
    projection = _Projection(
        locality_identity({**binding, "families": families}), group_limit, site_limit
    )
    if cursor is not None:
        projection.validate(families, cursor)
    return {
        "observation_identity": projection.identity,
        **{
            family: projection.family(family, families[family], cursor)
            for family in _FAMILIES
        },
    }
