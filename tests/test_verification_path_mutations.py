"""A pathlib spelling cannot qualify a reader after its constructor changes."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks import CodeMap
from hashmarks.codemap import python_binding_scope, verification_file_reads
from hashmarks.codemap.verification_file_reads import (
    literal_asset_file_references,
    literal_repository_file_reads,
)
from hashmarks.python_ast_cache import parse_python_ast

_READER = "tests/test_guide.py"
_ASSET = "tests/guide.bin"


def _reader(write: str) -> str:
    return (
        "import pathlib as p\n"
        "class Replacement: pass\n"
        f"{write}\n"
        "from pathlib import Path as Source\n"
        "def test_contents():\n"
        "    documents: list[Source] = [Source(__file__).with_name('guide.bin')]\n"
        "    for doc in documents:\n"
        "        assert doc.read_bytes()\n"
    )


@pytest.mark.parametrize(
    ("write", "qualified"),
    [
        ("vars(p)['Path'] = Replacement", False),
        ("p.__dict__['Path'] = Replacement", False),
        ("getattr(p, '__dict__').update(Path=Replacement)", False),
        ("ns = vars(p)\nns['Path'] = Replacement\ndel ns", False),
        ("ns = p.__dict__\nns.update(Path=Replacement)\nns = None", False),
        ("assign = setattr\nassign(p, 'Path', Replacement)", False),
        ("assign = setattr\nassign(p, 'Path', Replacement)\ndel assign", False),
        ("from builtins import delattr as remove\nremove(p, 'Path')", False),
        ("setter = setattr\nsetter(p, key, Replacement)", False),
        ("vars(p).update(values)", False),
        ("vars(p)[key] = Replacement", False),
        ("ns = vars(p)\nns.clear()", False),
        ("alias = p\nalias.Path = Replacement\ndel alias", False),
        ("if flag: alias = p\nalias.Path = Replacement", False),
        ("ns = vars(p)\ntry: ns['Path'] = Replacement\nfinally: del ns", False),
        (
            "import other\nns = vars(other)\nif flag: ns = vars(p)\nns['Path'] = Replacement",
            False,
        ),
        ("if flag: ns = vars(p)\nns['Path'] = Replacement", False),
        ("ns = vars(p)\nif flag: ns = {}\nns['Path'] = Replacement", False),
        ("ns = vars(p)\nif flag: ns = {}\nns['sibling'] = Replacement", True),
        ("ns = vars(p)\nns['sibling'] = Replacement\ndel ns", True),
        ("ns = vars(p)\nns = {}\nns['Path'] = Replacement", True),
        ("setter = setattr\nsetter(p, 'sibling', Replacement)", True),
        ("vars(p).copy()['Path'] = Replacement", True),
        ("other = {}\nother['Path'] = Replacement", True),
        ("other = {}\nother[key] = Replacement", True),
        ("for row in rows: row[key] = value", True),
        ("if flag: row = {}\nelse: row = {}\nrow[key] = value", True),
        ("if flag: ns = vars(p)\nelse: ns = {}\nns['Path'] = Replacement", False),
        ("import unrelated as another\nvars(another)['Path'] = Replacement", True),
        ("def other(p): vars(p)['Path'] = Replacement", True),
        ("def other(setattr): setattr(p, 'Path', Replacement)", True),
        ("def other(vars): vars(p)['Path'] = Replacement", True),
    ],
)
def test_mutation_evidence_governs_declared_paths_and_annotated_readers(
    write: str, qualified: bool
) -> None:
    source = _reader(write)
    tree = parse_python_ast(source)
    reads = literal_repository_file_reads(tree, _READER, _ASSET, raw=source.encode())
    asset_reads, declared = literal_asset_file_references(
        tree, _READER, _ASSET, source=source
    )
    assert bool(reads) is qualified
    assert bool(asset_reads) is qualified
    assert bool(declared) is qualified


def test_changed_set_drops_and_restores_mutated_path_reader(tmp_path: Path) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / _ASSET).write_bytes(b"fixture")
    reader = tmp_path / _READER
    with CodeMap(tmp_path) as cm:
        for member in ("sibling", "Path", "sibling"):
            reader.write_text(_reader(f"vars(p)['{member}'] = Replacement"))
            cm.index.sync()
            changed = cm.verification.changed_set([_ASSET])
            (change,) = assert_records(changed["changes"])
            consumers = assert_records(assert_object(change["asset"])["consumers"])
            qualified = member != "Path"
            assert {row["relation_kind"] for row in consumers} == (
                {"python-module-relative-path", "python-literal-file-read"}
                if qualified
                else {"literal-reference"}
            )
            assert [row["path"] for row in assert_records(changed["targets"])] == (
                [_READER] if qualified else []
            )
            assert changed["negative_evidence_admissible"] is False
            assert changed["execution_authority"] == "external"


def test_binding_bound_withholds_path_authority(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _reader("vars(p)['sibling'] = Replacement")
    tree = parse_python_ast(source)
    with monkeypatch.context() as limited:
        limited.setattr(python_binding_scope, "MAX_BINDING_NODES", 2)
        assert not literal_repository_file_reads(
            tree, _READER, _ASSET, raw=source.encode()
        )
        assert literal_asset_file_references(tree, _READER, _ASSET, source=source) == (
            [],
            [],
        )
    assert literal_repository_file_reads(tree, _READER, _ASSET, raw=source.encode())


def test_unrelated_literal_does_not_require_a_binding_pass() -> None:
    source = _reader("vars(p)['sibling'] = Replacement")
    tree = parse_python_ast(source)
    with patch.object(verification_file_reads, "PythonBindings") as bindings:
        assert not literal_repository_file_reads(
            tree, _READER, "tests/other.bin", raw=source.encode()
        )
        assert literal_asset_file_references(
            tree, _READER, "tests/other.bin", source=source
        ) == ([], [])
    bindings.assert_not_called()


@pytest.mark.parametrize(
    "write",
    [
        "vars(p)['Path'] = Replacement",
        "setter = setattr\nsetter(p, 'Path', Replacement)",
    ],
)
def test_missing_source_cannot_establish_an_unchanged_constructor(write: str) -> None:
    tree = parse_python_ast(_reader(write))
    assert not literal_repository_file_reads(tree, _READER, _ASSET)
    assert literal_asset_file_references(tree, _READER, _ASSET) == ([], [])


def test_dynamic_module_namespace_cannot_supply_a_path_import() -> None:
    source = _reader("").replace(
        "def test_contents():",
        "globals()['Source'] = Replacement\ndef test_contents():",
    )
    tree = parse_python_ast(source)
    assert not literal_repository_file_reads(tree, _READER, _ASSET, raw=source.encode())
    assert literal_asset_file_references(tree, _READER, _ASSET, source=source) == (
        [],
        [],
    )
