"""Reusing verifier facts after parser eviction still requires current bytes."""

import ast
import gc
import weakref
from pathlib import Path

import pytest

from hashmarks import CodeMap, python_ast_cache
from hashmarks.codemap.verification_reference_syntax import verification_reference_index


def test_verifier_replay_skips_parsing_until_import_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    relative = "tests/test_fee.py"
    verifier = tmp_path / relative
    verifier.parent.mkdir()
    (tmp_path / "owner.py").write_text("def quote_fee(): return 25\n")
    source = "from owner import quote_fee\ndef test_fee(): quote_fee()\n"
    verifier.write_text(source)
    task = "Change quote_fee in owner.py"
    parses: list[str | bytes] = []
    parse = python_ast_cache.parse_python_ast

    def counted(text: str | bytes, *, filename: str = "<unknown>") -> ast.Module:
        if Path(filename) == verifier:
            parses.append(text)
        return parse(text, filename=filename)

    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        monkeypatch.setattr(python_ast_cache, "parse_python_ast", counted)
        python_ast_cache.clear_ast_cache()
        first = cm.tasks.verification_relevance(task)
        (candidate,) = first["candidates"]
        assert candidate["path"] == relative
        assert candidate.get("direct_reference") is True
        assert candidate.get("test_symbol") == "test_fee"
        assert len(parses) == 1

        python_ast_cache.clear_ast_cache()
        assert cm.tasks.verification_relevance(task) == first
        assert len(parses) == 1

        verifier.write_text(source.replace("owner", "ghost"))
        cm.index.sync([relative])
        parses.clear()
        python_ast_cache.clear_ast_cache()
        changed = cm.tasks.verification_relevance(task)
        assert len(parses) == 1
        (unresolved,) = changed["candidates"]
        assert unresolved["path"] == relative
        assert unresolved.get("direct_reference") is False
        assert changed.get("verifier_identity_ambiguous") is True
        assert changed.get("negative_evidence_admissible") is False


def test_grammar_change_during_read_cannot_reuse_warm_facts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "test_grammar.py"
    path.write_text("from prices import tax\ndef test_tax(): tax()\n")
    original = verification_reference_index(python_ast_cache.read_python_ast(path))
    python_ast_cache.clear_ast_cache()
    read = Path.read_bytes

    def changing_grammar(member: Path) -> bytes:
        raw = read(member)
        if member == path:
            monkeypatch.setattr(python_ast_cache, "python_ast_signature", lambda: "new")
        return raw

    monkeypatch.setattr(Path, "read_bytes", changing_grammar)
    with pytest.raises(python_ast_cache.UnstablePythonSourceError):
        verification_reference_index(python_ast_cache.read_python_source(path))
    current = verification_reference_index(python_ast_cache.read_python_source(path))
    assert current == original and current is not original


def test_second_typing_mode_builds_from_one_stable_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "test_billing.py"
    path.write_bytes(
        b"from typing import TYPE_CHECKING\r\n"
        b"if TYPE_CHECKING:\r\n    from billing import debit\r\n"
    )
    guarded = verification_reference_index(python_ast_cache.read_python_ast(path))
    python_ast_cache.clear_ast_cache()
    stable = python_ast_cache.read_python_source(path)
    path.unlink()
    parse = python_ast_cache.parse_python_ast
    inputs: list[str | bytes] = []

    def counted(text: str | bytes, *, filename: str = "<unknown>") -> ast.Module:
        inputs.append(text)
        return parse(text, filename=filename)

    monkeypatch.setattr(python_ast_cache, "parse_python_ast", counted)
    assert verification_reference_index(stable) is guarded
    assert not inputs
    local = verification_reference_index(stable, typing_guards=False)
    assert guarded.guards["billing.debit"] == {"type-checking-only"}
    assert local.guards["billing.debit"] == {None}
    assert len(inputs) == 1
    assert inputs[0] == stable.parsed.source.replace("\n", "\r\n")
    with pytest.raises(FileNotFoundError):
        python_ast_cache.read_python_source(path)


def test_grammar_change_during_parse_cannot_publish_reference_facts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "test_discount.py"
    path.write_text("from prices import discount\ndef test_code(): discount()\n")
    stable = python_ast_cache.read_python_source(path)
    parse = python_ast_cache.parse_python_ast

    def switching(text: str | bytes, *, filename: str = "<unknown>") -> ast.Module:
        tree = parse(text, filename=filename)
        monkeypatch.setattr(python_ast_cache, "python_ast_signature", lambda: "other")
        return tree

    monkeypatch.setattr(python_ast_cache, "parse_python_ast", switching)
    with pytest.raises(python_ast_cache.UnstablePythonSourceError):
        verification_reference_index(stable)


def test_deferred_and_eager_reads_share_one_releasable_snapshot(tmp_path: Path) -> None:
    path = tmp_path / "test_ledger.py"
    path.write_text("from books import close_year\ndef test_ledger(): close_year()\n")
    stable = python_ast_cache.read_python_source(path)
    facts = verification_reference_index(stable)
    parsed = python_ast_cache.read_python_ast(path)
    assert parsed is stable.parsed
    handles = [weakref.ref(item) for item in (stable, parsed, parsed.tree)]
    del stable, parsed
    python_ast_cache.clear_ast_cache()
    gc.collect()
    assert all(handle() is None for handle in handles)
    assert (
        verification_reference_index(python_ast_cache.read_python_source(path)) is facts
    )


@pytest.mark.parametrize(
    ("invalid", "error"),
    [
        (b"def broken(: pass\n", SyntaxError),
        (
            b"# coding: latin-1\nlabel = '\xc3\xa9'\n",
            python_ast_cache.PythonSourceEncodingError,
        ),
        (b"label = '\xff'\n", UnicodeDecodeError),
    ],
)
def test_invalid_replacement_never_returns_cached_references(
    tmp_path: Path, invalid: bytes, error: type[Exception]
) -> None:
    path = tmp_path / "test_price.py"
    path.write_text("from orders import price\ndef test_price(): price()\n")
    previous = verification_reference_index(python_ast_cache.read_python_source(path))
    assert previous.name_uses["orders.price"] == {"test_price"}
    path.write_bytes(invalid)
    with pytest.raises(error):
        verification_reference_index(python_ast_cache.read_python_source(path))
    with pytest.raises(error):
        python_ast_cache.read_python_ast(path)
