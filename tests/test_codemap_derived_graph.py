from __future__ import annotations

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
    files: dict[str, tuple] = {}
    symbols: dict[str, tuple] = {}
    edges: dict[str, tuple] = {}
    lexical: dict[str, tuple] = {}
    derived: dict[str, tuple] = {}
    for path in sorted(store.paths()):
        row = dict(store.file_row(path))
        files[path] = (
            row["file_digest"],
            row["artifact_key"],
            row["language"],
            row["module_name"],
            row["evidence_visibility"],
            row["outline"],
            row["parse_error"],
            row["index_surface"],
            row["full_tokens"],
            row["lexical_count"],
        )
        symbols[path] = tuple(
            sorted(
                (
                    s["name"],
                    s["qualname"],
                    s["kind"],
                    s["signature"],
                    s["start_line"],
                    s["end_line"],
                    s["signature_tokens"],
                    s["body_tokens"],
                    s["parent"],
                    s["start_byte_column"],
                    s["end_byte_column"],
                )
                for s in store.symbols_for_path(path)
            )
        )
        # Sources may be None; repr keeps the order deterministic.
        edges[path] = tuple(
            sorted(
                (
                    (
                        e["source"],
                        e["kind"],
                        e["target"],
                        e["target_short"],
                        e["line"],
                        e["confidence"],
                    )
                    for e in store.edges_from(path)
                ),
                key=repr,
            )
        )
        lexical[path] = tuple(
            sorted(
                tuple(row)
                for row in store._db.execute(
                    "SELECT token, line FROM lexical WHERE path=?", (path,)
                ).fetchall()
            )
        )
        derived[path] = tuple(
            sorted(
                (
                    node["kind"],
                    node["identity"],
                    tuple(node["dependencies"]),
                    tuple(node["input_identities"]),
                )
                for node in store.derived_nodes(path)
            )
        )
    queries = {
        name: tuple(
            (row["path"], row["qualname"], row["start_line"], row["end_line"])
            for row in store.symbol(name)
        )
        for name in ("value", "public", "extra")
    }
    return {
        "paths": sorted(store.paths()),
        "files": files,
        "symbols": symbols,
        "edges": edges,
        "lexical": lexical,
        "derived": derived,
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
    steps: list[tuple[str, object, object, object]] = [
        ("initial", None, None, None),
        ("repeated", None, None, None),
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
    stale_coordinate = {**snapshot, "symbols": {"core.py": ()}}
    with pytest.raises(AssertionError, match="stale-coordinate"):
        _assert_index_parity(snapshot, stale_coordinate, step="stale-coordinate")
    stale_path = {**snapshot, "paths": ["core.py", "ghost.py"]}
    with pytest.raises(AssertionError, match="stale-path"):
        _assert_index_parity(snapshot, stale_path, step="stale-path")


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
