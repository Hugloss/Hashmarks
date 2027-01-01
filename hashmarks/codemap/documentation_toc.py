"""Bounded authored Markdown navigation locators, not generated semantics."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import TYPE_CHECKING, cast
from urllib.parse import urlsplit

from hashmarks.records import EvidenceVisibility

from .asset_reference_syntax import (
    _INLINE_LINK,
    _inline_code_ticks,
    _markdown_lines,
    _relative_destination,
)

if TYPE_CHECKING:
    from .repository_source import RepositorySource

TOC_QUERY_MAX = 256
_DOCUMENT_LIMIT = 4
_MEMBER_BYTES = 98_304
_ENTRY_LIMIT = 8
_LABEL_BYTES = 220
_SECTION_MEMBER_LIMIT = 3
_SECTION_TOPIC_LIMIT = 2
_SECTION_BYTES = 512
_SECTION_LINES = 3
_PATH_CANDIDATE_LIMIT = 2
_INDEXED_HEADING_LINE_LIMIT = 64
_INDEXED_HEADING_DISPLAY_LIMIT = 2
_HEADING = re.compile(r"^ {0,3}(?P<level>#{1,6})[ \t]+(?P<label>\S.*)$")
_LIST_LINK = re.compile(r"^ {0,3}(?:[-+*]|[0-9]{1,9}[.)])[ \t]+")
_WORD = re.compile(r"[^\W_]+", re.UNICODE)


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.casefold()))


# Strip only explicit question scaffolding. A concise literal topic, including
# meaningful repository words such as "change", "local" and "file", stays exact.
_QUESTION_PREFIXES = (
    ("where", "do", "i", "find"),
    ("where", "can", "i", "find"),
    ("where", "should", "i", "look"),
    ("how", "do", "i", "find"),
    ("how", "can", "i", "find"),
    ("where", "do", "i"),
    ("where", "can", "i"),
    ("how", "do", "i"),
    ("how", "can", "i"),
    ("where", "is"),
    ("where", "are"),
    ("what", "is"),
    ("what", "are"),
    ("how", "to"),
    ("why", "is"),
)
_QUESTION_FILLERS = frozenset(
    {"a", "an", "the", "of", "for", "about", "to", "in", "on", "and", "please"}
)
_QUESTION_WRAPPERS = (
    ("documentation", "for"),
    ("documentation", "about"),
    ("information", "about"),
    ("instructions", "for"),
)


def _locator_question(query: str) -> bool:
    words = _WORD.findall(query.casefold())
    return any(
        prefix[0] == "where" and tuple(words[: len(prefix)]) == prefix
        for prefix in _QUESTION_PREFIXES
    )


def _topic_terms(query: str) -> set[str]:
    words = _WORD.findall(query.casefold())
    for prefix in _QUESTION_PREFIXES:
        if tuple(words[: len(prefix)]) != prefix:
            continue
        rest = words[len(prefix) :]
        if rest and rest[0] == "the":
            rest = rest[1:]
        for wrapper in _QUESTION_WRAPPERS:
            if tuple(rest[: len(wrapper)]) == wrapper:
                rest = rest[len(wrapper) :]
                break
        terms = set(rest) - _QUESTION_FILLERS
        if terms:
            return terms
    return set(words)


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


def _link_entry(
    source: RepositorySource,
    path: str,
    line: int,
    paths: set[str],
    link: re.Match[str],
    description: str = "",
) -> dict[str, object] | None:
    if link["image"]:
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
    label = link[0][1 : link[0].index("](")].strip()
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


def _entries(
    source: RepositorySource, path: str, line: int, text: str, paths: set[str]
) -> Iterable[dict[str, object]]:
    if heading := _HEADING.match(text):
        if row := _heading_entry(heading, line):
            yield row
        return
    prefix = _LIST_LINK.match(text)
    if (
        prefix is not None
        and (link := _INLINE_LINK.match(text, prefix.end())) is not None
    ):
        if row := _link_entry(
            source, path, line, paths, link, text[link.end() :].strip()
        ):
            yield row
        return
    # The canonical line observer excludes fenced/HTML/indented code and
    # unmatched inline spans. Check each prose link's start against bounded
    # inline-code state; authored code labels are still permitted.
    ticks: int | None = None
    cursor = 0
    for link in _INLINE_LINK.finditer(text):
        ticks = _inline_code_ticks(text[cursor : link.start()], ticks)
        cursor = link.start()
        if ticks is not None:
            continue
        if row := _link_entry(source, path, line, paths, link):
            yield row


def _read_document(
    source: RepositorySource, path: str
) -> tuple[dict[str, object], list[tuple[int, str]]]:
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
    # file line breaks. Refuse them rather than claim incorrect physical lines.
    if any(char in text for char in "\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029"):
        return {"path": path, "state": "unsupported-line-basis"}, []
    return {
        "path": path,
        "state": "observed-bounded-syntax",
        "member_revision": observation["member_revision"],
    }, list(_markdown_lines(text, allow_inline_code=True))


def _document_rows(
    source: RepositorySource, path: str, paths: set[str], lines: list[tuple[int, str]]
) -> list[dict[str, object]]:
    return [
        {"document": path, **row}
        for line, text_line in lines
        for row in _entries(source, path, line, text_line, paths)
    ]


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


def _unique_link_matches(
    matches: list[tuple[int, int, int, int, dict[str, object]]],
) -> tuple[list[tuple[int, int, int, int, dict[str, object]]], int]:
    seen: set[tuple[object, object]] = set()
    rows = []
    duplicates = 0
    for match in matches:
        row = match[4]
        if row["kind"] == "declared-local-link":
            identity = (row["target"], row.get("declared_fragment"))
            if identity in seen:
                duplicates += 1
                continue
            seen.add(identity)
        rows.append(match)
    return rows, duplicates


def _locator_terms(row: dict[str, object]) -> set[str]:
    """Literal authored locator text, not qualification of a rendered anchor."""
    return _words(
        " ".join(
            str(row.get(key, "")) for key in ("label", "target", "declared_fragment")
        )
    )


def _topic_entries(
    query: str, rows_by_doc: list[list[dict[str, object]]], limit: int
) -> dict[str, object]:
    matches: list[tuple[int, int, int, int, dict[str, object]]] = []
    terms = _topic_terms(query)
    for position, rows in enumerate(rows_by_doc):
        for row in rows:
            title_terms = _locator_terms(row)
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
    eligible, duplicates = (
        _unique_link_matches(complete or matches) if terms else (matches, 0)
    )
    selected = eligible[:limit]
    return {
        "query": query,
        **({"topic_terms": sorted(terms)} if terms != _words(query) else {}),
        "selection": (
            "all-topic-terms" if terms != _words(query) else "all-literal-terms"
        )
        if complete
        else ("bounded-partial" if terms else "heading-overview"),
        "entries": [item[4] for item in selected],
        "omitted_matching_entries": len(matches) - len(selected),
        **({"duplicate_link_matches_omitted": duplicates} if duplicates else {}),
        "entry_limit": limit,
    }


def _indexed_document_paths(
    source: RepositorySource,
    indexed: set[str],
    terms: set[str],
    *,
    complete_only: bool = False,
) -> dict[str, object]:
    """Bounded literal basename locators, not an authored link or content claim."""
    # Require at least two meaningful literal terms and half the topic words.
    threshold = len(terms) if complete_only else max(2, (len(terms) + 1) // 2)
    ranked = []
    for path in indexed:
        if not path.lower().endswith((".md", ".markdown")):
            continue
        basename = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        words = _words(basename)
        matches = terms & words
        if len(matches) >= threshold:
            ranked.append((-len(matches), len(words), path, sorted(matches)))
    ranked.sort()
    shown = []
    for _, _, path, matches in ranked:
        if not _visible(source, path):
            continue
        shown.append({"path": path, "matched_path_terms": matches})
        if len(shown) > _PATH_CANDIDATE_LIMIT:
            break
    return {
        "basis": "literal-indexed-markdown-basename-match-not-authored-link",
        "shown": shown[:_PATH_CANDIDATE_LIMIT],
        "candidate_bound_reached": len(shown) > _PATH_CANDIDATE_LIMIT,
        "negative_evidence_admissible": False,
    }


def _indexed_heading_candidates(
    source: RepositorySource, indexed: set[str], terms: set[str]
) -> tuple[dict[str, set[int]], bool]:
    """Same-line literal index nominations scoped only to Markdown paths."""
    paths = [path for path in indexed if path.lower().endswith((".md", ".markdown"))]
    rows = source.store.lexical_candidates(
        sorted(terms),
        limit=_INDEXED_HEADING_LINE_LIMIT + 1,
        source_only=True,
        paths=paths,
    )
    candidates: dict[str, set[int]] = {}
    for row in rows[:_INDEXED_HEADING_LINE_LIMIT]:
        path = str(row["path"])
        if _visible(source, path):
            candidates.setdefault(path, set()).add(int(row["line"]))
    return candidates, len(rows) > _INDEXED_HEADING_LINE_LIMIT


def _admitted_indexed_heading(
    doc: dict[str, object],
    lines: list[tuple[int, str]],
    requested: set[int],
    terms: set[str],
) -> list[dict[str, object]]:
    """Qualify the exact physical candidate as conservative authored Markdown."""
    if doc["state"] != "observed-bounded-syntax":
        return []
    result = []
    for line, text in lines:
        if line not in requested or len(text.encode("utf-8")) > _SECTION_BYTES:
            continue
        marker = _HEADING.match(text)
        heading = _heading_entry(marker, line) if marker else None
        if heading is not None and terms <= _words(str(heading["label"])):
            result.append(
                {
                    "path": doc["path"],
                    "member_revision": doc["member_revision"],
                    "heading_line": line,
                    "heading": heading["label"],
                    "authored_excerpt": text,
                }
            )
    return result


class _SectionProjection:
    """Disposable read reuse for at most three one-hop authored link targets."""

    def __init__(
        self,
        source: RepositorySource,
        known: dict[str, tuple[dict[str, object], list[tuple[int, str]]]],
    ) -> None:
        self.source = source
        self.known = known
        self.target_reads: dict[str, dict[str, object]] = {}

    def _read(
        self, path: str
    ) -> tuple[dict[str, object], list[tuple[int, str]]] | None:
        if path in self.known:
            return self.known[path]
        if len(self.target_reads) >= _SECTION_MEMBER_LIMIT:
            return None
        observed = _read_document(self.source, path)
        self.known[path] = observed
        self.target_reads[path] = observed[0]
        return observed

    def _candidate(
        self, row: dict[str, object], terms: set[str], *, locator_only: bool
    ) -> tuple[int, dict[str, object], bool] | None:
        path = str(row["target"])
        covered = _locator_terms(row) | _words(str(row.get("description", "")))
        missing = terms - covered
        if not missing:
            return None
        observed = self._read(path)
        if observed is None:
            return None
        doc, lines = observed
        fragment = str(row.get("declared_fragment", ""))
        scope: dict[str, object] = {}
        if fragment:
            scoped = _literal_fragment_scope(lines, fragment)
            if scoped is None:
                return (0, {"unqualified_fragment": True}, False)
            lines, heading_line = scoped
            scope = {
                "target_scope": "literal-heading-section-not-rendered-anchor",
                "declared_fragment": fragment,
                "fragment_heading_line": heading_line,
            }
        heading_hit = (
            _complete_path_heading(lines, missing, missing) if locator_only else None
        )
        hit = heading_hit or _section_match(lines, missing, terms)
        if hit is None:
            return (0, {}, False)
        count, evidence = hit
        return (
            len(terms & covered) + count,
            {
                "path": path,
                "member_revision": doc["member_revision"],
                "via_document": row["document"],
                "via_line": row["line"],
                **scope,
                **({"locator_heading_only": True} if heading_hit else {}),
                **evidence,
            },
            count == len(missing),
        )

    def topic(self, group: dict[str, object]) -> None:
        if group["selection"] != "bounded-partial":
            return
        query = str(group["query"])
        terms = _topic_terms(query)
        locator_only = _locator_question(query)
        candidates = _section_candidates(group)
        best: tuple[int, dict[str, object]] = (0, {})
        examined = 0
        unqualified_fragments = 0
        for row in list(candidates.values())[:_SECTION_TOPIC_LIMIT]:
            result = self._candidate(row, terms, locator_only=locator_only)
            if result is None:
                continue
            examined += 1
            count, evidence, complete = result
            unqualified_fragments += int(evidence.get("unqualified_fragment") is True)
            if count > best[0]:
                best = (count, evidence)
            if complete:
                _retain_heading_locator(group, row, evidence)
                break
        if candidates:
            group["section_followthrough"] = {
                "coverage": "bounded-one-hop-authored-markdown-line-context",
                "examined_link_targets": examined,
                "omitted_link_targets": len(candidates) - examined,
                "source_byte_limit": _SECTION_BYTES,
                "line_limit": _SECTION_LINES,
                "entries": [best[1]] if best[0] else [],
                "negative_evidence_admissible": False,
                **(
                    {"unqualified_fragment_link_targets": unqualified_fragments}
                    if unqualified_fragments
                    else {}
                ),
            }

    def exact_indexed_heading_topic(
        self, group: dict[str, object], indexed: set[str]
    ) -> None:
        """Direct bounded locator fallback, before unrelated one-hop reads."""
        query = str(group["query"])
        terms = _topic_terms(query)
        if (
            group["selection"] != "bounded-partial"
            or not _locator_question(query)
            or len(terms) < 2
            or any(len(term) < 2 for term in terms)
        ):
            return
        # The existing basename route is already bounded and source-qualified.
        # Do not displace it when there is no authored link to follow.
        if (
            not any(
                row["kind"] == "declared-local-link"
                for row in cast("list[dict[str, object]]", group["entries"])
            )
            and _indexed_document_paths(self.source, indexed, terms)["shown"]
        ):
            return
        candidates, clipped = _indexed_heading_candidates(self.source, indexed, terms)
        # Preserve the existing authored-link/heading route when it already
        # nominates that target in the first two eligible source reads.
        handled = {
            path
            for path, fragment in list(_section_candidates(group))[
                :_SECTION_TOPIC_LIMIT
            ]
            if not fragment
        }
        pending = {
            path: lines for path, lines in candidates.items() if path not in handled
        }
        if not pending:
            return
        shown: list[dict[str, object]] = []
        examined = 0
        for path, requested in pending.items():
            observation = self._read(path)
            if observation is None:
                break
            examined += 1
            shown.extend(_admitted_indexed_heading(*observation, requested, terms))
            if len(shown) >= _INDEXED_HEADING_DISPLAY_LIMIT:
                break
        group["indexed_heading_locators"] = {
            "basis": "same-line-index-nomination-and-admitted-authored-heading",
            "entries": shown[:_INDEXED_HEADING_DISPLAY_LIMIT],
            "examined_paths": examined,
            "omitted_candidate_paths": len(pending) - examined,
            "candidate_line_bound_reached": clipped,
            "omitted_observed_headings": max(
                0, len(shown) - _INDEXED_HEADING_DISPLAY_LIMIT
            ),
            "negative_evidence_admissible": False,
        }
        if shown:
            group["omitted_matching_entries"] = cast(
                "int", group["omitted_matching_entries"]
            ) + len(cast("list[dict[str, object]]", group["entries"]))
            group["entries"] = []
            group["selection"] = "all-literal-indexed-heading-terms"

    def exact_path_topic(self, group: dict[str, object], indexed: set[str]) -> None:
        """Prefer complete indexed basename locators over partial authored links."""
        if group["selection"] != "bounded-partial" or not any(
            row["kind"] == "declared-local-link"
            for row in cast("list[dict[str, object]]", group["entries"])
        ):
            return
        terms = _topic_terms(str(group["query"]))
        if len(terms) < 2:
            return
        paths = _indexed_document_paths(self.source, indexed, terms, complete_only=True)
        if not paths["shown"]:
            return
        # The complete path locator is not a content match or authored link.
        # Preserve the count of omitted partial matches, not a false absence.
        paths["selection"] = "all-literal-basename-terms"
        group["path_candidates"] = paths
        group["omitted_matching_entries"] = cast(
            "int", group["omitted_matching_entries"]
        ) + len(cast("list[dict[str, object]]", group["entries"]))
        group["entries"] = []

    def path_topic(self, group: dict[str, object], indexed: set[str]) -> None:
        """Fallback only when the authored topic projection gives no link."""
        if (
            "path_candidates" in group
            or group["selection"] != "bounded-partial"
            or any(
                row["kind"] == "declared-local-link"
                for row in cast("list[dict[str, object]]", group["entries"])
            )
        ):
            return
        terms = _topic_terms(str(group["query"]))
        if len(terms) < 2:
            return
        paths = _indexed_document_paths(self.source, indexed, terms)
        candidates = cast("list[dict[str, object]]", paths["shown"])
        if not candidates:
            return
        group["path_candidates"] = paths
        # A complete literal basename is already a useful path locator.
        # Read partial path candidates only, using the existing shared
        # one-hop member and physical-line budget, not an expanded scan.
        if set(cast("list[str]", candidates[0]["matched_path_terms"])) == terms:
            return
        group["path_candidate_context"] = self._path_context(candidates, terms)

    def _path_context(
        self, candidates: list[dict[str, object]], terms: set[str]
    ) -> dict[str, object]:
        best: tuple[int, dict[str, object]] = (0, {})
        examined = 0
        for row in candidates:
            path = str(row["path"])
            missing = terms - set(cast("list[str]", row["matched_path_terms"]))
            observed = self._read(path)
            if observed is None:
                continue
            examined += 1
            doc, lines = observed
            hit = _complete_path_heading(lines, missing, terms) or _section_match(
                lines, missing, terms
            )
            if hit is None:
                continue
            count, evidence = hit
            matched = len(terms) - len(missing) + count
            if matched > best[0]:
                best = (
                    matched,
                    {
                        "path": path,
                        "member_revision": doc["member_revision"],
                        **evidence,
                    },
                )
            if count == len(missing):
                break
        return {
            "coverage": "bounded-source-line-context-for-indexed-path-candidate",
            "examined_paths": examined,
            "omitted_paths": len(candidates) - examined,
            "source_byte_limit": _SECTION_BYTES,
            "line_limit": _SECTION_LINES,
            "entries": [best[1]] if best[0] else [],
            "negative_evidence_admissible": False,
        }


def _retain_heading_locator(
    group: dict[str, object], row: dict[str, object], evidence: dict[str, object]
) -> None:
    if evidence.get("locator_heading_only") is not True:
        return
    # One joint literal link+heading locator covers every topic term.
    # Unexamined alternatives remain counted, not asserted absent.
    group["omitted_matching_entries"] = (
        cast("int", group["omitted_matching_entries"])
        + len(cast("list[dict[str, object]]", group["entries"]))
        - 1
    )
    group["entries"] = [row]


def _section_candidates(
    group: dict[str, object],
) -> dict[tuple[str, str], dict[str, object]]:
    candidates: dict[tuple[str, str], dict[str, object]] = {}
    for row in cast("list[dict[str, object]]", group["entries"]):
        if row["kind"] == "declared-local-link" and str(row["target"]).lower().endswith(
            (".md", ".markdown")
        ):
            candidates.setdefault(
                (str(row["target"]), str(row.get("declared_fragment", ""))), row
            )
    return candidates


def _literal_fragment_scope(
    lines: list[tuple[int, str]], fragment: str
) -> tuple[list[tuple[int, str]], int] | None:
    """One exact literal heading label; not a rendered-fragment resolver."""
    headings = [
        (pos, line, marker)
        for pos, (line, text) in enumerate(lines)
        if (marker := _HEADING.match(text))
    ]
    matches = [
        (pos, heading)
        for pos, line, marker in headings
        if (heading := _heading_entry(marker, line)) is not None
        and str(heading["label"]).casefold() == fragment.casefold()
    ]
    if len(matches) != 1:
        return None
    start, heading = matches[0]
    level = cast("int", heading["level"])
    end = next(
        (
            pos
            for pos, _line, marker in headings
            if pos > start and len(marker["level"]) <= level
        ),
        len(lines),
    )
    # Do not silently cross source lines the conservative syntax observer
    # excluded; an unseen heading boundary cannot qualify the fragment.
    end = next(
        (
            pos
            for pos in range(start + 1, end)
            if lines[pos][0] != lines[pos - 1][0] + 1
        ),
        end,
    )
    return lines[start:end], cast("int", heading["line"])


def _section_windows(
    lines: list[tuple[int, str]], pos: int, starts_heading: bool
) -> Iterable[tuple[int, str, int]]:
    line = lines[pos][0]
    chunk: list[str] = []
    for offset, (number, value) in enumerate(lines[pos : pos + _SECTION_LINES]):
        if number != line + offset or (offset and _HEADING.match(value)):
            break
        chunk.append(value)
        excerpt = "\n".join(chunk)
        size = len(excerpt.encode("utf-8"))
        if size > _SECTION_BYTES:
            break
        if not starts_heading or any(part.strip() for part in chunk[1:]):
            yield number, excerpt, size


def _complete_path_heading(
    lines: list[tuple[int, str]], missing: set[str], terms: set[str]
) -> tuple[int, dict[str, object]] | None:
    """An authored heading covering all required literal terms, not body evidence."""
    for line, text in lines:
        if (marker := _HEADING.match(text)) is None:
            continue
        heading = _heading_entry(marker, line)
        if (
            heading is None
            or not terms <= _words(str(heading["label"]))
            or len(text.encode("utf-8")) > _SECTION_BYTES
        ):
            continue
        return len(missing), {
            "heading": heading["label"],
            "heading_line": line,
            "start_line": line,
            "end_line": line,
            "authored_excerpt": text,
            "additional_literal_terms": sorted(missing),
        }
    return None


def _section_match(
    lines: list[tuple[int, str]], missing: set[str], terms: set[str]
) -> tuple[int, dict[str, object]] | None:
    """Find a bounded physical line window adding literal words to the link."""
    heading: dict[str, object] | None = None
    best: tuple[tuple[int, int, int], dict[str, object]] | None = None
    for pos, (line, text) in enumerate(lines):
        marker = _HEADING.match(text)
        if marker:
            heading = _heading_entry(marker, line)
        if heading is None or not text.strip():
            continue
        for number, excerpt, size in _section_windows(lines, pos, marker is not None):
            # Do not count a heading outside the exact excerpt as matched text.
            words = _words(excerpt)
            matched = missing & words
            score = (len(matched), len(terms & words), -size)
            if matched and (best is None or score > best[0]):
                best = (
                    score,
                    {
                        "heading": heading["label"],
                        "heading_line": heading["line"],
                        "start_line": line,
                        "end_line": number,
                        "authored_excerpt": excerpt,
                        "additional_literal_terms": sorted(matched),
                    },
                )
    return (best[0][0], best[1]) if best is not None else None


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
    known = {}
    for path in selected[:_DOCUMENT_LIMIT]:
        document, lines = _read_document(source, path)
        known[path] = (document, lines)
        rows = _document_rows(source, path, indexed, lines)
        if document["state"] == "observed-bounded-syntax":
            document["observed_entries"] = len(rows)
        documents.append(document)
        rows_by_doc.append(rows)
    groups = [
        _topic_entries(topic, rows_by_doc, _ENTRY_LIMIT if len(topics) == 1 else 4)
        for topic in topics
    ]
    expansion = _SectionProjection(source, known)
    for group in groups:
        expansion.exact_path_topic(group, indexed)
        if "path_candidates" not in group:
            expansion.exact_indexed_heading_topic(group, indexed)
            expansion.topic(group)
    for group in groups:
        expansion.path_topic(group, indexed)
    return {
        "scope": "bounded authored ATX headings and local links, optional one-hop context and literal indexed document path fallback; not semantic ownership or rendered anchors",
        "documents": documents,
        **(
            {"section_documents": list(expansion.target_reads.values())}
            if expansion.target_reads
            else {}
        ),
        "omitted_documents": max(0, len(selected) - _DOCUMENT_LIMIT),
        **(groups[0] if len(groups) == 1 else {"topics": groups}),
        "member_byte_limit": _MEMBER_BYTES,
        "negative_evidence_admissible": False,
    }
