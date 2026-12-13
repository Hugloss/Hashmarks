from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

import hashmarks
from hashmarks.producer_identity import native_producer_implementation_identity
from scripts import release_contract


def _source_root(path: Path, source: str) -> Path:
    package = path / "hashmarks"
    package.mkdir(parents=True)
    (path / "pyproject.toml").write_text(
        f'[project]\nname = "hashmarks"\nversion = "{hashmarks.__version__}"\n',
        encoding="utf-8",
    )
    (package / "__init__.py").write_text(
        "raise RuntimeError('selected package must not be imported')\n",
        encoding="utf-8",
    )
    (package / "feature.py").write_text(source, encoding="utf-8")
    return path


def _artifact(bundle: Path) -> tuple[Path, Path]:
    bundle.mkdir()
    artifact = bundle / "hashmarks-linux-x86_64"
    artifact.write_bytes(b"synthetic native executable")
    checksum = bundle / f"{artifact.name}.sha256"
    checksum.write_text(
        f"{hashlib.sha256(artifact.read_bytes()).hexdigest()}  {artifact.name}\n",
        encoding="utf-8",
    )
    return artifact, checksum


def _native_smoke(monkeypatch: pytest.MonkeyPatch, source: Path) -> str:
    identity = native_producer_implementation_identity(
        package_root=source / "hashmarks"
    )
    monkeypatch.setattr(
        release_contract, "_smoke_standalone", lambda *_args, **_kwargs: None
    )
    monkeypatch.setattr(
        release_contract,
        "_smoke_standalone_syntax",
        lambda _artifact: {
            **release_contract._standalone_syntax_evidence(),
            "provider_implementation_identity": identity,
        },
    )
    return identity


def _receipt(source: Path, bundle: Path) -> dict[str, object]:
    artifact, checksum = _artifact(bundle)
    return release_contract.standalone_qualification(
        source, artifact, checksum, platform="linux", architecture="x86_64"
    )


def _write_receipt(bundle: Path, receipt: dict[str, object]) -> None:
    payload = {
        key: value for key, value in receipt.items() if key != "qualification_identity"
    }
    receipt["qualification_identity"] = release_contract._manifest_identity(
        str(receipt["schema"]), payload
    )
    (bundle / release_contract.STANDALONE_QUALIFICATION_FILENAME).write_text(
        json.dumps(receipt), encoding="utf-8"
    )


def test_qualification_rejects_same_version_from_different_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = _source_root(tmp_path / "built", "VALUE = 1\n")
    selected = _source_root(tmp_path / "selected", "VALUE = 2\n")
    _native_smoke(monkeypatch, built)

    with pytest.raises(
        ValueError, match="implementation identity does not match selected source"
    ):
        _receipt(selected, tmp_path / "bundle")


def test_selected_source_receipt_is_validated_without_importing_a_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _source_root(tmp_path / "selected", "VALUE = 1\n")
    expected = _native_smoke(monkeypatch, source)
    bundle = tmp_path / "bundle"
    receipt = _receipt(source, bundle)
    syntax = receipt["syntax_smoke"]
    assert isinstance(syntax, dict)
    assert syntax["provider_implementation_identity"] == expected
    _write_receipt(bundle, receipt)

    completed = subprocess.run(
        [
            sys.executable,
            "-I",
            "-S",
            str(Path(release_contract.__file__).resolve()),
            "verify-standalone-qualification",
            "--root",
            str(source),
            "--bundle",
            str(bundle),
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    assert "Hashmarks standalone qualification: PASS" in completed.stdout


def test_receipt_rejects_different_selected_source_at_verification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built = _source_root(tmp_path / "built", "VALUE = 1\n")
    selected = _source_root(tmp_path / "selected", "VALUE = 2\n")
    _native_smoke(monkeypatch, built)
    bundle = tmp_path / "bundle"
    _write_receipt(bundle, _receipt(built, bundle))

    with pytest.raises(
        ValueError, match="implementation identity does not match selected source"
    ):
        release_contract._load_standalone_bundle(selected, bundle)


def test_receipt_rejects_resealed_non_integer_declaration_range(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _source_root(tmp_path / "source", "VALUE = 1\n")
    _native_smoke(monkeypatch, source)
    bundle = tmp_path / "bundle"
    receipt = _receipt(source, bundle)
    syntax = receipt["syntax_smoke"]
    assert isinstance(syntax, dict)
    declarations = syntax["native_range_smoke"]["declarations"]
    declarations["Feature.java::Feature.render"]["lines"] = [2.0, 4]
    _write_receipt(bundle, receipt)
    with pytest.raises(ValueError, match="native syntax evidence is missing"):
        release_contract._load_standalone_bundle(source, bundle)


def test_receipt_rejects_tampered_source_proof_with_recomputed_receipt_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _source_root(tmp_path / "source", "VALUE = 1\n")
    other = _source_root(tmp_path / "other", "VALUE = 2\n")
    _native_smoke(monkeypatch, source)
    bundle = tmp_path / "bundle"
    receipt = _receipt(source, bundle)
    syntax = receipt["syntax_smoke"]
    assert isinstance(syntax, dict)
    syntax["provider_implementation_identity"] = (
        native_producer_implementation_identity(package_root=other / "hashmarks")
    )
    _write_receipt(bundle, receipt)

    with pytest.raises(
        ValueError, match="implementation identity does not match selected source"
    ):
        release_contract._load_standalone_bundle(source, bundle)


@pytest.mark.parametrize("legacy_schema", [None, "v1", "v2"])
def test_receipt_rejects_legacy_or_missing_source_proof(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, legacy_schema: str | None
) -> None:
    source = _source_root(tmp_path / "source", "VALUE = 1\n")
    _native_smoke(monkeypatch, source)
    bundle = tmp_path / "bundle"
    receipt = _receipt(source, bundle)
    syntax = receipt["syntax_smoke"]
    assert isinstance(syntax, dict)
    syntax.pop("provider_implementation_identity")
    if legacy_schema is not None:
        receipt["schema"] = f"hashmarks.standalone-qualification.{legacy_schema}"
    _write_receipt(bundle, receipt)

    message = (
        "schema mismatch"
        if legacy_schema
        else "implementation identity is missing or malformed"
    )
    with pytest.raises(ValueError, match=message):
        release_contract._load_standalone_bundle(source, bundle)
