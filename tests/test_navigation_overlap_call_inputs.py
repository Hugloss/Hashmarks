"""Overlap and caller analysis share a sample boundary and exact source evidence."""

from __future__ import annotations

import re
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_object
from test_structural_locality import _codemap, _write

from hashmarks.codemap import CodeMap, navigation_overlap, python_call_bindings
from hashmarks.codemap.python_binding_scope import observe_scope_costs
from hashmarks.codemap.python_bindings import PythonBindings
from hashmarks.python_ast_cache import (
    clear_ast_cache,
    parse_python_ast,
    read_python_source,
)

_TARGET = "src/a.py::Writer.save"


def _fixture(root: Path) -> None:
    _write(
        root,
        "src/a.py",
        "class Writer:\n    def save(self):\n        value = 42\n        return value\n",
    )
    for path, name in (
        ("src/b.py", "first"),
        ("src/c.py", "second"),
        ("other.py", "outside"),
    ):
        _write(
            root,
            path,
            f"def {name}(client): return client.save()\n" + "# padding\n" * 30,
        )


def _accepted(report: dict[str, object]) -> dict[str, object]:
    return assert_object(assert_object(report["diagnostics"])["accepted_read"])


@pytest.mark.parametrize("explicit", [False, True])
@pytest.mark.parametrize("preview", [None, "wide"])
def test_only_sampled_callers_keep_whole_trees(
    tmp_path: Path, explicit: bool, preview: str | None
) -> None:
    _fixture(tmp_path)

    def profile(enabled: bool) -> dict[str, object]:
        with _codemap(tmp_path) as cm:
            cm.index.sync()
            clear_ast_cache()
            python_call_bindings._call_facts.cache_clear()
            store = cm.store
            with (
                patch.object(
                    store, "navigation_files", wraps=store.navigation_files
                ) as selection,
                nullcontext()
                if enabled
                else patch.object(store, "retained_python_artifact", return_value=None),
            ):
                report = cm.structure.navigation_profile(
                    [_TARGET] if explicit else None,
                    path=None if explicit else "src",
                    limit=None if explicit else 1,
                    overlap=True,
                    overlap_file_limit=2,
                    overlap_preview=preview,
                    result_mode="diagnostics",
                )
            if explicit:
                selection.assert_not_called()
            else:
                selection.assert_called_once_with("src", limit=3)
            return report

    actual = profile(True)
    previous = profile(False)
    assert actual["profile"] == previous["profile"]
    left, right = _accepted(previous), _accepted(actual)
    for k in ("digests", "checks"):
        assert (
            assert_object(left["reconciliation"])[k]
            == assert_object(right["reconciliation"])[k]
        )
    inputs = assert_object(assert_object(right["python_parsing"])["inputs"])
    assert inputs["function_proofs"] == {"parameter": 3 if explicit else 2}
    assert assert_object(inputs["full_after_proof"])["misses"] == 0


def test_local_owner_and_same_size_change_outside_overlap_sample(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "a.py",
        "class Writer:\n    def save(self):\n        x = 1\n        y = 2\n        return x+y\n",
    )
    text = (
        "def run():\n    client = factory()\n    return client.save()\n"
        + "# padding\n" * 30
    )
    _write(tmp_path, "b.py", text)

    def measure(cm: CodeMap, limit: int) -> dict[str, object]:
        return cm.structure.navigation_profile(
            path=".",
            limit=1,
            overlap=True,
            overlap_file_limit=limit,
            result_mode="diagnostics",
        )

    with _codemap(tmp_path) as cm:
        cm.index.sync()
        clear_ast_cache()
        first = measure(cm, 2)
        inputs = assert_object(
            assert_object(_accepted(first)["python_parsing"])["inputs"]
        )
        assert "overlap_sample" in assert_object(inputs["local_binding_fallbacks"])
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        clear_ast_cache()
        first = measure(cm, 1)
        inputs = assert_object(
            assert_object(_accepted(first)["python_parsing"])["inputs"]
        )
        assert inputs["function_proofs"] == {"local_binding": 1}
        _write(tmp_path, "b.py", text.replace("client =", "unused ="))
        changed = measure(cm, 1)
        assert not _accepted(changed)["targets_reused"]
        assert changed["profile"] != first["profile"]
    with _codemap(tmp_path) as fresh:
        assert changed["profile"] == fresh.structure.navigation_profile(
            path=".", limit=1, overlap=True, overlap_file_limit=1
        )


@pytest.mark.parametrize("ending", [b"\n", b"\r", b"\r\n"])
def test_line_index_is_lazy_and_preserves_utf8_byte_coordinates(ending: bytes) -> None:
    raw = ending.join(["π = 3".encode(), b"# comment", "result = π".encode(), b""])
    tree = parse_python_ast(raw)
    with observe_scope_costs() as costs:
        bindings = PythonBindings(tree, raw)
        assert bindings.range(tree) == {"start_byte": 0, "end_byte": len(raw)}
        assert costs.line_indexes == 0
        assert bindings.lines == [0, *(m.end() for m in re.finditer(rb"\r\n?|\n", raw))]
        span = bindings.range(tree.body[1])
        assert raw[span["start_byte"] : span["end_byte"]] == "result = π".encode()
        assert costs.line_indexes == 1 and costs.line_bytes == len(raw)
        assert costs.universal_indexes == int(b"\r" in ending)


def test_unparsed_receiver_does_not_replace_a_complete_handoff(tmp_path: Path) -> None:
    for filename in ("first.py", "second.py"):
        _write(tmp_path, filename, "def run(client): return client.save()\n")
    first = read_python_source(tmp_path / "first.py")
    second = read_python_source(tmp_path / "second.py")
    tree = first.parsed.tree
    routed = navigation_overlap._sample_sources(
        {"first.py": first, "second.py": second},
        {"sample.py": {"language": "python", "file_digest": first.file_digest}},
        {"first.py": first.file_digest, "second.py": second.file_digest},
    )
    assert routed["sample.py"].parsed.tree is tree
    assert "parsed" not in vars(second)
