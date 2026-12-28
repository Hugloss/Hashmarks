from __future__ import annotations

from pathlib import Path

import pytest
from contract_assertions import assert_array, assert_object, assert_records

from hashmarks.cli import main
from hashmarks.codemap import CodeMap


def _package(root: Path) -> None:
    (root / "pkg").mkdir()
    (root / "pkg" / "__init__.py").write_text("", encoding="utf-8")


def test_cache_invalidation_resolves_local_alias_to_exact_owner(tmp_path: Path) -> None:
    _package(tmp_path)
    (tmp_path / "pkg" / "state.py").write_text(
        "CACHE = {}\nALIAS = CACHE\n\ndef reset():\n    ALIAS.clear()\n",
        encoding="utf-8",
    )
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        graph = codemap.ownership.cache_invalidation_graph()
    edge = next(
        e
        for e in assert_records(graph["edges"])
        if e["relation"] == "invalidates-cache"
    )
    assert graph["schema"] == "hashmarks.cache-invalidation-ownership.v1"
    assert edge["source"] == "invalidator:pkg/state.py:reset"
    assert edge["target"] == "cache:pkg/state.py:CACHE"
    assert edge["confidence"] == "local-owner"
    assert edge["method"] == "clear"
    assert edge["target"] not in assert_array(graph["unresolved_cache_owners"])


def test_cache_invalidation_resolves_imported_symbol_alias(tmp_path: Path) -> None:
    _package(tmp_path)
    (tmp_path / "pkg" / "state.py").write_text("CACHE = {}\n", encoding="utf-8")
    (tmp_path / "consumer.py").write_text(
        "from pkg.state import CACHE as STATE_CACHE\nLOCAL = STATE_CACHE\n\ndef invalidate():\n    LOCAL.clear()\n",
        encoding="utf-8",
    )
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        graph = codemap.ownership.cache_invalidation_graph(["consumer.py"])
    edge = assert_records(graph["edges"])[0]
    assert edge["source"] == "invalidator:consumer.py:invalidate"
    assert edge["target"] == "cache:pkg/state.py:CACHE"
    assert edge["confidence"] == "qualified-symbol-import"


def test_cache_invalidation_resolves_module_alias_without_same_name_guess(
    tmp_path: Path,
) -> None:
    _package(tmp_path)
    (tmp_path / "pkg" / "a.py").write_text("CACHE = {}\n", encoding="utf-8")
    (tmp_path / "pkg" / "b.py").write_text("CACHE = {}\n", encoding="utf-8")
    (tmp_path / "consumer.py").write_text(
        "import pkg.a as active_state\n\ndef reset():\n    active_state.CACHE.clear()\n",
        encoding="utf-8",
    )
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        graph = codemap.ownership.cache_invalidation_graph(["consumer.py"])
    assert len(assert_records(graph["edges"])) == 1
    edge = assert_records(graph["edges"])[0]
    assert edge["target"] == "cache:pkg/a.py:CACHE"
    assert edge["confidence"] == "qualified-module-import"
    assert "cache:pkg/b.py:CACHE" in assert_array(graph["unresolved_cache_owners"])


def test_cache_invalidation_resolves_relative_import(tmp_path: Path) -> None:
    _package(tmp_path)
    (tmp_path / "pkg" / "state.py").write_text("CACHE = {}\n", encoding="utf-8")
    (tmp_path / "pkg" / "consumer.py").write_text(
        "from .state import CACHE\n\ndef reset():\n    CACHE.clear()\n",
        encoding="utf-8",
    )
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        graph = codemap.ownership.cache_invalidation_graph(["pkg/consumer.py"])
    assert assert_records(graph["edges"])[0]["target"] == "cache:pkg/state.py:CACHE"


def test_cache_invalidation_does_not_attach_unqualified_same_name(
    tmp_path: Path,
) -> None:
    _package(tmp_path)
    (tmp_path / "pkg" / "state.py").write_text("CACHE = {}\n", encoding="utf-8")
    (tmp_path / "other.py").write_text(
        "def reset(CACHE):\n    CACHE.clear()\n",
        encoding="utf-8",
    )
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        graph = codemap.ownership.cache_invalidation_graph(["other.py"])
    assert assert_records(graph["edges"]) == []
    assert assert_object(graph["summary"])["owners_without_resolved_invalidator"] == 1


def test_cache_invalidation_resolves_decorator_cache_clear(tmp_path: Path) -> None:
    _package(tmp_path)
    (tmp_path / "pkg" / "memo.py").write_text(
        "from functools import lru_cache\n\n@lru_cache(maxsize=8)\ndef value(x):\n    return x\n",
        encoding="utf-8",
    )
    (tmp_path / "maintenance.py").write_text(
        "from pkg.memo import value\n\ndef reset():\n    value.cache_clear()\n",
        encoding="utf-8",
    )
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        graph = codemap.ownership.cache_invalidation_graph(["maintenance.py"])
    edge = assert_records(graph["edges"])[0]
    assert edge["target"] == "cache:pkg/memo.py:value"
    assert edge["method"] == "cache_clear"


def test_cli_cache_invalidation_ownership(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _package(tmp_path)
    (tmp_path / "pkg" / "state.py").write_text(
        "CACHE = {}\n\ndef reset():\n    CACHE.clear()\n", encoding="utf-8"
    )
    assert main(["map", "sync", "--workspace", str(tmp_path)]) == 0
    capsys.readouterr()
    assert (
        main(["map", "cache-invalidation-ownership", "--workspace", str(tmp_path)]) == 0
    )
    out = capsys.readouterr().out
    assert '"schema": "hashmarks.cache-invalidation-ownership.v1"' in out
    assert '"relation": "invalidates-cache"' in out


def test_cache_invalidation_imported_symbol_shadowed_by_parameter_is_not_authority(
    tmp_path: Path,
) -> None:
    _package(tmp_path)
    (tmp_path / "pkg" / "state.py").write_text("CACHE = {}\n", encoding="utf-8")
    (tmp_path / "consumer.py").write_text(
        "from pkg.state import CACHE\n\ndef reset(CACHE):\n    CACHE.clear()\n",
        encoding="utf-8",
    )
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        graph = codemap.ownership.cache_invalidation_graph(["consumer.py"])
    assert assert_records(graph["edges"]) == []


def test_cache_invalidation_module_alias_shadowed_by_local_is_not_authority(
    tmp_path: Path,
) -> None:
    _package(tmp_path)
    (tmp_path / "pkg" / "state.py").write_text("CACHE = {}\n", encoding="utf-8")
    (tmp_path / "consumer.py").write_text(
        "import pkg.state as state\n\ndef reset(other):\n    state = other\n    state.CACHE.clear()\n",
        encoding="utf-8",
    )
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        graph = codemap.ownership.cache_invalidation_graph(["consumer.py"])
    assert assert_records(graph["edges"]) == []


def test_cache_invalidation_function_local_alias_to_import_remains_resolvable(
    tmp_path: Path,
) -> None:
    _package(tmp_path)
    (tmp_path / "pkg" / "state.py").write_text("CACHE = {}\n", encoding="utf-8")
    (tmp_path / "consumer.py").write_text(
        "from pkg.state import CACHE\n\ndef reset():\n    local = CACHE\n    local.clear()\n",
        encoding="utf-8",
    )
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        graph = codemap.ownership.cache_invalidation_graph(["consumer.py"])
    assert assert_records(graph["edges"])[0]["target"] == "cache:pkg/state.py:CACHE"


@pytest.mark.parametrize(
    "receiver", ["get_service().state", "services[0].state", "state_copy"]
)
def test_unqualified_receiver_cannot_supply_a_module_alias(
    tmp_path: Path, receiver: str
) -> None:
    _package(tmp_path)
    (tmp_path / "pkg" / "state.py").write_text("CACHE = {}\n")
    (tmp_path / "consumer.py").write_text(
        f"import pkg.state as state\n\ndef reset():\n    {receiver}.CACHE.clear()\n"
    )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        graph = cm.ownership.cache_invalidation_graph(["consumer.py"])
    assert assert_records(graph["edges"]) == []
    assert "cache:pkg/state.py:CACHE" in assert_array(graph["unresolved_cache_owners"])


@pytest.mark.parametrize(
    "source",
    [
        "import pkg.state as state\nstate = make()\nstate.CACHE.clear()",
        "import pkg.state as state\nstate: object = make()\nstate.CACHE.clear()",
        "import pkg.state as active\npkg.state.CACHE.clear()",
        "import pkg.state as state\nfrom other import state\nstate.CACHE.clear()",
        "from pkg.state import CACHE\nimport other as CACHE\nCACHE.clear()",
        "import pkg.state as state\ndef reset():\n    from other import state\n    state.CACHE.clear()",
        "import pkg.state as state\nreset = lambda state: state.CACHE.clear()",
        "class Reset:\n    import pkg.state as state\n    def run(self): state.CACHE.clear()",
        "def first():\n    import pkg.state as state\ndef reset():\n    state.CACHE.clear()",
        "def first():\n    from pkg.state import CACHE\ndef reset():\n    CACHE.clear()",
    ],
)
def test_cache_invalidator_needs_a_live_import_in_its_own_scope(source: str) -> None:
    from hashmarks.codemap.cache_invalidation import analyze_python_cache_invalidators

    assert (
        analyze_python_cache_invalidators(
            path="consumer.py",
            source=source,
            current_module="consumer",
            current_package=None,
            cache_owners=[{"module": "pkg.state", "owner": "CACHE"}],
        )
        == ()
    )


def test_local_imports_do_not_overwrite_the_enclosing_cache_binding() -> None:
    from hashmarks.codemap.cache_invalidation import analyze_python_cache_invalidators

    rows = analyze_python_cache_invalidators(
        path="consumer.py",
        source="import pkg.state as state\ndef inner():\n    import pkg.alt as state\n    state.CACHE.clear()\nstate.CACHE.clear()",
        current_module="consumer",
        current_package=None,
        cache_owners=[
            {"module": module, "owner": "CACHE"} for module in ("pkg.state", "pkg.alt")
        ],
    )
    assert [(r.invalidator, r.target_module) for r in rows] == [
        ("inner", "pkg.alt"),
        ("<module>", "pkg.state"),
    ]


def test_cache_alias_keeps_the_import_it_was_assigned(tmp_path: Path) -> None:
    _package(tmp_path)
    for module in ("state", "alt"):
        (tmp_path / "pkg" / f"{module}.py").write_text("CACHE = {}\n")
    (tmp_path / "consumer.py").write_text(
        "import pkg.state as active\n"
        "saved = active\n"
        "import pkg.alt as active\n"
        "def reset_old(): saved.CACHE.clear()\n"
        "def reset_current(): active.CACHE.clear()\n"
    )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        graph = cm.ownership.cache_invalidation_graph(["consumer.py"])
    assert {
        edge["source"]: edge["target"] for edge in assert_records(graph["edges"])
    } == {
        "invalidator:consumer.py:reset_old": "cache:pkg/state.py:CACHE",
        "invalidator:consumer.py:reset_current": "cache:pkg/alt.py:CACHE",
    }
