"""A cached syntax projection can survive eviction without owning a syntax tree."""

from __future__ import annotations

import ast
import gc
import weakref
from pathlib import Path
from typing import TYPE_CHECKING

from contract_assertions import assert_records

from hashmarks import CodeMap, python_ast_cache
from hashmarks.codemap import python_binding_scope
from hashmarks.codemap.python_call_bindings import (
    python_function_from_import,
    python_function_module_import,
    python_initializer_effect,
    python_local_call_bindings,
    python_nested_call_site,
)
from hashmarks.codemap.python_exports import python_export_bindings
from hashmarks.python_ast_cache import clear_ast_cache, read_python_ast

if TYPE_CHECKING:
    import pytest


def test_detached_call_facts_do_not_pin_the_file_or_its_declarations(
    tmp_path: Path,
) -> None:
    path = tmp_path / "module.py"
    path.write_text(
        "class Parent: pass\n"
        "Alias = Parent\n"
        "class Worker(Alias):\n"
        "    def run(self): return self.dispatch()\n"
        "    def dispatch(self): return 1\n"
        "def unrelated(): pass\n"
    )
    snapshot = read_python_ast(path)
    references = [weakref.ref(n) for n in (snapshot.tree, *snapshot.tree.body)]
    exports = python_export_bindings(str(path), snapshot.identity, snapshot.tree)
    assert exports.binding("Worker").declaration is snapshot.tree.body[2]
    facts = python_local_call_bindings(snapshot)
    del snapshot, exports
    clear_ast_cache()
    gc.collect()
    assert all(handle() is None for handle in references)

    current = read_python_ast(path)
    assert python_local_call_bindings(current) is facts
    worker = current.tree.body[2]
    assert isinstance(worker, ast.ClassDef)
    origin = facts.base_origin(current.tree, worker.bases[0])
    assert origin is not None and origin.declaration is current.tree.body[0]
    method = worker.body[0]
    assert isinstance(method, ast.FunctionDef)
    assert facts.method_receiver(method, "dispatch", 4) == "self"


def test_reparsed_call_inputs_keep_same_line_bases_and_imports_distinct(
    tmp_path: Path,
) -> None:
    path = tmp_path / "module.py"
    path.write_text(
        "from sources import Left, Right\n"
        "class Worker(Left, Right):\n"
        "    def __init__(self): Right.__init__(self)\n"
        "def entry():\n"
        "    import first as a, second as b\n"
        "    def helper(): return a.go(), b.go()\n"
        "    return helper()\n"
    )
    snapshot = read_python_ast(path)
    facts = python_local_call_bindings(snapshot)
    for i in range(32):
        other = tmp_path / f"extra_{i}.py"
        other.write_text(f"def another(): return {i}\n")
        read_python_ast(other)
    new = read_python_ast(path)
    assert new.tree is not snapshot.tree
    assert python_local_call_bindings(new) is facts
    worker, entry = new.tree.body[1:]
    assert isinstance(worker, ast.ClassDef) and isinstance(entry, ast.FunctionDef)
    imports = entry.body[0]
    assert isinstance(imports, ast.Import)
    assert python_initializer_effect(new, "Worker", "run").bases == (worker.bases[1],)
    assert python_function_module_import(new, "entry", "a", 6) is imports.names[0]
    assert python_function_module_import(new, "entry", "b", 6) is imports.names[1]
    assert python_nested_call_site(new, "entry", "helper", 7) == ("entry", 6)


def test_local_from_import_facts_do_not_retain_their_aliases(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "module.py"
    path.write_text(
        "def entry():\n"
        "    from sources import first as a, second as b\n"
        "    return a(), b()\n"
    )
    snapshot = read_python_ast(path)
    declarations = [
        node for node in ast.walk(snapshot.tree) if isinstance(node, ast.alias)
    ]
    references = [weakref.ref(node) for node in (snapshot.tree, *declarations)]
    facts = python_local_call_bindings(snapshot)
    del snapshot, declarations
    clear_ast_cache()
    gc.collect()
    assert all(handle() is None for handle in references)
    current = read_python_ast(path)
    assert python_local_call_bindings(current) is facts
    assert python_function_from_import(current, "entry", "a", 3) == "sources.first"
    assert python_function_from_import(current, "entry", "b", 3) == "sources.second"
    with monkeypatch.context() as bound:
        bound.setattr(python_binding_scope, "MAX_BINDING_NODES", 2)
        assert python_function_from_import(current, "entry", "a", 3) is None


def test_same_coordinates_cannot_reuse_facts_across_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "service.py"
    path.write_bytes(b"import a\r\na.run = other\r\n")
    first = read_python_ast(path)
    original = python_local_call_bindings(first)
    assert original.import_write_matches(0, ("a", "run"))
    path.write_bytes(b"import a\na.run = other\n")
    second = read_python_ast(path)
    assert second.source == first.source
    assert python_local_call_bindings(second) is not original
    path.write_bytes(b"import b\nb.run = other\n")
    current = read_python_ast(path)
    facts = python_local_call_bindings(current)
    assert facts.import_write_matches(0, ("b", "run"))
    assert not facts.import_write_matches(0, ("a", "run"))
    with monkeypatch.context() as bound:
        bound.setattr(python_binding_scope, "MAX_BINDING_NODES", 2)
        assert python_local_call_bindings(current).module_name_changed("anything")
    assert python_local_call_bindings(current) is facts
    monkeypatch.setattr(python_ast_cache, "python_ast_signature", lambda: "different")
    new_grammar = read_python_ast(path)
    assert new_grammar is not current
    assert python_local_call_bindings(new_grammar) is not facts


def test_changed_base_at_the_same_position_requires_reconciliation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("left", "next"):
        (tmp_path / f"{name}.py").write_text(
            "class Base:\n    def dispatch(self): pass\n"
        )
    path = tmp_path / "worker.py"
    source = "import left\nclass Worker(left.Base):\n    def run(self): return self.dispatch()\n"
    path.write_text(source)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        generation = cm.store.generation()
        original = cm.structure._python_class_header_base

        def change_before_read(
            member_path: str,
            base: ast.Name | ast.Attribute,
            enclosing: str,
            parent: ast.ClassDef | None,
            member: str,
        ) -> tuple[str, str] | None:
            monkeypatch.setattr(cm.structure, "_python_class_header_base", original)
            path.write_text(source.replace("left", "next"))
            return original(member_path, base, enclosing, parent, member)

        monkeypatch.setattr(
            cm.structure, "_python_class_header_base", change_before_read
        )
        packet = cm.context.build("Worker.run", limit=1, disclosure="evidence")
        assert packet.generation == cm.store.generation() > generation
        assert [item.path for item in packet.items] == ["worker.py", "next.py"]
        result = cm.structure.locality(
            "worker.py::Worker.run", max_depth=1, refresh=False
        )
        (edge,) = assert_records(result["edges"])
        assert edge["resolved_symbol_id"] == "next.py::Base.dispatch"
