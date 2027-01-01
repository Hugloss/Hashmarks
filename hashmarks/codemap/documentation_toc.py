"""Bounded authored Markdown navigation locators, not generated semantics."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import TYPE_CHECKING, cast
from urllib.parse import urlsplit

from hashmarks.records import EvidenceVisibility

from .asset_reference_syntax import _INLINE_LINK, _markdown_lines, _relative_destination

if TYPE_CHECKING:
    from .repository_source import RepositorySource

TOC_QUERY_MAX = 256
_DOCUMENT_LIMIT = 4
_MEMBER_BYTES = 98_304
_ENTRY_LIMIT = 8
_LABEL_BYTES = 220
_HEADING = re.compile(r"^ {0,3}(?P<level>#{1,6})[ \t]+(?P<label>\S.*)$")
_LIST_LINK = re.compile(r"^ {0,3}(?:[-+*]|[0-9]{1,9}[.)])[ \t]+")
_WORD = re.compile(r"[^\W_]+", re.UNICODE)


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.casefold()))


def _visible(source: RepositorySource, path: str) -> bool:
    policy = source.files.decide(path)
    if not policy.index or policy.evidence_visibility is EvidenceVisibility.DENY:
        return False
    indexed = source.reads.file_row(path)
    return (
        indexed is not None
        and indexed.get("evidence_visibility") != EvidenceVisibility.DENY.value
    )


def _heading_entry(heading: re.Match[str], line: int) -> dict[str, object] | None:
    label = re.sub(r"[ \t]+#+[ \t]*$", "", heading["label"]).strip()
    if not label or len(label.encode("utf-8")) > _LABEL_BYTES:
        return None
    return {
        "kind": "heading",
        "line": line,
        "label": label,
        "level": len(heading["level"]),
    }


def _entry(
    source: RepositorySource, path: str, line: int, text: str, paths: set[str]
) -> dict[str, object] | None:
    if heading := _HEADING.match(text):
        return _heading_entry(heading, line)
    prefix = _LIST_LINK.match(text)
    if prefix is None:
        return None
    link = _INLINE_LINK.match(text, prefix.end())
    if link is None or link["image"]:
        return None
    destination = link["destination"]
    target = _relative_destination(path, destination)
    if (
        target is None
        or target not in paths
        or not _visible(source, target)
        or len(target.encode("utf-8")) > _LABEL_BYTES
    ):
        return None
    # Keep authored label + immediate description, not a generated summary.
    label = text[prefix.end() + 1 : text.index("](", prefix.end())].strip()
    description = text[link.end() :].strip()
    fragment = urlsplit(destination.removeprefix("<").removesuffix(">")).fragment
    if (
        not label
        or len((label + description + fragment).encode("utf-8")) > _LABEL_BYTES
    ):
        return None
    return {
        "kind": "declared-local-link",
        "line": line,
        "label": label,
        "target": target,
        **({"description": description} if description else {}),
        **({"declared_fragment": fragment} if fragment else {}),
    }


def _document_rows(
    source: RepositorySource, path: str, paths: set[str]
) -> tuple[dict[str, object], list[dict[str, object]]]:
    observation, raw = source.member(path, include_bytes=True, max_bytes=_MEMBER_BYTES)
    if raw is None:
        return {
            "path": path,
            "state": "unavailable",
            "reason": observation.get("reason"),
        }, []
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeError:
        return {"path": path, "state": "unsupported-source"}, []
    # Python splitlines also recognizes Unicode separators that are not source
    # file line breaks. Normalize physical CRLF/CR, refuse other separators.
    if any(char in text for char in "\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029"):
        return {"path": path, "state": "unsupported-line-basis"}, []
    rows = [
        {"document": path, **row}
        for line, text_line in _markdown_lines(text, allow_inline_code=True)
        if (row := _entry(source, path, line, text_line, paths)) is not None
    ]
    return {
        "path": path,
        "state": "observed-bounded-syntax",
        "member_revision": observation["member_revision"],
        "observed_entries": len(rows),
    }, rows


def toc_topics(query: str | list[str]) -> list[str]:
    topics = [query] if isinstance(query, str) else query
    if (
        not isinstance(topics, list)
        or not 1 <= len(topics) <= 3
        or any(
            not isinstance(topic, str) or len(topic) > TOC_QUERY_MAX for topic in topics
        )
    ):
        raise ValueError(
            f"toc query must be one to three texts of at most {TOC_QUERY_MAX} characters each"
        )
    return topics


def _topic_entries(
    query: str, rows_by_doc: list[list[dict[str, object]]], limit: int
) -> dict[str, object]:
    matches: list[tuple[int, int, int, int, dict[str, object]]] = []
    terms = _words(query)
    for position, rows in enumerate(rows_by_doc):
        for row in rows:
            title_terms = _words(str(row["label"]) + " " + str(row.get("target", "")))
            overlap = len(
                terms & (title_terms | _words(str(row.get("description", ""))))
            )
            line = cast("int", row["line"])
            if terms and overlap:
                matches.append(
                    (-overlap, -len(terms & title_terms), position, line, row)
                )
            elif not terms:
                matches.append(
                    (0 if row["kind"] == "heading" else 1, line, position, 0, row)
                )
    matches.sort(key=lambda item: item[:4])
    # Exact literal coverage is a smaller positive projection when available.
    # Partial matches remain explicitly omitted, never evidence of absence.
    complete = [item for item in matches if terms and -item[0] == len(terms)]
    selected = (complete or matches)[:limit]
    return {
        "query": query,
        "selection": "all-literal-terms"
        if complete
        else ("bounded-partial" if terms else "heading-overview"),
        "entries": [item[4] for item in selected],
        "omitted_matching_entries": len(matches) - len(selected),
        "entry_limit": limit,
    }


def documentation_toc(
    source: RepositorySource,
    paths: Iterable[str],
    maps: Iterable[str],
    query: str | list[str],
) -> dict[str, object]:
    """Project authored headings/links over a few selected indexed documents."""
    topics = toc_topics(query)
    indexed = set(paths)
    # Match exact indexed spellings, never normalize a path into another file.
    priorities = (
        "docs/readme.md",
        "docs/index.md",
        "docs/toc.md",
        "agents.md",
        "readme.md",
        "index.md",
        "toc.md",
    )
    names = [
        path
        for name in priorities
        for path in sorted(indexed)
        if path.casefold() == name
    ]
    names.extend(sorted(maps))
    selected = list(
        dict.fromkeys(
            path for path in names if path in indexed and _visible(source, path)
        )
    )
    documents = []
    rows_by_doc = []
    for path in selected[:_DOCUMENT_LIMIT]:
        document, rows = _document_rows(source, path, indexed)
        documents.append(document)
        rows_by_doc.append(rows)
    groups = [
        _topic_entries(topic, rows_by_doc, _ENTRY_LIMIT if len(topics) == 1 else 4)
        for topic in topics
    ]
    return {
        "scope": "bounded authored ATX headings and list-item local links; not semantic ownership or rendered anchors",
        "documents": documents,
        "omitted_documents": max(0, len(selected) - _DOCUMENT_LIMIT),
        **(groups[0] if len(groups) == 1 else {"topics": groups}),
        "member_byte_limit": _MEMBER_BYTES,
        "negative_evidence_admissible": False,
    }
