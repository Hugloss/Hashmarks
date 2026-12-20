"""Unicode exact-owner matches are qualified before applying result bounds."""

from pathlib import Path

import pytest

from hashmarks.codemap import CodeMap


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

        # Too many spellings for expansion must still yield the complete result.
        rows = cm.reads.exact_symbol_candidates(["k_key", "k" * 10], limit=10)
        assert [row["name"] for row in rows] == names
