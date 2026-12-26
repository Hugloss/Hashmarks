"""Only complete visible Python index scopes can qualify record absence."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_object
from test_navigation_profile_target_qualification import QualificationProvider
from test_structural_locality import _codemap, _write

from hashmarks.codemap import CodeMap


def test_absence_qualified_when_scope_fully_parsed(tmp_path: Path) -> None:
    _write(
        tmp_path, "src/ok.py", "import os\n\ndef target():\n    return os.getcwd()\n"
    )
    _write(tmp_path, "src_extra/bad.py", "def unfinished(\n")
    with _codemap(tmp_path) as cm:
        missing = cm.structure.absence("./src", kind="definition", value="ghost")
        imported = cm.structure.absence("src", kind="import", value="os")
        present = cm.structure.absence("src", kind="definition", value="target")
        assert (
            assert_object(missing["freshness"])["generation"] == cm.store.generation()
        )
    assert missing["scope"] == "source-visible-indexed-python"
    assert missing["basis"] == "symbol-name"
    assert missing["prefix"] == "src"
    assert missing["indexed_files"] == 1
    assert missing["present"] is False and missing["count"] == 0
    assert missing["qualified"] is missing["negative_evidence_admissible"] is True
    assert imported["present"] is True and imported["count"] == 1
    assert imported["basis"] == "import-edge-target"
    assert present["present"] is True and present["count"] == 1
    assert present["negative_evidence_admissible"] is False


def test_parse_failure_unqualifies_absence_but_keeps_positive_evidence(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "src/ok.py", "def target():\n    return 1\n")
    _write(tmp_path, "src/broken.py", "def broken(\n")
    with _codemap(tmp_path) as cm:
        result = cm.structure.absence("src", kind="definition", value="ghost")
        positive = cm.structure.absence("src", kind="definition", value="target")
    assert result["present"] is result["count"] is None
    assert result["parse_error_files"] == 1
    assert result["qualified"] is result["negative_evidence_admissible"] is False
    assert positive["present"] is True
    assert positive["qualified"] is False


def test_import_matches_exact_spelling_across_edits_and_reopen(tmp_path: Path) -> None:
    _write(tmp_path, "pkg/example.py", "from .src import core as local\n")
    with _codemap(tmp_path) as cm:
        first = cm.structure.absence(".", kind="import", value=".src.core")
        assert first["present"] is True
        assert first["prefix"] == "."
    _write(tmp_path, "pkg/example.py", "from .src import other as local\n")
    with _codemap(tmp_path) as cm:
        second = cm.structure.absence("", kind="import", value=".src.core")
        assert second["present"] is False
        assert second["repository_identity"] != first["repository_identity"]


def test_empty_hidden_and_custom_scopes_do_not_prove_absence(tmp_path: Path) -> None:
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern="hidden/**"\nvisibility="deny"\n',
    )
    _write(tmp_path, "hidden/file.py", "import hidden\n")
    _write(tmp_path, "ok.py", "pass\n")
    with _codemap(tmp_path) as cm:
        for path in ("missing", "hidden"):
            result = cm.structure.absence(path, kind="import", value="hidden")
            assert result["present"] is None
            assert result["negative_evidence_admissible"] is False
    with CodeMap(
        tmp_path,
        state_dir=tmp_path / ".hashmarks-test-state",
        artifact_db=tmp_path / ".hashmarks-test-artifacts.sqlite3",
        range_provider=QualificationProvider(),
    ) as cm:
        result = cm.structure.absence("ok.py", kind="import", value="missing")
    assert result["present"] is result["count"] is None
    assert result["qualified"] is result["negative_evidence_admissible"] is False


def test_oversized_member_prevents_negative_claim(tmp_path: Path) -> None:
    _write(tmp_path, "ok.py", "pass\n")
    _write(tmp_path, "large.py", "import missing\n" + "# padded\n" * 50)
    with CodeMap(
        tmp_path,
        state_dir=tmp_path / ".hashmarks-test-state",
        artifact_db=tmp_path / ".hashmarks-test-artifacts.sqlite3",
        max_index_bytes=64,
    ) as cm:
        result = cm.structure.absence(".", kind="import", value="missing")
    assert result["present"] is None
    assert result["qualified"] is False


def test_absence_rejects_bad_requests_before_sync(tmp_path: Path) -> None:
    with (
        _codemap(tmp_path) as cm,
        patch.object(cm.index, "sync", side_effect=AssertionError),
    ):
        with pytest.raises(ValueError, match="kind"):
            cm.structure.absence("src", kind="call", value="target")
        with pytest.raises(ValueError):
            cm.structure.absence("../src", kind="definition", value="target")
        with pytest.raises(ValueError):
            cm.structure.absence(".", kind="import", value=" ")


def test_absence_does_not_mix_discovery_and_count_generations(tmp_path: Path) -> None:
    _write(tmp_path, "ok.py", "pass\n")
    with _codemap(tmp_path) as cm, _codemap(tmp_path) as writer:
        publication = cm.index.sync()
        _write(tmp_path, "ok.py", "import observed\n")
        writer.index.sync()
        # Simulate another writer publishing before the reader opens its read.
        with (
            patch.object(cm.index, "sync", return_value=publication),
            pytest.raises(RuntimeError, match="generation changed"),
        ):
            cm.structure.absence(".", kind="import", value="observed")
