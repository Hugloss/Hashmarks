"""Named receiver costs and equivalence to full module resolution."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_object
from test_structural_locality import _codemap, _write

from hashmarks.codemap import import_resolution
from hashmarks.codemap.python_receiver import ReceiverGroup
from hashmarks.navigation_table import navigation_table
from hashmarks.python_ast_cache import (
    PythonSourceSnapshot,
    clear_ast_cache,
    observe_parse_costs,
    python_ast_session,
)

_PATH = "client.py"
_PADDING = "# outside the function\n" * 50
_LOCAL = "def run():\n    client = factory()\n    return client.save()\n"


@pytest.mark.parametrize(
    ("source", "kind", "eligible"),
    [
        (_LOCAL, "local_binding", True),
        (
            "# header\r\nasync def run(client): return client.save()\r\n",
            "parameter",
            True,
        ),
        (
            "def run():\n    import lib as client\n    client.save()\n",
            "imported_module",
            False,
        ),
        (
            "from lib import client\ndef run(): return client.save()\n",
            "imported_member",
            False,
        ),
        ("class C:\n    def run(self): return self.save()\n", "self", False),
        ("class C:\n    def run(cls): return cls.save()\n", "cls", False),
        (
            "def run(): return (lambda client: client.save())(1)\n",
            "expression_local",
            False,
        ),
        (
            "def run(client): return client.save(), (lambda client: client.save())(1)\n",
            "ambiguous",
            False,
        ),
        (
            "def run(client):\n    client.save()\n    client.save()\n",
            "parameter",
            True,
        ),
        ("def run(): return client.save()\n", "unresolved", False),
    ],
)
def test_receiver_costs_preserve_evidence(
    tmp_path: Path, source: str, kind: str, eligible: bool
) -> None:
    _write(tmp_path, "owner.py", "class Writer:\n    def save(self): pass\n")
    _write(tmp_path, _PATH, source + _PADDING)

    def profile() -> dict[str, object]:
        with _codemap(tmp_path) as cm:
            cm.index.sync()
            clear_ast_cache()
            return cm.structure.navigation_profile(
                ["owner.py::Writer.save"], result_mode="diagnostics"
            )

    with patch.object(import_resolution, "local_receiver", return_value=None):
        old = profile()
    new = profile()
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
    before, after = (
        assert_object(assert_object(r["python_parsing"])["inputs"])
        for r in (left, right)
    )
    groups = assert_object(before["by_receiver"])
    volume = assert_object(before["by_origin"])["call_resolution"]
    assert groups == {kind: volume}
    assert "client" not in json.dumps(groups)
    assert "Full call-resolution misses by receiver" in navigation_table(old)
    if eligible:
        assert after["function_proofs"] == {kind: source.count(".save()")}
        assert after["by_receiver"] == {}
        partial = assert_object(assert_object(after["by_origin"])["receiver_function"])
        assert partial["misses"] == 1
        assert int(str(partial["bytes"])) < int(str(assert_object(volume)["bytes"]))
        assert "Local receiver proofs" in navigation_table(new)
    else:
        assert after["function_proofs"] == {}
        if kind == "expression_local":
            trial = assert_object(
                assert_object(after["by_origin"])["receiver_function"]
            )
            assert trial["misses"] == 1
        assert set(assert_object(after["by_receiver"])) == {kind}


@pytest.mark.parametrize("source", [_LOCAL + _LOCAL, _LOCAL, _LOCAL + _PADDING])
def test_duplicate_large_or_untracked_owner_uses_full_snapshot(
    tmp_path: Path, source: str
) -> None:
    _write(tmp_path, _PATH, source)
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        clear_ast_cache()
        imports = cm.structure.imports
        with (
            cm.store.reconciliation_snapshot(
                track_python=not source.endswith(_PADDING)
            ),
            imports._observe_call_inputs(),
            python_ast_session(),
            observe_parse_costs() as costs,
        ):
            cm.store.preload_reconciliation_rows([_PATH])
            snapshot, scope = imports._python_call_scope(
                _PATH,
                "run",
                "client.save",
                3,
                group=ReceiverGroup([("run", "client.save", 3)]),
            )
            assert snapshot is not None
            assert scope == ("uncertain" if source.count("def run") > 1 else "outer")
            assert costs.misses == 1 and not costs.inputs.function_proofs


def test_same_size_edit_between_receiver_reads_discards_proof(tmp_path: Path) -> None:
    source = _LOCAL + _PADDING
    _write(tmp_path, _PATH, source)
    original = import_resolution.local_receiver

    def change(
        resolver: import_resolution.RepositoryImports,
        path: str,
        current: PythonSourceSnapshot,
        call: tuple[str, str, int],
        group: ReceiverGroup,
    ) -> str:
        assert original(resolver, path, current, call, group) == "local_binding"
        _write(tmp_path, _PATH, source.replace("client =", "unused ="))
        return "local_binding"

    with _codemap(tmp_path) as cm:
        cm.index.sync()
        clear_ast_cache()
        imports = cm.structure.imports
        with (
            cm.store.reconciliation_snapshot(track_python=True),
            imports._observe_call_inputs() as inputs,
            python_ast_session(),
            observe_parse_costs() as costs,
            patch.object(
                import_resolution, "local_receiver", side_effect=change
            ) as called,
        ):
            cm.store.preload_reconciliation_rows([_PATH])
            snapshot, scope = imports._python_call_scope(
                _PATH,
                "run",
                "client.save",
                3,
                group=ReceiverGroup([("run", "client.save", 3)]),
            )
            called.assert_called_once()
            assert snapshot is not None and scope == "outer"
            assert not inputs.reusable and not costs.inputs.function_proofs


@pytest.mark.parametrize(
    ("tail", "reason"),
    [
        (
            "def other():\n    import unrelated\n    client = factory()\n    client.save()\n",
            None,
        ),
        (
            "def other():\n    from lib import writer as client\n    client.save()\n",
            "import_binding",
        ),
        (
            "def other():\n    import unrelated\n    if condition: import lib as client\n    client.save()\n",
            "import_binding",
        ),
        (
            "def other(client): return client.save(), (lambda client: client.save())(1)\n",
            "expression_scope",
        ),
        ("def other(client):\n" + "    client.save()\n" * 4, "reference_limit"),
        (_PADDING * 2 + "def other(client): return client.save()\n", "over_half_file"),
    ],
)
def test_group_proofs_require_every_call_to_qualify(
    tmp_path: Path, tail: str, reason: str | None
) -> None:
    _write(tmp_path, "owner.py", "class Writer:\n    def save(self): pass\n")
    _write(tmp_path, _PATH, _LOCAL + tail + _PADDING)

    def profile() -> dict[str, object]:
        with _codemap(tmp_path) as cm:
            cm.index.sync()
            clear_ast_cache()
            return cm.structure.navigation_profile(
                ["owner.py::Writer.save"], result_mode="diagnostics"
            )

    with patch.object(import_resolution, "local_receiver", return_value=None):
        full = profile()
    result = profile()
    assert result["profile"] == full["profile"]
    read = assert_object(assert_object(result["diagnostics"])["accepted_read"])
    inputs = assert_object(assert_object(read["python_parsing"])["inputs"])
    reasons = assert_object(inputs["local_binding_fallbacks"])
    if reason:
        assert inputs["group_proofs"] == 0 and not inputs["function_proofs"]
        assert reasons == {
            reason: assert_object(inputs["by_receiver"])["local_binding"]
        }
        assert "Local binding misses by fallback reason" in navigation_table(result)
    else:
        assert not reasons and inputs["group_proofs"] == 2
        trial = assert_object(assert_object(inputs["by_origin"])["receiver_function"])
        assert trial["misses"] == 1
        assert "multi-call groups  2" in navigation_table(result)


@pytest.mark.parametrize("edit", [True, False])
def test_group_checks_live_source_for_every_call(tmp_path: Path, edit: bool) -> None:
    source = _LOCAL + "    client.save()\n" + _PADDING
    _write(tmp_path, _PATH, source)
    group = ReceiverGroup([("run", "client.save", 3), ("run", "client.save", 4)])
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        clear_ast_cache()
        imports = cm.structure.imports
        with (
            cm.store.reconciliation_snapshot(track_python=True),
            imports._observe_call_inputs() as inputs,
            python_ast_session(),
            observe_parse_costs() as costs,
            patch.object(
                import_resolution,
                "read_python_source",
                wraps=import_resolution.read_python_source,
            ) as reads,
            patch.object(
                cm.store,
                "visible_symbol_candidates",
                wraps=cm.store.visible_symbol_candidates,
            ) as lookup,
        ):
            cm.store.preload_reconciliation_rows([_PATH])
            check = imports._python_call_scope
            assert check(_PATH, *group.calls[0], group=group) == (None, "local")
            if edit:
                _write(tmp_path, _PATH, source.replace("client =", "unused ="))
            snapshot, scope = check(_PATH, *group.calls[1], group=group)
            lookup.assert_called_once_with("run", path=_PATH, limit=2)
            if edit:
                assert snapshot is not None and scope == "outer"
                assert not inputs.reusable and costs.inputs.group_proofs == 1
                assert costs.inputs.later_full.misses == 0
            else:
                assert snapshot is None and scope == "local"
                assert reads.call_count == 4 and costs.inputs.group_proofs == 2
                assert costs.misses == 1
                inputs.read(imports.files, _PATH)
                assert costs.inputs.later_full.misses == 1
                assert costs.inputs.later_full.size == len(source)
