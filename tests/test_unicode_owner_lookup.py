"""Unicode exact-owner matches are qualified before applying result bounds."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from hashmarks.codemap import CodeMap
from hashmarks.codemap.repository_index_store import WorkspaceMapStore
from hashmarks.codemap.store_queries import _SYMBOL_LOWER, configure_symbol_indexes


@pytest.mark.parametrize("limit", [1, 20])
def test_duplicate_uppercase_unicode_owners_remain_ambiguous(
    tmp_path: Path, limit: int
) -> None:
    for path in ("a.py", "b.py"):
        (tmp_path / path).write_text("def Écharge_fee(): pass\n", encoding="utf-8")

    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        action = cm.tasks.action_map("Change Écharge_fee", limit=limit, per_role=1)

    assert action["exact_identifier_search"]["completeness"] == "complete"
    assert action["ambiguity"]["reason"] == "multiple-exact-identifier-edit-owners"
    assert action["ownership_authority"]["owner_resolved"] is False
    assert action["admitted_edit"] is None


def test_unicode_match_beyond_exact_window_revokes_completeness(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text(
        "".join(
            f"class Owner{i}:\n    def écharge_fee(self): pass\n" for i in range(1024)
        ),
        encoding="utf-8",
    )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        window = cm.ownership._task_action_exact_symbol_index_window
        prefix, complete = window(("écharge_fee",))
        assert len(prefix) == 1024
        assert complete

        (tmp_path / "b.py").write_text("def Écharge_fee(): pass\n", encoding="utf-8")
        cm.index.sync()
        bounded, complete = window(("écharge_fee",))
        assert bounded == prefix
        assert not complete

        action = cm.tasks.action_map("Change Écharge_fee", limit=1, per_role=1)

    assert action["exact_identifier_search"]["uniqueness_admissible"] is False
    assert action["exact_identifier_search"]["negative_evidence_admissible"] is False
    assert action["ambiguity"]["reason"] == "exact-identifier-search-bounded"
    assert action["admitted_edit"] is None


def test_mixed_lookup_respects_lowercase_qualified_names_and_order(
    tmp_path: Path,
) -> None:
    (tmp_path / "fees.py").write_text(
        "class Café:\n    def Évaluer(self): pass\n"
        "def Straße(): pass\n"
        "def İdentify(): pass\n"
        "def charge_fee(): pass\n",
        encoding="utf-8",
    )
    terms = ["charge_fee", "café.évaluer", "strasse", "i\u0307dentify"]
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        first = cm.reads.exact_symbol_candidates(terms, limit=1)
        all_rows = cm.reads.exact_symbol_candidates(terms, limit=10)
        assert first == all_rows[:1]
        assert [row["qualname"] for row in all_rows] == [
            "Café.Évaluer",
            "İdentify",
            "charge_fee",
        ]


def test_ascii_lookup_includes_all_kelvin_sign_spellings(tmp_path: Path) -> None:
    pytest.importorskip("tree_sitter_language_pack")
    # JavaScript preserves the spelling that Python's parser canonicalizes to K.
    names = ["K_key", "K_key", "K_Key", "K_Key", "K" * 10]
    (tmp_path / "keys.js").write_text(
        "".join(f"export function {name}() {{}}\n" for name in names), encoding="utf-8"
    )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        rows = cm.reads.exact_symbol_candidates(["k_key"], limit=10)
        assert [row["name"] for row in rows] == names[:4]

        # Repeated letters must not require enumerating spelling combinations.
        rows = cm.reads.exact_symbol_candidates(["k_key", "k" * 10], limit=10)
        assert [row["name"] for row in rows] == names


def test_exact_probes_do_not_lower_stored_rows_at_read_time(tmp_path: Path) -> None:
    (tmp_path / "fees.py").write_text(
        "class Café:\n    def Évaluer(self): pass\n"
        "def KKKKKKKKKK(): pass\n"
        + "".join(f"def unused_{i}(): pass\n" for i in range(512)),
        encoding="utf-8",
    )
    calls = 0

    def counted_lower(value: str) -> str:
        nonlocal calls
        calls += 1
        return value.lower()

    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        store = cm.store
        store._db.create_function(_SYMBOL_LOWER, 1, counted_lower, deterministic=True)
        assert not store.exact_symbol_candidates(["不存在"])
        assert len(store.exact_symbol_candidates(["évaluer"])) == 1
        assert len(store.exact_symbol_candidates(["café.évaluer"])) == 1
        mixed = store.exact_symbol_candidates(["évaluer", "Café.Évaluer", "k" * 10])
        assert [row["name"] for row in mixed] == ["Évaluer", "KKKKKKKKKK"]
        assert calls == 0


@pytest.mark.parametrize("old_lower", ["lower", "hashmarks_lower_0_0_0"])
def test_open_replaces_only_outdated_symbol_indexes(
    tmp_path: Path, old_lower: str
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    source = root / "fees.py"
    source.write_text("class Café:\n    def Évaluer(self): pass\n", encoding="utf-8")
    state = tmp_path / "state"
    with CodeMap(root, state_dir=state) as cm:
        cm.index.sync()
        publication = cm.index.publication_binding()
        path = cm.store.db_path
        db = cm.store._db
        if old_lower != "lower":
            db.create_function(old_lower, 1, str, deterministic=True)
        for column in ("name", "qualname"):
            index = f"symbol_{column}_lower_idx"
            db.execute(f"DROP INDEX {index}")
            db.execute(f"CREATE INDEX {index} ON symbol({old_lower}({column}))")
        db.commit()

    with closing(WorkspaceMapStore(path)) as reopened:
        for term in ("évaluer", "café.évaluer"):
            rows = reopened.exact_symbol_candidates([term])
            assert [row["qualname"] for row in rows] == ["Café.Évaluer"]
        assert reopened._db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        schema_version = reopened._db.execute("PRAGMA schema_version").fetchone()[0]

    with CodeMap(root, state_dir=state) as cm:
        assert cm.index.publication_binding() == publication
        assert (
            cm.store._db.execute("PRAGMA schema_version").fetchone()[0]
            == schema_version
        )
        source.write_text("def Öther(): pass\n", encoding="utf-8")
        cm.index.sync()
        assert not cm.store.exact_symbol_candidates(["évaluer", "café.évaluer"])
        assert len(cm.store.exact_symbol_candidates(["öther"])) == 1
        source.unlink()
        cm.index.sync()
        assert not cm.store.exact_symbol_candidates(["öther"])


def test_failed_symbol_index_replacement_rolls_back_both_indexes() -> None:
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript(
            """
            CREATE TABLE symbol(name TEXT, qualname TEXT);
            CREATE INDEX symbol_name_lower_idx ON symbol(lower(name));
            CREATE INDEX symbol_qualname_lower_idx ON symbol(lower(qualname));
            INSERT INTO symbol VALUES ('Évaluer', NULL);
            """
        )
        indexes = "SELECT sql FROM sqlite_master WHERE type='index' ORDER BY name"
        before = db.execute(indexes).fetchall()
        # The deliberately malformed second column fails after the first build.
        with pytest.raises(sqlite3.OperationalError):
            configure_symbol_indexes(db)
        assert not db.in_transaction
        assert db.execute(indexes).fetchall() == before
