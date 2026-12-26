from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest
from contract_assertions import assert_array, assert_object, assert_records

import hashmarks
import hashmarks_build
from scripts import release_contract
from scripts.release_contract import (
    publication_manifest,
    release_manifest,
    standalone_qualification,
)


def _root() -> Path:
    return Path(__file__).resolve().parents[1]


def _dist(tmp_path: Path) -> Path:
    dist = tmp_path / "dist"
    hashmarks_build.build_wheel(str(dist))
    hashmarks_build.build_sdist(str(dist))
    return dist


def _artifact_payload(platform: str, *, version: str | None = None) -> bytes:
    reported = version or hashmarks.__version__
    if platform == "linux":
        return f"#!/bin/sh\nprintf '%s\\n' 'hashmarks version {reported}'\n".encode()
    return b"MZ\x00synthetic-windows-standalone"


def _standalone_filename(platform: str) -> str:
    if platform == "linux":
        return "hashmarks-linux-x86_64"
    return "hashmarks-windows-x86_64.exe"


def _bundle(
    tmp_path: Path,
    platform: str,
    *,
    version: str | None = None,
) -> Path:
    bundle = tmp_path / f"standalone-{platform}"
    bundle.mkdir(parents=True)
    artifact = bundle / _standalone_filename(platform)
    artifact.write_bytes(_artifact_payload(platform, version=version))
    if platform == "linux":
        artifact.chmod(0o755)
    checksum = bundle / f"{artifact.name}.sha256"
    checksum.write_text(
        f"{hashlib.sha256(artifact.read_bytes()).hexdigest()}  {artifact.name}\n",
        encoding="utf-8",
    )
    # Publication-contract fixtures model qualification, not native grammars.
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(
            release_contract,
            "_smoke_standalone_syntax",
            lambda _path: {
                **release_contract._standalone_syntax_evidence(),
                "provider_implementation_identity": release_contract._source_implementation_identity(
                    _root()
                ),
            },
        )
        if platform == "windows":
            monkeypatch.setattr(
                release_contract, "_smoke_standalone", lambda *_args, **_kwargs: None
            )
        qualification = standalone_qualification(
            _root(),
            artifact,
            checksum,
            platform=platform,
            architecture="x86_64",
        )
    (bundle / release_contract.STANDALONE_QUALIFICATION_FILENAME).write_text(
        json.dumps(qualification, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return bundle


def _release_notes_root(tmp_path: Path, body: str) -> Path:
    root = tmp_path / "notes"
    root.mkdir()
    (root / "CHANGELOG.md").write_text(
        "# Changelog\n\n" + body,
        encoding="utf-8",
    )
    return root


def test_validate_release_notes_accepts_finalized_public_section(
    tmp_path: Path,
) -> None:
    root = _release_notes_root(
        tmp_path,
        "## 1.2.3 — 2026-09-26\n\n- Added Windows standalone support.\n",
    )

    release_contract.validate_release_notes(root, "1.2.3")


@pytest.mark.parametrize("leading", [False, True])
def test_release_notes_cannot_publish_with_stranded_entries(
    tmp_path: Path, leading: bool
) -> None:
    released = "## 1.2.3 — 2026-09-26\n\n- Public notes.\n\n"
    pending = "## Unreleased\n\n- Another change.\n\n"
    root = _release_notes_root(
        tmp_path, pending + released if leading else released + pending
    )
    output = tmp_path / "notes.md"
    with pytest.raises(SystemExit, match="Unreleased"):
        release_contract.main(
            [
                "validate-release-notes",
                "--root",
                str(root),
                "--version",
                "1.2.3",
                "--output",
                str(output),
            ]
        )
    assert not output.exists()


def test_validate_release_notes_requires_a_real_section_heading(tmp_path: Path) -> None:
    root = _release_notes_root(tmp_path, "### 1.2.3 — Sample\n\n- Example.\n")
    with pytest.raises(ValueError, match="must contain exactly one 1.2.3 heading"):
        release_contract.validate_release_notes(root, "1.2.3")


@pytest.mark.parametrize(
    ("section", "message"),
    [
        (
            "## 1.2.3 — Development\n\n- Real notes.\n",
            "still marks 1.2.3 as Development",
        ),
        (
            "## 1.2.3 — 2026-09-26\n\n"
            "- Replace this development placeholder with substantive public release notes.\n",
            "still contains the 1.2.3 release placeholder",
        ),
        (
            "## 1.2.3 — 2026-09-26\n\n",
            "has no public release notes for 1.2.3",
        ),
    ],
)
def test_validate_release_notes_rejects_unfinished_section(
    tmp_path: Path,
    section: str,
    message: str,
) -> None:
    root = _release_notes_root(tmp_path, section)

    with pytest.raises(ValueError, match=message):
        release_contract.validate_release_notes(root, "1.2.3")


def test_validate_release_notes_rejects_duplicate_release_heading(
    tmp_path: Path,
) -> None:
    root = _release_notes_root(
        tmp_path,
        "## 1.2.3 — First\n\n- A.\n\n## 1.2.3 — Second\n\n- B.\n",
    )

    with pytest.raises(ValueError, match="must contain exactly one 1.2.3 heading"):
        release_contract.validate_release_notes(root, "1.2.3")


def test_release_manifest_binds_exact_distribution_bytes(tmp_path: Path) -> None:
    manifest = release_manifest(
        _root(), _dist(tmp_path), tag=f"v{hashmarks.__version__}"
    )
    assert manifest["schema"] == "hashmarks.release-artifact-manifest.v2"
    assert manifest["project"] == "hashmarks"
    assert manifest["version"] == hashmarks.__version__
    assert manifest["tag"] == f"v{hashmarks.__version__}"
    assert manifest["publication_authority"] == "external"
    assert manifest["qualification_dependency_resolution"] == {
        "path": "uv.lock",
        "sha256": "sha256:"
        + hashlib.sha256((_root() / "uv.lock").read_bytes()).hexdigest(),
    }
    rows = assert_records(manifest["distributions"])
    assert [row["kind"] for row in rows] == ["wheel", "sdist"]
    assert all(str(row["sha256"]).startswith("sha256:") for row in rows)
    assert str(manifest["manifest_identity"]).startswith("sha256:")


def test_release_manifest_rejects_tag_version_drift(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="release tag mismatch"):
        release_manifest(_root(), _dist(tmp_path), tag="v999.0.0")


def test_release_manifest_rejects_extra_distribution(tmp_path: Path) -> None:
    dist = _dist(tmp_path)
    (dist / "extra.whl").write_bytes(b"not-a-wheel")
    with pytest.raises(ValueError, match="exactly the expected wheel and sdist"):
        release_manifest(_root(), dist, tag=f"v{hashmarks.__version__}")


def test_release_manifest_rejects_any_unexpected_publish_entry(tmp_path: Path) -> None:
    dist = _dist(tmp_path)
    (dist / "notes.txt").write_text("must not enter publish bundle", encoding="utf-8")
    with pytest.raises(ValueError, match="exactly the expected wheel and sdist"):
        release_manifest(_root(), dist, tag=f"v{hashmarks.__version__}")


def test_standalone_qualification_binds_native_smoke_and_checksum(
    tmp_path: Path,
) -> None:
    bundle = _bundle(tmp_path, "linux")
    qualification = json.loads(
        (bundle / release_contract.STANDALONE_QUALIFICATION_FILENAME).read_text(
            encoding="utf-8"
        )
    )

    assert qualification["schema"] == "hashmarks.standalone-qualification.v3"
    assert qualification["smoke"] == {
        "command": "--version",
        "reported_version": hashmarks.__version__,
        "status": "pass",
    }
    assert qualification["syntax_smoke"] == {
        "status": "pass",
        "grammars": ["javascript", "typescript", "tsx"],
        "navigation_targets": [
            "feature.mjs::renderValue",
            "feature.mjs::Renderer.render",
            "feature.ts::typedValue",
            "feature.tsx::Panel",
        ],
        "navigation_coverage": "syntax-qualified-with-relationship-limits",
        "source_fact_kinds": ["module-declaration", "call-site"],
        "native_range_smoke": {
            "grammars": ["csharp", "java"],
            "declarations": {
                "Feature.cs::Feature.Render": {
                    "lines": [2, 4],
                    "source_identity": "sha256:7bb118206678e0d3a126f6e9fdae9beda36321e65eb867b3792ce8bdfb0f5bca",
                },
                "Feature.java::Feature.render": {
                    "lines": [2, 4],
                    "source_identity": "sha256:07c8981198409cca9467c9f6d2e1527481573976d499fb731a7e2b477724a897",
                },
            },
            "syntax_qualified_files": None,
            "call_analysis": "unavailable",
            "declaration_basis": {
                "java": "advisory-outline-with-optional-native-ranges",
                "csharp": "path-only-with-optional-native-ranges",
            },
            "relationship_completeness": "not-established",
        },
        "provider_implementation_identity": release_contract._source_implementation_identity(
            _root()
        ),
    }
    assert qualification["standalone"]["platform"] == "linux"
    assert qualification["standalone"]["architecture"] == "x86_64"
    assert str(qualification["qualification_identity"]).startswith("sha256:")


def test_standalone_qualification_rejects_native_version_drift(
    tmp_path: Path,
) -> None:
    artifact = tmp_path / "hashmarks-linux-x86_64"
    artifact.write_bytes(_artifact_payload("linux", version="999.0.0"))
    artifact.chmod(0o755)
    checksum = tmp_path / "hashmarks-linux-x86_64.sha256"
    checksum.write_text(
        f"{hashlib.sha256(artifact.read_bytes()).hexdigest()}  {artifact.name}\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="standalone release version mismatch"):
        standalone_qualification(
            _root(),
            artifact,
            checksum,
            platform="linux",
            architecture="x86_64",
        )


def test_standalone_qualification_rejects_version_only_executable(
    tmp_path: Path,
) -> None:
    bundle = _bundle(tmp_path, "linux")
    artifact = bundle / "hashmarks-linux-x86_64"

    with pytest.raises(ValueError, match="native syntax smoke returned invalid JSON"):
        standalone_qualification(
            _root(),
            artifact,
            bundle / f"{artifact.name}.sha256",
            platform="linux",
            architecture="x86_64",
        )


@pytest.mark.parametrize("legacy_schema", [False, True])
def test_standalone_bundle_rejects_version_only_receipt(
    tmp_path: Path, legacy_schema: bool
) -> None:
    bundle = _bundle(tmp_path, "linux")
    receipt = bundle / release_contract.STANDALONE_QUALIFICATION_FILENAME
    payload = json.loads(receipt.read_text(encoding="utf-8"))
    payload.pop("syntax_smoke")
    payload.pop("qualification_identity")
    if legacy_schema:
        payload["schema"] = "hashmarks.standalone-qualification.v1"
    payload["qualification_identity"] = release_contract._manifest_identity(
        payload["schema"], payload
    )
    receipt.write_text(json.dumps(payload), encoding="utf-8")

    message = (
        "schema mismatch" if legacy_schema else "native syntax evidence is missing"
    )
    with pytest.raises(ValueError, match=message):
        release_contract._load_standalone_bundle(_root(), bundle)


@pytest.mark.parametrize("mutation", ["missing", "ranges", "source-identity"])
def test_standalone_bundle_rejects_missing_or_tampered_native_range_proof(
    tmp_path: Path, mutation: str
) -> None:
    bundle = _bundle(tmp_path, "linux")
    receipt = bundle / release_contract.STANDALONE_QUALIFICATION_FILENAME
    payload = json.loads(receipt.read_text(encoding="utf-8"))
    syntax = payload["syntax_smoke"]
    if mutation == "missing":
        syntax.pop("native_range_smoke")
    else:
        declaration = syntax["native_range_smoke"]["declarations"][
            "Feature.cs::Feature.Render"
        ]
        if mutation == "ranges":
            declaration["lines"] = [2, 2]
        else:
            declaration["source_identity"] = "sha256:" + "c" * 64
    payload.pop("qualification_identity")
    payload["qualification_identity"] = release_contract._manifest_identity(
        payload["schema"], payload
    )
    receipt.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="native syntax evidence is missing"):
        release_contract._load_standalone_bundle(_root(), bundle)


def test_publication_manifest_requires_linux_and_windows_qualifications(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match="standalone publication set mismatch"):
        publication_manifest(
            _root(),
            _dist(tmp_path),
            [_bundle(tmp_path, "linux")],
            tag=f"v{hashmarks.__version__}",
            source_sha="a" * 40,
        )


def test_publication_manifest_binds_both_native_standalone_sets(
    tmp_path: Path,
) -> None:
    manifest = publication_manifest(
        _root(),
        _dist(tmp_path),
        [_bundle(tmp_path, "windows"), _bundle(tmp_path, "linux")],
        tag=f"v{hashmarks.__version__}",
        source_sha="b" * 40,
    )

    assert manifest["schema"] == "hashmarks.release-publication-manifest.v3"
    assert manifest["source"] == {"commit_sha": "b" * 40}
    assert [
        (row["platform"], row["architecture"], row["filename"])
        for row in assert_records(manifest["standalones"])
    ] == [
        ("linux", "x86_64", "hashmarks-linux-x86_64"),
        ("windows", "x86_64", "hashmarks-windows-x86_64.exe"),
    ]
    assert [
        row["filename"] for row in assert_records(manifest["installer_checksums"])
    ] == [
        "hashmarks-linux-x86_64.sha256",
        "hashmarks-windows-x86_64.exe.sha256",
    ]
    assert [
        (row["platform"], row["filename"])
        for row in assert_records(manifest["bootstrap_installers"])
    ] == [
        ("linux-wsl", "install.sh"),
        ("windows", "install.ps1"),
    ]
    assert all(
        str(row["sha256"]).startswith("sha256:")
        for row in assert_records(manifest["bootstrap_installers"])
    )
    assert all(
        str(row["qualification_identity"]).startswith("sha256:")
        for row in assert_records(manifest["standalones"])
    )
    assert str(manifest["manifest_identity"]).startswith("sha256:")


def test_publication_asset_names_are_derived_from_manifest(
    tmp_path: Path,
) -> None:
    manifest = publication_manifest(
        _root(),
        _dist(tmp_path),
        [_bundle(tmp_path, "linux"), _bundle(tmp_path, "windows")],
        tag=f"v{hashmarks.__version__}",
        source_sha="9" * 40,
    )

    assert release_contract.publication_asset_names(manifest) == sorted(
        [
            "SHA256SUMS.txt",
            f"hashmarks-{hashmarks.__version__}-py3-none-any.whl",
            f"hashmarks-{hashmarks.__version__}.tar.gz",
            "hashmarks-linux-x86_64",
            "hashmarks-linux-x86_64.sha256",
            "hashmarks-windows-x86_64.exe",
            "hashmarks-windows-x86_64.exe.sha256",
            "install.ps1",
            "install.sh",
            "release-manifest.json",
        ]
    )


def test_publication_asset_names_reject_duplicate_public_name(
    tmp_path: Path,
) -> None:
    manifest = publication_manifest(
        _root(),
        _dist(tmp_path),
        [_bundle(tmp_path, "linux"), _bundle(tmp_path, "windows")],
        tag=f"v{hashmarks.__version__}",
        source_sha="8" * 40,
    )
    standalones = assert_array(manifest["standalones"])
    standalones.append(dict(assert_object(standalones[0])))
    payload = {
        key: value for key, value in manifest.items() if key != "manifest_identity"
    }
    manifest["manifest_identity"] = release_contract._manifest_identity(
        release_contract.PUBLICATION_SCHEMA,
        payload,
    )

    with pytest.raises(ValueError, match="duplicate public asset names"):
        release_contract.publication_asset_names(manifest)


def test_publication_asset_names_reject_tampered_manifest_identity(
    tmp_path: Path,
) -> None:
    manifest = publication_manifest(
        _root(),
        _dist(tmp_path),
        [_bundle(tmp_path, "linux"), _bundle(tmp_path, "windows")],
        tag=f"v{hashmarks.__version__}",
        source_sha="3" * 40,
    )
    assert_object(manifest["source"])["commit_sha"] = "0" * 40

    with pytest.raises(ValueError, match="publication manifest identity mismatch"):
        release_contract.publication_asset_names(manifest)


def test_publication_assets_cli_writes_exact_manifest_derived_names(
    tmp_path: Path,
) -> None:
    manifest = publication_manifest(
        _root(),
        _dist(tmp_path),
        [_bundle(tmp_path, "linux"), _bundle(tmp_path, "windows")],
        tag=f"v{hashmarks.__version__}",
        source_sha="7" * 40,
    )
    manifest_path = tmp_path / "release-manifest.json"
    output = tmp_path / "assets.txt"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    assert (
        release_contract.main(
            [
                "publication-assets",
                "--manifest",
                str(manifest_path),
                "--output",
                str(output),
            ]
        )
        == 0
    )
    assert output.read_text(encoding="utf-8").splitlines() == (
        release_contract.publication_asset_names(manifest)
    )


def test_materialize_publication_bundle_contains_only_manifest_owned_assets(
    tmp_path: Path,
) -> None:
    dist = _dist(tmp_path)
    linux = _bundle(tmp_path, "linux")
    windows = _bundle(tmp_path, "windows")
    manifest_path = tmp_path / "release-manifest.json"
    sums = tmp_path / "SHA256SUMS.txt"
    output = tmp_path / "public"

    release_contract.main(
        [
            "publication-manifest",
            "--root",
            str(_root()),
            "--dist",
            str(dist),
            "--standalone-bundle",
            str(linux),
            "--standalone-bundle",
            str(windows),
            "--tag",
            f"v{hashmarks.__version__}",
            "--source-sha",
            "6" * 40,
            "--output",
            str(manifest_path),
            "--sha256sums",
            str(sums),
        ]
    )
    release_contract.main(
        [
            "materialize-publication",
            "--root",
            str(_root()),
            "--manifest",
            str(manifest_path),
            "--sha256sums",
            str(sums),
            "--dist",
            str(dist),
            "--standalone-bundle",
            str(linux),
            "--standalone-bundle",
            str(windows),
            "--output-dir",
            str(output),
        ]
    )

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert sorted(path.name for path in output.iterdir()) == (
        release_contract.publication_asset_names(manifest)
    )
    assert release_contract.STANDALONE_QUALIFICATION_FILENAME not in {
        path.name for path in output.iterdir()
    }


def test_materialize_publication_bundle_rejects_post_manifest_byte_drift(
    tmp_path: Path,
) -> None:
    dist = _dist(tmp_path)
    linux = _bundle(tmp_path, "linux")
    windows = _bundle(tmp_path, "windows")
    manifest_path = tmp_path / "release-manifest.json"
    sums = tmp_path / "SHA256SUMS.txt"

    release_contract.main(
        [
            "publication-manifest",
            "--root",
            str(_root()),
            "--dist",
            str(dist),
            "--standalone-bundle",
            str(linux),
            "--standalone-bundle",
            str(windows),
            "--tag",
            f"v{hashmarks.__version__}",
            "--source-sha",
            "5" * 40,
            "--output",
            str(manifest_path),
            "--sha256sums",
            str(sums),
        ]
    )
    (windows / "hashmarks-windows-x86_64.exe").write_bytes(b"drift")

    with pytest.raises(SystemExit, match="qualified public asset digest mismatch"):
        release_contract.main(
            [
                "materialize-publication",
                "--root",
                str(_root()),
                "--manifest",
                str(manifest_path),
                "--sha256sums",
                str(sums),
                "--dist",
                str(dist),
                "--standalone-bundle",
                str(linux),
                "--standalone-bundle",
                str(windows),
                "--output-dir",
                str(tmp_path / "public"),
            ]
        )


def test_materialize_publication_bundle_rejects_stale_output_directory(
    tmp_path: Path,
) -> None:
    dist = _dist(tmp_path)
    linux = _bundle(tmp_path, "linux")
    windows = _bundle(tmp_path, "windows")
    manifest_path = tmp_path / "release-manifest.json"
    sums = tmp_path / "SHA256SUMS.txt"
    output = tmp_path / "public"
    output.mkdir()
    (output / "stale.bin").write_bytes(b"stale")

    release_contract.main(
        [
            "publication-manifest",
            "--root",
            str(_root()),
            "--dist",
            str(dist),
            "--standalone-bundle",
            str(linux),
            "--standalone-bundle",
            str(windows),
            "--tag",
            f"v{hashmarks.__version__}",
            "--source-sha",
            "4" * 40,
            "--output",
            str(manifest_path),
            "--sha256sums",
            str(sums),
        ]
    )

    with pytest.raises(SystemExit, match="publication output directory must be empty"):
        release_contract.main(
            [
                "materialize-publication",
                "--root",
                str(_root()),
                "--manifest",
                str(manifest_path),
                "--sha256sums",
                str(sums),
                "--dist",
                str(dist),
                "--standalone-bundle",
                str(linux),
                "--standalone-bundle",
                str(windows),
                "--output-dir",
                str(output),
            ]
        )


def test_materialize_publication_bundle_rejects_stale_combined_checksums(
    tmp_path: Path,
) -> None:
    dist = _dist(tmp_path)
    linux = _bundle(tmp_path, "linux")
    windows = _bundle(tmp_path, "windows")
    manifest_path = tmp_path / "release-manifest.json"
    sums = tmp_path / "SHA256SUMS.txt"

    release_contract.main(
        [
            "publication-manifest",
            "--root",
            str(_root()),
            "--dist",
            str(dist),
            "--standalone-bundle",
            str(linux),
            "--standalone-bundle",
            str(windows),
            "--tag",
            f"v{hashmarks.__version__}",
            "--source-sha",
            "a" * 40,
            "--output",
            str(manifest_path),
            "--sha256sums",
            str(sums),
        ]
    )
    sums.write_text(
        sums.read_text(encoding="utf-8") + f"{'0' * 64}  stale.bin\n",
        encoding="utf-8",
    )

    with pytest.raises(
        SystemExit,
        match="SHA256SUMS.txt does not match publication manifest",
    ):
        release_contract.main(
            [
                "materialize-publication",
                "--root",
                str(_root()),
                "--manifest",
                str(manifest_path),
                "--sha256sums",
                str(sums),
                "--dist",
                str(dist),
                "--standalone-bundle",
                str(linux),
                "--standalone-bundle",
                str(windows),
                "--output-dir",
                str(tmp_path / "public"),
            ]
        )


def test_publication_manifest_rejects_duplicate_platform_qualification(
    tmp_path: Path,
) -> None:
    first = _bundle(tmp_path / "first", "linux")
    second = _bundle(tmp_path / "second", "linux")
    windows = _bundle(tmp_path, "windows")

    with pytest.raises(ValueError, match="duplicate standalone qualification"):
        publication_manifest(
            _root(),
            _dist(tmp_path),
            [first, second, windows],
            tag=f"v{hashmarks.__version__}",
            source_sha="c" * 40,
        )


def test_publication_manifest_rejects_tampered_qualified_windows_bytes(
    tmp_path: Path,
) -> None:
    linux = _bundle(tmp_path, "linux")
    windows = _bundle(tmp_path, "windows")
    artifact = windows / "hashmarks-windows-x86_64.exe"
    artifact.write_bytes(artifact.read_bytes() + b"tampered")

    with pytest.raises(
        ValueError,
        match="standalone installer checksum does not match qualified standalone bytes",
    ):
        publication_manifest(
            _root(),
            _dist(tmp_path),
            [linux, windows],
            tag=f"v{hashmarks.__version__}",
            source_sha="d" * 40,
        )


def test_publication_manifest_rejects_tampered_qualification_identity(
    tmp_path: Path,
) -> None:
    linux = _bundle(tmp_path, "linux")
    windows = _bundle(tmp_path, "windows")
    receipt = windows / release_contract.STANDALONE_QUALIFICATION_FILENAME
    value = json.loads(receipt.read_text(encoding="utf-8"))
    value["qualification_identity"] = "sha256:" + "0" * 64
    receipt.write_text(json.dumps(value), encoding="utf-8")

    with pytest.raises(ValueError, match="qualification identity mismatch"):
        publication_manifest(
            _root(),
            _dist(tmp_path),
            [linux, windows],
            tag=f"v{hashmarks.__version__}",
            source_sha="e" * 40,
        )


def test_publication_manifest_rejects_extra_file_in_native_bundle(
    tmp_path: Path,
) -> None:
    linux = _bundle(tmp_path, "linux")
    windows = _bundle(tmp_path, "windows")
    (windows / "unqualified.exe").write_bytes(b"extra")

    with pytest.raises(ValueError, match="bundle must contain exactly"):
        publication_manifest(
            _root(),
            _dist(tmp_path),
            [linux, windows],
            tag=f"v{hashmarks.__version__}",
            source_sha="f" * 40,
        )


def test_publication_manifest_rejects_non_commit_source_identity(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match="source_sha must be an exact"):
        publication_manifest(
            _root(),
            _dist(tmp_path),
            [_bundle(tmp_path, "linux"), _bundle(tmp_path, "windows")],
            tag=f"v{hashmarks.__version__}",
            source_sha="main",
        )


def test_publication_manifest_cli_writes_checksums_for_every_public_asset(
    tmp_path: Path,
) -> None:
    dist = _dist(tmp_path)
    linux = _bundle(tmp_path, "linux")
    windows = _bundle(tmp_path, "windows")
    output = tmp_path / "release-manifest.json"
    sums = tmp_path / "SHA256SUMS.txt"

    assert (
        release_contract.main(
            [
                "publication-manifest",
                "--root",
                str(_root()),
                "--dist",
                str(dist),
                "--standalone-bundle",
                str(linux),
                "--standalone-bundle",
                str(windows),
                "--tag",
                f"v{hashmarks.__version__}",
                "--source-sha",
                "1" * 40,
                "--output",
                str(output),
                "--sha256sums",
                str(sums),
            ]
        )
        == 0
    )

    names = [line.split("  ", 1)[1] for line in sums.read_text().splitlines()]
    assert names == [
        f"hashmarks-{hashmarks.__version__}-py3-none-any.whl",
        f"hashmarks-{hashmarks.__version__}.tar.gz",
        "hashmarks-linux-x86_64",
        "hashmarks-windows-x86_64.exe",
        "hashmarks-linux-x86_64.sha256",
        "hashmarks-windows-x86_64.exe.sha256",
        "install.sh",
        "install.ps1",
    ]


def test_publication_verification_rejects_post_manifest_mutation(
    tmp_path: Path,
) -> None:
    dist = _dist(tmp_path)
    linux = _bundle(tmp_path, "linux")
    windows = _bundle(tmp_path, "windows")
    output = tmp_path / "release-manifest.json"
    sums = tmp_path / "SHA256SUMS.txt"
    source_sha = "2" * 40
    args = [
        "--root",
        str(_root()),
        "--dist",
        str(dist),
        "--standalone-bundle",
        str(linux),
        "--standalone-bundle",
        str(windows),
        "--tag",
        f"v{hashmarks.__version__}",
        "--source-sha",
        source_sha,
    ]
    release_contract.main(
        [
            "publication-manifest",
            *args,
            "--output",
            str(output),
            "--sha256sums",
            str(sums),
        ]
    )
    windows_checksum = windows / "hashmarks-windows-x86_64.exe.sha256"
    windows_checksum.write_text(
        windows_checksum.read_text(encoding="utf-8") + "unexpected\n",
        encoding="utf-8",
    )

    with pytest.raises(
        SystemExit,
        match="standalone installer checksum does not match qualified standalone bytes",
    ):
        release_contract.main(["verify-publication", *args, "--manifest", str(output)])


def test_release_contract_cli_translates_invalid_tag_without_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    dist = _dist(tmp_path)
    with pytest.raises(SystemExit, match="release tag mismatch"):
        release_contract.main(
            [
                "verify",
                "--root",
                str(_root()),
                "--dist",
                str(dist),
                "--tag",
                "v999.0.0",
                "--manifest",
                str(tmp_path / "missing.json"),
            ]
        )
    captured = capsys.readouterr()
    assert "Traceback" not in captured.err


def test_release_contract_cli_runs_without_installed_hashmarks(tmp_path: Path) -> None:
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            str(_root() / "scripts" / "release_contract.py"),
            "validate-tag",
            "--root",
            str(_root()),
            "--tag",
            f"v{hashmarks.__version__}",
        ],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0
    assert f"Hashmarks release tag: PASS (v{hashmarks.__version__})" in result.stdout
    assert result.stderr == ""


def test_release_manifest_is_stable_for_unchanged_bytes(tmp_path: Path) -> None:
    dist = _dist(tmp_path)
    first = release_manifest(_root(), dist, tag=f"v{hashmarks.__version__}")
    second = release_manifest(_root(), dist, tag=f"v{hashmarks.__version__}")
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)
