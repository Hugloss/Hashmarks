from __future__ import annotations

from unittest.mock import Mock, call

import pytest

from hashmarks.codemap.providers import SourceSyntaxError, TreeSitterRangeProvider
from scripts import standalone_build


def test_standalone_build_owns_packager_version_and_exact_argv() -> None:
    python = "/candidate/.venv/bin/python"

    assert standalone_build._packager_install_command(python) == (
        "uv",
        "pip",
        "install",
        "--python",
        python,
        "pyinstaller==6.22.3",
    )
    command = standalone_build._build_command(python)
    imports = tuple(arg for arg in command if arg.startswith("--hidden-import="))
    assert command == (
        python,
        "-m",
        "PyInstaller",
        "--clean",
        "--noconfirm",
        "--onefile",
        "--name",
        "hashmarks",
        "--collect-all",
        "hashmarks",
        "--recursive-copy-metadata",
        "hashmarks",
        "--recursive-copy-metadata",
        "tree-sitter-language-pack",
        *imports,
        "scripts/hashmarks_entrypoint.py",
    )
    for grammar in ("javascript", "typescript", "tsx"):
        assert (
            f"--hidden-import=tree_sitter_language_pack.bindings.{grammar}" in imports
        )
    assert "--hidden-import=tree_sitter_language_pack.bindings.zig" not in imports


def _provider(monkeypatch: pytest.MonkeyPatch) -> Mock:
    provider = Mock(spec=TreeSitterRangeProvider)
    provider.available = True
    provider.syntax_tree.return_value = object()
    monkeypatch.setattr(TreeSitterRangeProvider, "auto", lambda: provider)
    return provider


def test_preflight_loads_every_advertised_parser(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = _provider(monkeypatch)

    standalone_build._check_native_parsers()

    assert provider.syntax_tree.call_args_list == [
        call(b"", language)
        for language in sorted(TreeSitterRangeProvider._LANGUAGE_NAMES)
    ]


def test_missing_syntax_runtime_prevents_packager_install_and_build(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    unavailable = TreeSitterRangeProvider(detail="missing syntax runtime")
    monkeypatch.setattr(TreeSitterRangeProvider, "auto", lambda: unavailable)
    run = Mock()
    monkeypatch.setattr(standalone_build.subprocess, "run", run)

    with pytest.raises(RuntimeError, match="standalone native syntax unavailable"):
        standalone_build.main()

    run.assert_not_called()


@pytest.mark.parametrize(
    "failure",
    [
        None,
        ImportError("binding missing"),
        LookupError("grammar missing"),
        OSError("binding cannot load"),
        SourceSyntaxError("native-syntax-parse-failed"),
    ],
)
def test_missing_advertised_parser_prevents_packager_install_and_build(
    monkeypatch: pytest.MonkeyPatch, failure: Exception | None
) -> None:
    provider = _provider(monkeypatch)

    def syntax_tree(source: bytes, language: str) -> object | None:
        assert source == b""
        if language == "java":
            if failure is not None:
                raise failure
            return None
        return object()

    provider.syntax_tree.side_effect = syntax_tree
    run = Mock()
    monkeypatch.setattr(standalone_build.subprocess, "run", run)

    with pytest.raises(
        RuntimeError, match="standalone native parser unavailable for java"
    ):
        standalone_build.main()

    run.assert_not_called()


def test_working_separate_binding_does_not_require_an_inpack_module(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = _provider(monkeypatch)
    monkeypatch.setattr(
        standalone_build,
        "find_spec",
        lambda name: (
            None if name == "tree_sitter_language_pack.bindings.csharp" else object()
        ),
    )
    run = Mock()
    monkeypatch.setattr(standalone_build.subprocess, "run", run)

    assert standalone_build.main() == 0

    provider.syntax_tree.assert_any_call(b"", "csharp")
    assert run.call_count == 2
    command = run.call_args_list[1].args[0]
    assert "--hidden-import=tree_sitter_language_pack.bindings.csharp" not in command
    assert "--hidden-import=tree_sitter_language_pack.bindings.java" in command


def test_locked_native_provider_passes_parser_preflight() -> None:
    standalone_build._check_native_parsers()
