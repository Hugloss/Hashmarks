"""Computed receivers have no lexical root, but still need a current, unique scope."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_object
from test_structural_locality import _codemap, _write

from hashmarks.navigation_table import navigation_table
from hashmarks.python_ast_cache import (
    clear_ast_cache,
    observe_parse_costs,
    python_ast_session,
)

_TARGET = "<expression>.save"
_PATH = "client.py"


def test_current_computed_call_skips_only_the_unneeded_parse(tmp_path: Path) -> None:
    _write(tmp_path, "owner.py", "class Writer:\n    def save(self): pass\n")
    _write(tmp_path, _PATH, "def run(): return factory().save()\n")

    def profile(enabled: bool) -> dict[str, object]:
        with _codemap(tmp_path) as cm:
            cm.index.sync()
            clear_ast_cache()
            measure = cm.structure.navigation_profile
            if enabled:
                return measure(["owner.py::Writer.save"], result_mode="diagnostics")
            with patch.object(
                cm.structure.imports, "_computed_scope_proven", return_value=False
            ):
                return measure(["owner.py::Writer.save"], result_mode="diagnostics")

    old = profile(False)
    new = profile(True)
    assert old["profile"] == new["profile"]
    left, right = (
        assert_object(assert_object(r["diagnostics"])["accepted_read"])
        for r in (old, new)
    )
    for k in ("checks", "digests"):
        assert (
            assert_object(left["reconciliation"])[k]
            == assert_object(right["reconciliation"])[k]
        )
    before, after = (assert_object(r["python_parsing"]) for r in (left, right))
    assert before["misses"] == 2 and after["misses"] == 1
    assert after["computed_receiver_proofs"] == 1
    origins = assert_object(assert_object(before["inputs"])["by_origin"])
    assert set(origins) == {"computed_receiver", "forwarding"}
    assert "client.py" not in json.dumps(origins)
    assert "Parse misses by request" in navigation_table(new)
    assert "Indexed scope checks  1" in navigation_table(new)


@pytest.mark.parametrize(
    ("text", "owner", "scope"),
    [
        ("def run(): pass\ndef run(): pass\n", "run", "uncertain"),
        ("def run(): pass\ndef run(): pass\n", "run@L2", "outer"),
        ("class Runner: pass\n", "Runner", "uncertain"),
        ("def run(): pass\n", "absent", "uncertain"),
        ("def (\n", "run", "uncertain"),
    ],
)
def test_unqualified_owner_or_parse_uses_normal_ast(
    tmp_path: Path, text: str, owner: str, scope: str
) -> None:
    _write(tmp_path, _PATH, text)
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        clear_ast_cache()
        imports = cm.structure.imports
        with (
            cm.store.reconciliation_snapshot(track_python=True),
            imports._observe_call_inputs(),
            python_ast_session(),
            observe_parse_costs() as costs,
        ):
            cm.store.preload_reconciliation_rows([_PATH])
            assert imports._python_call_scope(_PATH, owner, _TARGET, 1)[1] == scope
            assert costs.misses == 1 and costs.inputs.computed_receiver_proofs == 0


def test_same_size_edit_and_read_failure_disable_reuse(tmp_path: Path) -> None:
    source = "def run(): return factory().save()\n"
    _write(tmp_path, _PATH, source)
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        clear_ast_cache()
        imports = cm.structure.imports
        with (
            cm.store.reconciliation_snapshot(track_python=True),
            imports._observe_call_inputs() as inputs,
            python_ast_session(),
            observe_parse_costs() as costs,
        ):
            cm.store.preload_reconciliation_rows([_PATH])
            check = imports._python_call_scope
            assert check(_PATH, "run", _TARGET, 1) == (None, "outer")
            assert costs.misses == 0 and _PATH in inputs.keys
            _write(tmp_path, _PATH, source.replace("run", "new"))
            assert check(_PATH, "run", _TARGET, 1)[1] == "uncertain"
            assert not inputs.reusable and costs.misses == 1
            (tmp_path / _PATH).unlink()
            assert check(_PATH, "run", _TARGET, 1) == (None, "uncertain")
            assert costs.inputs.computed_receiver_proofs == 1


def test_untracked_index_and_named_receivers_keep_the_parse(tmp_path: Path) -> None:
    _write(tmp_path, _PATH, "def run(): return factory().save()\n")
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        imports = cm.structure.imports
        for tracked, target in ((False, _TARGET), (True, "client.save")):
            clear_ast_cache()
            with (
                cm.store.reconciliation_snapshot(track_python=tracked),
                imports._observe_call_inputs(),
                python_ast_session(),
                observe_parse_costs() as costs,
            ):
                cm.store.preload_reconciliation_rows([_PATH])
                snapshot, scope = imports._python_call_scope(_PATH, "run", target, 1)
                assert snapshot is not None and scope == "outer"
                assert costs.misses == 1 and costs.inputs.computed_receiver_proofs == 0


def test_computed_module_scope_does_not_authorize_later_named_calls(
    tmp_path: Path,
) -> None:
    _write(tmp_path, _PATH, "factory().save()\nclient.save()\n")
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        clear_ast_cache()
        imports = cm.structure.imports
        with (
            cm.store.reconciliation_snapshot(track_python=True),
            imports._observe_call_inputs(),
            python_ast_session(),
            observe_parse_costs() as costs,
        ):
            cm.store.preload_reconciliation_rows([_PATH])
            assert imports._python_call_scope(_PATH, "", _TARGET, 1) == (None, "outer")
            assert costs.misses == 0
            assert (
                imports._python_call_scope(_PATH, "", "client.save", 2)[0] is not None
            )
            assert costs.misses == 1
