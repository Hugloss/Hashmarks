"""One CLI output owner for validated repository packets and plain projection."""

from __future__ import annotations

import codecs
import json
import logging
import os
import sys
from pathlib import Path
from typing import cast

from hashmarks._command_output import log_command_output

from .codemap.source_languages import SOURCE_LANGUAGES
from .codemap.task_evidence_contract import read_task_evidence
from .errors import RepositoryCliError
from .evidence_inspection import task_brief_projection
from .evidence_presentation_response import presentation_response
from .evidence_presentation_text import encode_record

logger = logging.getLogger(__name__)


def _print(
    value: object,
    *,
    compact: bool = False,
    printable_unicode: bool = False,
    sort_keys: bool = True,
) -> None:
    utf8 = (
        printable_unicode
        and codecs.lookup(sys.stdout.encoding or "ascii").name == "utf-8"
    )
    rendered = json.dumps(
        value,
        indent=None if compact else 2,
        separators=(",", ":") if compact else None,
        sort_keys=sort_keys,
        ensure_ascii=not utf8,
    )
    if utf8 and (not rendered.isascii() or "\x7f" in rendered):
        # JSON has already escaped newlines inside strings. Keep formatting
        # newlines, and escape any other nonprintable characters individually.
        escapes = {
            ord(char): json.dumps(char)[1:-1]
            for char in set(rendered)
            if char != "\n" and not char.isprintable()
        }
        if escapes:
            rendered = rendered.translate(escapes)
    log_command_output(logger, rendered)


def _python_member(path: object) -> bool:
    return (
        isinstance(path, str)
        and SOURCE_LANGUAGES.get(Path(path).suffix.lower()) == "python"
    )


def _python_source_output(operation: str, packet: dict[str, object]) -> bool:
    if operation not in {"outline", "source"}:
        return False
    if _python_member(packet.get("path")):
        return True
    if operation != "source" or packet.get("ambiguous") is not True:
        return False
    matches = packet.get("matches")
    return (
        isinstance(matches, list)
        and bool(matches)
        and all(
            isinstance(match, dict) and _python_member(match.get("path"))
            for match in matches
        )
    )


CLI_TASK_BRIEF_SCHEMA = "hashmarks.cli-task-evidence-brief.v1"


def _validate_brief_save_path(path: str | None, *, brief: bool) -> None:
    if path is None:
        return
    if not brief:
        raise RepositoryCliError("--save-full requires --brief")
    if os.path.lexists(path):
        raise RepositoryCliError("--save-full target already exists")
    if not Path(path).parent.is_dir():
        raise RepositoryCliError("--save-full target directory does not exist")


def _save_full_task_packet(path: str, packet: object) -> None:
    """Write an explicitly requested caller-owned output, never overwrite."""
    serialized = json.dumps(
        packet, ensure_ascii=True, separators=(",", ":"), sort_keys=True
    )
    try:
        # Match simple output redirection, except that an existing target is
        # rejected and the new artifact is private by default on POSIX.
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write(serialized + "\n")
    except OSError as exc:
        raise RepositoryCliError(f"cannot save full task evidence: {exc}") from exc


def _print_brief_task_evidence(value: object, *, save_full: str | None) -> None:
    """Emit the shared readable facts while optionally exporting exact full v5."""
    native = read_task_evidence(value)
    facts = task_brief_projection(native)
    if save_full is not None:
        _save_full_task_packet(save_full, native)
    _print(
        {
            "schema": CLI_TASK_BRIEF_SCHEMA,
            **facts,
            "source_evidence_identity": native["evidence_packet_identity"],
            "portable_baseline": False,
            "full_v5_saved": save_full is not None,
        },
        compact=True,
    )


def _print_plain_task_evidence(value: object) -> None:
    """Display the existing validated initial text, not a portable packet."""
    envelope = presentation_response(
        "task_evidence", value, format="text", result_mode="initial"
    )
    projection = cast("dict[str, object]", envelope["presentation"])
    native = cast("dict[str, object]", envelope["result"])
    text = projection["text"]
    if not isinstance(text, str):
        raise RuntimeError("initial text projection is unavailable")
    footer = (
        f"\nSource schema: {projection['source_schema']}; "
        f"initial evidence identity: {native['evidence_packet_identity']}; "
        f"source evidence identity: {native['source_evidence_identity']}."
        f"\nCoverage: {projection['coverage']}; authority: {projection['authority']}; "
        f"execution effect: {projection['execution_effect']}."
        f"\nProjection disclosure: {encode_record(projection['unprojected_sections'])}."
        "\nNavigation only; not a saved comparison packet. For a portable full v5 "
        "baseline before editing: hashmarks task-evidence TASK --result-mode default "
        "--presentation none > prior.json."
    )
    # Keep intended physical records, escaping other nonprintable characters
    # and characters unavailable in the selected terminal encoding.
    rendered = text + footer
    escapes = {
        ord(char): json.dumps(char)[1:-1]
        for char in set(rendered)
        if char != "\n" and not char.isprintable()
    }
    encoding = sys.stdout.encoding or "utf-8"
    safe = (
        rendered.translate(escapes)
        .encode(encoding, errors="backslashreplace")
        .decode(encoding)
    )
    log_command_output(logger, safe)
