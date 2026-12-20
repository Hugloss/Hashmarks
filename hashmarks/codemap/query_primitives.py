from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator
from functools import lru_cache

from .python_ast import identifier_terms

_WORD_RE = re.compile(r"[^\W\d]\w*")


def _identifier_continuation(char: str) -> bool:
    # Unlike regex \w, identifier continuations include combining marks.
    # Keep JavaScript's dollar sign and join controls inside task names too.
    return (
        char.isalnum()
        or char in "_$"
        or (
            not char.isascii()
            and (("a" + char).isidentifier() or char in "\u200c\u200d")
        )
    )


def _task_identifier_end(text: str, start: int) -> int:
    pos = start
    if pos < len(text) and text[pos] == "#":
        pos += 1
    if pos == len(text) or not (text[pos].isidentifier() or text[pos] == "$"):
        return start
    pos += 1
    while pos < len(text) and _identifier_continuation(text[pos]):
        pos += 1
    return pos


def _task_identifiers(task: str) -> Iterator[str]:
    """Keep task names whole, including dotted scopes and private members."""
    start = 0
    while start < len(task):
        end = _task_identifier_end(task, start)
        if end == start:
            start += 1
            continue
        while end < len(task) and task[end] == ".":
            member_end = _task_identifier_end(task, end + 1)
            if member_end == end + 1:
                break
            end = member_end
        yield task[start:end]
        start = end


def _task_words(task: str) -> Iterator[str]:
    for identifier in _task_identifiers(task):
        yield from identifier.split(".")


def _python_identifier_aliases(task: str, terms: set[str]) -> dict[str, str]:
    """Python's parser normalizes identifiers before the index sees them."""
    if task.isascii():
        return {}
    aliases = {}
    for token in _task_identifiers(task):
        literal = token.lower()
        if literal in terms and all(part.isidentifier() for part in token.split(".")):
            canonical = unicodedata.normalize("NFKC", token).lower()
            if canonical != literal:
                aliases[literal] = canonical
    return aliases


def _identifier_shape(text: str) -> str:
    """Compare snake and camel shapes without dropping non-ASCII letters."""
    return "".join(
        char for char in text.lower() if char != "_" and _identifier_continuation(char)
    )


def _has_structural_term(text: str, term: str) -> bool:
    """Allow underscore-delimited test markers, never a partial Unicode name."""

    def boundary(char: str) -> bool:
        return char == "_" or (char != "#" and not _identifier_continuation(char))

    start = text.find(term)
    while start >= 0:
        end = start + len(term)
        if (start == 0 or boundary(text[start - 1])) and (
            end == len(text) or boundary(text[end])
        ):
            return True
        start = text.find(term, start + 1)
    return False


def _identifier_query_parts(query: str) -> tuple[str, ...]:
    parts = tuple(query.strip().split("."))
    return (
        parts if len(parts) <= 2 and all(part.isidentifier() for part in parts) else ()
    )


_TASK_STOPWORDS = frozenset(
    [
        "a",
        "an",
        "the",
        "and",
        "or",
        "but",
        "if",
        "then",
        "else",
        "when",
        "where",
        "what",
        "which",
        "who",
        "why",
        "how",
        "does",
        "do",
        "did",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "to",
        "of",
        "in",
        "on",
        "at",
        "by",
        "for",
        "from",
        "with",
        "without",
        "into",
        "through",
        "over",
        "under",
        "between",
        "about",
        "against",
        "during",
        "before",
        "after",
        "above",
        "below",
        "up",
        "down",
        "out",
        "off",
        "again",
        "further",
        "then",
        "once",
        "here",
        "there",
        "all",
        "any",
        "both",
        "each",
        "few",
        "more",
        "most",
        "other",
        "some",
        "such",
        "no",
        "nor",
        "not",
        "only",
        "own",
        "same",
        "so",
        "than",
        "too",
        "very",
        "can",
        "will",
        "just",
        "should",
        "now",
        "need",
        "needs",
        "needed",
        "change",
        "changes",
        "changing",
        "include",
        "including",
        "relevant",
        "likely",
        "affected",
        "affect",
        "remains",
        "remain",
        "untouched",
        "first",
        "start",
        "appropriate",
        "instead",
        "predict",
        "reconsidered",
        "responsibility",
        "capability",
        "file",
        "files",
        "why",
        "local",
        "move",
        "name",
        "area",
        "fact",
        "facts",
        "describe",
        "rule",
        "rules",
        "one",
        "two",
        "also",
        "must",
        "would",
        "could",
        "should",
        "may",
        "might",
        "belongs",
        "belong",
        "happen",
        "happens",
    ]
)


@lru_cache(maxsize=8192)
def _query_terms(query: str) -> tuple[str, ...]:
    """Return immutable normalized query terms with bounded process-local reuse.

    Tokenization is pure. Reusing it avoids rebuilding the same identifier-term
    sets in scoring/reranking inner loops while retaining no repository authority.
    """
    terms: set[str] = set()
    tokens = _WORD_RE.findall(query)
    parts = _identifier_query_parts(query)
    if parts and not query.isascii():
        tokens.extend((".".join(parts), *parts))
    for token in tokens:
        terms.update(identifier_terms(token))
    # Very short terms are usually noise in code retrieval.
    return tuple(
        sorted(
            (term for term in terms if len(term) >= 2),
            key=lambda value: (-len(value), value),
        )
    )


_TASK_GOVERNANCE_CUES = frozenset(
    {
        "owner",
        "owners",
        "ownership",
        "owns",
        "owned",
        "authority",
        "authoritative",
        "belongs",
        "belong",
        "boundary",
        "boundaries",
        "architectural",
        "architecture",
        "forbidden",
        "allowed",
        "contract",
        "contracts",
        "invariant",
        "invariants",
        "review",
        "proposal",
        "should",
        "must",
        "never",
        "responsibility",
    }
)

_TASK_EVIDENCE_FAMILIES: tuple[tuple[frozenset[str], tuple[str, ...]], ...] = (
    (
        frozenset(
            {
                "privacy",
                "private",
                "public",
                "secret",
                "secrets",
                "leak",
                "leaking",
                "redact",
                "redaction",
                "sanitize",
                "sanitized",
            }
        ),
        ("privacy", "security", "confidentiality", "redaction", "exposure"),
    ),
    (
        frozenset(
            {
                "observe",
                "observer",
                "observability",
                "diagnostic",
                "diagnostics",
                "log",
                "logs",
                "logging",
                "metric",
                "metrics",
                "status",
            }
        ),
        ("observability", "diagnostics", "logging", "metrics", "status"),
    ),
    (
        frozenset({"local", "offline", "checkout", "repository", "workspace"}),
        ("local", "offline", "repository", "workspace"),
    ),
    (
        frozenset({"ci", "cd", "pipeline", "release", "delivery", "automation"}),
        ("ci", "cd", "pipeline", "release", "delivery", "automation"),
    ),
    (
        frozenset(
            {
                "lock",
                "lockfile",
                "fingerprint",
                "hash",
                "digest",
                "identity",
                "provenance",
            }
        ),
        ("lock", "identity", "fingerprint", "digest", "provenance"),
    ),
    (
        frozenset(
            {
                "dependency",
                "dependencies",
                "package",
                "packages",
                "lockfile",
                "materialize",
                "materialization",
                "resolution",
            }
        ),
        ("dependency", "lockfile", "package", "materialization", "resolution"),
    ),
    (
        frozenset({"browser"}),
        ("browser", "preflight"),
    ),
    (
        frozenset({"observer", "readonly", "read_only", "read-only"}),
        ("observer", "readonly"),
    ),
    (
        frozenset({"snapshot", "snapshots", "content", "workspace", "sandbox"}),
        ("snapshot", "content", "workspace", "sandbox"),
    ),
    (
        frozenset({"retry", "retries", "backoff", "network", "egress"}),
        ("retry", "network", "backoff", "egress"),
    ),
    (
        frozenset(
            {
                "capacity",
                "resource",
                "resources",
                "headroom",
                "memory",
                "cpu",
                "pressure",
                "limit",
                "limits",
            }
        ),
        ("capacity", "resource", "headroom", "memory", "cpu", "limits"),
    ),
)
