"""SQL write locality must not change authored lexical facts or publication."""

import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from hashmarks.codemap import CodeMap
from hashmarks.codemap.derived import derive_file_nodes
from hashmarks.codemap.parsers import parse_source
from hashmarks.codemap.repository_index_store import WorkspaceMapStore
from hashmarks.records import EvidenceVisibility, LexicalRecord


def test_only_the_sql_projection_groups_rows_by_token(tmp_path: Path) -> None:
    path = "source.py"
    source = parse_source("def f(): pass\n", file_digest="test", language="python")
    records = (
        LexicalRecord("zeta", 4),
        LexicalRecord("alpha", 1),
        LexicalRecord("zeta", 2),
    )
    artifact = replace(source, lexical=records)
    expected = {node.kind: node.identity for node in derive_file_nodes(path, artifact)}
    with closing(WorkspaceMapStore(tmp_path / "map.db")) as store:
        store._db.executescript(
            """
            CREATE TEMP TABLE inserted (token TEXT, line INTEGER);
            CREATE TEMP TRIGGER observe_inserts AFTER INSERT ON lexical
            BEGIN INSERT INTO inserted VALUES (new.token, new.line); END;
            """
        )
        store.set_file(
            path,
            artifact,
            nodes=derive_file_nodes(path, artifact),
            module_name="source",
            visibility=EvidenceVisibility.SOURCE,
        )
        rows = store._db.execute("SELECT token,line FROM inserted ORDER BY rowid")
        assert [tuple(row) for row in rows] == [("alpha", 1), ("zeta", 4), ("zeta", 2)]
        assert artifact.lexical == records
        assert {
            row["kind"]: row["identity"] for row in store.derived_nodes(path)
        } == expected

        # A conflicting input still aborts the replacement, preserving the old rows.
        duplicate = replace(
            artifact, lexical=(LexicalRecord("other", 1), records[0], records[0])
        )
        with pytest.raises(sqlite3.IntegrityError):
            store.set_file(
                path,
                duplicate,
                nodes=derive_file_nodes(path, duplicate),
                module_name="source",
                visibility=EvidenceVisibility.SOURCE,
            )
        assert not store.lexical_candidates(["other"])
        assert [r["line"] for r in store.lexical_candidates(["zeta"])] == [2, 4]
        assert store.lexical_counts_by_path() == {path: len(records)}


def test_lexical_replacement_and_removal_preserve_other_members(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    owner = root / "owner.py"
    owner.write_text("zeta = 1\nalpha = zeta\n")
    (root / "peer.py").write_text("zeta = 2\n")
    with CodeMap(
        root, state_dir=tmp_path / "state", artifact_db=tmp_path / "artifacts.db"
    ) as cm:
        cold = cm.index.sync()
        warm = cm.index.sync()
        assert warm.generation == cold.generation
        assert warm.reused_artifacts == 2
        assert warm.economics["persisted_file_writes"] == 0
        assert cm.store.lexical_counts_by_path() == {"owner.py": 3, "peer.py": 1}
        owner.write_text("new_value = 1\n")
        cm.index.sync(["owner.py"])
        assert [row["path"] for row in cm.store.lexical_candidates(["zeta"])] == [
            "peer.py"
        ]
        assert [row["path"] for row in cm.store.lexical_candidates(["new_value"])] == [
            "owner.py"
        ]
        owner.unlink()
        cm.index.sync(["owner.py"])
        assert cm.store.lexical_counts_by_path() == {"peer.py": 1}
        assert not cm.store.lexical_candidates(["new_value"])
