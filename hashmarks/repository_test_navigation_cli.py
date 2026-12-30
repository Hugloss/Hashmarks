"""CLI-specific bounded test-navigation defaults and legacy full mode."""

from __future__ import annotations

from typing import TYPE_CHECKING

from . import operation_contract as _help

if TYPE_CHECKING:
    from argparse import ArgumentParser, Namespace, _SubParsersAction
    from collections.abc import Callable

    from .codemap.evidence_graph import RepositoryRelationships


def add_test_navigation_cli(
    sub: _SubParsersAction[ArgumentParser],
    add_common_arguments: Callable[..., None],
    handler: Callable[[Namespace], int],
) -> None:
    command = sub.add_parser(
        "tests",
        help="show ordered bounded test-path evidence",
        description=_help.operation_description("tests"),
    )
    add_common_arguments(command, inherited=True)
    command.add_argument("query")
    command.add_argument("--max-depth", type=int, default=12, help=_help.MAX_DEPTH_HELP)
    command.add_argument(
        "--result-mode",
        choices=_help.operation_modes("tests"),
        default="navigation",
        help=_help.TEST_NAVIGATION_MODE_HELP,
    )
    command.add_argument(
        "--limit",
        type=int,
        help=f"{_help.TEST_NAVIGATION_LIMIT_HELP} (default {_help.TEST_NAVIGATION_DEFAULT_LIMIT})",
    )
    command.set_defaults(func=handler, automatic_update_check=True)


def test_navigation_response(
    relationships: RepositoryRelationships, args: Namespace
) -> dict[str, object]:
    if args.result_mode == "default":
        if args.limit is not None:
            raise ValueError("--limit requires navigation result mode")
        return relationships.tests(args.query, max_depth=args.max_depth)
    return relationships.test_navigation(
        args.query,
        max_depth=args.max_depth,
        limit=_help.TEST_NAVIGATION_DEFAULT_LIMIT if args.limit is None else args.limit,
    )
