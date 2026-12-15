"""Alias cleanup must never erase a preceding write or certify an ordinary use."""

from __future__ import annotations

from pathlib import Path
from textwrap import indent

import pytest
from contract_assertions import assert_records

from hashmarks import CodeMap
from hashmarks.codemap.python_bindings import PythonBindings
from hashmarks.python_ast_cache import parse_python_ast


def _bindings(source: str) -> PythonBindings:
    raw = source.encode()
    return PythonBindings(parse_python_ast(raw), raw)


@pytest.mark.parametrize(
    "write",
    [
        "d.publish = other; del d",
        "alias = d; del d; alias.publish = other",
        "ns = vars(d); ns['publish'] = other; del ns",
        "ns = d.__dict__; ns.update(publish=other); ns = {}",
        "ns = vars(d); del d; ns['publish'] = other",
        "alias = vars(d); ns = alias; del alias; ns['publish'] = other",
        "writer = setattr; writer(d, 'publish', other); del writer",
        "ns = vars; ns(d)['publish'] = other; ns = None",
        "name = '__dict__'; ns = getattr(d, name); del name; ns['publish'] = other",
        "ns: dict = d.__dict__; ns.clear(); del ns",
        "ns = {}; ns = vars(d); ns['publish'] = other; ns = {}",
    ],
)
def test_mutation_retains_import_at_operand_read(tmp_path: Path, write: str) -> None:
    (tmp_path / "service.py").write_text("def publish(): pass\n")
    body = f"import service as d\n{write}\nfrom service import publish as send\nreturn send()\n"
    source = "def invoke():\n" + indent(body, "    ")
    (tmp_path / "client.py").write_text(source)
    assert _bindings(source).import_member_write("service", ("publish",)) is not None
    with CodeMap(tmp_path) as cm:
        forward = cm.structure.locality("client.py::invoke")
        reverse = cm.structure.locality("service.py::publish", max_depth=0)
        calls = [
            row
            for row in assert_records(forward["edges"])
            if row["target_text"] == "send"
        ]
        assert [row["resolved_symbol_id"] for row in calls] == [None]
        assert assert_records(reverse["nodes"])[0]["exact_callers"] == []


@pytest.mark.parametrize(
    "write",
    [
        "ns = vars(d); ns = {}; ns['publish'] = other",
        "ns = vars(d); del ns; ns = {}; ns['publish'] = other",
        "ns = vars(d); ns['different'] = other; del ns",
        "ns = vars(d).copy(); ns['publish'] = other; del ns",
        "for row in rows: row[key] = other",
        "if flag: row = {}\nelse: row = {}\nrow[key] = other",
        "ns = vars(d)\ndef change(ns):\n    ns['publish'] = other\n    del ns",
        "import unrelated as writer; writer.publish = other; del writer",
        "ns = vars(d); ns = vars(unrelated); ns['publish'] = other",
    ],
)
def test_unrelated_cleanup_preserves_independent_import(
    tmp_path: Path, write: str
) -> None:
    (tmp_path / "service.py").write_text("def publish(): pass\n")
    source = (
        "import service as d\nimport unrelated\n"
        + write
        + "\nfrom service import publish as send\ndef invoke(): return send()\n"
    )
    (tmp_path / "client.py").write_text(source)
    assert _bindings(source).import_member_write("service", ("publish",)) is None
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("client.py::invoke")
        assert (
            assert_records(packet["edges"])[0]["resolved_symbol_id"]
            == "service.py::publish"
        )


@pytest.mark.parametrize("cleanup", ["del ns", "ns = None"])
def test_namespace_cleanup_preserves_decorator_mutation(
    tmp_path: Path, cleanup: str
) -> None:
    (tmp_path / "model.py").write_text(
        "import dataclasses as d\nns = vars(d)\nns['dataclass'] = lambda cls: object\n"
        f"{cleanup}\nfrom dataclasses import dataclass\n@dataclass\nclass Entry: pass\n"
        "def local(): return Entry()\n"
    )
    (tmp_path / "client.py").write_text(
        "from model import Entry\ndef use(): return Entry()\n"
    )
    with CodeMap(tmp_path) as cm:
        for target in ("client.py::use", "model.py::local"):
            packet = cm.structure.locality(target)
            assert assert_records(packet["edges"])[0]["resolved_symbol_id"] is None
        reverse = cm.structure.locality("model.py::Entry", max_depth=0)
        assert assert_records(reverse["nodes"])[0]["exact_callers"] == []


def test_ordinary_alias_evidence_remains_unknown_after_cleanup() -> None:
    source = "import service as d\nd.publish()\ndel d\n"
    calls = [row for row in _bindings(source).observe() if row["kind"] == "call-site"]
    assert calls[0]["qualification"] == "unknown"
    assert calls[0]["target"] is None


def test_uncertain_namespace_cannot_establish_a_builtin_replacement(
    tmp_path: Path,
) -> None:
    (tmp_path / "service.py").write_text("def publish(): pass\n")
    source = (
        "import service as d\nimport builtins\nns = vars(builtins)\n"
        "if flag: ns = {}\nns['vars'] = None\nvars(d)['publish'] = None\n"
        "from service import publish as send\ndef invoke(): return send()\n"
    )
    (tmp_path / "client.py").write_text(source)
    bindings = _bindings(source)
    assert bindings.import_member_write("builtins", ("vars",)) is None
    assert bindings.import_member_write("service", ("publish",)) is not None
    with CodeMap(tmp_path) as cm:
        forward = cm.structure.locality("client.py::invoke")
        reverse = cm.structure.locality("service.py::publish", max_depth=0)
        assert assert_records(forward["edges"])[0]["resolved_symbol_id"] is None
        assert assert_records(reverse["nodes"])[0]["exact_callers"] == []


@pytest.mark.parametrize(
    "write",
    [
        "ns = vars(d)\ntry: ns['publish'] = other\nfinally: del ns",
        "ns = vars(d)\nif flag: ns = {}\nns['publish'] = other",
        "if flag: ns = vars(d)\nns['publish'] = other",
        "alias = d\ntry: alias.publish = other\nfinally: del alias",
        "ns = vars(d)\ndef change(): ns['publish'] = other\nchange()\ndel ns",
    ],
)
def test_uncertain_write_withholds_only_matching_imports(
    tmp_path: Path, write: str
) -> None:
    (tmp_path / "service.py").write_text("def publish(): pass\ndef sibling(): pass\n")
    (tmp_path / "api.py").write_text("from service import publish as send, sibling\n")
    source = (
        f"import service as d\n{write}\nfrom api import send, sibling\n"
        "def invoke(): return send(), sibling()\n"
    )
    (tmp_path / "client.py").write_text(source)
    assert _bindings(source).import_member_write("service", ("publish",)) is None
    with CodeMap(tmp_path) as cm:
        forward = cm.structure.locality("client.py::invoke")
        reverse = cm.structure.locality("service.py::publish", max_depth=0)
        assert {
            row["target_text"]: row["resolved_symbol_id"]
            for row in assert_records(forward["edges"])
        } == {"send": None, "sibling": "service.py::sibling"}
        assert assert_records(reverse["nodes"])[0]["exact_callers"] == []
