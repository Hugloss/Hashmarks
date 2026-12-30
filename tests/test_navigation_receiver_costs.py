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
    read_python_source,
)

_PATH = "client.py"
_PADDING = "# outside the function\n" * 50
_LOCAL = "def run():\n    client = factory()\n    return client.save()\n"


def _profile(tmp_path: Path) -> dict[str, object]:
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        clear_ast_cache()
        return cm.structure.navigation_profile(
            ["owner.py::Writer.save"], result_mode="diagnostics"
        )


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

    with patch.object(import_resolution, "local_receiver", return_value=None):
        old = _profile(tmp_path)
    new = _profile(tmp_path)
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
        ("def other(client):\n" + "    client.save()\n" * 8, "reference_limit"),
        (
            "def other(client):\n" + "    client.save()\n" * 4 + _PADDING * 30,
            "large_group_source",
        ),
        (_PADDING * 2 + "def other(client): return client.save()\n", None),
        (
            _PADDING * 2
            + "async def other():\n    import lib as client\n    client.save()\n",
            "import_binding",
        ),
        (
            _PADDING * 2
            + "def other(client): return client.save(), (lambda client: client.save())(1)\n",
            "expression_scope",
        ),
        (
            "def other(client):\n"
            + "    # repeated padding\n" * 65
            + "    client.save()\n",
            "combined_over_half",
        ),
    ],
)
def test_group_proofs_require_every_call_to_qualify(
    tmp_path: Path, tail: str, reason: str | None
) -> None:
    _write(tmp_path, "owner.py", "class Writer:\n    def save(self): pass\n")
    _write(tmp_path, _PATH, _LOCAL + tail + _PADDING)

    with patch.object(import_resolution, "local_receiver", return_value=None):
        full = _profile(tmp_path)
    result = _profile(tmp_path)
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
        origins = assert_object(inputs["by_origin"])
        if tail.startswith(_PADDING):
            trial = assert_object(origins["receiver_disjoint"])
            assert trial["misses"] == 2
            assert inputs["disjoint_proofs"] == 2
            assert inputs["half_file_groups"] == {"separate_fit": 1}
            assert "Local receiver proofs from separate spans  2" in navigation_table(
                result
            )
        else:
            assert assert_object(origins["receiver_function"])["misses"] == 1
        assert "multi-call groups  2" in navigation_table(result)


@pytest.mark.parametrize("edit", [True, False])
@pytest.mark.parametrize("separate", [False, True])
def test_group_checks_live_source_for_every_call(
    tmp_path: Path, edit: bool, separate: bool
) -> None:
    source = _LOCAL + "    client.save()\n" + _PADDING
    if separate:
        source = _LOCAL + _PADDING + _LOCAL.replace("run", "later")
    _write(tmp_path, _PATH, source)
    second = ("later", "client.save", 56) if separate else ("run", "client.save", 4)
    group = ReceiverGroup([("run", "client.save", 3), second])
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
                "visible_owner_candidates",
                wraps=cm.store.visible_owner_candidates,
            ) as lookup,
        ):
            cm.store.preload_reconciliation_rows([_PATH])
            check = imports._python_call_scope
            assert check(_PATH, *group.calls[0], group=group) == (None, "local")
            if edit:
                _write(tmp_path, _PATH, source.replace("client =", "unused ="))
            snapshot, scope = check(_PATH, *group.calls[1], group=group)
            lookup.assert_called_once_with(
                _PATH, ["run", "later"] if separate else ["run"]
            )
            if edit:
                assert snapshot is not None and scope == "outer"
                assert not inputs.reusable and costs.inputs.group_proofs == 1
                assert costs.inputs.later_full.misses == 0
            else:
                assert snapshot is None and scope == "local"
                assert reads.call_count == 4 and costs.inputs.group_proofs == 2
                assert costs.misses == 1 + int(separate)
                inputs.read(imports.files, _PATH)
                assert costs.inputs.later_full.misses == 1
                assert costs.inputs.later_full.size == len(source)


def test_separate_function_budget_uses_combined_utf8_bytes(tmp_path: Path) -> None:
    first = "def first(): return 'ééé'"
    last = "def last(): return '猫'"
    size = len((first + last).encode())
    for delta in (0, -1):
        gap = "#" + "." * (size - 3 + delta)
        path = tmp_path / _PATH
        path.write_bytes(f"{first}\n{gap}\n{last}".encode())
        snapshot = read_python_source(path, fresh=True)
        assert snapshot.size_bytes == size * 2 + delta
        parts, reason = snapshot.function_sources([(1, 1), (3, 3)])
        if delta:
            assert not parts and reason == "combined_over_half"
        else:
            assert parts == [(1, 1, first), (3, 3, last)] and reason is None
        assert snapshot.function_sources([(1, 2), (2, 3)]) == ([], "overlapping_spans")
        assert snapshot.function_sources([(3, 3), (1, 1)]) == ([], "overlapping_spans")
        assert snapshot.function_sources([(1, 1), (4, 4)]) == ([], "source_bounds")
    path.write_bytes(f"{first}\n#{'.' * 16384}\n{last}".encode())
    assert read_python_source(path, fresh=True).function_sources([(1, 1), (3, 3)]) == (
        [],
        "span_limit",
    )


def _many_functions(count: int) -> str:
    return "".join(
        (_PADDING if i == 3 else "") + _LOCAL.replace("run", f"run{i}")
        for i in range(count)
    )


@pytest.mark.parametrize("count", [5, 8])
@pytest.mark.parametrize("ambiguous", [False, True])
def test_large_group_shares_two_slices_only_after_all_calls_qualify(
    tmp_path: Path, count: int, ambiguous: bool
) -> None:
    source = _many_functions(count - int(ambiguous))
    if ambiguous:
        source = source.rstrip() + ", (lambda client: client.save())(1)\n"
    _write(tmp_path, "owner.py", "class Writer:\n    def save(self): pass\n")
    _write(tmp_path, _PATH, source)

    with patch.object(import_resolution, "local_receiver", return_value=None):
        full = _profile(tmp_path)
    result = _profile(tmp_path)
    assert result["profile"] == full["profile"]
    read = assert_object(assert_object(result["diagnostics"])["accepted_read"])
    inputs = assert_object(assert_object(read["python_parsing"])["inputs"])
    assert "Receiver groups above four calls" in navigation_table(result)
    owners = count - int(ambiguous)
    assert f"Owner batches 1  Owners {owners}" in navigation_table(result)
    counts = assert_object(read["store_reads"])
    assert counts["store_visible_symbol_candidate_batches"] == 1
    assert counts["store_visible_symbol_batched_owners"] == owners
    assert "client" not in json.dumps(inputs["large_groups"])
    if ambiguous:
        assert inputs["large_proofs"] == 0 and not inputs["function_proofs"]
        assert set(assert_object(inputs["large_groups"])) == {"expression_scope"}
    else:
        assert inputs["large_groups"] == {
            "qualified": {
                "groups": 1,
                "calls": count,
                "owners": count,
                "bytes": len(source),
            }
        }
        assert inputs["large_proofs"] == inputs["disjoint_proofs"] == count
        assert (
            assert_object(assert_object(inputs["by_origin"])["receiver_disjoint"])[
                "misses"
            ]
            == 2
        )


def test_large_group_rechecks_snapshot_after_earlier_calls(tmp_path: Path) -> None:
    source = _many_functions(8)
    _write(tmp_path, _PATH, source)
    group = ReceiverGroup(
        [
            (f"run{i}", "client.save", 3 * (i + 1) + (50 if i >= 3 else 0))
            for i in range(8)
        ]
    )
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
                "visible_owner_candidates",
                wraps=cm.store.visible_owner_candidates,
            ) as lookup,
        ):
            cm.store.preload_reconciliation_rows([_PATH])
            check = imports._python_call_scope
            for call in group.calls[:-1]:
                assert check(_PATH, *call, group=group) == (None, "local")
            assert reads.call_count == 14 and costs.misses == 2
            lookup.assert_called_once_with(_PATH, [f"run{i}" for i in range(8)])
            counters = cm.store.read_counters()
            assert counters["visible_symbol_candidate_batches"] == 1
            assert counters["visible_symbol_batched_owners"] == 8
            _write(tmp_path, _PATH, source.replace("client =", "unused ="))
            snapshot, scope = check(_PATH, *group.calls[-1], group=group)
            assert snapshot is not None and scope == "outer"
            assert not inputs.reusable and costs.inputs.large_proofs == 7


def test_large_group_limits_parts_and_counts_utf8_gap_bytes(tmp_path: Path) -> None:
    path = tmp_path / _PATH
    fn = "def run(client): return client.save()"
    spans = [(i, i) for i in range(1, 10, 2)]
    # Omitting all four gaps would fit, but would require five parses.
    path.write_text(("\n#" + "x" * 48 + "\n").join([fn] * 5))
    assert read_python_source(path, fresh=True).function_sources(spans, share=True) == (
        [],
        "combined_over_half",
    )
    # Largest byte gap is shorter in characters. Keep original line offsets.
    path.write_text(
        "\n".join([fn, "#" + "x" * 110, fn, "#" + "猫" * 108, fn, "#", fn, "#", fn])
    )
    parts, reason = read_python_source(path, fresh=True).function_sources(
        spans, share=True
    )
    assert reason is None
    assert [(a, b) for a, b, _ in parts] == [(1, 3), (5, 9)]


@pytest.mark.parametrize("size", [32768, 32769])
def test_large_group_reuses_one_owner_up_to_byte_limit(
    tmp_path: Path, size: int
) -> None:
    source = _LOCAL + "    client.save()\n" * 4
    _write(tmp_path, _PATH, source + "#" + "." * (size - len(source) - 1))
    _write(tmp_path, "owner.py", "class Writer:\n    def save(self): pass\n")
    read = assert_object(
        assert_object(_profile(tmp_path)["diagnostics"])["accepted_read"]
    )
    inputs = assert_object(assert_object(read["python_parsing"])["inputs"])
    eligible = size == 32768
    assert inputs["large_proofs"] == (5 if eligible else 0)
    assert inputs["large_groups"] == {
        ("qualified" if eligible else "large_group_source"): {
            "calls": 5,
            "owners": 1,
            "groups": 1,
            "bytes": size,
        }
    }
    if eligible:
        assert (
            assert_object(assert_object(inputs["by_origin"])["receiver_function"])[
                "misses"
            ]
            == 1
        )
