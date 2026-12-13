"""Project verification commands for model-free repository evidence checks."""

from __future__ import annotations

from collections.abc import Iterable


def _positional_targets(
    args: list[str], start: int, *, skip: set[str] | None = None
) -> list[str]:
    ignored = skip or set()
    return [
        value
        for value in args[start:]
        if value not in ignored and not value.startswith("-")
    ]


def _pytest_surface(args: list[str], start: int) -> dict[str, str | None]:
    targets = _positional_targets(args, start)
    target = targets[-1] if targets else ""
    path, _separator, selector = target.partition("::")
    return {"runner": "pytest", "surface": path or None, "selector": selector or None}


def _tsc_surface(args: list[str]) -> dict[str, str | None]:
    for flag in ("-p", "--project"):
        if flag not in args:
            continue
        index = args.index(flag)
        config = args[index + 1] if index + 1 < len(args) else None
        return {"runner": "typescript-compiler", "surface": config, "selector": None}
    return {"runner": "typescript-compiler", "surface": None, "selector": None}


def _go_surface(args: list[str]) -> dict[str, str | None]:
    targets = _positional_targets(args, 2)
    surface = targets[-1] if targets else None
    return {"runner": "go-test", "surface": surface, "selector": None}


def _node_surface(args: list[str]) -> dict[str, str | None]:
    targets = _positional_targets(args, 2)
    surface = targets[-1] if targets else None
    return {"runner": "node-test", "surface": surface, "selector": None}


def _vitest_surface(args: list[str]) -> dict[str, str | None]:
    targets = _positional_targets(args, 1, skip={"run"})
    surface = targets[-1] if targets else None
    return {"runner": "vitest", "surface": surface, "selector": None}


def _maybe_python_pytest(args: list[str]) -> dict[str, str | None] | None:
    if args[:3] == ["python", "-m", "pytest"]:
        return _pytest_surface(args, 3)
    return None


def _maybe_pytest(args: list[str]) -> dict[str, str | None] | None:
    if args and (args[0].endswith("pytest") or args[0] == "pytest"):
        return _pytest_surface(args, 1)
    return None


def _maybe_go(args: list[str]) -> dict[str, str | None] | None:
    if args[:2] == ["go", "test"]:
        return _go_surface(args)
    return None


def _maybe_tsc(args: list[str]) -> dict[str, str | None] | None:
    if args and args[0] == "tsc":
        return _tsc_surface(args)
    return None


def _maybe_node(args: list[str]) -> dict[str, str | None] | None:
    if args[:2] == ["node", "--test"]:
        return _node_surface(args)
    return None


def _maybe_vitest(args: list[str]) -> dict[str, str | None] | None:
    if args and args[0].endswith("vitest"):
        return _vitest_surface(args)
    return None


def verification_surface(argv: Iterable[str]) -> dict[str, str | None]:
    args = [str(value) for value in argv]
    parsers = (
        _maybe_python_pytest,
        _maybe_pytest,
        _maybe_go,
        _maybe_tsc,
        _maybe_node,
        _maybe_vitest,
    )
    for parser in parsers:
        result = parser(args)
        if result is not None:
            return result
    runner = args[0] if args else "unknown"
    return {"runner": runner, "surface": None, "selector": None}


def verification_surface_equivalent(
    candidate: Iterable[str], authority: Iterable[str]
) -> bool:
    left, right = verification_surface(candidate), verification_surface(authority)
    if left["runner"] != right["runner"] or left["surface"] != right["surface"]:
        return False
    required_selector = right.get("selector")
    return required_selector is None or left.get("selector") == required_selector
