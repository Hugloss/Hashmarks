from __future__ import annotations

import argparse
import email
import hashlib
import json
import os
import re
import runpy
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, TypedDict, cast

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping


class SubParsers(Protocol):
    def add_parser(self, name: str) -> argparse.ArgumentParser: ...


class _NativeRangeDeclaration(TypedDict):
    lines: list[int]
    source_identity: str


def _log_command_output(*values: object) -> None:
    sys.stdout.write(" ".join(str(value) for value in values) + "\n")


SCHEMA = "hashmarks.release-artifact-manifest.v2"
PUBLICATION_SCHEMA = "hashmarks.release-publication-manifest.v3"
STANDALONE_QUALIFICATION_SCHEMA = "hashmarks.standalone-qualification.v3"
STANDALONE_QUALIFICATION_FILENAME = "standalone-qualification.json"
STANDALONE_SPECS = {
    ("linux", "x86_64"): "hashmarks-linux-x86_64",
    ("windows", "x86_64"): "hashmarks-windows-x86_64.exe",
}
REQUIRED_STANDALONES = frozenset(STANDALONE_SPECS)
BOOTSTRAP_INSTALLERS = {
    "linux-wsl": "install.sh",
    "windows": "install.ps1",
}
_STANDALONE_SYNTAX_FILES = {
    "common.mjs": "export function formatValue(value) {\n  return String(value);\n}\n",
    "feature.mjs": (
        'import {formatValue} from "./common.mjs";\n'
        "export function renderValue(value) {\n  return formatValue(value);\n}\n"
        "export class Renderer {\n  render(value) {\n"
        "    return formatValue(value);\n  }\n}\n"
    ),
    "feature.ts": (
        "export function typedValue(value: number): number {\n  return value + 1;\n}\n"
    ),
    "feature.tsx": (
        "export function Panel() {\n  return <section>ready</section>;\n}\n"
    ),
}
_STANDALONE_SYNTAX_TARGETS = {
    "feature.mjs::renderValue": [2, 4],
    "feature.mjs::Renderer.render": [6, 8],
    "feature.ts::typedValue": [1, 3],
    "feature.tsx::Panel": [1, 3],
}
_NATIVE_RANGE_BASES = {
    "java": "advisory-outline-with-optional-native-ranges",
    "csharp": "path-only-with-optional-native-ranges",
}
_STANDALONE_NATIVE_RANGE_FILES = {
    "Feature.cs": (
        "public class Feature {\n  public int Render(int value) {\n"
        "    return value + 1;\n  }\n}\n"
    ),
    "Feature.java": (
        "public class Feature {\n  public int render(int value) {\n"
        "    return value + 1;\n  }\n}\n"
    ),
}
# Canonical source identities observed for these exact generic fixture bytes.
# Qualification consumes those identities rather than duplicating their producer.
_STANDALONE_NATIVE_RANGE_DECLARATIONS: dict[str, _NativeRangeDeclaration] = {
    "Feature.cs::Feature.Render": {
        "lines": [2, 4],
        "source_identity": "sha256:7bb118206678e0d3a126f6e9fdae9beda36321e65eb867b3792ce8bdfb0f5bca",
    },
    "Feature.java::Feature.render": {
        "lines": [2, 4],
        "source_identity": "sha256:07c8981198409cca9467c9f6d2e1527481573976d499fb731a7e2b477724a897",
    },
}


def _project(root: Path) -> dict[str, object]:
    value = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))[
        "project"
    ]
    if not isinstance(value, dict):
        raise ValueError("[project] must be a table")
    return value


def _expected_tag(root: Path) -> str:
    return f"v{_project(root)['version']}"


def changelog_sections(changelog: str) -> tuple[str, str, list[str]]:
    """Split the preamble, pending notes and release sections at level-two headings."""
    preamble, *sections = re.split(r"(?m)(?=^##[ \t]+)", changelog)
    pending = None
    for index, section in enumerate(sections):
        heading, _, body = section.partition("\n")
        if heading[2:].strip() != "Unreleased":
            continue
        if index != 0:
            raise ValueError("CHANGELOG.md must put Unreleased first and only once")
        pending = body
    if pending is None:
        return preamble, "", sections
    return preamble, pending, sections[1:]


def validate_release_notes(root: Path, version: str) -> str:
    """Return exactly the validated public section for the selected release."""
    if re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version) is None:
        raise ValueError(f"invalid release version: {version!r}")

    changelog = (root.resolve() / "CHANGELOG.md").read_text(encoding="utf-8")
    _, pending, sections = changelog_sections(changelog)
    if pending.strip():
        raise ValueError(f"CHANGELOG.md has Unreleased notes outside {version}")
    marker = f"## {version} — "
    matches = [section for section in sections if section.startswith(marker)]
    if len(matches) != 1:
        raise ValueError(f"CHANGELOG.md must contain exactly one {version} heading")

    section = matches[0]
    heading, _, body = section.partition("\n")
    heading_label = heading.removeprefix(marker).strip()
    if not heading_label or "development" in heading_label.lower():
        raise ValueError(f"CHANGELOG.md still marks {version} as Development")

    if not body.strip():
        raise ValueError(f"CHANGELOG.md has no public release notes for {version}")
    if "replace this development placeholder" in body.lower():
        raise ValueError(
            f"CHANGELOG.md still contains the {version} release placeholder"
        )
    return section.rstrip() + "\n"


def _release_request_version(root: Path) -> tuple[str, bool]:
    request = tomllib.loads(
        (root / ".github" / "release-request.toml").read_text(encoding="utf-8")
    )
    unknown = set(request) - {"version", "source_sha", "publication_attempt"}
    if unknown:
        raise ValueError(f"unsupported release-request fields: {sorted(unknown)!r}")
    version = request.get("version")
    if (
        not isinstance(version, str)
        or re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version) is None
    ):
        raise ValueError(f"invalid release version: {version!r}")

    source_sha = request.get("source_sha")
    if source_sha is not None and (
        not isinstance(source_sha, str)
        or re.fullmatch(r"[0-9a-f]{40}", source_sha) is None
    ):
        raise ValueError(
            "source_sha must be an exact lowercase 40-character commit SHA"
        )
    attempt = request.get("publication_attempt")
    if attempt is not None and (
        isinstance(attempt, bool) or not isinstance(attempt, int) or attempt < 1
    ):
        raise ValueError("publication_attempt must be a positive integer")

    return version, set(request) == {"version"}


def _validate_normal_release_source(root: Path, version: str) -> None:
    project_version = str(_project(root)["version"])
    if version != project_version:
        raise ValueError(
            f"release request/version mismatch: request={version!r} project={project_version!r}"
        )
    runtime = (root / "hashmarks" / "_version.py").read_text(encoding="utf-8")
    runtime_matches = re.findall(r'^__version__ = "([^"]+)"$', runtime, re.MULTILINE)
    if runtime_matches != [version]:
        raise ValueError("release runtime version does not match the request")
    readme = (root / "README.md").read_text(encoding="utf-8")
    if readme.count(f"Current package version: **{version}**.") != 1:
        raise ValueError("README package version does not match the request")
    validate_release_notes(root, version)


def _base_project_version(root: Path, base_ref: str) -> str:
    if re.fullmatch(r"[0-9a-f]{40}", base_ref) is None:
        raise ValueError("base-ref must be an exact lowercase 40-character commit SHA")
    try:
        base_project = subprocess.check_output(
            ["git", "show", f"{base_ref}:pyproject.toml"],
            cwd=root,
            text=True,
            stderr=subprocess.PIPE,
        )
    except subprocess.CalledProcessError as exc:
        raise ValueError("cannot read base package version") from exc
    base_version = str(tomllib.loads(base_project)["project"]["version"])
    if re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", base_version) is None:
        raise ValueError(f"invalid base package version: {base_version!r}")
    return base_version


def validate_release_candidate(
    root: Path,
    *,
    base_ref: str | None = None,
    normal_only: bool = False,
) -> str:
    """Check a changed release request before it can trigger publication."""
    root = root.resolve()
    version, normal = _release_request_version(root)
    if normal_only and not normal:
        raise ValueError("release-check requires a normal version-only release request")
    if not normal:
        return version  # Publish re-proves the selected source for retry requests.
    _validate_normal_release_source(root, version)
    if base_ref is not None:
        base_version = _base_project_version(root, base_ref)
        if tuple(map(int, version.split("."))) <= tuple(
            map(int, base_version.split("."))
        ):
            raise ValueError(
                f"release version {version} must be greater than base {base_version}"
            )
    return version


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def _canonical_json(payload: object) -> bytes:
    """Keep JSON number types distinct in both identity and evidence checks."""
    return json.dumps(
        payload, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def _manifest_identity(schema: str, payload: dict[str, object]) -> str:
    canonical = _canonical_json(payload)
    return "sha256:" + hashlib.sha256(schema.encode() + b"\0" + canonical).hexdigest()


def _wheel_metadata(path: Path) -> tuple[str, str]:
    with zipfile.ZipFile(path) as archive:
        names = [
            name for name in archive.namelist() if name.endswith(".dist-info/METADATA")
        ]
        if len(names) != 1:
            raise ValueError("wheel must contain exactly one METADATA file")
        message = email.message_from_bytes(archive.read(names[0]))
    return str(message["Name"]), str(message["Version"])


def _sdist_metadata(path: Path) -> tuple[str, str]:
    with tarfile.open(path, "r:gz") as archive:
        candidates = [
            m for m in archive.getmembers() if m.name.endswith("/pyproject.toml")
        ]
        if len(candidates) != 1:
            raise ValueError("sdist must contain exactly one pyproject.toml")
        stream = archive.extractfile(candidates[0])
        if stream is None:
            raise ValueError("unable to read sdist pyproject.toml")
        project = tomllib.loads(stream.read().decode("utf-8"))["project"]
    return str(project["name"]), str(project["version"])


def _distribution_row(path: Path, *, kind: str) -> dict[str, object]:
    name, version = _wheel_metadata(path) if kind == "wheel" else _sdist_metadata(path)
    return {
        "kind": kind,
        "filename": path.name,
        "size_bytes": path.stat().st_size,
        "sha256": _sha256(path),
        "project": name,
        "version": version,
    }


def release_manifest(root: Path, dist: Path, *, tag: str) -> dict[str, object]:
    root = root.resolve()
    dist = dist.resolve()
    project = _project(root)
    name = str(project["name"])
    version = str(project["version"])
    expected_tag = f"v{version}"
    if tag != expected_tag:
        raise ValueError(
            f"release tag mismatch: expected {expected_tag!r}, got {tag!r}"
        )

    expected_wheel = f"{name.replace('-', '_')}-{version}-py3-none-any.whl"
    expected_sdist = f"{name}-{version}.tar.gz"
    entries = sorted(path.name for path in dist.iterdir())
    expected_entries = sorted((expected_wheel, expected_sdist))
    if entries != expected_entries:
        raise ValueError(
            "release dist must contain exactly the expected wheel and sdist; "
            f"expected {expected_entries!r}, got {entries!r}"
        )

    rows = [
        _distribution_row(dist / expected_wheel, kind="wheel"),
        _distribution_row(dist / expected_sdist, kind="sdist"),
    ]
    for row in rows:
        if row["project"] != name or row["version"] != version:
            raise ValueError(f"distribution metadata mismatch: {row['filename']}")

    if not (root / "uv.lock").is_file():
        raise ValueError("committed uv.lock is required for release qualification")

    payload: dict[str, object] = {
        "schema": SCHEMA,
        "project": name,
        "version": version,
        "tag": tag,
        "distributions": rows,
        "qualification_dependency_resolution": {
            "path": "uv.lock",
            "sha256": _sha256(root / "uv.lock"),
        },
        "publication_authority": "external",
    }
    payload["manifest_identity"] = _manifest_identity(SCHEMA, payload)
    return payload


def _standalone_filename(platform: str, architecture: str) -> str:
    filename = STANDALONE_SPECS.get((platform, architecture))
    if filename is None:
        raise ValueError(f"unsupported standalone platform: {platform}/{architecture}")
    return filename


def _standalone_row(
    path: Path,
    *,
    version: str,
    platform: str,
    architecture: str,
) -> dict[str, object]:
    path = path.resolve()
    expected_filename = _standalone_filename(platform, architecture)
    if path.name != expected_filename:
        raise ValueError(
            "standalone release filename mismatch: "
            f"expected {expected_filename!r}, got {path.name!r}"
        )
    if not path.is_file():
        raise ValueError(f"standalone release artifact is missing: {path}")
    return {
        "kind": "standalone",
        "filename": path.name,
        "size_bytes": path.stat().st_size,
        "sha256": _sha256(path),
        "platform": platform,
        "architecture": architecture,
        "version": version,
    }


def _standalone_checksum_row(
    path: Path,
    standalone: dict[str, object],
) -> dict[str, object]:
    path = path.resolve()
    artifact_name = str(standalone["filename"])
    expected_filename = f"{artifact_name}.sha256"
    if path.name != expected_filename:
        raise ValueError(
            "standalone checksum filename mismatch: "
            f"expected {expected_filename!r}, got {path.name!r}"
        )
    if not path.is_file():
        raise ValueError(f"standalone checksum artifact is missing: {path}")

    digest = str(standalone["sha256"]).removeprefix("sha256:")
    expected = f"{digest}  {artifact_name}\n"
    if path.read_text(encoding="utf-8").replace("\r\n", "\n") != expected:
        raise ValueError(
            "standalone installer checksum does not match qualified standalone bytes"
        )
    return {
        "kind": "installer-checksum",
        "filename": path.name,
        "size_bytes": path.stat().st_size,
        "sha256": _sha256(path),
        "for": artifact_name,
        "platform": standalone["platform"],
        "architecture": standalone["architecture"],
    }


def _smoke_standalone(path: Path, *, version: str) -> None:
    try:
        completed = subprocess.run(
            [str(path.resolve()), "--version"],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("standalone release version smoke test failed") from exc
    expected = f"hashmarks version {version}"
    if completed.returncode != 0:
        raise ValueError(
            "standalone release version smoke test failed with "
            f"exit code {completed.returncode}"
        )
    if completed.stdout.strip() != expected:
        raise ValueError(
            "standalone release version mismatch: "
            f"expected {expected!r}, got {completed.stdout.strip()!r}"
        )


def _standalone_syntax_json(
    path: Path, root: Path, arguments: tuple[str, ...]
) -> dict[str, object]:
    environment = dict(os.environ)
    environment.pop("PYTHONPATH", None)
    environment.pop("PYTHONHOME", None)
    environment.update(
        HASHMARKS_NO_UPDATE_CHECK="1",
        XDG_CACHE_HOME=str(root.parent / "cache"),
        LOCALAPPDATA=str(root.parent / "cache"),
    )
    try:
        completed = subprocess.run(
            [
                str(path.resolve()),
                "--workspace",
                str(root),
                "--state-dir",
                str(root.parent / "state"),
                *arguments,
            ],
            cwd=root,
            env=environment,
            check=False,
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("standalone native syntax smoke failed to execute") from exc
    if completed.returncode != 0:
        raise ValueError(
            f"standalone native syntax smoke {arguments[0]} failed with "
            f"exit code {completed.returncode}: {completed.stderr.strip()}"
        )
    try:
        packet = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise ValueError(
            "standalone native syntax smoke returned invalid JSON"
        ) from exc
    if not isinstance(packet, dict):
        raise ValueError("standalone native syntax smoke must return a JSON object")
    return packet


def _native_implementation_identity(packet: dict[str, object]) -> str:
    identity = packet.get("provider_implementation_identity")
    if (
        not isinstance(identity, str)
        or re.fullmatch(r"sha256:[0-9a-f]{64}", identity) is None
    ):
        raise ValueError(
            "standalone native implementation identity is missing or malformed"
        )
    return identity


def _source_implementation_identity(root: Path) -> str:
    # Publication runs with stdlib-only machinery and an independently selected
    # --root. Load the canonical owner without importing either package runtime.
    owner = Path(__file__).resolve().parents[1] / "hashmarks" / "producer_identity.py"
    namespace = runpy.run_path(str(owner))
    native_producer_implementation_identity = cast(
        "Callable[..., str]", namespace["native_producer_implementation_identity"]
    )
    return native_producer_implementation_identity(package_root=root / "hashmarks")


def _validate_standalone_source(root: Path, syntax: dict[str, object]) -> None:
    observed = _native_implementation_identity(syntax)
    if observed != _source_implementation_identity(root):
        raise ValueError(
            "standalone implementation identity does not match selected source"
        )


def _check_standalone_declarations(
    packet: dict[str, object], targets: Mapping[str, object]
) -> dict[str, dict[str, object]]:
    rows = packet.get("targets")
    if not isinstance(rows, list) or len(rows) != len(targets):
        raise ValueError("standalone native syntax navigation declarations are missing")
    observed: dict[str, dict[str, object]] = {}
    for row in rows:
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("target"), str)
            or not isinstance(row.get("source_identity"), str)
            or re.fullmatch(r"sha256:[0-9a-f]{64}", row["source_identity"]) is None
        ):
            raise ValueError("standalone native syntax declaration evidence is missing")
        lines = row.get("lines")
        if not isinstance(lines, list) or any(type(line) is not int for line in lines):
            raise ValueError("standalone native syntax declaration ranges do not match")
        observed[row["target"]] = row
    if {target: row["lines"] for target, row in observed.items()} != targets:
        raise ValueError("standalone native syntax declaration ranges do not match")
    if packet.get("negative_evidence_admissible") is not False:
        raise ValueError("standalone native syntax navigation uncertainty is missing")
    return observed


def _check_standalone_navigation(packet: dict[str, object]) -> str:
    rows = _check_standalone_declarations(packet, _STANDALONE_SYNTAX_TARGETS)
    for target, row in rows.items():
        language = "javascript" if target.startswith("feature.mjs::") else "typescript"
        _check_standalone_target_capability(row, language)
    _check_standalone_navigation_coverage(packet)
    return _native_implementation_identity(packet)


def _check_standalone_target_capability(row: dict[str, object], language: str) -> None:
    coverage = row.get("coverage")
    if (
        row.get("language") != language
        or not isinstance(coverage, dict)
        or coverage.get("call_analysis") != "unavailable"
    ):
        raise ValueError(
            "standalone native syntax target capability qualification differs"
        )


def _coverage_matches(
    row: Mapping[str, object], expected: Mapping[str, object]
) -> bool:
    # Require explicit nulls and exact count types while allowing extensions.
    return all(
        key in row and type(row[key]) is type(value) and row[key] == value
        for key, value in expected.items()
    )


def _check_standalone_language(
    row: dict[str, object], count: int, *, syntax_qualified: bool = True
) -> None:
    expected = {
        "indexed_files": count,
        "files_without_parse_error": count,
        "syntax_qualified_files": count if syntax_qualified else None,
        "syntax_unavailable_files": 0,
        "parse_error_files": 0,
        "indexed_call_edges": 0,
        "declaration_basis": (
            "native-syntax"
            if syntax_qualified
            else _NATIVE_RANGE_BASES[str(row["language"])]
        ),
        "builtin_call_extraction": "not-emitted",
        "relationship_completeness": "not-established",
    }
    if not _coverage_matches(row, expected):
        raise ValueError(
            "standalone native syntax coverage or relationship limits differ"
        )


def _check_standalone_navigation_coverage(packet: dict[str, object]) -> None:
    _check_standalone_scope_coverage(packet, {"javascript": 1, "typescript": 2})


def _check_standalone_scope_coverage(
    packet: dict[str, object], counts: dict[str, int], *, syntax_qualified: bool = True
) -> None:
    coverage = packet.get("coverage")
    expected = {
        "scope": "target-files",
        "indexed_files": sum(counts.values()),
        "admitted_files": sum(counts.values()),
        "excluded_files": {},
    }
    if (
        not isinstance(coverage, dict)
        or not _coverage_matches(coverage, expected)
        or coverage.get("negative_evidence_admissible") is not False
    ):
        raise ValueError("standalone native syntax scoped coverage is missing")
    rows = coverage.get("languages")
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError("standalone native syntax language coverage is missing")
    languages = {row.get("language"): row for row in rows}
    if set(languages) != set(counts) or len(rows) != len(counts):
        raise ValueError("standalone native syntax language coverage does not match")
    for language, count in counts.items():
        _check_standalone_language(
            languages[language], count, syntax_qualified=syntax_qualified
        )


def _check_standalone_native_ranges(packet: dict[str, object]) -> str:
    rows = _check_standalone_declarations(
        packet,
        {
            target: row["lines"]
            for target, row in _STANDALONE_NATIVE_RANGE_DECLARATIONS.items()
        },
    )
    for target, row in rows.items():
        expected = _STANDALONE_NATIVE_RANGE_DECLARATIONS[target]
        if row["source_identity"] != expected["source_identity"]:
            raise ValueError("standalone native range source identity does not match")
        language = "csharp" if target.startswith("Feature.cs::") else "java"
        _check_standalone_target_capability(row, language)
    _check_standalone_scope_coverage(
        packet, {"csharp": 1, "java": 1}, syntax_qualified=False
    )
    return _native_implementation_identity(packet)


def _check_standalone_ecmascript(packet: dict[str, object]) -> None:
    if packet.get("availability") != "observed":
        raise ValueError("standalone native ECMAScript syntax is unavailable")
    if (
        packet.get("semantic_resolution") != "not-performed"
        or packet.get("negative_evidence") != "not-admissible"
    ):
        raise ValueError("standalone native ECMAScript uncertainty is missing")
    facts = packet.get("facts")
    if not isinstance(facts, list) or not all(isinstance(row, dict) for row in facts):
        raise ValueError("standalone native ECMAScript syntax facts are missing")
    imports = any(
        fact.get("kind") == "module-declaration"
        and fact.get("declaration_kind") == "import"
        and fact.get("module_specifier") == "./common.mjs"
        for fact in facts
    )
    callees = [fact.get("callee") for fact in facts if fact.get("kind") == "call-site"]
    calls = any(
        isinstance(callee, dict) and callee.get("name") == "formatValue"
        for callee in callees
    )
    if not imports or not calls:
        raise ValueError("standalone native ECMAScript import/call evidence is missing")


def _standalone_syntax_evidence() -> dict[str, object]:
    return {
        "status": "pass",
        "grammars": ["javascript", "typescript", "tsx"],
        "navigation_targets": list(_STANDALONE_SYNTAX_TARGETS),
        "navigation_coverage": "syntax-qualified-with-relationship-limits",
        "source_fact_kinds": ["module-declaration", "call-site"],
        "native_range_smoke": {
            "grammars": ["csharp", "java"],
            "declarations": {
                target: {
                    "lines": list(row["lines"]),
                    "source_identity": row["source_identity"],
                }
                for target, row in _STANDALONE_NATIVE_RANGE_DECLARATIONS.items()
            },
            "syntax_qualified_files": None,
            "call_analysis": "unavailable",
            "declaration_basis": dict(_NATIVE_RANGE_BASES),
            "relationship_completeness": "not-established",
        },
    }


def _smoke_standalone_syntax(path: Path) -> dict[str, object]:
    with tempfile.TemporaryDirectory(prefix="hashmarks-standalone-syntax-") as name:
        root = Path(name) / "repo"
        root.mkdir()
        for filename, source in _STANDALONE_SYNTAX_FILES.items():
            (root / filename).write_text(source, encoding="utf-8", newline="\n")
        implementation_identity = _check_standalone_navigation(
            _standalone_syntax_json(
                path, root, ("navigation-profile", *_STANDALONE_SYNTAX_TARGETS)
            )
        )
        _check_standalone_ecmascript(
            _standalone_syntax_json(
                path,
                root,
                (
                    "source-observation",
                    "feature.mjs",
                    "--result-mode",
                    "ecmascript",
                    "--limit",
                    "32",
                ),
            )
        )
        for filename, source in _STANDALONE_NATIVE_RANGE_FILES.items():
            (root / filename).write_text(source, encoding="utf-8", newline="\n")
        range_identity = _check_standalone_native_ranges(
            _standalone_syntax_json(
                path,
                root,
                ("navigation-profile", *_STANDALONE_NATIVE_RANGE_DECLARATIONS),
            )
        )
        if range_identity != implementation_identity:
            raise ValueError("standalone native range implementation identity changed")
    return {
        **_standalone_syntax_evidence(),
        "provider_implementation_identity": implementation_identity,
    }


def standalone_qualification(
    root: Path,
    artifact: Path,
    checksum: Path,
    *,
    platform: str,
    architecture: str,
) -> dict[str, object]:
    root = root.resolve()
    project = _project(root)
    name = str(project["name"])
    version = str(project["version"])
    standalone = _standalone_row(
        artifact,
        version=version,
        platform=platform,
        architecture=architecture,
    )
    installer_checksum = _standalone_checksum_row(checksum, standalone)
    _smoke_standalone(artifact, version=version)
    syntax_smoke = _smoke_standalone_syntax(artifact)
    _validate_standalone_source(root, syntax_smoke)

    payload: dict[str, object] = {
        "schema": STANDALONE_QUALIFICATION_SCHEMA,
        "project": name,
        "version": version,
        "standalone": standalone,
        "installer_checksum": installer_checksum,
        "smoke": {
            "command": "--version",
            "reported_version": version,
            "status": "pass",
        },
        "syntax_smoke": syntax_smoke,
    }
    payload["qualification_identity"] = _manifest_identity(
        STANDALONE_QUALIFICATION_SCHEMA,
        payload,
    )
    return payload


def _validate_qualification_identity(value: dict[str, object]) -> None:
    recorded = str(value.get("qualification_identity") or "")
    payload = {
        key: item for key, item in value.items() if key != "qualification_identity"
    }
    expected = _manifest_identity(STANDALONE_QUALIFICATION_SCHEMA, payload)
    if recorded != expected:
        raise ValueError("standalone qualification identity mismatch")


def _read_standalone_qualification(bundle: Path) -> dict[str, object]:
    receipt_path = bundle / STANDALONE_QUALIFICATION_FILENAME
    if not receipt_path.is_file():
        raise ValueError(f"standalone qualification receipt is missing: {receipt_path}")
    value = json.loads(receipt_path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("standalone qualification receipt must be an object")
    if value.get("schema") != STANDALONE_QUALIFICATION_SCHEMA:
        raise ValueError("standalone qualification schema mismatch")
    _validate_qualification_identity(value)
    return value


def _qualification_parts(
    root: Path,
    value: dict[str, object],
) -> tuple[dict[str, object], dict[str, object], str, str, str]:
    standalone = value.get("standalone")
    checksum = value.get("installer_checksum")
    smoke = value.get("smoke")
    if not isinstance(standalone, dict) or not isinstance(checksum, dict):
        raise ValueError("standalone qualification receipt is malformed")
    if not isinstance(smoke, dict) or smoke.get("status") != "pass":
        raise ValueError("standalone qualification smoke evidence is missing")
    syntax = value.get("syntax_smoke")
    if not isinstance(syntax, dict):
        raise ValueError("standalone qualification native syntax evidence is missing")
    evidence = {
        key: item
        for key, item in syntax.items()
        if key != "provider_implementation_identity"
    }
    if _canonical_json(evidence) != _canonical_json(_standalone_syntax_evidence()):
        raise ValueError("standalone qualification native syntax evidence is missing")
    _validate_standalone_source(root, syntax)

    project = _project(root)
    version = str(project["version"])
    if value.get("project") != project["name"] or value.get("version") != version:
        raise ValueError("standalone qualification project/version mismatch")
    if smoke.get("reported_version") != version:
        raise ValueError("standalone qualification smoke version mismatch")

    platform = str(standalone.get("platform") or "")
    architecture = str(standalone.get("architecture") or "")
    return standalone, checksum, platform, architecture, version


def _validate_standalone_bundle_members(
    bundle: Path,
    artifact_name: str,
) -> None:
    expected_entries = sorted(
        (
            artifact_name,
            f"{artifact_name}.sha256",
            STANDALONE_QUALIFICATION_FILENAME,
        )
    )
    entries = sorted(path.name for path in bundle.iterdir())
    if entries != expected_entries:
        raise ValueError(
            "standalone bundle must contain exactly artifact, checksum, and "
            f"qualification receipt; expected {expected_entries!r}, got {entries!r}"
        )


def _load_standalone_bundle(
    root: Path, bundle: Path
) -> tuple[dict[str, object], dict[str, object], object]:
    root = root.resolve()
    bundle = bundle.resolve()
    value = _read_standalone_qualification(bundle)
    standalone, checksum, platform, architecture, version = _qualification_parts(
        root, value
    )
    artifact_name = _standalone_filename(platform, architecture)
    _validate_standalone_bundle_members(bundle, artifact_name)
    observed_standalone = _standalone_row(
        bundle / artifact_name,
        version=version,
        platform=platform,
        architecture=architecture,
    )
    observed_checksum = _standalone_checksum_row(
        bundle / f"{artifact_name}.sha256",
        observed_standalone,
    )
    if standalone != observed_standalone or checksum != observed_checksum:
        raise ValueError("standalone qualification does not match current bundle bytes")
    return standalone, checksum, value["qualification_identity"]


def _qualified_standalones(
    root: Path,
    bundles: list[Path],
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    qualifications = [_load_standalone_bundle(root, bundle) for bundle in bundles]
    standalones: list[dict[str, object]] = []
    checksums: list[dict[str, object]] = []
    observed: set[tuple[str, str]] = set()
    for qualified_standalone, qualified_checksum, identity in qualifications:
        standalone = dict(qualified_standalone)
        checksum = dict(qualified_checksum)
        key = (str(standalone["platform"]), str(standalone["architecture"]))
        if key in observed:
            raise ValueError(f"duplicate standalone qualification: {key[0]}/{key[1]}")
        observed.add(key)
        standalone["qualification_identity"] = identity
        checksum["qualification_identity"] = identity
        standalones.append(standalone)
        checksums.append(checksum)

    if observed != REQUIRED_STANDALONES:
        missing = sorted(REQUIRED_STANDALONES - observed)
        extra = sorted(observed - REQUIRED_STANDALONES)
        raise ValueError(
            f"standalone publication set mismatch: missing={missing!r} extra={extra!r}"
        )
    standalones.sort(key=lambda row: (str(row["platform"]), str(row["architecture"])))
    checksums.sort(key=lambda row: (str(row["platform"]), str(row["architecture"])))
    return standalones, checksums


def _bootstrap_installer_rows(root: Path) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for platform, filename in BOOTSTRAP_INSTALLERS.items():
        path = root.resolve() / filename
        if not path.is_file():
            raise ValueError(f"bootstrap installer is missing: {path}")
        rows.append(
            {
                "kind": "bootstrap-installer",
                "filename": filename,
                "size_bytes": path.stat().st_size,
                "sha256": _sha256(path),
                "platform": platform,
            }
        )
    return rows


def publication_manifest(
    root: Path,
    dist: Path,
    standalone_bundles: list[Path],
    *,
    tag: str,
    source_sha: str,
) -> dict[str, object]:
    if re.fullmatch(r"[0-9a-f]{40}", source_sha) is None:
        raise ValueError(
            "source_sha must be an exact lowercase 40-character commit SHA"
        )

    package = release_manifest(root, dist, tag=tag)
    standalones, installer_checksums = _qualified_standalones(
        root,
        standalone_bundles,
    )
    payload: dict[str, object] = {
        "schema": PUBLICATION_SCHEMA,
        "project": package["project"],
        "version": package["version"],
        "tag": package["tag"],
        "source": {"commit_sha": source_sha},
        "distributions": package["distributions"],
        "standalones": standalones,
        "installer_checksums": installer_checksums,
        "bootstrap_installers": _bootstrap_installer_rows(root),
        "qualification_dependency_resolution": package[
            "qualification_dependency_resolution"
        ],
        "package_qualification_identity": package["manifest_identity"],
        "publication_authority": package["publication_authority"],
    }
    payload["manifest_identity"] = _manifest_identity(PUBLICATION_SCHEMA, payload)
    return payload


def _validate_publication_identity(manifest: dict[str, object]) -> None:
    recorded = str(manifest.get("manifest_identity") or "")
    payload = {
        key: value for key, value in manifest.items() if key != "manifest_identity"
    }
    expected = _manifest_identity(PUBLICATION_SCHEMA, payload)
    if recorded != expected:
        raise ValueError("publication manifest identity mismatch")


def _artifact_rows(manifest: dict[str, object], key: str) -> list[dict[str, object]]:
    rows = manifest.get(key)
    if not isinstance(rows, list):
        raise ValueError(f"publication manifest {key} must be a list")
    result: list[dict[str, object]] = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("filename"), str):
            raise ValueError(f"publication manifest {key} contains an invalid row")
        result.append(row)
    return result


def publication_asset_names(manifest: dict[str, object]) -> list[str]:
    if manifest.get("schema") != PUBLICATION_SCHEMA:
        raise ValueError("publication asset list requires a publication manifest")
    _validate_publication_identity(manifest)

    names = ["release-manifest.json", "SHA256SUMS.txt"]
    for key in (
        "distributions",
        "standalones",
        "installer_checksums",
        "bootstrap_installers",
    ):
        for row in _artifact_rows(manifest, key):
            names.append(str(row["filename"]))

    if len(names) != len(set(names)):
        raise ValueError("publication manifest contains duplicate public asset names")
    return sorted(names)


def _standalone_publication_source(
    filename: str,
    standalone_bundles: list[Path],
) -> Path:
    matches = [
        bundle.resolve() / filename
        for bundle in standalone_bundles
        if (bundle.resolve() / filename).is_file()
    ]
    if len(matches) != 1:
        raise ValueError(
            f"qualified public asset {filename!r} must resolve in exactly one "
            "standalone bundle"
        )
    return matches[0]


def _publication_source_map(
    manifest: dict[str, object],
    *,
    root: Path,
    manifest_path: Path,
    sha256sums_path: Path,
    dist: Path,
    standalone_bundles: list[Path],
) -> dict[str, Path]:
    if sha256sums_path.read_text(encoding="utf-8").replace("\r\n", "\n") != (
        _sha256sums_text(manifest)
    ):
        raise ValueError("SHA256SUMS.txt does not match publication manifest")
    sources = {
        "release-manifest.json": manifest_path.resolve(),
        "SHA256SUMS.txt": sha256sums_path.resolve(),
    }
    for row in _artifact_rows(manifest, "distributions"):
        filename = str(row["filename"])
        sources[filename] = dist.resolve() / filename
    for key in ("standalones", "installer_checksums"):
        for row in _artifact_rows(manifest, key):
            filename = str(row["filename"])
            sources[filename] = _standalone_publication_source(
                filename,
                standalone_bundles,
            )
    for row in _artifact_rows(manifest, "bootstrap_installers"):
        filename = str(row["filename"])
        sources[filename] = root.resolve() / filename
    return sources


def _publication_rows_by_name(
    manifest: dict[str, object],
) -> dict[str, dict[str, object]]:
    return {
        str(row["filename"]): row
        for key in (
            "distributions",
            "standalones",
            "installer_checksums",
            "bootstrap_installers",
        )
        for row in _artifact_rows(manifest, key)
    }


def _copy_publication_sources(
    manifest: dict[str, object],
    sources: dict[str, Path],
    output_dir: Path,
) -> None:
    names = publication_asset_names(manifest)
    if set(sources) != set(names):
        raise ValueError("publication source set does not match manifest asset names")

    output_dir = output_dir.resolve()
    if output_dir.exists() and any(output_dir.iterdir()):
        raise ValueError("publication output directory must be empty")
    output_dir.mkdir(parents=True, exist_ok=True)

    rows = _publication_rows_by_name(manifest)
    for name in names:
        source = sources[name]
        if not source.is_file():
            raise ValueError(f"qualified public asset is missing: {source}")
        row = rows.get(name)
        if row is not None and _sha256(source) != row["sha256"]:
            raise ValueError(f"qualified public asset digest mismatch: {name}")
        shutil.copyfile(source, output_dir / name)

    observed = sorted(path.name for path in output_dir.iterdir() if path.is_file())
    if observed != names:
        raise ValueError("materialized publication asset set mismatch")


def _sha256sums_text(manifest: dict[str, object]) -> str:
    checksum_rows = _artifact_rows(manifest, "distributions")
    for key in ("standalones", "installer_checksums", "bootstrap_installers"):
        if key in manifest:
            checksum_rows.extend(_artifact_rows(manifest, key))

    lines = []
    for row in checksum_rows:
        digest = str(row["sha256"]).removeprefix("sha256:")
        lines.append(f"{digest}  {row['filename']}")
    return "\n".join(lines) + "\n"


def _write_sha256sums(manifest: dict[str, object], path: Path) -> None:
    path.write_text(_sha256sums_text(manifest), encoding="utf-8")


def _write_json(value: dict[str, object], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def _write_manifest(
    value: dict[str, object],
    *,
    output_path: str,
    sha256sums_path: str,
) -> None:
    _write_json(value, Path(output_path))
    _write_sha256sums(value, Path(sha256sums_path))
    _log_command_output(json.dumps(value, indent=2, sort_keys=True))


def _add_publication_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--root", default=".")
    parser.add_argument("--dist", required=True)
    parser.add_argument(
        "--standalone-bundle",
        action="append",
        required=True,
        dest="standalone_bundles",
    )
    parser.add_argument("--tag", required=True)
    parser.add_argument("--source-sha", required=True)


def _add_validation_commands(sub: SubParsers) -> None:
    tag = sub.add_parser("validate-tag")
    tag.add_argument("--root", default=".")
    tag.add_argument("--tag", required=True)

    release_notes = sub.add_parser("validate-release-notes")
    release_notes.add_argument("--root", default=".")
    release_notes.add_argument("--version", required=True)
    release_notes.add_argument(
        "--output", type=Path, help="Write the validated Markdown section"
    )

    candidate = sub.add_parser("validate-release-candidate")
    candidate.add_argument("--root", default=".")
    candidate.add_argument("--base-ref")
    candidate.add_argument("--normal-only", action="store_true")


def _add_package_commands(sub: SubParsers) -> None:
    manifest = sub.add_parser("manifest")
    manifest.add_argument("--root", default=".")
    manifest.add_argument("--dist", required=True)
    manifest.add_argument("--tag", required=True)
    manifest.add_argument("--output", required=True)
    manifest.add_argument("--sha256sums", required=True)

    verify = sub.add_parser("verify")
    verify.add_argument("--root", default=".")
    verify.add_argument("--dist", required=True)
    verify.add_argument("--tag", required=True)
    verify.add_argument("--manifest", required=True)


def _add_standalone_commands(sub: SubParsers) -> None:
    syntax = sub.add_parser("standalone-syntax-smoke")
    syntax.add_argument("--artifact", required=True)

    standalone = sub.add_parser("standalone-qualification")
    standalone.add_argument("--root", default=".")
    standalone.add_argument("--artifact", required=True)
    standalone.add_argument("--checksum", required=True)
    standalone.add_argument("--platform", choices=("linux", "windows"), required=True)
    standalone.add_argument("--architecture", choices=("x86_64",), required=True)
    standalone.add_argument("--output", required=True)

    verify = sub.add_parser("verify-standalone-qualification")
    verify.add_argument("--root", default=".")
    verify.add_argument("--bundle", required=True)


def _add_publication_commands(sub: SubParsers) -> None:
    publication = sub.add_parser("publication-manifest")
    _add_publication_arguments(publication)
    publication.add_argument("--output", required=True)
    publication.add_argument("--sha256sums", required=True)

    verify = sub.add_parser("verify-publication")
    _add_publication_arguments(verify)
    verify.add_argument("--manifest", required=True)

    assets = sub.add_parser("publication-assets")
    assets.add_argument("--manifest", required=True)
    assets.add_argument("--output", required=True)

    materialize = sub.add_parser("materialize-publication")
    materialize.add_argument("--root", default=".")
    materialize.add_argument("--manifest", required=True)
    materialize.add_argument("--sha256sums", required=True)
    materialize.add_argument("--dist", required=True)
    materialize.add_argument(
        "--standalone-bundle",
        action="append",
        required=True,
        dest="standalone_bundles",
    )
    materialize.add_argument("--output-dir", required=True)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Validate and bind Hashmarks release artifacts."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    _add_validation_commands(sub)
    _add_package_commands(sub)
    _add_standalone_commands(sub)
    _add_publication_commands(sub)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return _run_command(args)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise SystemExit(str(exc)) from exc


def _run_validate_tag(args: argparse.Namespace, root: Path) -> int:
    expected = _expected_tag(root)
    if args.tag != expected:
        raise SystemExit(
            f"release tag mismatch: expected {expected!r}, got {args.tag!r}"
        )
    _log_command_output(f"Hashmarks release tag: PASS ({expected})")
    return 0


def _run_validate_release_notes(args: argparse.Namespace, root: Path) -> int:
    section = validate_release_notes(root, args.version)
    if args.output is not None:
        args.output.write_text(section, encoding="utf-8")
    _log_command_output(f"Hashmarks release notes: PASS ({args.version})")
    return 0


def _run_standalone_command(args: argparse.Namespace, root: Path) -> int:
    if args.command == "standalone-syntax-smoke":
        syntax = _smoke_standalone_syntax(Path(args.artifact))
        _log_command_output(json.dumps(syntax, indent=2, sort_keys=True))
        return 0
    if args.command == "standalone-qualification":
        value = standalone_qualification(
            root,
            Path(args.artifact),
            Path(args.checksum),
            platform=args.platform,
            architecture=args.architecture,
        )
        _write_json(value, Path(args.output))
        _log_command_output(json.dumps(value, indent=2, sort_keys=True))
        return 0
    _load_standalone_bundle(root, Path(args.bundle))
    _log_command_output("Hashmarks standalone qualification: PASS")
    return 0


def _run_publication_assets(args: argparse.Namespace) -> int:
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("publication manifest must be an object")
    names = publication_asset_names(manifest)
    Path(args.output).write_text("\n".join(names) + "\n", encoding="utf-8")
    _log_command_output("Hashmarks publication asset set: PASS")
    return 0


def _run_materialize_publication(args: argparse.Namespace) -> int:
    manifest_path = Path(args.manifest)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("publication manifest must be an object")
    sources = _publication_source_map(
        manifest,
        root=Path(args.root),
        manifest_path=manifest_path,
        sha256sums_path=Path(args.sha256sums),
        dist=Path(args.dist),
        standalone_bundles=[Path(item) for item in args.standalone_bundles],
    )
    _copy_publication_sources(manifest, sources, Path(args.output_dir))
    _log_command_output("Hashmarks publication bundle materialization: PASS")
    return 0


def _run_publication_command(args: argparse.Namespace, root: Path) -> int:
    value = publication_manifest(
        root,
        Path(args.dist),
        [Path(item) for item in args.standalone_bundles],
        tag=args.tag,
        source_sha=args.source_sha,
    )
    if args.command == "publication-manifest":
        _write_manifest(
            value,
            output_path=args.output,
            sha256sums_path=args.sha256sums,
        )
        return 0
    recorded = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    if recorded != value:
        raise SystemExit(
            "release publication manifest does not match current artifact bytes"
        )
    _log_command_output("Hashmarks release publication manifest: PASS")
    return 0


def _run_package_command(args: argparse.Namespace, root: Path) -> int:
    value = release_manifest(root, Path(args.dist), tag=args.tag)
    if args.command == "manifest":
        _write_manifest(
            value,
            output_path=args.output,
            sha256sums_path=args.sha256sums,
        )
        return 0
    recorded = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    if recorded != value:
        raise SystemExit(
            "release artifact manifest does not match current distribution bytes"
        )
    _log_command_output("Hashmarks release artifact manifest: PASS")
    return 0


def _run_command(args: argparse.Namespace) -> int:
    root = Path(getattr(args, "root", ".")).resolve()
    if args.command == "validate-tag":
        result = _run_validate_tag(args, root)
    elif args.command == "validate-release-notes":
        result = _run_validate_release_notes(args, root)
    elif args.command == "validate-release-candidate":
        version = validate_release_candidate(
            root, base_ref=args.base_ref, normal_only=args.normal_only
        )
        _log_command_output(f"Hashmarks release candidate: PASS ({version})")
        result = 0
    elif args.command == "publication-assets":
        result = _run_publication_assets(args)
    elif args.command == "materialize-publication":
        result = _run_materialize_publication(args)
    elif args.command in {
        "standalone-syntax-smoke",
        "standalone-qualification",
        "verify-standalone-qualification",
    }:
        result = _run_standalone_command(args, root)
    elif args.command in {"publication-manifest", "verify-publication"}:
        result = _run_publication_command(args, root)
    else:
        result = _run_package_command(args, root)
    return result


if __name__ == "__main__":
    raise SystemExit(main())
