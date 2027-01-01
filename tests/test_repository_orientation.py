"""Orientation offers bounded repository observations, not execution advice."""

from pathlib import Path

import pytest
from contract_assertions import (
    assert_array,
    assert_integer,
    assert_records,
    assert_text,
)

from hashmarks.codemap import CodeMap
from hashmarks.evidence_presentation import present_repository_evidence


def _write(root: Path, path: str, text: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def _layout(root: Path) -> None:
    _write(root, "AGENTS.md", "root")
    _write(root, "src/AGENTS.override.md", "nested")
    _write(root, "src/agents.md", "lowercase decoy")
    _write(root, "docs/CODEMAP.md", "map")
    _write(root, "restricted/AGENTS.md", "hidden")
    _write(root, "restricted/CODEMAP.md", "hidden map")
    _write(root, "restricted/package.json", '{"scripts":{"test:hidden":"echo 1"}}')
    _write(
        root,
        ".hashmarks-context.toml",
        '[[rule]]\npattern = "restricted/**"\nvisibility = "deny"\n',
    )
    _write(root, "src/owner.py", "def len(value): return 2\n")
    _write(
        root,
        "src/work.py",
        "from src.owner import len as local_len\n"
        "from json import loads\n"
        "import builtins\n"
        "def observe(value):\n"
        + "    str(value); dict(); len(value); local_len(value); loads(value)\n"
        * 50,
    )
    _write(
        root,
        "Makefile",
        "# check-comment:\n"
        ".PHONY: test-decoy\n"
        "build:\n\t@echo test-recipe\n"
        "check: build\n\t@echo check\n"
        "test-unit:\n\t@echo test\n"
        "define HELP\ncheck-macro:\nendef\n"
        "DYNAMIC = check-dynamic\n$(DYNAMIC):\n\t@echo hidden\n",
    )
    _write(
        root,
        "package.json",
        '{"scripts":{"test":"node --test","check:lint":"eslint .","start":"node server.js"}}',
    )


def test_orientation_observes_imports_instruction_paths_and_check_declarations(
    tmp_path: Path,
) -> None:
    _layout(tmp_path)
    with CodeMap(tmp_path) as cm:
        packet = cm.context.orient()
        assert packet["schema"] == "hashmarks.repository-capsule.v1"
        assert assert_text(packet["frequent_dependency_targets_basis"]).startswith(
            "indexed import"
        )
        # A real explicit builtin import and real repository/external import
        # targets survive; unbound lexical calls do not become dependencies.
        assert packet["frequent_dependency_targets"] == [
            {"target": "builtins", "references": 1},
            {"target": "json.loads", "references": 1},
            {"target": "src.owner.len", "references": 1},
        ]
        assert packet["instruction_files"] == ["AGENTS.md", "src/AGENTS.override.md"]
        assert packet["repository_map_candidates"] == ["docs/CODEMAP.md"]
        assert packet["orientation_path_omissions"] == {
            "instruction_files": 0,
            "repository_map_candidates": 0,
        }
        checks = assert_records(packet["declared_check_candidates"])
        assert [(row["path"], row["kind"], row["names"]) for row in checks] == [
            ("Makefile", "make-target", ["check", "test-unit"]),
            ("package.json", "npm-script", ["test", "check:lint"]),
        ]
        for row in checks:
            member, raw = cm.source.member(assert_text(row["path"]), include_bytes=True)
            assert raw and member["member_revision"] == row["member_revision"]
            assert row["state"] == "observed-syntax" and row["omitted"] == 0
        assert "no execution or completeness claim" in assert_text(
            packet["orientation_scope"]
        )
        presentation = present_repository_evidence(packet, format="text")
        text = assert_text(presentation["text"])
        assert "AGENTS.md" in text and "Makefile" in text
        assert "indexed import target occurrences" in text


def test_orientation_reports_omissions_and_preserves_no_absence_claim(
    tmp_path: Path,
) -> None:
    for number in range(10):
        _write(tmp_path, f"area{number}/AGENTS.md", "instructions")
        _write(tmp_path, f"area{number}/CODEMAP.md", "map")
    _write(
        tmp_path,
        "Makefile",
        "".join(f"test-{number}:\n\t@echo selected\n" for number in range(10)),
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.context.orient(max_areas=1)
        assert len(assert_array(packet["instruction_files"])) == 8
        assert len(assert_array(packet["repository_map_candidates"])) == 8
        assert packet["orientation_path_omissions"] == {
            "instruction_files": 2,
            "repository_map_candidates": 2,
        }
        check = assert_records(packet["declared_check_candidates"])[0]
        assert len(assert_array(check["names"])) == 8 and check["omitted"] == 2
        assert len(assert_array(packet["areas"])) == 1
        assert packet["stale"] is None  # Index continuity is not strengthened.


@pytest.mark.parametrize(
    ("package", "policy", "expected"),
    [
        (
            '{"scripts":{"test":"one","test":"two"}}',
            "",
            {
                "path": "package.json",
                "kind": "npm-script",
                "state": "unsupported-source",
            },
        ),
        (
            '{"scripts":{"test":"node --test"}}',
            '[[rule]]\npattern = "package.json"\nvisibility = "outline"\n',
            {
                "path": "package.json",
                "kind": "npm-script",
                "state": "unavailable",
                "reason": "source-evidence-not-visible",
            },
        ),
    ],
)
def test_orientation_does_not_invent_entries_from_unqualified_source(
    tmp_path: Path, package: str, policy: str, expected: dict[str, object]
) -> None:
    _write(tmp_path, "package.json", package)
    if policy:
        _write(tmp_path, ".hashmarks-context.toml", policy)
    with CodeMap(tmp_path) as cm:
        packet = cm.context.orient()
        assert packet["declared_check_candidates"] == [expected]


def test_orientation_rejects_ambiguous_custom_recipe_target_boundaries(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "Makefile", ".RECIPEPREFIX := >\ncheck:\n>echo test: decoy\n")
    with CodeMap(tmp_path) as cm:
        packet = cm.context.orient()
        assert packet["declared_check_candidates"] == [
            {"path": "Makefile", "kind": "make-target", "state": "unsupported-source"}
        ]


def test_orientation_updates_declared_check_names_after_reconciliation(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "Makefile", "check:\n\t@echo first\n")
    with CodeMap(tmp_path) as cm:
        first = cm.context.orient()
        _write(tmp_path, "Makefile", "test:\n\t@echo second\n")
        # No watcher proof: do not repeat the prior names when source bytes
        # and the indexed revision have diverged.
        unavailable = cm.context.orient()
        assert unavailable["declared_check_candidates"] == [
            {
                "path": "Makefile",
                "kind": "make-target",
                "state": "unavailable",
                "reason": "member-revision-mismatch",
            }
        ]
        cm.index.sync()
        second = cm.context.orient()
        previous = assert_records(first["declared_check_candidates"])[0]
        current = assert_records(second["declared_check_candidates"])[0]
        assert previous["names"] == ["check"] and current["names"] == ["test"]
        assert previous["member_revision"] != current["member_revision"]
        assert assert_integer(second["generation"]) > assert_integer(
            first["generation"]
        )
