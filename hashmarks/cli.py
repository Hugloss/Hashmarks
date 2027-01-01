from __future__ import annotations

import argparse
import json
import logging
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import TextIO

from hashmarks._command_output import log_command_output

from ._version import __version__
from .client import (
    DaemonCompatibilityError,
    DaemonProtocolError,
    DaemonUnavailableError,
    IdentityClient,
    RepositoryIdentityMode,
    StateDirectoryError,
    prepare_default_state_dir,
)
from .errors import UserFacingError
from .file_store import UnstableFileError
from .input_observation import DEFAULT_MAX_INPUT_MEMBERS
from .mcp_launch import installed_mcp_command
from .observation import UnstableObservationError
from .opencode_registration import (
    effective_command_uses_executable,
    inspect_effective_hashmarks_command,
)
from .paths import canonical_host_path
from .release_update import (
    ReleaseCheckError,
    ReleaseInfo,
    StandaloneUpgradeError,
    automatic_check_allowed,
    delegate_standalone_upgrade,
    fetch_latest_release,
    periodic_release_check,
    standalone_upgrade_command,
)

logger = logging.getLogger(__name__)


def _version(args: argparse.Namespace) -> int:
    del args
    _print({"version": __version__})
    return 0


def _workspace(value: str) -> Path:
    return canonical_host_path(value)


def _client(args: argparse.Namespace) -> IdentityClient:
    return IdentityClient(
        args.workspace, state_dir=args.state_dir, timeout=args.timeout
    )


def _print(value: object) -> None:
    log_command_output(logger, json.dumps(value, indent=2, sort_keys=True))


def _text(*values: object, file: TextIO | None = None) -> None:
    for value in values:
        log_command_output(logger, value, file=file)


def _interactive_terminal() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


def _render_release(release: ReleaseInfo, *, announce: bool) -> None:
    if announce:
        _text("A newer Hashmarks version is available.", "")
    _text(
        f"Hashmarks {release.current_version}",
        f"Latest: {release.latest_version}",
    )


def _render_external_upgrade_guidance(latest_version: str) -> None:
    tag = f"v{latest_version}"
    _text(
        "",
        "This installation is managed outside Hashmarks.",
        "Use the native mechanism that installed or owns this Hashmarks installation.",
        "Hashmarks does not detect, validate, or certify that package-manager state.",
        "",
        "Exact GitHub release (wheel and source distribution):",
        f"    https://github.com/Hugloss/Hashmarks/releases/tag/{tag}",
        "",
        "No changes were made.",
    )


def _render_standalone_upgrade(
    release: ReleaseInfo,
    command: str,
    *,
    announce: bool,
) -> None:
    _render_release(release, announce=announce)
    _text(
        "",
        "This installation uses the Hashmarks standalone installer.",
        "",
        "Native upgrade command:",
        "",
        f"    {command}",
    )


def _prompt_upgrade() -> bool:
    _text("", "[1] Upgrade now", "[2] Skip for now")
    return input("Select [1/2]: ").strip() == "1"


def _delegate_selected_standalone_upgrade(command: str) -> None:
    _text(
        "",
        "Delegating update to the Hashmarks standalone installer.",
        "Hashmarks exits before the installer mutates the installation.",
        "Restart Hashmarks after the upgrade completes.",
    )
    delegate_standalone_upgrade(command)


def _upgrade(args: argparse.Namespace) -> int:
    del args
    release = fetch_latest_release(__version__, timeout=5.0)
    if not release.update_available:
        if release.current_version == release.latest_version:
            _text(f"Hashmarks {release.current_version} is up to date.")
        else:
            _text(
                f"Hashmarks {release.current_version} is newer than the latest "
                f"stable release {release.latest_version}.",
                "No changes were made.",
            )
        return 0

    command = standalone_upgrade_command(release.latest_version)
    if command is None:
        _render_release(release, announce=False)
        _render_external_upgrade_guidance(release.latest_version)
        return 0

    _render_standalone_upgrade(release, command, announce=False)
    if not _interactive_terminal():
        _text("", "No changes were made.")
        return 0
    if not _prompt_upgrade():
        _text("Upgrade skipped.")
        return 0
    _delegate_selected_standalone_upgrade(command)
    return 0


def _maybe_offer_periodic_upgrade() -> None:
    interactive = _interactive_terminal()
    if not automatic_check_allowed(interactive=interactive):
        return
    release = periodic_release_check(
        __version__,
        interactive=interactive,
    )
    if release is None:
        return
    upgrade_command = standalone_upgrade_command(release.latest_version)
    if upgrade_command is None:
        _render_release(release, announce=True)
        _render_external_upgrade_guidance(release.latest_version)
        return

    _render_standalone_upgrade(release, upgrade_command, announce=True)
    if not _prompt_upgrade():
        _text("Upgrade skipped for now.")
        return
    _delegate_selected_standalone_upgrade(upgrade_command)


def _daemon_serve_command(workspace: Path, state: Path) -> list[str]:
    command = [sys.executable]
    if not getattr(sys, "frozen", False):
        command.extend(["-m", "hashmarks.cli"])
    command.extend(
        [
            "--workspace",
            str(workspace),
            "--state-dir",
            str(state),
            "daemon",
            "serve",
        ]
    )
    return command


def _daemon_start(args: argparse.Namespace) -> int:
    client = _client(args)
    try:
        status = client.status()
    except DaemonUnavailableError:
        pass
    except DaemonCompatibilityError as exc:
        raise SystemExit(
            f"an incompatible identity daemon is already present at {client.socket_path}: {exc}; "
            "stop/terminate the old daemon before starting this version"
        ) from exc
    else:
        _print({"already_running": True, **status})
        return 0

    workspace = canonical_host_path(args.workspace)
    state = (
        prepare_default_state_dir(workspace)
        if args.state_dir is None
        else canonical_host_path(args.state_dir)
    )
    state.mkdir(parents=True, exist_ok=True)
    log_path = state / "identity-daemon.log"
    log = log_path.open("ab", buffering=0)
    cmd = _daemon_serve_command(workspace, state)
    subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=log,
        stderr=log,
        start_new_session=True,
        close_fds=True,
    )
    log.close()
    deadline = time.monotonic() + args.start_timeout
    while time.monotonic() < deadline:
        try:
            status = client.status()
        except (DaemonUnavailableError, DaemonCompatibilityError):
            time.sleep(0.05)
            continue
        _print({"started": True, "log": str(log_path), **status})
        return 0
    raise SystemExit(f"daemon did not become ready; see {log_path}")


def _daemon_serve(args: argparse.Namespace) -> int:
    from .daemon import IdentityDaemon

    daemon = IdentityDaemon(args.workspace, state_dir=args.state_dir)
    daemon.serve_forever()
    return 0


def _daemon_status(args: argparse.Namespace) -> int:
    value = _client(args).status()
    _print(value)
    return 0


def _daemon_stop(args: argparse.Namespace) -> int:
    value = _client(args).stop()
    _print(value)
    return 0


def _snapshot(args: argparse.Namespace) -> int:
    from .identity import RepositoryIdentity

    with RepositoryIdentity(
        args.workspace,
        state_dir=args.state_dir,
        mode=args.mode,
        timeout=args.timeout,
    ) as identity:
        snapshot = identity.snapshot(*args.input, verify=args.verify)
    _print(snapshot.as_dict())
    return 0


def _observe_inputs(args: argparse.Namespace) -> int:
    from .identity import RepositoryIdentity

    with RepositoryIdentity(
        args.workspace,
        state_dir=args.state_dir,
        mode=args.mode,
        timeout=args.timeout,
    ) as identity:
        observation = identity.observe_inputs(
            *args.input,
            exclude=args.exclude,
            require_matches=not args.allow_unmatched,
            verify=args.verify,
            max_members=args.max_members,
        )
    _print(observation.as_dict())
    return 0


def _stats(args: argparse.Namespace) -> int:
    from .identity import RepositoryIdentity

    with RepositoryIdentity(
        args.workspace,
        state_dir=args.state_dir,
        mode=args.mode,
        timeout=args.timeout,
    ) as identity:
        value = identity.stats()
    _print(value)
    return 0


def _prune_targets(args: argparse.Namespace) -> tuple[Path, ...]:
    from .cache_retention import real_directory, regular_file
    from .client import default_state_dir
    from .state_prune import find_state_dirs

    if args.all_under:
        if args.state_dir is not None:
            raise UserFacingError("--all-under cannot be combined with --state-dir")
        roots = [Path(path).expanduser() for path in args.all_under]
        for root in roots:
            if not real_directory(root):
                raise UserFacingError(f"not a directory: {root}")
        return find_state_dirs(roots)
    state = args.state_dir or default_state_dir(args.workspace)
    if not real_directory(state):
        raise UserFacingError(f"state directory is not a real directory: {state}")
    if state == args.workspace or state in args.workspace.parents:
        raise UserFacingError("refusing to prune a workspace or its parent")
    if state.name != ".hashmarks" and not any(
        regular_file(state / name)
        for name in ("identity.sqlite3", "codemap.sqlite3", "context-cache.sqlite3")
    ):
        raise UserFacingError("no Hashmarks store in the supplied state directory")
    return (state,)


def _prune(args: argparse.Namespace) -> int:
    from .cache_retention import cutoff_time
    from .state_prune import prune_state_dir

    cutoff_time(args.max_age_days, None)
    if args.keys_from is not None and not args.shared:
        raise UserFacingError("--keys-from requires --shared")
    if args.shared:
        from .codemap.cache_locations import prune_shared_cache

        if args.state_dir is not None or args.all_under:
            raise UserFacingError(
                "--shared is separate from --state-dir and --all-under"
            )
        shared = prune_shared_cache(
            max_age_days=args.max_age_days,
            dry_run=args.dry_run,
            keys=(
                args.keys_from.read_text(encoding="ascii").splitlines()
                if args.keys_from is not None
                else None
            ),
        )
        _print(
            {
                "shared_root": str(shared.shared_root),
                "dry_run": args.dry_run,
                "removed": [str(path) for path in shared.removed],
                "keys_scanned": shared.keys_scanned,
                "idle_keys": shared.idle_keys,
                "empty_databases": shared.empty_databases,
                "expired_databases": shared.expired_databases,
                "database_disk_bytes": shared.database_disk_bytes,
                "directory_disk_bytes": shared.directory_disk_bytes,
                "snapshot_disk_bytes": shared.snapshot_disk_bytes,
                "removable_disk_bytes": shared.removable_disk_bytes,
                "retained_payload_bytes": shared.retained_payload_bytes,
                "artifact_rows": shared.artifact_rows,
                "artifact_payload_bytes": shared.artifact_payload_bytes,
                "reclaimed_bytes": shared.reclaimed_bytes,
                "skipped_databases": [str(path) for path in shared.skipped_databases],
            }
        )
        return int(bool(shared.skipped_databases))
    reports = []
    total = 0
    for state in _prune_targets(args):
        report = prune_state_dir(
            state, max_age_days=args.max_age_days, dry_run=args.dry_run
        )
        total += report.reclaimed_bytes
        reports.append(
            {
                "state_dir": str(report.state_dir),
                "removed": [str(path) for path in report.removed],
                "reclaimed_bytes": report.reclaimed_bytes,
                "context_blobs": report.context_blobs,
                "context_bytes": report.context_bytes,
            }
        )
    if args.all_under:
        _print(
            {"dry_run": args.dry_run, "state_dirs": reports, "reclaimed_bytes": total}
        )
    else:
        _print({"dry_run": args.dry_run, **reports[0]})
    return 0


def _doctor(args: argparse.Namespace) -> int:
    from .identity import RepositoryIdentity

    with RepositoryIdentity(
        args.workspace,
        state_dir=args.state_dir,
        mode=args.mode,
        timeout=args.timeout,
    ) as identity:
        value = identity.doctor()
    if args.mcp:
        from .mcp_readiness import mcp_readiness

        value = {
            **value,
            "mcp": mcp_readiness(
                args.workspace,
                state_dir=args.state_dir,
                tool_names=args.mcp_tool,
                query_surfaces=getattr(args, "mcp_query_surface", None),
            ),
        }
    _print(value)
    return 0


def _mcp(args: argparse.Namespace) -> int:
    if args.contract:
        from .mcp_launch import current_contract_summary

        if args.tool or args.query_surface:
            raise UserFacingError(
                "--contract describes the full MCP catalog and cannot be filtered"
            )
        _print(
            current_contract_summary(
                str(args.workspace),
                state_dir=str(args.state_dir) if args.state_dir is not None else None,
            )
        )
        return 0

    from .mcp_server import run_stdio

    run_stdio(
        args.workspace,
        state_dir=args.state_dir,
        tool_names=args.tool,
        query_surfaces=getattr(args, "query_surface", None),
    )
    return 0


def _installed_hashmarks_executable() -> Path:
    if getattr(sys, "frozen", False):
        return canonical_host_path(sys.executable)
    resolved = shutil.which("hashmarks")
    if resolved is None:
        raise UserFacingError(
            "hashmarks executable is not on PATH; install the standalone binary first"
        )
    return canonical_host_path(resolved)


def _install(args: argparse.Namespace) -> int:
    if not args.opencode:
        raise UserFacingError("choose a host to register, for example --opencode")
    opencode = shutil.which("opencode")
    if opencode is None:
        raise UserFacingError("opencode executable is not on PATH")
    executable = _installed_hashmarks_executable()
    command = [
        opencode,
        "mcp",
        "add",
        "hashmarks",
        "--",
        *installed_mcp_command(executable, "."),
    ]
    result = subprocess.run(command, check=False)
    if result.returncode != 0:
        raise UserFacingError(
            f"OpenCode rejected Hashmarks MCP registration (exit {result.returncode})"
        )
    effective_command, diagnostic = inspect_effective_hashmarks_command(opencode)
    payload = {
        "host": "opencode",
        "registered": True,
        "hashmarks": str(executable),
        "workspace": ".",
    }
    if effective_command is None:
        payload["effective_registration"] = "unverified"
        payload["diagnostic"] = diagnostic
    elif effective_command_uses_executable(effective_command, executable):
        payload["effective_registration"] = "active"
    else:
        payload["effective_registration"] = "shadowed"
        payload["effective_command"] = effective_command
        payload["warning"] = (
            "OpenCode's effective project configuration shadows the installed "
            "Hashmarks registration; Hashmarks did not modify project configuration."
        )
    _print(payload)
    return 0


def _add_mode_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--mode",
        choices=tuple(mode.value for mode in RepositoryIdentityMode),
        default=RepositoryIdentityMode.AUTO.value,
        help="auto uses a running daemon and safely falls back to local identity",
    )


def _add_common_arguments(
    parser: argparse.ArgumentParser, *, inherited: bool = False
) -> None:
    default = argparse.SUPPRESS if inherited else "."
    parser.add_argument(
        "--workspace",
        default=default,
        help="repository root (default current directory)",
    )
    parser.add_argument(
        "--state-dir",
        help="directory for state bound to this workspace (default .hashmarks)",
        default=argparse.SUPPRESS if inherited else None,
    )
    parser.add_argument(
        "--timeout",
        help="daemon request timeout in seconds (default 30)",
        type=float,
        default=argparse.SUPPRESS if inherited else 30.0,
    )


def _add_daemon_cli(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    version = sub.add_parser("version")
    version.set_defaults(func=_version, automatic_update_check=False)

    daemon = sub.add_parser("daemon")
    daemon.set_defaults(automatic_update_check=False)
    daemon_sub = daemon.add_subparsers(dest="daemon_command", required=True)
    start = daemon_sub.add_parser("start")
    _add_common_arguments(start, inherited=True)
    start.add_argument(
        "--start-timeout",
        type=float,
        default=60.0,
        help="seconds to wait for daemon startup (default 60)",
    )
    start.set_defaults(func=_daemon_start)
    serve = daemon_sub.add_parser("serve")
    _add_common_arguments(serve, inherited=True)
    serve.set_defaults(func=_daemon_serve)
    status = daemon_sub.add_parser("status")
    _add_common_arguments(status, inherited=True)
    status.set_defaults(func=_daemon_status)
    stop = daemon_sub.add_parser("stop")
    _add_common_arguments(stop, inherited=True)
    stop.set_defaults(func=_daemon_stop)


def _add_identity_cli(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    snapshot = sub.add_parser("snapshot")
    _add_common_arguments(snapshot, inherited=True)
    _add_mode_argument(snapshot)
    snapshot.add_argument(
        "--input",
        action="append",
        required=True,
        help="workspace input path or pattern, repeatable",
    )
    snapshot.add_argument(
        "--verify",
        action="store_true",
        help="verify input content by reading the selected files",
    )
    snapshot.set_defaults(func=_snapshot, automatic_update_check=True)

    _add_input_observation_cli(sub)

    stats = sub.add_parser("stats")
    _add_common_arguments(stats, inherited=True)
    _add_mode_argument(stats)
    stats.set_defaults(func=_stats, automatic_update_check=True)

    from .cache_retention import DEFAULT_AGE_DAYS

    prune = sub.add_parser("prune", help="remove stale scratch and derived cache data")
    _add_common_arguments(prune, inherited=True)
    prune.add_argument(
        "--max-age-days",
        type=float,
        default=DEFAULT_AGE_DAYS,
        help="retention in days (default: %(default)s)",
    )
    prune.add_argument(
        "--shared",
        action="store_true",
        help="prune the shared snapshot and artifact cache across repositories",
    )
    prune.add_argument(
        "--keys-from",
        type=Path,
        metavar="FILE",
        help="with --shared, retire only whole caches listed by exact key, one per line",
    )
    prune.add_argument(
        "--dry-run",
        action="store_true",
        help="preview eligible cache data without removing it",
    )
    prune.add_argument(
        "--all-under",
        action="append",
        default=None,
        metavar="DIR",
        help="prune every .hashmarks state dir found below DIR (repeatable)",
    )
    prune.set_defaults(func=_prune, automatic_update_check=False)

    doctor = sub.add_parser("doctor")
    _add_common_arguments(doctor, inherited=True)
    _add_mode_argument(doctor)
    doctor.add_argument(
        "--mcp",
        action="store_true",
        help=(
            "also qualify the local read-only MCP catalog and emit a "
            "diagnostic-only machine-readable readiness receipt"
        ),
    )
    from .mcp_contract import MCP_AVAILABLE_TOOL_NAMES

    doctor.add_argument(
        "--mcp-tool",
        action="append",
        choices=MCP_AVAILABLE_TOOL_NAMES,
        default=None,
        help="with --mcp, qualify an explicit tool projection",
    )
    from .codemap.repository_intelligence_query import QUERY_SURFACES

    doctor.add_argument(
        "--mcp-query-surface",
        action="append",
        choices=QUERY_SURFACES,
        default=None,
        help=(
            "with --mcp, restrict repository_intelligence_query to selected "
            "canonical query surfaces"
        ),
    )
    doctor.set_defaults(func=_doctor, automatic_update_check=True)


def _add_input_observation_cli(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    observe = sub.add_parser(
        "observe-inputs", help="observe selected-input identity and complete inventory"
    )
    _add_common_arguments(observe, inherited=True)
    _add_mode_argument(observe)
    observe.add_argument(
        "--input",
        action="append",
        default=[],
        help="workspace input path or pattern, repeatable",
    )
    observe.add_argument(
        "--exclude",
        action="append",
        default=[],
        help="exclude matching workspace members, repeatable",
    )
    observe.add_argument(
        "--allow-unmatched",
        action="store_true",
        help="accept input patterns that match no members",
    )
    observe.add_argument(
        "--verify",
        action="store_true",
        help="verify input content by reading the selected files",
    )
    observe.add_argument(
        "--max-members",
        type=int,
        default=DEFAULT_MAX_INPUT_MEMBERS,
        help="maximum selected files in the inventory",
    )
    observe.set_defaults(func=_observe_inputs, automatic_update_check=True)


_UNKNOWN_COMMAND_GUIDANCE = {
    "search": "Try hashmarks find QUERY for indexed paths/symbols or hashmarks grep QUERY for lexical matches.",
    "query": "Try hashmarks task-evidence TASK --result-mode initial --presentation text for a repository question, or hashmarks repository-intelligence-query --input-json FILE for a structured query.",
    "read": "For a known file read it directly. Try hashmarks source PATH::QUALNAME for an exact symbol or hashmarks outline PATH for structure.",
}


class _RootCommandParser(argparse.ArgumentParser):
    def _check_value(self, action: argparse.Action, value: object) -> None:
        # Let argparse identify the actual parsed command token. Inspecting argv
        # or matching its rendered error could mistake option values for verbs.
        try:
            super()._check_value(action, value)
        except argparse.ArgumentError:
            hint = (
                _UNKNOWN_COMMAND_GUIDANCE.get(value)
                if action.dest == "command" and isinstance(value, str)
                else None
            )
            if hint is None:
                raise
            self.exit(2, f"{self.prog}: error: unknown command {value!r}. {hint}\n")


def main(argv: list[str] | None = None) -> int:
    parser = _RootCommandParser(
        prog="hashmarks",
        usage=(
            "%(prog)s [-h] [--version] [--workspace DIR] [--state-dir DIR] "
            "[--timeout SECONDS] COMMAND [args]"
        ),
        description=(
            "Coding quick-start (choose the smallest evidence request):\n"
            "  Known file: read it directly. Known symbol: hashmarks find SYMBOL --limit 4\n"
            "  Known name, code/tests: hashmarks find SYMBOL --result-mode member-brief\n"
            "  Documentation topics: hashmarks orient --toc 'TERM' [--toc 'OTHER']\n"
            "  Exact symbol: hashmarks structural-locality PATH::SYMBOL --result-mode member-brief\n"
            "  Unknown edit owner: hashmarks task-evidence 'QUESTION' --brief\n"
            "  Related tests: hashmarks tests PATH --limit 8\n"
            "Bounded navigation is not runtime proof or test sufficiency."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"hashmarks version {__version__}",
    )
    _add_common_arguments(parser)
    parser.set_defaults(automatic_update_check=False)
    sub = parser.add_subparsers(
        prog="hashmarks",
        dest="command",
        required=True,
        parser_class=argparse.ArgumentParser,
    )
    _add_daemon_cli(sub)
    _add_identity_cli(sub)
    mcp = sub.add_parser(
        "mcp", help="serve this workspace as a local read-only MCP stdio server"
    )
    _add_common_arguments(mcp, inherited=True)
    from .mcp_contract import MCP_AVAILABLE_TOOL_NAMES

    mcp.add_argument(
        "--contract",
        action="store_true",
        help="print the full installed MCP contract summary as JSON and exit",
    )
    mcp.add_argument(
        "--tool",
        action="append",
        choices=MCP_AVAILABLE_TOOL_NAMES,
        default=None,
        help="repeat to expose only the selected MCP tools (tests is explicit opt-in)",
    )
    from .codemap.repository_intelligence_query import QUERY_SURFACES

    mcp.add_argument(
        "--query-surface",
        action="append",
        choices=QUERY_SURFACES,
        default=None,
        help=(
            "repeat to restrict repository_intelligence_query to selected "
            "canonical query surfaces"
        ),
    )
    mcp.set_defaults(func=_mcp, automatic_update_check=False)
    install = sub.add_parser(
        "install", help="register the installed Hashmarks executable with agent hosts"
    )
    install.add_argument(
        "--opencode",
        action="store_true",
        help="register this Hashmarks installation with OpenCode",
    )
    install.set_defaults(func=_install, automatic_update_check=True)
    upgrade = sub.add_parser(
        "upgrade",
        help="check the latest release and explicitly hand standalone installs to the existing installer",
    )
    upgrade.set_defaults(func=_upgrade, automatic_update_check=False)
    from .repository_cli import add_repository_cli

    add_repository_cli(sub, add_common_arguments=_add_common_arguments)
    args = parser.parse_args(argv)
    try:
        if args.automatic_update_check:
            _maybe_offer_periodic_upgrade()
        args.workspace = _workspace(args.workspace)
        if args.state_dir is not None:
            state = Path(args.state_dir)
            if not state.is_absolute():
                state = args.workspace / state
            args.state_dir = (
                state if args.func is _prune else canonical_host_path(state)
            )
        return int(args.func(args))
    except (
        UserFacingError,
        DaemonProtocolError,
        StateDirectoryError,
        ReleaseCheckError,
        sqlite3.Error,
        StandaloneUpgradeError,
        ValueError,
        OSError,
        UnstableObservationError,
        UnstableFileError,
    ) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    raise SystemExit(main())
