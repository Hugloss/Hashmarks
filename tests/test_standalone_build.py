from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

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


@pytest.mark.host_console_script
def test_syntax_smoke_exercises_real_profile() -> None:
    standalone_build._smoke_syntax(
        Path(sys.executable).with_name(standalone_build.EXECUTABLE)
    )


@pytest.mark.parametrize(
    "targets",
    [[], ["label.ts::label", "count.js::count"], ["label.ts::label"] * 3],
)
def test_syntax_smoke_rejects_unavailable_or_partial_results(
    targets: list[str],
) -> None:
    with patch.object(standalone_build.subprocess, "run") as run:
        run.return_value.stdout = json.dumps(
            {
                "schema": "hashmarks.navigation-profile.v1",
                "targets": [{"target": name} for name in targets],
            }
        )
        with pytest.raises(RuntimeError, match="native syntax smoke failed"):
            standalone_build.main()
        assert run.call_args.args[0][0] == str(
            standalone_build.ROOT / "dist" / standalone_build.EXECUTABLE
        )
