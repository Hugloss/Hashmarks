from __future__ import annotations

import importlib
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("host", ["codex", "claude", "pi"])
def test_host_gate_main_builds_from_repository_root(
    host: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate = importlib.import_module(f"scripts.host_qualification.{host}_mcp_host_gate")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(gate.shutil, "which", lambda _: "synthetic-host")
    monkeypatch.setattr(
        gate,
        "run",
        lambda argv, **_: subprocess.CompletedProcess(argv, 0, "host-version\n", ""),
    )
    if host == "pi":
        monkeypatch.setattr(gate, "_adapter_installed", lambda *_: True)

    # Reach the existing installed-wheel boundary through the real entry point
    # without invoking a paid model or an external host in unit tests.
    builds: list[Path] = []

    def observe_build(*, project_root: Path, **_: object) -> None:
        builds.append(project_root)
        raise gate.HostGateEnvironmentBlocked("synthetic build boundary")

    monkeypatch.setattr(gate, "build_installed_wheel", observe_build)
    receipt = tmp_path / "receipt.json"
    assert gate.main(["--receipt", str(receipt)]) == 2
    assert builds == [ROOT]
    assert (builds[0] / "pyproject.toml").is_file()
    assert json.loads(receipt.read_text(encoding="utf-8"))["status"] == (
        "ENVIRONMENT_BLOCKED"
    )
