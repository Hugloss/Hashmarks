"""Build the canonical Hashmarks standalone executable."""

from __future__ import annotations

import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path

from hashmarks.codemap.providers import TreeSitterRangeProvider

ROOT = Path(__file__).resolve().parents[1]
PYINSTALLER_REQUIREMENT = "pyinstaller==6.22.3"
PYINSTALLER_ARGS = (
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
)


def _packager_install_command(python: str) -> tuple[str, ...]:
    return (
        "uv",
        "pip",
        "install",
        "--python",
        python,
        PYINSTALLER_REQUIREMENT,
    )


def _build_command(python: str) -> tuple[str, ...]:
    # The pack loads grammar extensions by name. Collect only CodeMap's grammars.
    # Separately distributed bindings are ordinary imports of the pack.
    bindings = (
        f"tree_sitter_language_pack.bindings.{grammar}"
        for grammar in sorted(set(TreeSitterRangeProvider._LANGUAGE_NAMES.values()))
    )
    return (
        python,
        "-m",
        "PyInstaller",
        *PYINSTALLER_ARGS,
        *(f"--hidden-import={name}" for name in bindings if find_spec(name)),
        "scripts/hashmarks_entrypoint.py",
    )


def _check_native_parsers() -> None:
    provider = TreeSitterRangeProvider.auto()
    if not provider.available:
        raise RuntimeError(
            f"standalone native syntax unavailable: {provider.status().detail}"
        )
    # An empty source proves each advertised parser can load and parse, without
    # making a declaration/relationship coverage claim or duplicating a grammar list.
    for language in sorted(TreeSitterRangeProvider._LANGUAGE_NAMES):
        try:
            tree = provider.syntax_tree(b"", language)
        except (
            ImportError,
            LookupError,
            OSError,
            RuntimeError,
            TypeError,
            ValueError,
        ) as exc:
            raise RuntimeError(
                f"standalone native parser unavailable for {language}: {exc}"
            ) from exc
        if tree is None:
            raise RuntimeError(f"standalone native parser unavailable for {language}")


def main() -> int:
    _check_native_parsers()
    python = sys.executable
    subprocess.run(
        _packager_install_command(python),
        cwd=ROOT,
        check=True,
    )
    subprocess.run(
        _build_command(python),
        cwd=ROOT,
        check=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
