"""Largest callable spans are selected from eligible indexed declarations."""

import sys
from dataclasses import replace

import pytest
from test_repository_index_component import index as index

from hashmarks.codemap.derived import derive_file_nodes
from hashmarks.codemap.indexing_lifecycle import RepositoryIndex
from hashmarks.codemap.structural_locality_model import locality_target_parts
from hashmarks.records import EvidenceVisibility, ParsedArtifact, SymbolRecord


def test_navigation_targets_rank_visible_callables_before_limiting(
    index: RepositoryIndex,
) -> None:
    root = index.workspace
    (root / ".hashmarks-context.toml").write_text(
        '[[rule]]\npattern="hidden.py"\nvisibility="deny"\n'
        '[[rule]]\npattern="outline.py"\nvisibility="outline"\n'
    )
    for path in ("hidden.py", "outline.py"):
        (root / path).write_text("def restricted():\n" + "    pass\n" * 10)
    (root / "a.py").write_text("def small(): pass\n")
    (root / "b.py").write_text("def z():\n    pass\ndef a():\n    pass\n")
    (root / "c.py").write_text("def peer():\n    pass\n")
    (root / "z.py").write_text(
        "class Service:\n    def run(self):\n        value = 1\n        return value\n"
    )
    index.sync()

    ordered = [
        ("z.py", "Service.run"),
        ("b.py", "z"),
        ("b.py", "a"),
        ("c.py", "peer"),
        ("a.py", "small"),
    ]
    assert index.store.navigation_targets("", limit=2) == (5, ordered[:2])
    assert index.store.navigation_targets("", limit=10) == (5, ordered)


def test_navigation_scope_uses_literal_segments_and_exact_files(
    index: RepositoryIndex,
) -> None:
    for name in ("pkg_", "pkg_extra", "pkgX"):
        folder = index.workspace / name
        folder.mkdir()
        (folder / "main.py").write_text("def main(): pass\n")
    nested = index.workspace / "pkg_" / "nested"
    nested.mkdir()
    (nested / "worker.py").write_text("def work():\n    pass\n")
    index.sync()

    select = index.store.navigation_targets
    direct = ("pkg_/main.py", "main")
    assert select("pkg_", limit=2) == (2, [("pkg_/nested/worker.py", "work"), direct])
    assert select("pkg_/main.py", limit=2) == (1, [direct])
    assert select("pkg", limit=2) == (0, [])


@pytest.mark.parametrize("prefix", ["", "pkg", "pkg/many.py"])
def test_target_selection_qualifies_each_file_once_before_limiting(
    index: RepositoryIndex, prefix: str
) -> None:
    directory = index.workspace / "pkg"
    directory.mkdir()
    path = "pkg/many.py"
    (index.workspace / path).write_text(
        "".join(f"def item_{n}(): pass\n" for n in range(128))
        + "def longest():\n    value = 1\n    return value\n"
    )
    (directory / "empty.py").write_text("pass\n")
    index.sync()
    checked: list[str] = []

    def counted_strip(value: str) -> str:
        checked.append(value)
        return value.strip()

    index.store._db.create_function(
        "hashmarks_strip", 1, counted_strip, deterministic=True
    )
    assert index.store.navigation_targets(prefix, limit=1) == (129, [(path, "longest")])
    assert checked.count(path) == 1
    assert "pkg/empty.py" not in checked


def test_sparse_target_selection_skips_symbol_free_and_unrelated_members(
    index: RepositoryIndex,
) -> None:
    scope = "lib_é%'s"
    member = f"{scope}/target.py"
    directory = index.workspace / scope
    directory.mkdir()
    (index.workspace / member).write_text("def run(): pass\n")
    index.sync()

    def measure(prefix: str) -> int:
        ticks = 0

        def step() -> int:
            nonlocal ticks
            ticks += 1
            return 0

        index.store._db.set_progress_handler(step, 10)
        try:
            assert index.store.navigation_targets(prefix, limit=1) == (
                1,
                [(member, "run")],
            )
        finally:
            index.store._db.set_progress_handler(None, 0)
        return ticks

    root = measure("")
    scoped = measure(scope)
    for i in range(128):
        (directory / f"empty{i}.py").write_text("pass\n")
    index.sync()
    assert measure("") <= 2 * root + 2
    for neighbor in (scope + "-copy", scope + "0", "libXétwo's"):
        sibling = index.workspace / neighbor
        sibling.mkdir()
        (sibling / "busy.py").write_text(
            "".join(f"def other_{i}():\n    return {i}\n" for i in range(128))
        )
    index.sync()
    assert measure(scope) <= 2 * scoped + 2


def test_navigation_targets_reject_unaddressable_or_unparsed_spans(
    index: RepositoryIndex,
) -> None:
    # A provider may emit several declarations at the same source position.
    artifact = ParsedArtifact(
        artifact_key="fixture",
        file_digest="fixture",
        language="javascript",
        parser="fixture",
        full_tokens=10,
        outline="",
        symbols=tuple(
            SymbolRecord(name, name, "function", "", start, end, 1, 1)
            for name, start, end in (
                ("z", 1, 2),
                ("a", 1, 2),
                ("missing_start", 0, 10),
                ("inverted", 3, 2),
                ("", 1, 10),
                (" ambiguous", 1, 10),
            )
        ),
    )
    for path, member in (
        ("valid.js", artifact),
        ("bad::path.js", artifact),
        ("bad\\path.js", artifact),
        ("partial.js", replace(artifact, parse_error="incomplete")),
    ):
        index.store.set_file(
            path,
            member,
            nodes=derive_file_nodes(path, member),
            module_name=None,
            visibility=EvidenceVisibility.SOURCE,
        )

    assert index.store.navigation_targets("", limit=2) == (
        2,
        [("valid.js", "a"), ("valid.js", "z")],
    )


def test_automatic_selection_excludes_paths_and_names_changed_by_strip(
    index: RepositoryIndex,
) -> None:
    # Otherwise the longer declaration could be measured as its shorter sibling.
    spaces = tuple(filter(str.isspace, map(chr, range(sys.maxunicode + 1))))
    artifact = ParsedArtifact(
        artifact_key="fixture",
        file_digest="fixture",
        language="javascript",
        parser="fixture",
        full_tokens=10,
        outline="",
        symbols=(SymbolRecord("run", "run", "function", "", 1, 2, 1, 1),)
        + tuple(
            SymbolRecord("run", f"run{space}", "function", "", 1, 10, 1, 1)
            for space in spaces
        ),
    )
    index.store.set_file(
        "some file.js",
        artifact,
        nodes=derive_file_nodes("some file.js", artifact),
        module_name=None,
        visibility=EvidenceVisibility.SOURCE,
    )
    longer = replace(artifact, symbols=(replace(artifact.symbols[0], end_line=20),))
    for space in spaces:
        index.store.set_file(
            f"{space}some file.js",
            longer,
            nodes=derive_file_nodes(f"{space}some file.js", longer),
            module_name=None,
            visibility=EvidenceVisibility.SOURCE,
        )
    assert index.store.navigation_targets("", limit=1) == (1, [("some file.js", "run")])


@pytest.mark.parametrize("target", ["./ a.py::f", ".\\\u2002a.py::f", "a.py /::f"])
def test_explicit_target_rejects_whitespace_exposed_by_normalization(
    target: str,
) -> None:
    with pytest.raises(ValueError, match="surrounding whitespace"):
        locality_target_parts(target)
