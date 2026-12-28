"""Empty navigation selections retain scoped syntax and relationship limits."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks.codemap import CodeMap
from hashmarks.codemap.derived import derive_file_nodes
from hashmarks.codemap.providers import ProviderStatus, TreeSitterRangeProvider
from hashmarks.records import (
    EdgeRecord,
    EvidenceVisibility,
    ParsedArtifact,
    SymbolRecord,
)

if TYPE_CHECKING:
    from hashmarks.codemap.providers import SourceRangeProvider


def _write(root: Path, path: str, source: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(source, encoding="utf-8")


def _codemap(root: Path, provider: SourceRangeProvider | None = None) -> CodeMap:
    return CodeMap(
        root,
        state_dir=root / ".hashmarks-test-state",
        artifact_db=root / ".hashmarks-test-artifacts.sqlite3",
        range_provider=TreeSitterRangeProvider() if provider is None else provider,
    )


def _coverage(profile: dict[str, object]) -> tuple[dict, dict[str, dict]]:
    coverage = assert_object(profile["coverage"])
    languages = {
        str(row["language"]): row for row in assert_records(coverage["languages"])
    }
    assert coverage["negative_evidence_admissible"] is False
    return coverage, languages


def test_missing_syntax_is_distinct_from_no_observed_files(tmp_path: Path) -> None:
    _write(tmp_path, "client/main.mjs", "export function render() { return 1; }\n")
    with _codemap(tmp_path) as cm:
        observed = cm.structure.navigation_profile(path="client")
        missing = cm.structure.navigation_profile(path="elsewhere")
    coverage, languages = _coverage(observed)
    assert observed["targets"] == []
    assert coverage["selection_state"] == "no-eligible-callables-observed"
    assert coverage["indexed_files"] == 1
    javascript = languages["javascript"]
    assert javascript["syntax_unavailable_files"] == 1
    assert javascript["parse_error_files"] == 0
    assert javascript["syntax_qualified_files"] == 0
    assert javascript["indexed_callables"] == 0
    assert javascript["builtin_call_extraction"] == "not-emitted"
    empty, empty_languages = _coverage(missing)
    assert empty["selection_state"] == "no-source-visible-indexed-files-observed"
    assert empty["indexed_files"] == 0
    assert empty_languages == {}


def test_counts_keep_parse_errors_and_ignore_target_selection_limit(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "lib/settings.py", "VALUE = 1\n")
    _write(tmp_path, "lib/first.py", "def first():\n    return 1\n")
    _write(tmp_path, "lib/second.py", "def second():\n    return 2\n")
    _write(tmp_path, "lib/invalid.py", "def private_error_marker(\n")
    with _codemap(tmp_path) as cm:
        limited = cm.structure.navigation_profile(path="lib", limit=1)
        wider = cm.structure.navigation_profile(path="lib", limit=2)
    coverage, languages = _coverage(limited)
    assert coverage == assert_object(wider["coverage"])
    assert coverage["selection_state"] == "targets-observed"
    assert coverage["indexed_files"] == 4
    python = languages["python"]
    assert python["files_without_parse_error"] == python["syntax_qualified_files"] == 3
    assert python["parse_error_files"] == 1
    assert python["syntax_unavailable_files"] == 0
    assert python["indexed_callables"] == 2
    assert python["builtin_call_extraction"] == "python-ast"
    assert "private_error_marker" not in json.dumps(coverage)
    assert "invalid.py" not in json.dumps(coverage)


def test_visibility_hidden_members_do_not_contribute_counts(tmp_path: Path) -> None:
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern="private/**"\nvisibility="deny"\n'
        '[[rule]]\npattern="outline/**"\nvisibility="outline"\n',
    )
    _write(tmp_path, "public/visible.py", "def visible(): return 1\n")
    _write(tmp_path, "private/hidden.mjs", "export function hidden() {}\n")
    _write(tmp_path, "outline/hidden.go", "package hidden\nfunc hidden() {}\n")
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile()
        hidden = cm.structure.navigation_profile(path="private")
        outline = cm.structure.navigation_profile(path="outline")
    coverage, languages = _coverage(profile)
    assert coverage["indexed_files"] == 1
    assert set(languages) == {"python"}
    for packet in (hidden, outline):
        empty, rows = _coverage(packet)
        assert empty["selection_state"] == "no-source-visible-indexed-files-observed"
        assert empty["indexed_files"] == 0
        assert rows == {}
    assert "hidden" not in json.dumps(coverage)


def test_literal_scope_and_explicit_targets_count_only_their_files(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "lib_%/owner.py",
        "import math\ndef first(): return math.sqrt(1)\ndef second(): return first()\n",
    )
    _write(
        tmp_path,
        "lib_other/outside.py",
        "import math\ndef outside(): return math.sqrt(3)\n",
    )
    _write(tmp_path, "lib_%_outside/outside.mjs", "export function outside() {}\n")
    with _codemap(tmp_path) as cm:
        whole = cm.structure.navigation_profile()
        automatic = cm.structure.navigation_profile(path="lib_%")
        explicit = cm.structure.navigation_profile(
            ["lib_%/owner.py::second", "lib_%/owner.py::first"]
        )
    automatic_coverage, automatic_languages = _coverage(automatic)
    explicit_coverage, explicit_languages = _coverage(explicit)
    assert (
        automatic_coverage["indexed_files"] == explicit_coverage["indexed_files"] == 1
    )
    assert automatic_languages == explicit_languages
    assert explicit_coverage["scope"] == "target-files"
    assert automatic_coverage["scope"] == "scoped-files"
    assert automatic_languages["python"]["indexed_callables"] == 2
    assert automatic_languages["python"]["indexed_call_edges"] == 2
    assert automatic_languages["python"]["indexed_import_edges"] == 1
    _, all_languages = _coverage(whole)
    assert all_languages["python"]["indexed_callables"] == 3
    assert all_languages["python"]["indexed_call_edges"] == 3
    assert all_languages["python"]["indexed_import_edges"] == 2


def test_no_callables_does_not_promote_path_only_evidence_to_parsed_syntax(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "styles/site.css", ".label { color: red; }\n")
    _write(tmp_path, "settings.py", "")
    with _codemap(tmp_path) as cm:
        styles = cm.structure.navigation_profile(path="styles")
        settings = cm.structure.navigation_profile(path="settings.py")
    style_coverage, style_languages = _coverage(styles)
    assert style_coverage["selection_state"] == "no-eligible-callables-observed"
    css = style_languages["css"]
    assert css["files_without_parse_error"] == 1
    assert css["syntax_qualified_files"] is None
    assert css["declaration_basis"] == "path-only-with-optional-native-ranges"
    assert css["relationship_completeness"] == "not-established"
    settings_coverage, settings_languages = _coverage(settings)
    assert settings_coverage["selection_state"] == "no-eligible-callables-observed"
    assert settings_languages["python"]["syntax_qualified_files"] == 1
    assert settings_languages["python"]["indexed_callables"] == 0


def test_unavailable_typescript_does_not_include_hidden_typescript(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern="client/private/**"\nvisibility="deny"\n',
    )
    _write(tmp_path, "client/empty.py", "")
    _write(
        tmp_path, "client/main.ts", "export function render(): number { return 1; }\n"
    )
    _write(tmp_path, "client/private/hidden.ts", "export const secret = 1;\n")
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile(path="client")
    coverage, languages = _coverage(profile)
    assert coverage["indexed_files"] == 2
    assert coverage["selection_state"] == "no-eligible-callables-observed"
    assert languages["python"]["syntax_qualified_files"] == 1
    assert languages["typescript"]["indexed_files"] == 1
    assert languages["typescript"]["syntax_unavailable_files"] == 1
    assert languages["typescript"]["syntax_qualified_files"] == 0


def test_advisory_outlines_do_not_claim_native_syntax_or_call_extraction(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "lib/main.go", "package example\nfunc Run() { helper() }\n")
    _write(tmp_path, "lib/main.rs", "pub fn run() { helper(); }\n")
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile(path="lib")
    _, languages = _coverage(profile)
    assert set(languages) == {"go", "rust"}
    for row in languages.values():
        assert row["indexed_callables"] == 1
        assert row["indexed_call_edges"] == 0
        assert row["syntax_qualified_files"] is None
        assert (
            row["declaration_basis"] == "advisory-outline-with-optional-native-ranges"
        )
        assert row["builtin_call_extraction"] == "not-emitted"
        assert row["reference_basis"] == "bounded-indexed-edge-name-candidates"


def test_custom_provider_edges_are_counted_without_inventing_syntax_provenance(
    tmp_path: Path,
) -> None:
    class CustomProvider:
        def signature(self, language: str) -> str:
            return "custom-range-provider-v1"

        def enrich(
            self, artifact: ParsedArtifact, source: str | bytes, language: str
        ) -> ParsedArtifact:
            return replace(
                artifact,
                edges=(EdgeRecord(None, "call", "helper", 1),),
                parse_error=None,
            )

        def status(self) -> ProviderStatus:
            return ProviderStatus("custom", True)

    _write(tmp_path, "client/main.ts", "helper();\n")
    with _codemap(tmp_path, CustomProvider()) as cm:
        profile = cm.structure.navigation_profile(path="client")
    coverage, languages = _coverage(profile)
    typescript = languages["typescript"]
    assert coverage["indexed_files"] == 1
    assert typescript["files_without_parse_error"] == 1
    assert typescript["indexed_call_edges"] == 1
    assert typescript["builtin_call_extraction"] == "not-emitted"
    assert typescript["declaration_basis"] == "configured-provider-index"
    assert typescript["syntax_qualified_files"] is None


def test_native_declarations_do_not_imply_call_or_test_coverage(tmp_path: Path) -> None:
    pytest.importorskip("tree_sitter_language_pack")
    native = TreeSitterRangeProvider.auto()
    assert native.available
    _write(
        tmp_path,
        "client/run.mjs",
        "import './helper.mjs';\nexport function run() { helper(); }\n",
    )
    _write(tmp_path, "client/broken.mjs", "export function broken( {\n")
    with _codemap(tmp_path, native) as cm:
        profile = cm.structure.navigation_profile(path="client")
    coverage, languages = _coverage(profile)
    javascript = languages["javascript"]
    assert coverage["indexed_files"] == 2
    assert javascript["syntax_qualified_files"] == 1
    assert javascript["parse_error_files"] == 1
    assert javascript["syntax_unavailable_files"] == 0
    assert javascript["indexed_callables"] == 1
    assert javascript["indexed_import_edges"] == 1
    assert javascript["indexed_call_edges"] == 0
    assert javascript["builtin_call_extraction"] == "not-emitted"
    assert (
        javascript["verification_basis"]
        == "bounded-reverse-file-relationships-and-indexed-callers"
    )
    assert javascript["relationship_completeness"] == "not-established"


def test_coverage_reconciles_changed_scope_in_the_same_profile_generation(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "client/run.mjs", "export function run() {}\n")
    with _codemap(tmp_path) as cm:
        before = cm.structure.navigation_profile(path="client")
        (tmp_path / "client/run.mjs").unlink()
        _write(tmp_path, "client/run.py", "def run(): return 1\n")
        after = cm.structure.navigation_profile(path="client")
    first, first_languages = _coverage(before)
    second, second_languages = _coverage(after)
    assert first["selection_state"] == "no-eligible-callables-observed"
    assert second["selection_state"] == "targets-observed"
    assert set(first_languages) == {"javascript"}
    assert set(second_languages) == {"python"}
    assert before["repository_identity"] != after["repository_identity"]
    assert assert_object(after["freshness"])["state"] == "current"


def test_navigation_scope_preserves_literal_paths_visibility_and_bounds(
    tmp_path: Path,
) -> None:
    scope = "lib_é%'s"
    good = f"{scope}/nested/use.py"
    broken = f"{scope}/a.py"
    _write(tmp_path, good, "from other import call\ndef use(): return call()\n")
    _write(tmp_path, broken, "def broken(\n")
    _write(tmp_path, f"{scope}/b.py", "def hidden(): pass\n")
    _write(tmp_path, f"{scope}/z.py", "def last(): pass\n")
    _write(tmp_path, f"{scope}-copy/no.py", "def sibling(): pass\n")
    _write(tmp_path, f"{scope}0/no.py", "def sibling(): pass\n")
    _write(tmp_path, "libXétwo's/no.py", "def wildcard(): pass\n")
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        f'[[rule]]\npattern="{scope}/b.py"\nvisibility="outline"\n',
    )
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        store = cm.store
        (counts,) = store.navigation_scope_counts(scope)
        assert counts["indexed_files"] == 3
        assert counts["parse_error_files"] == 1
        assert counts["indexed_callables"] == 2
        assert counts["indexed_call_edges"] == counts["indexed_import_edges"] == 1
        assert store.navigation_files(scope, limit=1) == [good]
        assert store.navigation_files(scope, limit=10) == [good, f"{scope}/z.py"]
        assert store.navigation_files(good, limit=2) == [good]
        assert store.navigation_files(broken, limit=2) == []
        assert store.navigation_scope_counts(good) == store.navigation_scope_counts(
            "", paths=[good, good, f"{scope}/b.py", "missing.py"]
        )
        assert store.navigation_scope_counts(f"{scope}/missing") == []


def test_narrow_navigation_work_does_not_scale_with_unrelated_files(
    tmp_path: Path,
) -> None:
    """Count SQLite instructions instead of relying on wall-clock timings."""
    member = "middle/target.py"
    _write(tmp_path, member, "def target(): return 1\n")
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        store = cm.store

        def measure() -> list[int]:
            ticks = 0

            def step() -> int:
                nonlocal ticks
                ticks += 1
                return 0

            store._db.set_progress_handler(step, 10)
            try:
                (directory,) = store.navigation_scope_counts("middle")
                counted = ticks
                assert store.navigation_scope_counts("", paths=[member]) == [directory]
                explicit = ticks - counted
                assert store.navigation_files("middle", limit=2) == [member]
                return [counted, explicit, ticks - counted - explicit]
            finally:
                store._db.set_progress_handler(None, 0)

        before = measure()
        for folder in ("aaa", "zzz"):
            for i in range(128):
                _write(tmp_path, f"{folder}/{i}.py", "pass\n")
        cm.index.sync()
        after = measure()
        # Allow for callback granularity and small planner differences.
        for small, large in zip(before, after, strict=True):
            assert large <= 2 * small + 2


def test_coverage_counts_remain_independent_across_reopen_and_replacement(
    tmp_path: Path,
) -> None:
    path = "src/owner.ts"
    empty = ParsedArtifact("empty", "empty", "typescript", "fixture", 0, "")
    populated = replace(
        empty,
        artifact_key="populated",
        file_digest="populated",
        symbols=tuple(
            SymbolRecord(name, name, kind, "", 1, 1, 1, 1)
            for name, kind in (("C", "class"), ("m", "method"), ("f", "function"))
        ),
        edges=(
            EdgeRecord("f", "call", "m", 1),
            EdgeRecord("f", "call", "m", 1),
            EdgeRecord(None, "import", "dependency", 1),
            EdgeRecord("C", "inherits", "Base", 1),
        ),
    )
    with _codemap(tmp_path) as cm:
        store = cm.store
        store.set_file(
            path,
            populated,
            nodes=derive_file_nodes(path, populated),
            module_name=None,
            visibility=EvidenceVisibility.SOURCE,
        )
        store.set_file(
            "src/empty.ts",
            empty,
            nodes=derive_file_nodes("src/empty.ts", empty),
            module_name=None,
            visibility=EvidenceVisibility.SOURCE,
        )
        # Simulate a populated map created before the partial indexes existed.
        for name in (
            "symbol_callable_path_idx",
            "edge_call_path_idx",
            "edge_import_path_idx",
        ):
            store._db.execute(f"DROP INDEX {name}")
        generation = store.generation()
        (before,) = store.navigation_scope_counts("src")
        assert before["indexed_files"] == 2
        assert before["no_declaration_files"] == 1
        assert before["indexed_symbols"] == 3
        assert before["indexed_callables"] == 2
        assert before["indexed_call_edges"] == 2
        assert before["indexed_import_edges"] == 1

    with _codemap(tmp_path) as cm:
        store = cm.store
        assert store.generation() == generation
        assert store.navigation_scope_counts("src") == [before]
        store.set_file(
            path,
            empty,
            nodes=derive_file_nodes(path, empty),
            module_name=None,
            visibility=EvidenceVisibility.SOURCE,
        )
        (after,) = store.navigation_scope_counts("src")
        assert after["no_declaration_files"] == 2
        assert after["indexed_symbols"] == after["indexed_callables"] == 0
        assert after["indexed_call_edges"] == after["indexed_import_edges"] == 0
        store.delete_paths([path])
        assert store.navigation_scope_counts("", paths=[path]) == []


def test_coverage_work_skips_other_edge_kinds_in_the_same_file(tmp_path: Path) -> None:
    path = "src/model.py"
    artifact = ParsedArtifact(
        "initial",
        "initial",
        "python",
        "fixture",
        0,
        "",
        edges=(EdgeRecord(None, "import", "lib", 1), EdgeRecord("f", "call", "run", 2)),
    )
    with _codemap(tmp_path) as cm:
        store = cm.store

        def measure(member: ParsedArtifact) -> int:
            store.set_file(
                path,
                member,
                nodes=derive_file_nodes(path, member),
                module_name=None,
                visibility=EvidenceVisibility.SOURCE,
            )
            ticks = 0

            def step() -> int:
                nonlocal ticks
                ticks += 1
                return 0

            store._db.set_progress_handler(step, 10)
            try:
                (counts,) = store.navigation_scope_counts("src")
                assert (
                    counts["indexed_call_edges"] == counts["indexed_import_edges"] == 1
                )
                return ticks
            finally:
                store._db.set_progress_handler(None, 0)

        before = measure(artifact)
        other = tuple(EdgeRecord("f", "parameter-type", f"T{i}", 3) for i in range(512))
        after = measure(
            replace(
                artifact,
                artifact_key="more",
                file_digest="more",
                edges=artifact.edges + other,
            )
        )
        assert after <= 2 * before + 2
