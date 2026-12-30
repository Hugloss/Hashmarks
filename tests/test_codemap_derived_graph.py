from __future__ import annotations

from collections.abc import Callable
from random import Random
from typing import TYPE_CHECKING

import pytest
from contract_assertions import assert_object, assert_records, assert_text

from hashmarks.codemap import CodeMap

if TYPE_CHECKING:
    from pathlib import Path


def test_sync_persists_dependency_tracked_derived_surfaces(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    ws = tmp_path / "repo"
    ws.mkdir()
    (ws / "service.py").write_text("def public(x: int) -> int:\n    return x + 1\n")
    with CodeMap(ws) as codemap:
        result = codemap.index.sync()
        graph = codemap.index.derived_graph("service.py")
    assert result.indexed == 1
    nodes = {row["kind"]: row for row in assert_records(graph["nodes"])}
    assert set(nodes) == {
        "content",
        "symbol_surface",
        "relationship_surface",
        "outline_surface",
        "lexical_surface",
    }
    assert nodes["symbol_surface"]["dependencies"] == ["service.py::content"]
    assert nodes["outline_surface"]["dependencies"] == ["service.py::symbol_surface"]
    assert all(
        assert_text(row["identity"]).startswith("sha256:") for row in nodes.values()
    )


def test_body_only_change_can_preserve_symbol_surface_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    ws = tmp_path / "repo"
    ws.mkdir()
    source = ws / "service.py"
    source.write_text("def public(x: int) -> int:\n    return x + 1\n")
    with CodeMap(ws) as codemap:
        codemap.index.sync()
        before = {
            x["kind"]: x
            for x in assert_records(codemap.index.derived_graph("service.py")["nodes"])
        }
        source.write_text("def public(x: int) -> int:\n    y = x + 1\n    return y\n")
        codemap.index.sync(["service.py"])
        after = {
            x["kind"]: x
            for x in assert_records(codemap.index.derived_graph("service.py")["nodes"])
        }
    assert before["content"]["identity"] != after["content"]["identity"]
    assert before["symbol_surface"]["identity"] == after["symbol_surface"]["identity"]
    assert (
        before["symbol_surface"]["input_identities"]
        != after["symbol_surface"]["input_identities"]
    )


def test_signature_change_changes_symbol_and_outline_surfaces(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    ws = tmp_path / "repo"
    ws.mkdir()
    source = ws / "service.py"
    source.write_text("def public(x: int) -> int:\n    return x\n")
    with CodeMap(ws) as codemap:
        codemap.index.sync()
        before = {
            x["kind"]: x
            for x in assert_records(codemap.index.derived_graph("service.py")["nodes"])
        }
        source.write_text("def public(x: str) -> str:\n    return x\n")
        codemap.index.sync(["service.py"])
        after = {
            x["kind"]: x
            for x in assert_records(codemap.index.derived_graph("service.py")["nodes"])
        }
    assert before["symbol_surface"]["identity"] != after["symbol_surface"]["identity"]
    assert before["outline_surface"]["identity"] != after["outline_surface"]["identity"]


def test_deleted_file_removes_derived_nodes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    ws = tmp_path / "repo"
    ws.mkdir()
    source = ws / "service.py"
    source.write_text("x = 1\n")
    with CodeMap(ws) as codemap:
        codemap.index.sync()
        assert assert_records(codemap.index.derived_graph("service.py")["nodes"])
        source.unlink()
        codemap.index.sync(["service.py"])
        assert assert_records(codemap.index.derived_graph("service.py")["nodes"]) == []


def test_body_only_change_reports_semantic_invalidation_shields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    ws = tmp_path / "repo"
    ws.mkdir()
    source = ws / "service.py"
    source.write_text("def public(x: int) -> int:\n    return x + 1\n")
    with CodeMap(ws) as codemap:
        codemap.index.sync()
        source.write_text("def public(x: int) -> int:\n    y = x + 1\n    return y\n")
        result = codemap.index.sync(["service.py"])
    assert result.semantic_invalidation_shields >= 1
    assert result.derived_surfaces_preserved >= result.semantic_invalidation_shields
    assert result.derived_surfaces_changed >= 1


def test_signature_change_does_not_shield_symbol_surface(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    ws = tmp_path / "repo"
    ws.mkdir()
    source = ws / "service.py"
    source.write_text("def public(x: int) -> int:\n    return x\n")
    with CodeMap(ws) as codemap:
        codemap.index.sync()
        source.write_text("def public(x: str) -> str:\n    return x\n")
        result = codemap.index.sync(["service.py"])
        nodes = {
            x["kind"]: x
            for x in assert_records(codemap.index.derived_graph("service.py")["nodes"])
        }
    assert result.derived_surfaces_changed >= 2
    # content and symbol surface changed; any shield applies only to unrelated unchanged surfaces.
    assert nodes["symbol_surface"]["input_identities"]


def test_shielding_never_skips_line_level_storage_refresh(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    ws = tmp_path / "repo"
    ws.mkdir()
    source = ws / "service.py"
    source.write_text("def first():\n    return 1\n\ndef second():\n    return 2\n")
    with CodeMap(ws) as codemap:
        codemap.index.sync()
        before = {s["name"]: s for s in codemap.store.symbols_for_path("service.py")}
        source.write_text(
            "# inserted line\ndef first():\n    return 1\n\ndef second():\n    return 2\n"
        )
        result = codemap.index.sync(["service.py"])
        after = {s["name"]: s for s in codemap.store.symbols_for_path("service.py")}
    assert result.semantic_invalidation_shields >= 1
    assert before["first"]["start_line"] != after["first"]["start_line"]
    assert after["first"]["start_line"] == 2


def test_change_impact_projects_reachable_files_into_repository_surfaces(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    ws = tmp_path / "repo"
    ws.mkdir()
    (ws / "src").mkdir()
    (ws / "tests").mkdir()
    (ws / "docs").mkdir()
    (ws / "core.py").write_text("def value():\n    return 1\n")
    (ws / "api.py").write_text(
        "from core import value\ndef public():\n    return value()\n"
    )
    (ws / "tests" / "test_api.py").write_text(
        "from api import public\ndef test_public():\n    assert public() == 1\n"
    )
    with CodeMap(ws) as codemap:
        codemap.index.sync()
        impact = codemap.changes.impact("core.py")
    impl = {
        row["path"]
        for row in assert_records(assert_object(impact["surfaces"])["implementation"])
    }
    verification = {
        row["path"]
        for row in assert_records(assert_object(impact["surfaces"])["verification"])
    }
    assert "api.py" in impl
    assert "tests/test_api.py" in verification
    assert impact["authority"] == "advisory-navigation-only"
    assert all(
        row["provenance"] == "reverse-file-graph"
        for row in assert_records(assert_object(impact["surfaces"])["implementation"])
    )


def test_change_impact_is_bounded_and_does_not_change_task_retrieval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    ws = tmp_path / "repo"
    ws.mkdir()
    (ws / "a.py").write_text("def root():\n    return 1\n")
    for index in range(5):
        (ws / f"b{index}.py").write_text(
            f"from a import root\ndef use_{index}():\n    return root()\n"
        )
    with CodeMap(ws) as codemap:
        codemap.index.sync()
        before = tuple(hit.path for hit in codemap.search.find_task("root", limit=10))
        impact = codemap.changes.impact("a.py", limit_per_surface=2)
        after = tuple(hit.path for hit in codemap.search.find_task("root", limit=10))
    assert len(assert_records(assert_object(impact["surfaces"])["implementation"])) <= 2
    assert before == after


def test_derived_graph_revalidates_exact_path_after_unsignaled_rewrite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    ws = tmp_path / "repo"
    ws.mkdir()
    source = ws / "service.py"
    source.write_text("def public(x: int) -> int:\n    return x\n")
    with CodeMap(ws) as codemap:
        codemap.index.sync()
        before = {
            row["kind"]: row
            for row in assert_records(
                codemap.index.derived_graph("service.py")["nodes"]
            )
        }
        source.write_text("def renamed(x: str) -> str:\n    return x\n")
        after = {
            row["kind"]: row
            for row in assert_records(
                codemap.index.derived_graph("service.py")["nodes"]
            )
        }
    assert before["content"]["identity"] != after["content"]["identity"]
    assert before["symbol_surface"]["identity"] != after["symbol_surface"]["identity"]


def _index_snapshot(codemap: CodeMap) -> dict:
    """Comparable semantic state, excluding timings and generation counters."""
    store = codemap.store
    # Compare complete tables independently. Iterating only admitted paths
    # would hide a stale lexical, relationship or derived row after deletion.
    tables = {
        "files": "file_map",
        "symbols": "symbol",
        "edges": "edge",
        "lexical": "lexical",
        "derived": "derived_node",
    }
    rows = {
        key: tuple(
            sorted(map(tuple, store._db.execute(f"SELECT * FROM {table}")), key=repr)
        )
        for key, table in tables.items()
    }
    queries = {
        name: tuple(
            (row["path"], row["qualname"], row["start_line"], row["end_line"])
            for row in store.symbol(name)
        )
        for name in ("value", "public", "extra")
    }
    return {
        "paths": sorted(store.paths()),
        **rows,
        "queries": queries,
    }


def _assert_index_parity(actual: dict, expected: dict, *, step: str) -> None:
    for key in ("paths", "files", "symbols", "edges", "lexical", "derived", "queries"):
        if actual[key] != expected[key]:
            raise AssertionError(f"incremental/clean divergence at {step}: {key}")


def _clean_rebuild_snapshot(ws: Path, tmp_path: Path, step: str) -> dict:
    with CodeMap(
        ws,
        state_dir=tmp_path / f"clean-{step}-state",
        artifact_db=tmp_path / f"clean-{step}-artifacts.sqlite3",
    ) as codemap:
        codemap.index.sync()
        return _index_snapshot(codemap)


def _exercise_incremental_sequence(codemap: CodeMap, ws: Path, tmp_path: Path) -> None:
    core, api, extra = ws / "core.py", ws / "api.py", ws / "extra.py"

    def check(step: str) -> None:
        _assert_index_parity(
            _index_snapshot(codemap),
            _clean_rebuild_snapshot(ws, tmp_path, step),
            step=step,
        )

    def derived(path: str) -> dict[str, dict]:
        return {node["kind"]: node for node in codemap.store.derived_nodes(path)}

    # Same signature, new content: content identity moves, symbol surface
    # identity must survive the body-only edit.
    def body_only_ok() -> bool:
        after = derived("api.py")
        return (
            after["content"]["identity"] != api_before["content"]["identity"]
            and after["symbol_surface"]["identity"]
            == api_before["symbol_surface"]["identity"]
        )

    api_before: dict[str, dict] = {}
    steps: list[
        tuple[
            str,
            Callable[[], object] | None,
            list[str] | None,
            Callable[[], bool] | None,
        ]
    ] = [
        ("initial", None, None, None),
        ("repeated", None, ["core.py", "api.py"], None),
        (
            "body-only",
            lambda: api.write_text(
                "from core import value\n\n\ndef public():\n    result = value()\n    return result\n"
            ),
            ["api.py"],
            body_only_ok,
        ),
        (
            "line-shift",
            lambda: core.write_text("# header\ndef value():\n    return 1\n"),
            ["core.py"],
            lambda: codemap.store.symbols_for_path("core.py")[0]["start_line"] == 2,
        ),
        (
            "signature",
            lambda: core.write_text(
                "# header\ndef value(x: int) -> int:\n    return x\n"
            ),
            ["core.py"],
            None,
        ),
        (
            "create",
            lambda: extra.write_text(
                "from core import value\n\n\ndef extra():\n    return value(2)\n"
            ),
            ["extra.py"],
            None,
        ),
        (
            "delete",
            lambda: extra.unlink(),
            ["extra.py"],
            lambda: (
                "extra.py" not in codemap.store.paths()
                and codemap.store.symbol("extra") == []
            ),
        ),
        (
            "recreate",
            lambda: extra.write_text("def extra():\n    return 42\n"),
            ["extra.py"],
            None,
        ),
        ("final-full", None, None, None),
    ]
    for name, mutate, sync_arg, verify in steps:
        if name == "body-only":
            api_before = {
                node["kind"]: node for node in codemap.store.derived_nodes("api.py")
            }
        if mutate is not None:
            mutate()
        codemap.index.sync(sync_arg)
        check(name)
        if verify is not None:
            assert verify()


def test_incremental_sync_matches_clean_rebuild_after_generated_edits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    ws = tmp_path / "repo"
    ws.mkdir()
    (ws / "core.py").write_text("def value():\n    return 1\n")
    (ws / "api.py").write_text(
        "from core import value\n\n\ndef public():\n    return value()\n"
    )
    with CodeMap(ws) as codemap:
        _exercise_incremental_sequence(codemap, ws, tmp_path)


def test_parity_comparison_detects_stale_row_or_coordinate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    ws = tmp_path / "repo"
    ws.mkdir()
    (ws / "core.py").write_text("def value():\n    return 1\n")
    with CodeMap(ws) as codemap:
        codemap.index.sync()
        snapshot = _index_snapshot(codemap)
        codemap.store._db.execute("UPDATE symbol SET start_line = 999")
        with pytest.raises(AssertionError, match="stale-coordinate: symbols"):
            _assert_index_parity(
                _index_snapshot(codemap), snapshot, step="stale-coordinate"
            )
        codemap.store._db.rollback()
        codemap.store._db.execute("INSERT INTO lexical VALUES ('ghost.py', 'ghost', 1)")
        with pytest.raises(AssertionError, match="stale-path: lexical"):
            _assert_index_parity(_index_snapshot(codemap), snapshot, step="stale-path")


@pytest.mark.parametrize("seed", [31, 57])
def test_seeded_member_changes_match_clean_rebuild(tmp_path: Path, seed: int) -> None:
    rng = Random(seed)
    ws = tmp_path / "repo"
    ws.mkdir()
    with CodeMap(
        ws, state_dir=tmp_path / "state", artifact_db=tmp_path / "artifacts.db"
    ) as cm:
        cm.index.sync()
        for i in range(12):
            name = rng.choice(("value", "public", "extra"))
            member = ws / f"{name}.py"
            if member.exists() and rng.choice((True, False)):
                member.unlink()
            else:
                target = rng.choice(("value", "public", "extra"))
                member.write_text(
                    "\n" * rng.randrange(3)
                    + f"def {name}():\n    return {target}({i})\n"
                )
            cm.index.sync([member.name])
            step = f"{seed}-{i}-{member.name}"
            _assert_index_parity(
                _index_snapshot(cm),
                _clean_rebuild_snapshot(ws, tmp_path, step),
                step=step,
            )


def test_derived_graph_obeys_live_context_policy_before_exposing_nodes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    ws = tmp_path / "repo"
    ws.mkdir()
    private = ws / "private"
    private.mkdir()
    source = private / "hidden.py"
    source.write_text("def hidden():\n    return 1\n")
    with CodeMap(ws) as codemap:
        codemap.index.sync()
        assert assert_records(codemap.index.derived_graph("private/hidden.py")["nodes"])
        (ws / ".hashmarks-context.toml").write_text(
            '[[rule]]\npattern = "private/**"\nindex = false\n',
            encoding="utf-8",
        )
        assert (
            assert_records(codemap.index.derived_graph("private/hidden.py")["nodes"])
            == []
        )


# Same normalized symbol rows and relationships, different current bytes.
_REUSE_BASE = "def public(x: int):\n    return first(x) + 1\n"
_REUSE_EDIT = "def public(x: int):\n    return first(x) + 2\n"


def _symbol_writes(
    cm: CodeMap, paths: list[str] | None, *, probe: bool | None = None
) -> list[str]:
    writes: list[str] = []
    probed = False

    def trace(sql: str) -> None:
        nonlocal probed
        if (
            sql.startswith("SELECT * FROM symbol WHERE path=")
            and "ORDER BY rowid LIMIT" in sql
        ):
            probed = True
        if sql.startswith(("DELETE FROM symbol WHERE", "INSERT INTO symbol(")):
            if "'api.py'" in sql or "'src/api.py'" in sql:
                writes.append(sql)

    cm.store._db.set_trace_callback(trace)
    try:
        cm.index.sync(paths)
    finally:
        cm.store._db.set_trace_callback(None)
    if probe is not None:
        assert probed is probe
    return writes


@pytest.mark.parametrize(
    ("case", "new_source", "skip"),
    [
        ("body", _REUSE_EDIT, True),
        ("line", "# shifted\n" + _REUSE_EDIT, False),
        (
            "tokens",
            "def public(x: int):\n    return first(x) + 234567890123456789\n",
            False,
        ),
        ("signature", _REUSE_EDIT.replace("int", "str"), False),
        ("outgoing", _REUSE_EDIT.replace("first", "other"), False),
        ("visibility", _REUSE_EDIT, False),
        ("missing-node", _REUSE_EDIT, False),
        ("stale-node", _REUSE_EDIT, False),
        ("stale-row", _REUSE_EDIT, False),
        ("missing-row", _REUSE_EDIT, False),
        ("extra-row", _REUSE_EDIT, False),
    ],
)
def test_symbol_publication_skip_requires_current_complete_rows(
    tmp_path: Path, case: str, new_source: str, skip: bool
) -> None:
    ws = tmp_path / "repo"
    ws.mkdir()
    api = ws / "api.py"
    api.write_text(_REUSE_BASE)
    with CodeMap(
        ws, state_dir=tmp_path / "state", artifact_db=tmp_path / "artifacts"
    ) as seed:
        seed.index.sync()
        base_nodes = {
            r["kind"]: r["identity"] for r in seed.store.derived_nodes("api.py")
        }
        corruptions = {
            "missing-node": "DELETE FROM derived_node WHERE kind='outline_surface'",
            "stale-node": "UPDATE derived_node SET identity='stale' WHERE kind='content'",
            "stale-row": "UPDATE symbol SET start_line=99",
            "missing-row": "DELETE FROM symbol",
            "extra-row": """INSERT INTO symbol SELECT path,'ghost','ghost',kind,signature,
                start_line,end_line,signature_tokens,body_tokens,parent,start_byte_column,end_byte_column FROM symbol""",
        }
        if case in corruptions:
            seed.store._db.execute(corruptions[case])
            seed.store._db.commit()
    if case == "visibility":
        (ws / ".hashmarks-context.toml").write_text(
            '[[rule]]\npattern = "api.py"\nvisibility = "outline"\n'
        )
    api.write_text(new_source)
    with CodeMap(
        ws, state_dir=tmp_path / "state", artifact_db=tmp_path / "artifacts"
    ) as cm:
        writes = _symbol_writes(
            cm,
            ["api.py"],
            probe=case in {"body", "tokens", "stale-row", "missing-row", "extra-row"},
        )
        assert len(writes) == (0 if skip else 2)
        after_nodes = {
            r["kind"]: r["identity"] for r in cm.store.derived_nodes("api.py")
        }
        if case in {"body", "line", "tokens", "outgoing"}:
            assert base_nodes["symbol_surface"] == after_nodes["symbol_surface"]
        if case == "outgoing":
            assert (
                base_nodes["relationship_surface"]
                != after_nodes["relationship_surface"]
            )
        expected = _clean_rebuild_snapshot(ws, tmp_path, case)
        _assert_index_parity(_index_snapshot(cm), expected, step=case)
        if case != "visibility":
            with CodeMap(
                ws,
                state_dir=tmp_path / "source-state",
                artifact_db=tmp_path / "source-artifacts",
            ) as clean:
                clean.index.sync()
                assert cm.source.read("api.py::public") == clean.source.read(
                    "api.py::public"
                )
        else:
            row = cm.store.file_row("api.py")
            assert row is not None and row["evidence_visibility"] == "outline"
        api.unlink()
        cm.index.sync(["api.py"])
        _assert_index_parity(
            _index_snapshot(cm),
            _clean_rebuild_snapshot(ws, tmp_path, "deleted"),
            step="deleted",
        )


def test_symbol_publication_skip_rejects_parser_configuration_change(
    tmp_path: Path,
) -> None:
    from hashmarks.codemap.providers import ProviderStatus
    from hashmarks.records import ParsedArtifact

    class RangeProvider:
        def __init__(self, version: str) -> None:
            self.version = version

        def signature(self, language: str) -> str:
            return f"test:{self.version}:{language}"

        def enrich(
            self, artifact: ParsedArtifact, source: str | bytes, language: str
        ) -> ParsedArtifact:
            return artifact

        def status(self) -> ProviderStatus:
            return ProviderStatus("synthetic", True, self.version)

    ws = tmp_path / "repo"
    ws.mkdir()
    api = ws / "api.py"
    api.write_text(_REUSE_BASE)
    state, artifacts = tmp_path / "state", tmp_path / "artifacts"
    with CodeMap(
        ws, state_dir=state, artifact_db=artifacts, range_provider=RangeProvider("1")
    ) as cm:
        cm.index.sync()
        row = cm.store.file_row("api.py")
        assert row is not None
        old_key = row["artifact_key"]
    api.write_text(_REUSE_EDIT)
    with CodeMap(
        ws, state_dir=state, artifact_db=artifacts, range_provider=RangeProvider("2")
    ) as cm:
        assert len(_symbol_writes(cm, ["api.py"])) == 2
        row = cm.store.file_row("api.py")
        assert row is not None and row["artifact_key"] != old_key
        with CodeMap(
            ws,
            state_dir=tmp_path / "clean",
            artifact_db=tmp_path / "clean-artifacts",
            range_provider=RangeProvider("2"),
        ) as clean:
            clean.index.sync()
            _assert_index_parity(
                _index_snapshot(cm), _index_snapshot(clean), step="parser-configuration"
            )


def test_symbol_publication_skip_interruption_rolls_back_siblings(
    tmp_path: Path,
) -> None:
    import sqlite3

    ws = tmp_path / "repo"
    ws.mkdir()
    api = ws / "api.py"
    api.write_text(_REUSE_BASE)
    state, artifacts = tmp_path / "state", tmp_path / "artifacts"
    with CodeMap(ws, state_dir=state, artifact_db=artifacts) as cm:
        cm.index.sync()
        before = _index_snapshot(cm)
        generation = cm.store.generation()
        cm.store._db.execute(
            "CREATE TEMP TRIGGER fail_lexical BEFORE INSERT ON lexical BEGIN SELECT RAISE(ABORT, 'interrupted lexical write'); END"
        )
        api.write_text(_REUSE_EDIT)
        with pytest.raises(sqlite3.IntegrityError, match="interrupted lexical write"):
            cm.index.sync(["api.py"])
        assert cm.store.generation() == generation
        _assert_index_parity(_index_snapshot(cm), before, step="rolled-back")
    with CodeMap(ws, state_dir=state, artifact_db=artifacts) as cm:
        assert _symbol_writes(cm, ["api.py"]) == []
        _assert_index_parity(
            _index_snapshot(cm),
            _clean_rebuild_snapshot(ws, tmp_path, "reopened"),
            step="reopened",
        )


def test_symbol_publication_skip_rejects_byte_column_shift(tmp_path: Path) -> None:
    ws = tmp_path / "repo"
    ws.mkdir()
    api = ws / "api.py"
    api.write_text("prefix = 1; public = 2\n")
    with CodeMap(
        ws, state_dir=tmp_path / "state", artifact_db=tmp_path / "artifacts"
    ) as cm:
        cm.index.sync()
        before = {r["kind"]: r["identity"] for r in cm.store.derived_nodes("api.py")}
        prior = cm.source.read("api.py::public")
        api.write_text("prefix = 1;  public = 2\n")
        assert len(_symbol_writes(cm, ["api.py"], probe=True)) == 3
        after = {r["kind"]: r["identity"] for r in cm.store.derived_nodes("api.py")}
        assert before["symbol_surface"] == after["symbol_surface"]
        assert before["relationship_surface"] == after["relationship_surface"]
        current = cm.source.read("api.py::public")
        assert prior["content"] == current["content"] == "public = 2"
        assert current["start_byte_column"] == len("prefix = 1;  ")
        assert prior["start_byte_column"] != current["start_byte_column"]
        _assert_index_parity(
            _index_snapshot(cm),
            _clean_rebuild_snapshot(ws, tmp_path, "columns"),
            step="columns",
        )


def test_symbol_publication_skip_rejects_dependency_module_change(
    tmp_path: Path,
) -> None:
    ws = tmp_path / "repo"
    (ws / "src").mkdir(parents=True)
    api = ws / "src" / "api.py"
    api.write_text(_REUSE_BASE)
    manifest = ws / "pyproject.toml"
    manifest.write_text('[project]\nname="fixture"\nversion="1.0"\n')
    with CodeMap(
        ws, state_dir=tmp_path / "state", artifact_db=tmp_path / "artifacts"
    ) as cm:
        cm.index.sync()
        row = cm.store.file_row("src/api.py")
        assert row is not None and row["module_name"] == "src.api"
        api.write_text(_REUSE_EDIT)
        manifest.write_text(
            '[project]\nname="fixture"\nversion="1.0"\n[tool.setuptools.package-dir]\n""="src"\n'
        )
        assert len(_symbol_writes(cm, ["pyproject.toml", "src/api.py"])) == 2
        row = cm.store.file_row("src/api.py")
        assert row is not None and row["module_name"] == "api"
        _assert_index_parity(
            _index_snapshot(cm),
            _clean_rebuild_snapshot(ws, tmp_path, "module"),
            step="module",
        )


def test_symbol_publication_skip_preserves_bounded_tied_row_order(
    tmp_path: Path,
) -> None:
    ws = tmp_path / "repo"
    ws.mkdir()
    api = ws / "api.py"
    api.write_text("value = 1; value = 2\n# stable\n")
    with CodeMap(
        ws, state_dir=tmp_path / "state", artifact_db=tmp_path / "artifacts"
    ) as cm:
        cm.index.sync()
        original = cm.store.symbols_for_paths_many(["api.py"], limit_per_path=1)
        api.write_text("value = 1; value = 2\n# stable \n")
        assert _symbol_writes(cm, ["api.py"]) == []
        assert cm.store.symbols_for_paths_many(["api.py"], limit_per_path=1) == original
        # Equal values in a different insertion order are not sufficient for tied bounds.
        rows = list(cm.store._db.execute("SELECT * FROM symbol ORDER BY rowid DESC"))
        cm.store._db.execute("DELETE FROM symbol")
        cm.store._db.executemany(
            "INSERT INTO symbol VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows
        )
        cm.store._db.commit()
        api.write_text("value = 1; value = 2\n# stable  \n")
        assert len(_symbol_writes(cm, ["api.py"])) == 3
        assert cm.store.symbols_for_paths_many(["api.py"], limit_per_path=1) == original
        _assert_index_parity(
            _index_snapshot(cm),
            _clean_rebuild_snapshot(ws, tmp_path, "ties"),
            step="ties",
        )
