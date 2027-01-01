"""Real source changes and authority lifecycle for explicit literal sets."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
from native_evidence_support import (
    assert_literal_returned_counts,
    materialize_dependency,
)

from hashmarks.client import IdentityClient
from hashmarks.codemap import CodeMap


@pytest.mark.parametrize("limit", [1, 2, 5, 100])
def test_literal_display_conserves_member_counts_and_original_locations(
    tmp_path: Path, limit: int
) -> None:
    sources = {
        "a.py": "def pack():\r\n    return 'café ZipInfo ZipInfo'\r\n",
        "b.py": "def unpack():\n    # ZipInfo\n    return 'Zip'\n",
        "c.py": "def empty():\n    return 0\n",
    }
    for path, source in sources.items():
        (tmp_path / path).write_bytes(source.encode("utf-8"))
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        packet: Any = cm.source.scoped_literals(
            ["c.py", "a.py", "b.py", "a.py"],
            ["missing", "ZipInfo", "Zip"],
            limit=limit,
            context_lines=1,
        )
        reordered = cm.source.scoped_literals(
            list(sources), ["Zip", "missing", "ZipInfo"], limit=limit, context_lines=1
        )
        single: Any = cm.source.scoped_occurrences(
            list(sources), "ZipInfo", context_lines=1
        )
    assert packet == reordered
    assert_literal_returned_counts(packet)
    assert packet["observed_match_count"] == packet["exact_match_count"] == 7
    assert packet["observed_source_bytes"] == sum(
        len(source.encode("utf-8")) for source in sources.values()
    )
    assert packet["source_coverage"] == "complete"
    assert packet["truncation"] == ("truncated" if limit < 7 else "complete")
    expected = [
        ("a.py", 2, 18, "Zip"),
        ("a.py", 2, 18, "ZipInfo"),
        ("a.py", 2, 26, "Zip"),
        ("a.py", 2, 26, "ZipInfo"),
        ("b.py", 2, 7, "Zip"),
        ("b.py", 2, 7, "ZipInfo"),
        ("b.py", 3, 13, "Zip"),
    ]
    assert [
        (row["path"], row["line"], row["column"], row["literal"])
        for row in packet["occurrences"]
    ] == expected[:limit]
    originals = {row["evidence_identity"]: row for row in single["occurrences"]}
    for row in packet["occurrences"]:
        assert row["column_unit"] == "unicode-codepoint"
        assert row["enclosing_symbol"] in {"pack", "unpack"}
        assert row["occurrence_kind"] in {"string-literal", "comment"}
        if row["literal"] == "ZipInfo":
            assert row == originals[row["evidence_identity"]]


@pytest.mark.parametrize("producer", ["uv", "maven"])
def test_manifest_literal_changes_reconcile_and_reopen_without_old_locations(
    tmp_path: Path, producer: str, native_dependency_corpus: Path
) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    materialize_dependency(root, native_dependency_corpus / producer / "v1")
    paths = ["pyproject.toml", "uv.lock"] if producer == "uv" else ["pom.xml"]
    literals = ["dummy-dep", "1.0.0", "2.0.0"]
    with CodeMap(root, state_dir=state) as cm:
        cm.index.sync()
        before: Any = cm.source.scoped_literals(paths, literals)
        saved = deepcopy(before)
        materialize_dependency(root, native_dependency_corpus / producer / "v2")
        unsynced: Any = cm.source.scoped_literals(paths, literals)
        # Unindexed manifests expose their freshly captured bytes directly;
        # source completeness does not prove repository freshness.
        assert unsynced["source_coverage"] == "complete"
        assert unsynced["freshness"] == "unknown"
        assert unsynced["exact_match_count"] == (6 if producer == "uv" else 2)
        assert all(
            row["negative_evidence"] == "not-admissible"
            for row in unsynced["literal_observations"]
        )
        assert all(row["literal"] != "1.0.0" for row in unsynced["occurrences"])
        cm.index.sync(paths)
        after: Any = cm.source.scoped_literals(paths, literals)
        assert before == saved
    for packet, version in ((before, "1.0.0"), (after, "2.0.0")):
        facts = {row["literal"]: row for row in packet["literal_observations"]}
        assert facts[version]["exact_match_count"] == 1
        assert facts["dummy-dep"]["exact_match_count"] == (5 if producer == "uv" else 1)
        assert (
            facts["2.0.0" if version == "1.0.0" else "1.0.0"]["exact_match_count"] == 0
        )
        assert_literal_returned_counts(packet)
    old = next(row for row in before["occurrences"] if row["literal"] == "1.0.0")
    new = next(row for row in after["occurrences"] if row["literal"] == "2.0.0")
    assert old["member_revision"] != new["member_revision"]
    assert old["evidence_identity"] != new["evidence_identity"]
    with CodeMap(root, state_dir=state) as cm:
        reopened: Any = cm.source.scoped_literals(paths, literals)
        assert reopened == after


@pytest.mark.parametrize("producer", ["uv", "maven"])
def test_manifest_literal_rename_delete_and_reopen_preserve_missing_scope(
    tmp_path: Path, producer: str, native_dependency_corpus: Path
) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    materialize_dependency(root, native_dependency_corpus / producer / "v2")
    target = "uv.lock" if producer == "uv" else "pom.xml"
    renamed = "moved-" + target
    literals = ["dummy-dep", "1.0.0", "2.0.0"]
    with CodeMap(root, state_dir=state) as cm:
        cm.index.sync()
        (root / target).rename(root / renamed)
        missing: Any = cm.source.scoped_literals([target], literals)
        assert missing["source_coverage"] == "unknown"
        assert missing["exact_match_count"] is None
        assert all(row["path"] != target for row in missing["occurrences"])
        cm.index.sync([target, renamed])
        renamed_packet: Any = cm.source.scoped_literals([renamed], literals)
        assert all(row["path"] == renamed for row in renamed_packet["occurrences"])
        assert renamed_packet["exact_match_count"] == (4 if producer == "uv" else 2)
        (root / renamed).unlink()
        cm.index.sync([renamed])
    with CodeMap(root, state_dir=state) as cm:
        deleted: Any = cm.source.scoped_literals([renamed], literals)
    assert deleted["occurrences"] == []
    assert deleted["exact_match_count"] is None
    assert deleted["negative_evidence"] == "not-admissible"
    assert deleted["member_observations"][0]["state"] == "known-absent"


@pytest.mark.parametrize(
    ("path", "content", "reason"),
    [
        (".env", b"REJECTED_SENTINEL=needle\n", "repository-evidence-denied"),
        ("missing.py", None, "member-not-present"),
        ("encoded.py", b"\xffREJECTED_SENTINEL needle\n", "invalid-utf8"),
        ("binary.py", b"\x00REJECTED_SENTINEL needle\n", "null-byte-text"),
        ("large.py", b"REJECTED_SENTINEL needle\n" * 5, "source-size-bound"),
    ],
)
def test_literal_partial_scope_preserves_positive_rows_without_absence(
    tmp_path: Path, path: str, content: bytes | None, reason: str
) -> None:
    (tmp_path / "safe.py").write_text("value = 'needle'\n", encoding="utf-8")
    if content is not None:
        (tmp_path / path).write_bytes(content)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        packet: Any = cm.source.scoped_literals(
            ["safe.py", path],
            ["needle", "absent"],
            max_member_bytes=32,
            context_lines=1,
        )
    assert packet["source_coverage"] == "unknown"
    assert packet["exact_match_count"] is None
    assert packet["observed_match_count"] == 1
    assert [(row["path"], row["literal"]) for row in packet["occurrences"]] == [
        ("safe.py", "needle")
    ]
    assert all(
        row["exact_match_count"] is None
        and row["negative_evidence"] == "not-admissible"
        for row in packet["literal_observations"]
    )
    rejected = next(row for row in packet["member_observations"] if row["path"] == path)
    assert rejected["reason"] == reason
    assert rejected["observed_match_counts"] is None
    assert "REJECTED_SENTINEL" not in json.dumps(packet)
    assert_literal_returned_counts(packet)


@pytest.mark.skipif(
    not sys.platform.startswith("linux"), reason="native inotify barrier"
)
def test_real_identity_watcher_qualifies_absence_then_invalidates_immediate_edit(
    tmp_path: Path,
) -> None:
    root, state = tmp_path / "repo", tmp_path / "state"
    root.mkdir()
    target = root / "a.py"
    target.write_text("value = 'left left right'\n", encoding="utf-8")
    (root / "outside.py").write_text("value = 'absent'\n", encoding="utf-8")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "hashmarks.cli",
            "--workspace",
            str(root),
            "--state-dir",
            str(state),
            "daemon",
            "start",
        ],
        env={**os.environ, "HASHMARKS_NO_UPDATE_CHECK": "1"},
        check=True,
        capture_output=True,
    )
    client = IdentityClient(root, state_dir=state)
    try:
        client.input_root(["a.py"])
        with CodeMap(root, state_dir=state) as cm:
            cm.index.sync()
            before: Any = cm.source.scoped_literals(
                ["a.py"], ["left", "right", "absent"], limit=1
            )
            assert before["freshness"] == "current"
            assert before["truncation"] == "truncated"
            assert before["exact_match_count"] == 3
            facts = {row["literal"]: row for row in before["literal_observations"]}
            assert facts["absent"]["exact_match_count"] == 0
            assert facts["absent"]["negative_evidence"] == (
                "admissible-within-explicit-member-set"
            )
            assert_literal_returned_counts(before)
            target.write_text("value = 'left right absent'\n", encoding="utf-8")
            stale: Any = cm.source.scoped_literals(
                ["a.py"], ["left", "absent"], limit=1
            )
            assert stale["freshness"] == "stale"
            assert stale["source_coverage"] == "unknown"
            assert stale["exact_match_count"] is None
            assert stale["occurrences"] == []
            cm.index.sync(["a.py"])
            after: Any = cm.source.scoped_literals(
                ["a.py"], ["left", "absent"], limit=1
            )
            assert after["freshness"] == "current"
            assert after["exact_match_count"] == 2
            assert all(
                row["negative_evidence"] == "not-admissible"
                for row in after["literal_observations"]
            )
            assert_literal_returned_counts(after)
        with CodeMap(root, state_dir=state) as cm:
            reopened: Any = cm.source.scoped_literals(["a.py"], ["unseen"])
        assert reopened["freshness"] == "current"
        assert reopened["exact_match_count"] == 0
        assert reopened["negative_evidence"] == (
            "admissible-within-explicit-member-and-literal-set"
        )
    finally:
        client.stop()


def test_internal_path_balance_preserves_counts_and_default_literal_order(
    tmp_path: Path,
) -> None:
    for name in ("a.py", "b.py", "c.py"):
        (tmp_path / name).write_text(
            "value = 'alpha beta alpha beta alpha beta'\n", encoding="utf-8"
        )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        paths = ["c.py", "b.py", "a.py"]
        default: Any = cm.source.scoped_literals(paths, ["beta", "alpha"], limit=3)
        balanced: Any = cm.source.scoped_literals(
            paths, ["beta", "alpha"], limit=3, balance_paths=True
        )
        roomy: Any = cm.source.scoped_literals(
            paths, ["beta", "alpha"], limit=30, balance_paths=True
        )
        complete: Any = cm.source.scoped_literals(paths, ["beta", "alpha"], limit=30)
    assert default["selection_order"] == "round-robin-by-literal"
    assert [row["path"] for row in default["occurrences"]] == ["a.py"] * 3
    assert balanced["selection_order"] == "round-robin-by-path-and-literal"
    assert [row["path"] for row in balanced["occurrences"]] == ["a.py", "b.py", "c.py"]
    assert balanced["exact_match_count"] == default["exact_match_count"] == 18
    assert balanced["observed_source_bytes"] == default["observed_source_bytes"]
    assert balanced["source_coverage"] == default["source_coverage"] == "complete"
    assert (
        balanced["negative_evidence"]
        == default["negative_evidence"]
        == "not-admissible"
    )
    assert_literal_returned_counts(balanced)
    assert roomy == complete


def test_internal_preferred_lines_keep_late_hits_with_unchanged_counts(
    tmp_path: Path,
) -> None:
    for name in ("a.py", "b.py"):
        (tmp_path / name).write_text(
            "# needle\n" * 100 + "needle = 1\n", encoding="utf-8"
        )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        default: Any = cm.source.scoped_literals(
            ["a.py", "b.py"], ["needle"], limit=4, balance_paths=True
        )
        priority: Any = cm.source.scoped_literals(
            ["a.py", "b.py"],
            ["needle"],
            limit=4,
            balance_paths=True,
            preferred_lines={"a.py": frozenset({101}), "b.py": frozenset({101})},
        )
        with pytest.raises(ValueError, match="preferred lines"):
            cm.source.scoped_literals(
                ["a.py"], ["needle"], preferred_lines={"b.py": frozenset({101})}
            )
    assert priority["selection_order"] == "indexed-line-priority-then-round-robin"
    assert {(row["path"], row["line"]) for row in priority["occurrences"][:2]} == {
        ("a.py", 101),
        ("b.py", 101),
    }
    assert all(row["line"] < 101 for row in default["occurrences"])
    assert default["exact_match_count"] == priority["exact_match_count"] == 202
    assert priority["observed_source_bytes"] == default["observed_source_bytes"]
    assert priority["source_coverage"] == default["source_coverage"] == "complete"
    assert (
        priority["negative_evidence"]
        == default["negative_evidence"]
        == "not-admissible"
    )
    assert_literal_returned_counts(priority)


def test_internal_priority_distinguishes_dotted_spelling_from_same_line_variables_and_strings(
    tmp_path: Path,
) -> None:
    text = 'member = source.member(path), "source.member("\n'
    (tmp_path / "a.py").write_text(text, encoding="utf-8")
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        default: Any = cm.source.scoped_literals(["a.py"], ["member"], limit=3)
        preferred: Any = cm.source.scoped_literals(
            ["a.py"], ["member"], limit=3, preferred_lines={"a.py": frozenset({1})}
        )
    assert default["exact_match_count"] == preferred["exact_match_count"] == 3
    assert default["observed_source_bytes"] == preferred["observed_source_bytes"]
    assert all("source_spelling" not in row for row in default["occurrences"])
    first = preferred["occurrences"][0]
    assert first["source_spelling"] == "dotted-call-spelling"
    assert first["column"] == text.index(".member(") + 2
    assert all("source_spelling" not in row for row in preferred["occurrences"][1:])
    assert_literal_returned_counts(preferred)
