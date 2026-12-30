"""Standalone outlines qualify declaration provenance like navigation coverage."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks.cli import main
from hashmarks.codemap import CodeMap
from hashmarks.codemap.providers import ProviderStatus, TreeSitterRangeProvider
from hashmarks.records import ParsedArtifact


@pytest.mark.parametrize(
    "case",
    [
        (
            "valid.py",
            "def good():\n    return 17\n",
            "python-ast",
            True,
            1,
        ),
        (
            "valid.js",
            "export function good() { return 17; }\n",
            "native-syntax",
            True,
            1,
        ),
        (
            "valid.ts",
            "export function good(): number { return 17; }\n",
            "native-syntax",
            True,
            1,
        ),
        (
            "valid.tsx",
            "export function Good() { return <div>17</div>; }\n",
            "native-syntax",
            True,
            1,
        ),
        (
            "broken.py",
            "def retained():\n    return 17\ndef fractured(\n",
            "python-ast",
            False,
            0,
        ),
        (
            "broken.js",
            "export function retained() { return 17; }\nfunction fractured(\n",
            "native-syntax",
            False,
            0,
        ),
        (
            "broken.ts",
            "export function retained(): number { return 17; }\nfunction fractured(\n",
            "native-syntax",
            False,
            0,
        ),
        (
            "broken.tsx",
            "export function Retained() { return <div>17</div>; }\nfunction Fractured(\n",
            "native-syntax",
            False,
            0,
        ),
        (
            "broken.go",
            "package specimen\nfunc Visible() int { return 17 }\nfunc fractured(\n",
            "advisory-outline-with-optional-native-ranges",
            None,
            2,
        ),
        (
            "broken.rs",
            "pub fn visible() -> i32 { 17 }\nfn fractured(\n",
            "advisory-outline-with-optional-native-ranges",
            None,
            2,
        ),
        (
            "broken.java",
            "class Visible {\n public int count() { return 17; }\n}\nclass Fractured {\n",
            "advisory-outline-with-optional-native-ranges",
            None,
            3,
        ),
        (
            "broken.sql",
            "CREATE TABLE visible (count INT);\nCREATE TABLE fractured (\n",
            "advisory-outline-with-optional-native-ranges",
            None,
            2,
        ),
        (
            "broken.c",
            "int visible(void) { return 17; }\nint fractured(\n",
            "path-only-with-optional-native-ranges",
            None,
            0,
        ),
    ],
)
def test_outline_provenance_matches_native_navigation_and_cli(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    case: tuple[str, str, str, bool | None, int],
) -> None:
    name, source, basis, qualified, symbol_count = case
    pytest.importorskip("tree_sitter_language_pack")
    assert TreeSitterRangeProvider.auto().available
    root = tmp_path / "repo"
    root.mkdir()
    (root / name).write_text(source)
    state = tmp_path / "state"
    with CodeMap(root, state_dir=state) as cm:
        packet = cm.source.outline(name)
        profile = cm.structure.navigation_profile(path=name)
        coverage = assert_object(profile["coverage"])
        (language,) = assert_records(coverage["languages"])
    assert packet["schema"] == "hashmarks.outline.v1"
    assert packet["declaration_basis"] == language["declaration_basis"] == basis
    assert packet["syntax_qualified"] is qualified
    assert language["syntax_qualified_files"] == (
        None if qualified is None else int(qualified)
    )
    assert (packet["parse_error"] is not None) == (qualified is False)
    assert len(assert_records(packet["symbols"])) == symbol_count
    assert (
        main(["--workspace", str(root), "--state-dir", str(state), "outline", name])
        == 0
    )
    assert json.loads(capsys.readouterr().out) == packet


def test_provider_unavailable_outline_is_not_syntax_qualified(tmp_path: Path) -> None:
    (tmp_path / "example.ts").write_text("export function ready() { return 17; }\n")
    with CodeMap(tmp_path, range_provider=TreeSitterRangeProvider()) as cm:
        packet = cm.source.outline("example.ts")
    assert packet["parse_error"] == "native-syntax-unavailable"
    assert packet["declaration_basis"] == "native-syntax"
    assert packet["syntax_qualified"] is False
    assert packet["symbols"] == []


def test_custom_provider_null_error_does_not_attest_syntax(tmp_path: Path) -> None:
    class CustomProvider:
        def signature(self, language: str) -> str:
            return "custom-range-provider-v1"

        def enrich(
            self, artifact: ParsedArtifact, source: str | bytes, language: str
        ) -> ParsedArtifact:
            return replace(artifact, parse_error=None)

        def status(self) -> ProviderStatus:
            return ProviderStatus("custom", True)

    (tmp_path / "broken.ts").write_text("function fractured(\n")
    with CodeMap(tmp_path, range_provider=CustomProvider()) as cm:
        packet = cm.source.outline("broken.ts")
        coverage = assert_object(cm.structure.navigation_profile()["coverage"])
        (language,) = assert_records(coverage["languages"])
    assert packet["parse_error"] is None
    assert packet["declaration_basis"] == "configured-provider-index"
    assert packet["syntax_qualified"] is None
    assert language["declaration_basis"] == packet["declaration_basis"]
    assert language["syntax_qualified_files"] is None
