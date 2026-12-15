from __future__ import annotations

import subprocess
import sys
import tomllib
from datetime import UTC, datetime
from pathlib import Path

import pytest

from scripts.release_contract import validate_release_candidate
from scripts.release_prepare import prepare_release


def _release_tree(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "hashmarks").mkdir(parents=True)
    (root / ".github").mkdir()
    (root / "pyproject.toml").write_text(
        '[project]\nname = "hashmarks"\nversion = "1.2.3"\n',
        encoding="utf-8",
    )
    (root / "hashmarks" / "_version.py").write_text(
        '__version__ = "1.2.3"\n',
        encoding="utf-8",
    )
    (root / "README.md").write_text(
        "# Hashmarks\n\nCurrent package version: **1.2.3**.\n",
        encoding="utf-8",
    )
    (root / "CHANGELOG.md").write_text(
        "# Changelog\n\n## 1.2.3 — Previous release\n\n- Previous notes.\n",
        encoding="utf-8",
    )
    (root / ".github" / "release-request.toml").write_text(
        'version = "1.2.3"\n'
        'source_sha = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"\n'
        "publication_attempt = 4\n",
        encoding="utf-8",
    )
    return root


def test_prepare_release_updates_mechanical_version_authorities(
    tmp_path: Path,
) -> None:
    root = _release_tree(tmp_path)

    prepare_release(root, "1.3.0")

    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))[
        "project"
    ]
    assert project["version"] == "1.3.0"
    assert (root / "hashmarks" / "_version.py").read_text(
        encoding="utf-8"
    ) == '__version__ = "1.3.0"\n'
    assert "Current package version: **1.3.0**." in (root / "README.md").read_text(
        encoding="utf-8"
    )

    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    assert changelog.startswith(
        "# Changelog\n\n"
        "## 1.3.0 — Development\n\n"
        "- Replace this development placeholder with substantive public release notes.\n\n"
        "## 1.2.3 — Previous release\n"
    )


def test_prepare_release_resets_retry_authority_for_normal_release(
    tmp_path: Path,
) -> None:
    root = _release_tree(tmp_path)

    prepare_release(root, "1.3.0")

    request = tomllib.loads(
        (root / ".github" / "release-request.toml").read_text(encoding="utf-8")
    )
    assert request == {"version": "1.3.0"}


def test_prepare_release_promotes_only_pending_notes_for_publication(
    tmp_path: Path,
) -> None:
    root = _release_tree(tmp_path)
    changelog = root / "CHANGELOG.md"
    heading = "# Changelog\n\n"
    history = changelog.read_text(encoding="utf-8").removeprefix(heading)
    notes = "- Added output for Åland.\n\n### Fixes\n\n- Keep nested headings.\n"
    changelog.write_text(
        heading + "## Unreleased\n\n" + notes + "\n" + history, encoding="utf-8"
    )
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    before = datetime.now(UTC).date()
    subprocess.run(
        [sys.executable, str(scripts / "release_prepare.py"), "--version", "1.3.0"],
        cwd=root,
        check=True,
    )
    after = datetime.now(UTC).date()
    assert validate_release_candidate(root, normal_only=True) == "1.3.0"
    output = tmp_path / "release-notes.md"
    subprocess.run(
        [
            sys.executable,
            str(scripts / "release_contract.py"),
            "validate-release-notes",
            "--root",
            str(root),
            "--version",
            "1.3.0",
            "--output",
            str(output),
        ],
        cwd=tmp_path,
        check=True,
    )
    published = output.read_text(encoding="utf-8")
    assert published in {f"## 1.3.0 — {day}\n\n{notes}" for day in (before, after)}
    assert changelog.read_text(encoding="utf-8") == heading + published + "\n" + history


def test_empty_unreleased_keeps_development_placeholder(tmp_path: Path) -> None:
    root = _release_tree(tmp_path)
    changelog = root / "CHANGELOG.md"
    changelog.write_text("# Changelog\n\n## Unreleased\n\n", encoding="utf-8")

    prepare_release(root, "1.3.0")

    assert "Replace this development placeholder" in changelog.read_text(
        encoding="utf-8"
    )
    with pytest.raises(ValueError, match="still marks 1.3.0 as Development"):
        validate_release_candidate(root)


@pytest.mark.parametrize(
    "first", ["## Unreleased\n\n- A.\n\n", "## 1.2.3 — Prior\n\n- Prior.\n\n"]
)
def test_ambiguous_unreleased_fails_before_edits(tmp_path: Path, first: str) -> None:
    root = _release_tree(tmp_path)
    changelog = root / "CHANGELOG.md"
    changelog.write_text(
        "# Changelog\n\n" + first + "## Unreleased\n\n- B.\n", encoding="utf-8"
    )
    before = {path: path.read_bytes() for path in root.rglob("*") if path.is_file()}

    with pytest.raises(ValueError, match="Unreleased"):
        prepare_release(root, "1.3.0")

    assert {path: path.read_bytes() for path in before} == before


@pytest.mark.parametrize("version", ["1.2", "v1.3.0", "../1.3.0", "1.3.0rc1"])
def test_prepare_release_rejects_non_release_versions(
    tmp_path: Path,
    version: str,
) -> None:
    root = _release_tree(tmp_path)

    with pytest.raises(ValueError, match="invalid release version"):
        prepare_release(root, version)

    assert (
        tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"][
            "version"
        ]
        == "1.2.3"
    )


def test_prepare_release_rejects_existing_release_before_writing(
    tmp_path: Path,
) -> None:
    root = _release_tree(tmp_path)
    changelog = root / "CHANGELOG.md"
    changelog.write_text(
        "# Changelog\n\n"
        "## 1.3.0 — Existing\n\n- Existing notes.\n\n"
        "## 1.2.3 — Previous release\n\n- Previous notes.\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="already contains release 1.3.0"):
        prepare_release(root, "1.3.0")

    assert (
        tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"][
            "version"
        ]
        == "1.2.3"
    )


@pytest.mark.parametrize("version", ["1.2.3", "1.2.2", "1.1.9"])
def test_prepare_release_rejects_nonincreasing_version_before_writing(
    tmp_path: Path, version: str
) -> None:
    root = _release_tree(tmp_path)
    before = {
        path: path.read_bytes()
        for path in (
            root / "pyproject.toml",
            root / "hashmarks" / "_version.py",
            root / "README.md",
            root / "CHANGELOG.md",
            root / ".github" / "release-request.toml",
        )
    }

    with pytest.raises(ValueError, match="must be greater than 1.2.3"):
        prepare_release(root, version)

    assert {path: path.read_bytes() for path in before} == before
