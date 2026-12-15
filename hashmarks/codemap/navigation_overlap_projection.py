"""Stateless continuation of the bounded overlap sample, with no new reads."""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from typing import NamedTuple

from hashmarks.navigation_overlap_evidence import (
    OVERLAP_EVIDENCE_FAMILIES as _FAMILIES,
)

from .repository_observation import packet_digest, packet_digest_with_size

_CURSOR = re.compile(
    r"(o1\.[A-Za-z0-9_-]{43}\.)([0-4])\.(0|[1-9][0-9]{0,8})(?:\.([1-9][0-9]{0,8}))?"
)


class OverlapSite(NamedTuple):
    path: str
    line: int
    name: str
    kind: str = ""
    owner: str = ""
    qualname: str = ""
    target: str = ""

    def record(self) -> dict[str, object]:
        record: dict[str, object] = {
            "path": self.path,
            "line": self.line,
            "name": self.name,
        }
        if self.kind:
            record.update(kind=self.kind, owner=self.owner or None)
        if self.qualname:
            record["qualname"] = self.qualname
        if self.target:
            record["target"] = self.target
        return record


class OverlapGroup(NamedTuple):
    sites: list[OverlapSite]
    facts: dict[str, str]

    def page(self, suffix: str, offset: int, limit: int) -> dict[str, object]:
        """Only materialize records for the requested slice."""
        end = offset + limit
        group: dict[str, object] = {
            **self.facts,
            "site_count": len(self.sites),
            "sites": [site.record() for site in self.sites[offset:end]],
        }
        if end < len(self.sites):
            group["next_sites_cursor"] = f"{suffix}.{end}"
        return group


@dataclass(frozen=True)
class OverlapCursor:
    prefix: str
    family: str
    group_offset: int
    site_offset: int = 0

    def offsets(self) -> dict[str, object]:
        return {
            "family": self.family,
            "group_offset": self.group_offset,
            **({"site_offset": self.site_offset} if self.site_offset else {}),
        }

    def validate(
        self, groups: list[OverlapGroup], group_limit: int, site_limit: int
    ) -> None:
        if self.group_offset >= len(groups):
            raise ValueError("overlap cursor group offset is outside the observation")
        if self.site_offset:
            valid = (
                self.site_offset < len(groups[self.group_offset].sites)
                and self.site_offset % site_limit == 0
            )
        else:
            valid = self.group_offset > 0 and self.group_offset % group_limit == 0
        if not valid:
            raise ValueError("overlap cursor offset is not a continuation boundary")


def parse_overlap_cursor(value: str | None) -> OverlapCursor | None:
    """Reject malformed or oversized transport before synchronizing the repository."""
    if value is None:
        return None
    match = _CURSOR.fullmatch(value) if isinstance(value, str) else None
    if not match:
        raise ValueError(
            "invalid overlap_cursor: join cursor_prefix and the returned suffix"
        )
    prefix, family, group, site = match.groups()
    return OverlapCursor(prefix, _FAMILIES[int(family)], int(group), int(site or 0))


def _prefix(
    binding: dict[str, object],
    families: dict[str, list[OverlapGroup]],
    *,
    group_digests: dict[str, list[str]] | None = None,
    encoded_group_sizes: dict[str, list[int]] | None = None,
) -> str:
    # Qualified source groups can rebind their cursors without another walk.
    # On a cold observation, collect canonical sizes while hashing each group
    # once; the retention budget can consume these without reading sites again.
    if group_digests:
        identities = group_digests
    else:
        identities: dict[str, list[str]] = {}
        for key, groups in families.items():
            hashes: list[str] = []
            sizes: list[int] = []
            for group in groups:
                if encoded_group_sizes is None:
                    hashes.append(packet_digest("navigation-overlap-group.v1", group))
                else:
                    digest, size = packet_digest_with_size(
                        "navigation-overlap-group.v1", group
                    )
                    hashes.append(digest)
                    sizes.append(size)
            identities[key] = hashes
            if encoded_group_sizes is not None:
                encoded_group_sizes[key] = sizes
        if group_digests is not None:
            group_digests.update(identities)
    digest = packet_digest("navigation-overlap.v1", [binding, identities])
    token = base64.urlsafe_b64encode(bytes.fromhex(digest)).decode("ascii").rstrip("=")
    return f"o1.{token}."


@dataclass(frozen=True)
class OverlapProjection:
    group_limit: int
    site_limit: int

    def _family(
        self, key: str, groups: list[OverlapGroup], cursor: OverlapCursor | None
    ) -> tuple[dict[str, object], bool]:
        if cursor and cursor.family != key:
            return {"observed_groups": len(groups), "groups": []}, False
        index = _FAMILIES.index(key)
        start = cursor.group_offset if cursor else 0
        site = cursor.site_offset if cursor else 0
        end = start + (1 if site else self.group_limit)
        rows = [
            group.page(f"{index}.{offset}", site, self.site_limit)
            for offset, group in enumerate(groups[start:end], start)
        ]
        page: dict[str, object] = {"observed_groups": len(groups), "groups": rows}
        if not site and end < len(groups):
            page["next_cursor"] = f"{index}.{end}"
        return page, "next_cursor" in page or any(
            "next_sites_cursor" in row for row in rows
        )

    def project(
        self,
        families: dict[str, list[OverlapGroup]],
        binding: dict[str, object],
        cursor: OverlapCursor | None,
        *,
        precomputed_prefix: str | None = None,
        group_digests: dict[str, list[str]] | None = None,
        encoded_group_sizes: dict[str, list[int]] | None = None,
    ) -> dict[str, object]:
        # Only the caller that validated the original complete sample may
        # supply its prior prefix; ordinary projections compute it anew.
        prefix = precomputed_prefix
        if cursor:
            prefix = prefix or _prefix(
                binding,
                families,
                group_digests=group_digests,
                encoded_group_sizes=encoded_group_sizes,
            )
            if cursor.prefix != prefix:
                raise ValueError("overlap cursor no longer matches this observation")
            cursor.validate(families[cursor.family], self.group_limit, self.site_limit)
        result: dict[str, object] = {}
        for key, groups in families.items():
            result[key], more = self._family(key, groups, cursor)
            if more:
                prefix = prefix or _prefix(
                    binding,
                    families,
                    group_digests=group_digests,
                    encoded_group_sizes=encoded_group_sizes,
                )
                result["cursor_prefix"] = prefix
        return result
