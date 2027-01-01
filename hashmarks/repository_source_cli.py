"""Native CLI transport for canonical explicit source observations."""

from __future__ import annotations

from typing import TYPE_CHECKING

from . import operation_contract as _help
from .codemap.scoped_source_anchors import validated_scoped_anchors
from .codemap.source_line_correspondence import validated_source_lines
from .errors import RepositoryCliError
from .paths import normalize_relative_path

if TYPE_CHECKING:
    from argparse import ArgumentParser, Namespace, _SubParsersAction
    from collections.abc import Callable

    from .codemap import CodeMap


def _source_literal_observation(
    codemap: CodeMap, args: Namespace, requested: list[int]
) -> object:
    mode = args.result_mode
    literals = args.literal or []
    limit = args.limit if args.limit is not None else 50
    if mode == "literals":
        return codemap.source.scoped_literals(
            args.path,
            literals,
            limit=limit,
            context_lines=args.context_lines,
            balance_paths=args.balance_paths,
        )
    if mode == "scope":
        return codemap.source.scoped_occurrences(
            args.path, literals[0], limit=limit, context_lines=args.context_lines
        )
    return codemap.source.observe(
        args.path[0],
        literal=literals[0] if literals else None,
        limit=limit,
        context_lines=args.context_lines,
        lines=requested,
        anchor_context_lines=1 if requested else 0,
    )


def _source_anchor_cli_request(args: Namespace) -> dict[str, list[int]]:
    if args.literal or args.balance_paths or args.context_lines:
        raise RepositoryCliError("anchors mode uses explicit PATH:LINE locators only")
    requested: dict[str, list[int]] = {}
    for value in args.path:
        path, separator, line = value.rpartition(":")
        if not separator or not line.isascii() or not line.isdecimal():
            raise RepositoryCliError("anchors mode requires PATH:LINE locators")
        requested.setdefault(path, []).append(int(line))
    return validated_scoped_anchors(requested)


def _observe_scoped_anchors(
    codemap: CodeMap, requested: dict[str, list[int]]
) -> object:
    codemap.index.sync(list(requested))
    return codemap.source.scoped_anchors(requested)


def source_observation_request(args: Namespace) -> Callable[[CodeMap], object]:
    """Validate CLI selectors before opening repository state."""
    requested = validated_source_lines(args.line or ())
    mode = args.result_mode
    options = _source_observation_options(args)
    if mode == "anchors":
        selected = _source_anchor_cli_request(args)
        return lambda codemap: _observe_scoped_anchors(codemap, selected)
    _validate_source_cli_selectors(args)

    def observe(codemap: CodeMap) -> object:
        codemap.index.sync(args.path)
        if mode == "range":
            return codemap.source.range_receipt(
                args.path[0],
                start_byte=args.start_byte,
                end_byte=args.end_byte,
                **options,
            )
        if mode == "ecmascript":
            return codemap.source.ecmascript(args.path[0], **options)
        if mode == "bindings":
            return codemap.source.bindings(args.path[0], **options)
        return _source_literal_observation(codemap, args, requested)

    return observe


def _validate_source_cli_selectors(args: Namespace) -> None:
    _validate_source_literal_cli(args)
    if args.result_mode in {"scope", "literals"}:
        for path in args.path:
            normalize_relative_path(path, allow_root=False)
    if args.balance_paths and args.result_mode != "literals":
        raise RepositoryCliError("--balance-paths requires literals mode")


def _validate_source_literal_cli(args: Namespace) -> None:
    mode = args.result_mode
    literals = args.literal or []
    if not 1 <= len(args.path) <= (32 if mode in {"scope", "literals"} else 1):
        raise RepositoryCliError(
            "scope/literals require 1 to 32 explicit paths; other modes require one"
        )
    permitted = {"member": (0, 1), "scope": (1, 1), "literals": (1, 8)}
    low, high = permitted.get(mode, (0, 0))
    if not low <= len(literals) <= high or len(literals) != len(set(literals)):
        raise RepositoryCliError(
            "member accepts zero or one literal; scope one; literals 1 to 8 distinct strings"
        )
    if any(
        not value or len(value) > 256 or "\n" in value or "\r" in value
        for value in literals
    ):
        raise RepositoryCliError(
            "literal must be a nonempty single-line query <=256 characters"
        )
    if args.context_lines and not literals:
        raise RepositoryCliError("--context-lines requires --literal")
    if args.line and literals:
        raise RepositoryCliError("--line cannot be combined with --literal")
    if mode in permitted and args.limit is not None and not 1 <= args.limit <= 50:
        raise RepositoryCliError("literal observation limit must be between 1 and 50")


def _source_observation_options(args: Namespace) -> dict[str, int]:
    mode = args.result_mode
    if mode != "member" and args.line:
        raise RepositoryCliError("--line requires member mode")
    if mode == "range":
        if args.start_byte is None or args.end_byte is None:
            raise RepositoryCliError("range mode requires --start-byte and --end-byte")
    elif args.start_byte is not None or args.end_byte is not None:
        raise RepositoryCliError("byte coordinates require range mode")
    limit_modes = {"ecmascript", "bindings", "scope", "literals"}
    if args.literal and mode == "member":
        limit_modes.add("member")
    if args.limit is not None and mode not in limit_modes:
        raise RepositoryCliError(
            "--limit requires source literals, ecmascript or bindings mode"
        )
    if args.max_bytes is not None and mode not in {"range", "ecmascript", "bindings"}:
        raise RepositoryCliError(
            "--max-bytes requires range, ecmascript or bindings mode"
        )
    return {
        name: value
        for name, value in (("max_bytes", args.max_bytes), ("limit", args.limit))
        if value is not None
    }


def add_source_observation_cli(
    sub: _SubParsersAction[ArgumentParser],
    add_common_arguments: Callable[..., None],
    add_presentation: Callable[[ArgumentParser], None],
    handler: Callable[[Namespace], int],
) -> None:
    source = sub.add_parser(
        "source-observation",
        help="observe selected source members, exact literals, byte range or syntax facts",
        description=_help.operation_description("source_observation"),
    )
    add_common_arguments(source, inherited=True)
    add_presentation(source)
    source.add_argument(
        "path",
        nargs="+",
        help="explicit repository-relative members; anchors mode uses PATH:LINE locators",
    )
    source.add_argument(
        "--result-mode",
        choices=tuple(_help.operation_modes("source_observation")),
        default="member",
        help=_help.SOURCE_MODE_HELP
        + "; scope/literals: exact literal occurrences in selected members",
    )
    source.add_argument(
        "--start-byte", type=int, help="zero-based inclusive byte start"
    )
    source.add_argument("--end-byte", type=int, help="zero-based exclusive byte end")
    source.add_argument("--max-bytes", type=int, help=_help.SOURCE_BYTES_HELP)
    source.add_argument(
        "--limit",
        type=int,
        help=_help.SOURCE_LIMIT_HELP + "; literal, ecmascript and bindings modes only",
    )
    source.add_argument(
        "--line", type=int, action="append", help="1-based source line; repeatable"
    )
    source.add_argument(
        "--literal",
        action="append",
        help="exact single-line string; repeat for literals mode",
    )
    source.add_argument(
        "--context-lines",
        type=int,
        choices=(0, 1),
        default=0,
        help="include one neighboring physical line around each literal match",
    )
    source.add_argument(
        "--balance-paths",
        action="store_true",
        help="literals mode: prefer witnesses across paths under a truncated result cap",
    )
    source.set_defaults(func=handler, automatic_update_check=True)
