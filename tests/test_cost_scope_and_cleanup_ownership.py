"""D1/D3 ownership decisions: distinct cost scopes, distinct cleanups.

Each observe_*_costs owns its own typed totals and ContextVar. The
set/reset idiom restores the enclosing value on nesting and exceptions.
CodeMap and WorktreeOverlay each close exactly the resources they own;
RepositoryIdentity closes its lazily acquired resources in dependency order.
"""

from __future__ import annotations

import shutil
from contextlib import nullcontext
from contextvars import Context, ContextVar
from pathlib import Path
from typing import TYPE_CHECKING, TypeVar

import pytest

from hashmarks.codemap import CodeMap, worktree_overlay
from hashmarks.codemap import python_binding_scope as scope_module
from hashmarks.codemap import python_call_bindings as call_module
from hashmarks.codemap import reconciliation_costs as reconciliation_module
from hashmarks.codemap.worktree_overlay import WorktreeOverlay
from hashmarks.identity import RepositoryIdentity

if TYPE_CHECKING:
    from collections.abc import Callable
    from contextlib import AbstractContextManager


_Costs = TypeVar("_Costs")


def _nested_restores(
    observe: Callable[[], AbstractContextManager[_Costs]],
    current: ContextVar[_Costs | None],
) -> None:
    with observe() as outer:
        assert current.get() is outer
        assert Context().run(current.get) is None
        with observe() as inner:
            assert inner is not outer
            assert current.get() is inner
        assert current.get() is outer
        with pytest.raises(RuntimeError, match="boom"):
            with observe():
                raise RuntimeError("boom")
        assert current.get() is outer
    assert current.get() is None


def test_call_cost_scope_restores_on_nesting_and_exceptions() -> None:
    _nested_restores(call_module.observe_call_costs, call_module._call_costs)


def test_scope_cost_scope_restores_on_nesting_and_exceptions() -> None:
    _nested_restores(scope_module.observe_scope_costs, scope_module._scope_costs)


def test_reconciliation_cost_scope_restores_on_nesting_and_exceptions() -> None:
    _nested_restores(
        reconciliation_module.observe_reconciliation_costs,
        reconciliation_module.current_reconciliation_costs,
    )


@pytest.mark.parametrize("fail", [False, True])
def test_codemap_close_is_idempotent_after_context_exit(
    tmp_path: Path, fail: bool
) -> None:
    (tmp_path / "a.py").write_text("def alpha():\n    return 1\n")
    codemap = CodeMap(tmp_path)
    with pytest.raises(RuntimeError, match="caller failed") if fail else nullcontext():
        with codemap:
            codemap.index.sync()
            if fail:
                raise RuntimeError("caller failed")
    codemap.close()  # Second close must not raise or double-release resources.


@pytest.mark.parametrize("fail", [False, True])
def test_overlay_close_is_idempotent_after_context_exit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fail: bool
) -> None:
    monkeypatch.setattr(
        worktree_overlay, "default_runtime_dir", lambda _: tmp_path / "runtime"
    )
    base = tmp_path / "base"
    base.mkdir()
    (base / "a.py").write_text("def alpha():\n    return 1\n")
    worktree = tmp_path / "worker"
    shutil.copytree(base, worktree)
    with CodeMap(base) as codemap:
        codemap.index.sync()
        overlay = WorktreeOverlay(
            codemap.index,
            codemap.search,
            codemap.reads,
            worktree,
            worker_id="agent-a",
            artifact_db=codemap.index.artifact_db_path,
        )
        with (
            pytest.raises(RuntimeError, match="caller failed")
            if fail
            else nullcontext()
        ):
            with overlay:
                overlay.sync(["a.py"])
                if fail:
                    raise RuntimeError("caller failed")
        overlay.close()
        assert codemap.store.symbol("alpha")


def test_identity_releases_its_owned_resources_once_on_exception(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    identity = RepositoryIdentity(tmp_path, mode="local")
    order: list[str] = []
    with pytest.raises(RuntimeError, match="caller failed"):
        with identity:
            engine = identity._local()
            codemap = identity.code_map()
            close_map, close_engine = codemap.close, engine.close

            def release_map() -> None:
                order.append("map")
                close_map()

            def release_engine() -> None:
                order.append("engine")
                close_engine()

            monkeypatch.setattr(codemap, "close", release_map)
            monkeypatch.setattr(engine, "close", release_engine)
            raise RuntimeError("caller failed")
    identity.close()
    assert order == ["map", "engine"]
