from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from hashmarks.producer_identity import native_producer_implementation_identity
from scripts import release_contract


@pytest.mark.host_console_script
def test_syntax_smoke_exercises_real_profile_and_source(
    capsys: pytest.CaptureFixture[str],
) -> None:
    executable = "hashmarks.exe" if os.name == "nt" else "hashmarks"
    path = Path(sys.executable).with_name(executable)
    assert (
        release_contract.main(["standalone-syntax-smoke", "--artifact", str(path)]) == 0
    )
    evidence = json.loads(capsys.readouterr().out)
    assert (
        evidence.pop("provider_implementation_identity")
        == native_producer_implementation_identity()
    )
    assert evidence == release_contract._standalone_syntax_evidence()


def _navigation_packet() -> dict[str, object]:
    declarations = [
        ("feature.mjs::renderValue", [2, 4]),
        ("feature.mjs::Renderer.render", [6, 8]),
        ("feature.ts::typedValue", [1, 3]),
        ("feature.tsx::Panel", [1, 3]),
    ]
    return {
        "provider_implementation_identity": "sha256:" + "a" * 64,
        "targets": [
            {
                "target": target,
                "lines": lines,
                "source_identity": "sha256:" + "b" * 64,
                "language": "javascript"
                if target.startswith("feature.mjs::")
                else "typescript",
                "coverage": {"call_analysis": "unavailable"},
            }
            for target, lines in declarations
        ],
        "negative_evidence_admissible": False,
        "coverage": {
            "scope": "target-files",
            "indexed_files": 3,
            "admitted_files": 3,
            "excluded_files": {},
            "negative_evidence_admissible": False,
            "languages": [
                {
                    "language": language,
                    "indexed_files": count,
                    "files_without_parse_error": count,
                    "syntax_qualified_files": count,
                    "syntax_unavailable_files": 0,
                    "parse_error_files": 0,
                    "indexed_call_edges": 0,
                    "declaration_basis": "native-syntax",
                    "builtin_call_extraction": "not-emitted",
                    "relationship_completeness": "not-established",
                }
                for language, count in (("javascript", 1), ("typescript", 2))
            ],
        },
    }


def _native_range_packet() -> dict[str, object]:
    return {
        "provider_implementation_identity": "sha256:" + "a" * 64,
        "targets": [
            {
                "target": target,
                "lines": list(row["lines"]),
                "source_identity": row["source_identity"],
                "language": "csharp" if target.startswith("Feature.cs::") else "java",
                "coverage": {"call_analysis": "unavailable"},
            }
            for target, row in release_contract._STANDALONE_NATIVE_RANGE_DECLARATIONS.items()
        ],
        "negative_evidence_admissible": False,
        "coverage": {
            "scope": "target-files",
            "indexed_files": 2,
            "admitted_files": 2,
            "excluded_files": {},
            "negative_evidence_admissible": False,
            "languages": [
                {
                    "language": language,
                    "indexed_files": 1,
                    "files_without_parse_error": 1,
                    "syntax_qualified_files": None,
                    "syntax_unavailable_files": 0,
                    "parse_error_files": 0,
                    "indexed_call_edges": 0,
                    "declaration_basis": (
                        "advisory-outline-with-optional-native-ranges"
                        if language == "java"
                        else "path-only-with-optional-native-ranges"
                    ),
                    "builtin_call_extraction": "not-emitted",
                    "relationship_completeness": "not-established",
                }
                for language in ("csharp", "java")
            ],
        },
    }


def _ecmascript_packet() -> dict[str, object]:
    return {
        "availability": "observed",
        "semantic_resolution": "not-performed",
        "negative_evidence": "not-admissible",
        "facts": [
            {
                "kind": "module-declaration",
                "declaration_kind": "import",
                "module_specifier": "./common.mjs",
            },
            {"kind": "call-site", "callee": {"name": "formatValue"}},
        ],
    }


def test_syntax_smoke_runs_exact_executable_in_isolated_generic_workspace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    executable = tmp_path / "artifact"
    commands: list[str] = []
    monkeypatch.setenv("PYTHONPATH", "must-not-supply-source-imports")
    monkeypatch.setenv("PYTHONHOME", "must-not-supply-source-runtime")

    def run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        assert command[0] == str(executable.resolve())
        root = Path(command[2])
        assert command[1:5:2] == ["--workspace", "--state-dir"]
        assert root == kwargs["cwd"]
        expected_files = [
            "common.mjs",
            "feature.mjs",
            "feature.ts",
            "feature.tsx",
        ]
        native_ranges = command[5] == "navigation-profile" and command[6].endswith(
            ".Render"
        )
        if native_ranges:
            expected_files = ["Feature.cs", "Feature.java", *expected_files]
        assert sorted(path.name for path in root.iterdir()) == expected_files
        assert "<section>ready</section>" in (root / "feature.tsx").read_text()
        environment = kwargs["env"]
        assert isinstance(environment, dict)
        assert "PYTHONPATH" not in environment and "PYTHONHOME" not in environment
        assert environment["HASHMARKS_NO_UPDATE_CHECK"] == "1"
        assert environment["LOCALAPPDATA"] == str(root.parent / "cache")
        assert environment["XDG_CACHE_HOME"] == str(root.parent / "cache")
        commands.append(command[5])
        if native_ranges:
            packet = _native_range_packet()
        elif command[5] == "navigation-profile":
            packet = _navigation_packet()
        else:
            packet = _ecmascript_packet()
        return subprocess.CompletedProcess(command, 0, json.dumps(packet), "")

    monkeypatch.setattr(release_contract.subprocess, "run", run)

    evidence = release_contract._smoke_standalone_syntax(executable)

    assert commands == [
        "navigation-profile",
        "source-observation",
        "navigation-profile",
    ]
    assert evidence["status"] == "pass"
    assert evidence["grammars"] == ["javascript", "typescript", "tsx"]
    assert evidence["provider_implementation_identity"] == "sha256:" + "a" * 64
    native_ranges = evidence["native_range_smoke"]
    assert isinstance(native_ranges, dict)
    assert native_ranges["grammars"] == ["csharp", "java"]
    assert native_ranges["syntax_qualified_files"] is None
    assert native_ranges["declaration_basis"] == {
        "java": "advisory-outline-with-optional-native-ranges",
        "csharp": "path-only-with-optional-native-ranges",
    }


@pytest.mark.parametrize("missing", [0, 1])
def test_native_ranges_reject_missing_declarations(missing: int) -> None:
    packet = _native_range_packet()
    rows = packet["targets"]
    assert isinstance(rows, list)
    rows.pop(missing)

    with pytest.raises(ValueError, match="navigation declarations are missing"):
        release_contract._check_standalone_native_ranges(packet)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("lines", None, "declaration ranges do not match"),
        ("lines", [2, 2], "declaration ranges do not match"),
        ("lines", [2.0, 4], "declaration ranges do not match"),
        ("source_identity", None, "declaration evidence is missing"),
        ("source_identity", "sha256:invalid", "declaration evidence is missing"),
        ("source_identity", "sha256:" + "c" * 64, "source identity does not match"),
        (
            "coverage",
            {"call_analysis": "available"},
            "target capability qualification differs",
        ),
    ],
)
def test_native_ranges_reject_wrong_declaration_evidence(
    field: str, value: object, message: str
) -> None:
    packet = _native_range_packet()
    rows = packet["targets"]
    assert isinstance(rows, list)
    rows[0][field] = value

    with pytest.raises(ValueError, match=message):
        release_contract._check_standalone_native_ranges(packet)


@pytest.mark.parametrize("target_index", [0, 1])
@pytest.mark.parametrize("language", [None, "typescript"])
def test_native_ranges_require_each_target_language(
    target_index: int, language: str | None
) -> None:
    packet = _native_range_packet()
    rows = packet["targets"]
    assert isinstance(rows, list)
    if language is None:
        rows[target_index].pop("language")
    else:
        rows[target_index]["language"] = language

    with pytest.raises(ValueError, match="target capability qualification differs"):
        release_contract._check_standalone_native_ranges(packet)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("syntax_qualified_files", 1),
        ("indexed_files", True),
        ("files_without_parse_error", 1.0),
        ("syntax_unavailable_files", False),
        ("parse_error_files", 1),
        ("declaration_basis", "native-syntax"),
        ("builtin_call_extraction", "native-syntax"),
        ("relationship_completeness", "complete"),
    ],
)
def test_native_ranges_preserve_language_coverage_limits(
    field: str, value: object
) -> None:
    packet = _native_range_packet()
    coverage = packet["coverage"]
    assert isinstance(coverage, dict)
    coverage["languages"][0][field] = value

    with pytest.raises(ValueError, match="coverage or relationship limits differ"):
        release_contract._check_standalone_native_ranges(packet)


def test_native_ranges_require_explicit_null_syntax_qualification() -> None:
    packet = _native_range_packet()
    coverage = packet["coverage"]
    assert isinstance(coverage, dict)
    coverage["languages"][0].pop("syntax_qualified_files")

    with pytest.raises(ValueError, match="coverage or relationship limits differ"):
        release_contract._check_standalone_native_ranges(packet)


def test_syntax_smoke_rejects_changed_native_range_implementation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def packet(
        _path: Path, _root: Path, arguments: tuple[str, ...]
    ) -> dict[str, object]:
        if arguments[0] == "source-observation":
            return _ecmascript_packet()
        if arguments[1].startswith("feature.mjs"):
            return _navigation_packet()
        result = _native_range_packet()
        result["provider_implementation_identity"] = "sha256:" + "c" * 64
        return result

    monkeypatch.setattr(release_contract, "_standalone_syntax_json", packet)

    with pytest.raises(ValueError, match="range implementation identity changed"):
        release_contract._smoke_standalone_syntax(tmp_path / "artifact")


@pytest.mark.parametrize("identity", [None, "", "sha256:invalid", "sha256:" + "A" * 64])
def test_syntax_smoke_rejects_missing_or_malformed_native_identity(
    identity: object,
) -> None:
    packet = _navigation_packet()
    packet["provider_implementation_identity"] = identity

    with pytest.raises(
        ValueError, match="implementation identity is missing or malformed"
    ):
        release_contract._check_standalone_navigation(packet)


@pytest.mark.parametrize("missing", range(4))
def test_syntax_smoke_rejects_missing_javascript_typescript_or_tsx_declaration(
    missing: int,
) -> None:
    packet = _navigation_packet()
    rows = packet["targets"]
    assert isinstance(rows, list)
    rows.pop(missing)

    with pytest.raises(ValueError, match="navigation declarations are missing"):
        release_contract._check_standalone_navigation(packet)


@pytest.mark.parametrize("lines", [[1, 1], [True, 3], [1, 3.0], [True, 3.0]])
def test_syntax_smoke_rejects_invalid_declaration_ranges(lines: list[object]) -> None:
    packet = _navigation_packet()
    rows = packet["targets"]
    assert isinstance(rows, list)
    rows[2]["lines"] = lines

    with pytest.raises(ValueError, match="declaration ranges do not match"):
        release_contract._check_standalone_navigation(packet)


def test_syntax_smoke_rejects_duplicate_targets_and_missing_source_identity() -> None:
    packet = _navigation_packet()
    rows = packet["targets"]
    assert isinstance(rows, list)
    rows[0] = rows[1]
    with pytest.raises(ValueError, match="declaration ranges do not match"):
        release_contract._check_standalone_navigation(packet)
    rows[0].pop("source_identity")
    with pytest.raises(ValueError, match="declaration evidence is missing"):
        release_contract._check_standalone_navigation(packet)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("syntax_unavailable_files", 1),
        ("parse_error_files", 1),
        ("syntax_qualified_files", 0),
        ("syntax_qualified_files", True),
        ("parse_error_files", 0.0),
        ("indexed_call_edges", False),
        ("declaration_basis", "advisory-outline"),
        ("builtin_call_extraction", "native-syntax"),
        ("relationship_completeness", "complete"),
    ],
)
def test_syntax_smoke_rejects_unqualified_or_overstated_navigation_coverage(
    field: str, value: object
) -> None:
    packet = _navigation_packet()
    coverage = packet["coverage"]
    assert isinstance(coverage, dict)
    coverage["languages"][0][field] = value

    with pytest.raises(ValueError, match="coverage or relationship limits differ"):
        release_contract._check_standalone_navigation(packet)


@pytest.mark.parametrize("target_index", range(4))
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("language", None),
        ("language", "python"),
        ("coverage", None),
        ("coverage", {}),
        ("coverage", {"call_analysis": "bounded-static"}),
        ("coverage", {"call_analysis": "unknown"}),
    ],
)
def test_syntax_smoke_rejects_missing_or_overstated_target_capability(
    target_index: int,
    field: str,
    value: object,
) -> None:
    packet = _navigation_packet()
    rows = packet["targets"]
    assert isinstance(rows, list)
    if value is None:
        rows[target_index].pop(field)
    else:
        rows[target_index][field] = value

    with pytest.raises(ValueError, match="target capability qualification differs"):
        release_contract._check_standalone_navigation(packet)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("admitted_files", None),
        ("admitted_files", 0),
        ("excluded_files", None),
        ("excluded_files", {"native-syntax-unavailable": 3}),
    ],
)
@pytest.mark.parametrize("native_ranges", [False, True])
def test_syntax_smoke_rejects_inconsistent_admitted_inventory(
    field: str,
    value: object,
    native_ranges: bool,
) -> None:
    packet = _native_range_packet() if native_ranges else _navigation_packet()
    coverage = packet["coverage"]
    assert isinstance(coverage, dict)
    if value is None:
        coverage.pop(field)
    else:
        coverage[field] = value

    with pytest.raises(ValueError, match="scoped coverage is missing"):
        if native_ranges:
            release_contract._check_standalone_native_ranges(packet)
        else:
            release_contract._check_standalone_navigation(packet)


def test_syntax_smoke_keeps_additional_qualified_evidence() -> None:
    packet = _navigation_packet()
    rows = packet["targets"]
    assert isinstance(rows, list)
    for row in rows:
        row["coverage"]["caller_reference_bound_complete"] = True
        row["verification_path_reasons"] = []
    packet["future_observation"] = {"status": "unknown"}

    assert release_contract._check_standalone_navigation(packet) == "sha256:" + "a" * 64


@pytest.mark.parametrize("field", ["admitted_files", "indexed_files"])
def test_syntax_smoke_rejects_float_inventory_counts(field: str) -> None:
    packet = _navigation_packet()
    coverage = packet["coverage"]
    assert isinstance(coverage, dict)
    coverage[field] = 3.0
    with pytest.raises(ValueError, match="scoped coverage is missing"):
        release_contract._check_standalone_navigation(packet)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("availability", "unavailable", "syntax is unavailable"),
        ("facts", [], "import/call evidence is missing"),
        ("semantic_resolution", "performed", "uncertainty is missing"),
        ("negative_evidence", "admissible", "uncertainty is missing"),
    ],
)
def test_syntax_smoke_rejects_missing_or_overstated_source_evidence(
    field: str, value: object, message: str
) -> None:
    packet = _ecmascript_packet()
    packet[field] = value

    with pytest.raises(ValueError, match=message):
        release_contract._check_standalone_ecmascript(packet)


@pytest.mark.parametrize("missing", [0, 1])
def test_syntax_smoke_requires_both_import_and_call_facts(missing: int) -> None:
    packet = _ecmascript_packet()
    facts = packet["facts"]
    assert isinstance(facts, list)
    facts.pop(missing)

    with pytest.raises(ValueError, match="import/call evidence is missing"):
        release_contract._check_standalone_ecmascript(packet)
