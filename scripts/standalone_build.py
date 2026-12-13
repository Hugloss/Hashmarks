"""Build the canonical Hashmarks standalone executable."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from importlib.util import find_spec
from pathlib import Path

from hashmarks.codemap.providers import TreeSitterRangeProvider

ROOT = Path(__file__).resolve().parents[1]
PYINSTALLER_REQUIREMENT = "pyinstaller==6.22.3"
EXECUTABLE = "hashmarks.exe" if os.name == "nt" else "hashmarks"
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


def _smoke_syntax(executable: Path) -> None:
    """Require real declarations from the frozen CLI, even on a syntax-enabled host."""
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        repo = root / "repo"
        repo.mkdir()
        (repo / "label.ts").write_text(
            "export function label(n: number): string {return String(n);}\n",
            encoding="utf-8",
        )
        (repo / "View.tsx").write_text(
            "export function View() {return <p>Hi</p>;}\n", encoding="utf-8"
        )
        (repo / "count.js").write_text(
            "export function count() {return 1;}\n", encoding="utf-8"
        )
        result = subprocess.run(
            [
                str(executable.resolve()),
                "--workspace",
                str(repo),
                "--state-dir",
                str(root / "state"),
                "navigation-profile",
            ],
            cwd=root,
            env={
                **os.environ,
                "HASHMARKS_NO_UPDATE_CHECK": "1",
                "XDG_CACHE_HOME": temp,
            },
            check=True,
            stdout=subprocess.PIPE,
            timeout=60,
        )
    targets = sorted(row["target"] for row in json.loads(result.stdout)["targets"])
    if targets != ["View.tsx::View", "count.js::count", "label.ts::label"]:
        raise RuntimeError(f"standalone native syntax smoke failed, got {targets!r}")


def main() -> int:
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
    _smoke_syntax(ROOT / "dist" / EXECUTABLE)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
