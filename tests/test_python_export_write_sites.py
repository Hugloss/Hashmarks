"""Bounded export-site candidates must preserve canonical syntax authority."""

from __future__ import annotations

import ast
import gc
import weakref
from pathlib import Path
from typing import cast

import pytest

from hashmarks.codemap import python_exports as exports


def _module(source: str) -> ast.Module:
    # A sufficiently wide source exercises indexed admission, not only the
    # established small-module fallback. The padding has no cross-name writes.
    padding = "".join(f"unused_{index:03d} = {index}\n" for index in range(24))
    return ast.parse(padding + source + "\n" + padding)


@pytest.mark.parametrize(
    "source",
    [
        "def Public():\n    return 1",
        "Public = 1\ndef Public():\n    return 2",
        "from .first import Public\nfrom .second import Public",
        "from .first import *\nfrom .second import Public",
        "if CHECK:\n    from .first import *\nclass Public:\n    pass",
        "class Nested:\n    global Public\n    Public = 2",
        "class Nested:\n    def run(self):\n        global Public\n        Public = 2",
        "def use(value=(Public := 1)):\n    return value",
        "VALUE: int\nPublic: object\nPublic: object = 3",
        "from .other import Internal as Public\nPublic = 5",
        "try:\n    call()\nexcept Exception as Public:\n    pass",
        "match data:\n    case {'key': item, **Public}:\n        pass",
    ],
)
def test_indexed_lookup_matches_canonical_full_scan_at_every_line(
    source: str,
) -> None:
    tree = _module(source)
    indexed = exports.python_export_bindings(
        "/repo/synthetic.py", (1, 2, 3, 4, 5), tree
    )
    economy = indexed.write_site_economics()
    assert economy["indexed"] is True
    assert economy["statements"] == len(tree.body)
    assert cast("int", economy["write_sites"]) >= 0
    for name in ("Public", "unused_000", "unused_023", "Other", "*"):
        for before in (None, 1, 10, 25, 30, 200):
            observed = indexed.binding(name, before_line=before)
            expected = exports._export_binding(
                tree.body, name, before_line=before
            )
            assert observed == expected, (source, name, before)


def test_lookup_uses_only_admitted_write_sites(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tree = _module("from .other import *\nfrom .impl import Public")
    indexed = exports.python_export_bindings(
        "/repo/fast.py", (1, 2, 3, 4, 5), tree
    )
    before = exports._statement_export_binding
    observed: list[ast.stmt] = []

    def spy(
        statement: ast.stmt,
        name: str,
        writes: frozenset[str] | None = None,
    ) -> exports.PythonExportBinding | None:
        observed.append(statement)
        return before(statement, name, writes)

    monkeypatch.setattr(exports, "_statement_export_binding", spy)
    result = indexed.binding("Public")
    assert result.kind == "ambiguous"
    assert result.targets == (".other.Public", ".impl.Public")
    assert len(observed) == 2
    assert len(tree.body) > 40
    assert all(statement in tree.body for statement in observed)


def test_small_and_oversized_indexes_fall_back_to_full_scan() -> None:
    short = ast.parse("from .small import Public")
    short_index = exports.python_export_bindings(
        "/repo/short.py", (1, 2, 3, 4, 5), short
    )
    assert short_index.write_site_economics()["indexed"] is False
    assert short_index.binding("Public").targets == (".small.Public",)

    too_wide = ast.parse(
        "".join(f"name_{index:05d} = {index}\n" for index in range(4200))
    )
    large = exports.python_export_bindings(
        "/repo/wide.py", (1, 2, 3, 4, 5), too_wide
    )
    assert large.write_site_economics()["indexed"] is False
    assert large.binding("name_04199").kind == "local"
    assert large.binding("missing").kind == "unknown"


def test_revalidation_is_owned_by_snapshots_and_source_only_api() -> None:
    first_tree = _module("from .left import Public")
    first = exports.python_export_bindings(
        "/repo/mod.py", (1, 2, 3, 4, 5), first_tree
    )
    assert (
        exports.python_export_bindings("/repo/mod.py", (1, 2, 3, 4, 5), first_tree)
        is first
    )
    # A new content identity invalidates the reuse owner even for the same
    # tree. It does not publish fresh source authority from this syntax index.
    renewed = exports.python_export_bindings(
        "/repo/mod.py", (1, 2, 4, 4, 5), first_tree
    )
    assert renewed is not first

    standalone = ast.parse("class Public: pass")
    assert exports.python_export_binding(standalone, "Public") == ("local", [])
    declaration = standalone.body[0]
    assert isinstance(declaration, ast.ClassDef)
    declaration.name = "Other"
    assert exports.python_export_binding(standalone, "Public") == ("unknown", [])


def test_index_does_not_keep_evicted_module_alive(tmp_path: Path) -> None:
    tree = _module("class Public: pass")
    references = (weakref.ref(tree), weakref.ref(tree.body[0]))
    indexed = exports.python_export_bindings(
        str(tmp_path / "synthetic.py"), (1, 2, 3, 4, 5), tree
    )
    assert indexed.binding("Public").kind == "local"
    del indexed, tree
    gc.collect()
    assert all(reference() is None for reference in references)
