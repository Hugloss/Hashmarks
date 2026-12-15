"""Identical test syntax cannot carry another repository's import evidence."""

from pathlib import Path

from hashmarks import CodeMap
from hashmarks.python_ast_cache import clear_ast_cache

_VERIFIER = "tests/test_writer.py"
_EXPORT = "from owner import Store as Writer\n"


def test_identical_verifier_requalifies_reexports_after_eviction_and_reopen(
    tmp_path: Path,
) -> None:
    first, second = tmp_path / "first", tmp_path / "second"
    for root in (first, second):
        (root / "tests").mkdir(parents=True)
        (root / _VERIFIER).write_text(
            "import facade as api\ndef test_writer(): api.Writer.write_value(None)\n"
        )
        (root / "owner.py").write_text(
            f"class Store:\n    def write_value(self): return '{root.name}'\n"
        )
    (first / "facade.py").write_text(_EXPORT)
    (second / "facade.py").write_text("if enabled:\n    " + _EXPORT)

    def observe(root: Path, *, ambiguous: bool) -> dict[str, object]:
        clear_ast_cache()
        with CodeMap(
            root,
            state_dir=tmp_path / f"{root.name}-state",
            artifact_db=tmp_path / f"{root.name}.sqlite3",
        ) as cm:
            cm.index.sync()
            relevance = cm.tasks.verification_relevance(
                "Change Store.write_value in owner.py"
            )
            (candidate,) = relevance["candidates"]
            assert candidate["path"] == _VERIFIER
            assert candidate.get("direct_reference") is (not ambiguous)
            assert relevance.get("verifier_identity_ambiguous") is ambiguous
            if ambiguous:
                assert relevance.get("negative_evidence_admissible") is False
                assert relevance.get("verifier_identity_ambiguity_sources") == [
                    "direct-reference"
                ]
            else:
                assert candidate.get("test_symbol") == "test_writer"
                assert candidate.get("reference_symbols") == ["write_value"]
            revisions = {
                str(member["path"]): member["member_revision"]
                for member in candidate.get("supporting_source_members", [])
            }
            for path in (_VERIFIER, "facade.py", "owner.py"):
                current, _ = cm.source.member(path)
                assert revisions[path] == current["member_revision"]
            return revisions

    qualified = observe(first, ambiguous=False)
    uncertain = observe(second, ambiguous=True)
    assert qualified[_VERIFIER] == uncertain[_VERIFIER]
    assert qualified["owner.py"] != uncertain["owner.py"]
    assert qualified["facade.py"] != uncertain["facade.py"]

    (second / "facade.py").write_text(_EXPORT)
    restored = observe(second, ambiguous=False)
    assert restored["owner.py"] == uncertain["owner.py"]
    assert restored["facade.py"] == qualified["facade.py"]
    assert observe(first, ambiguous=False) == qualified
