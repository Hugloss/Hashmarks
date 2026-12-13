from __future__ import annotations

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
