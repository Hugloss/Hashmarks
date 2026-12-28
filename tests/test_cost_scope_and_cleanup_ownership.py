"""D1/D3 ownership decisions: distinct cost scopes, distinct cleanups.

Each observe_*_costs owns its own typed totals and ContextVar; the
set/reset idiom restores the enclosing value on nesting and exceptions.
CodeMap and WorktreeOverlay each close exactly the resources they own;
IdentityClient owns no disposable resource and has no close.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from hashmarks.codemap import CodeMap
from hashmarks.codemap import python_binding_scope as scope_module
from hashmarks.codemap import python_call_bindings as call_module
from hashmarks.codemap import reconciliation_costs as reconciliation_module
from hashmarks.codemap.worktree_overlay import WorktreeOverlay

if TYPE_CHECKING:
    from collections.abc import Iterator
    from contextlib import AbstractContextManager


def _nested_restores(
    observe: object,
    current: object,
) -> None:
    with observe() as outer:  # type: ignore[operator]
        assert current.get() is outer  # type: ignore[attr-defined]
        with observe() as inner:  # type: ignore[operator]
            assert current.get() is inner  # type: ignore[attr-defined]
        assert current.get() is outer  # type: ignore[attr-defined]
        with pytest.raises(RuntimeError, match="boom"):
            with observe():  # type: ignore[operator]
                raise RuntimeError("boom")
        assert current.get() is outer  # type: ignore[attr-defined]
    assert current.get() is None  # type: ignore[attr-defined]


def test_call_cost_scope_restores_on_nesting_and_exceptions() -> None:
    _nested_restores(call_module.observe_call_costs, call_module._call_costs)


def test_scope_cost_scope_restores_on_nesting_and_exceptions() -> None:
    _nested_restores(scope_module.observe_scope_costs, scope_module._scope_costs)


def test_reconciliation_cost_scope_restores_on_nesting_and_exceptions() -> None:
    _nested_restores(
        reconciliation_module.observe_reconciliation_costs,
        reconciliation_module.current_reconciliation_costs,
    )


def test_codemap_close_is_idempotent_after_context_exit(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("def alpha():\n    return 1\n")
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
    codemap.close()  # Second close must not raise or double-release resources.


def test_overlay_close_is_idempotent_after_context_exit(tmp_path: Path) -> None:
    base = tmp_path / "base"
    base.mkdir()
    (base / "a.py").write_text("def alpha():\n    return 1\n")
    worktree = tmp_path / "worker"
    shutil.copytree(base, worktree)
    with CodeMap(base) as codemap:
        codemap.index.sync()
        with WorktreeOverlay(
            codemap.index,
            codemap.search,
            codemap.reads,
            worktree,
            worker_id="agent-a",
            artifact_db=codemap.index.artifact_db_path,
        ) as overlay:
            overlay.sync(["a.py"])
        overlay.close()
