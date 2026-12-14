from __future__ import annotations

import ast
import sys
from pathlib import Path
from textwrap import indent

import pytest

from hashmarks.codemap import CodeMap
from hashmarks.codemap.verification_defaults import VERIFICATION_RELEVANCE_DEFAULTS
from hashmarks.codemap.verification_file_reads import literal_repository_file_reads
from hashmarks.python_ast_cache import parse_python_ast

_TARGET = "docs/guide.md"
_READER = "tests/test_guide.py"
_PREFIX = "from pathlib import Path\nROOT = Path(__file__).resolve().parents[1]\n"
_READ = "(ROOT / 'docs/guide.md').read_text()"
_FINITE_BINDING = "documents = [ROOT / 'docs/other.md', ROOT / 'docs/guide.md']\n"
_FINITE_LOOP = "for document in documents:\n    assert document.read_text()"


def _source(body: str) -> str:
    return _PREFIX + "def test_commands():\n" + indent(body, "    ") + "\n"


@pytest.mark.parametrize(
    ("declarations", "receiver"),
    [
        ("", "P(__file__).with_name('thresholds.txt')"),
        ("", "P(__file__).resolve().with_name('thresholds.txt')"),
        ("", "P(__file__).parent / 'thresholds.txt'"),
        ("", "P(__file__).resolve().parent.parent / 'checks/thresholds.txt'"),
        ("HERE = P(__file__).parent", "HERE / 'thresholds.txt'"),
        ("INPUT = P(__file__).with_name('thresholds.txt')", "INPUT"),
        ("HERE = P(__file__).parent\nINPUT: P = HERE / 'thresholds.txt'", "INPUT"),
    ],
)
@pytest.mark.parametrize("tests_only", [False, True])
def test_module_relative_literal_read_reuses_exact_reader_location(
    declarations: str, receiver: str, tests_only: bool
) -> None:
    reader = "pkg/checks/test_settings.py"
    tree = ast.parse(
        "from pathlib import Path as P\n"
        + declarations
        + "\n"
        + f"def test_settings(): return ({receiver}).read_bytes()\n"
    )
    target = "pkg/checks/thresholds.txt"
    (read,) = literal_repository_file_reads(tree, reader, target, tests_only=tests_only)
    assert read["basis"] == "unshadowed-pathlib-literal-read"
    assert read["source_path"] == target
    assert read["test_symbol" if tests_only else "reader_symbol"] == "test_settings"
    assert (
        literal_repository_file_reads(
            tree, reader, "other/thresholds.txt", tests_only=tests_only
        )
        == []
    )


@pytest.mark.parametrize(
    "source",
    [
        "P = object()\nINPUT = P(__file__).with_name('thresholds.txt')\nINPUT.read_text()",
        "__file__ = 'another.py'\nP(__file__).with_name('thresholds.txt').read_text()",
        "from other import *\nP(__file__).with_name('thresholds.txt').read_text()",
        "P(__file__).with_name(filename).read_text()",
        "P(__file__).with_name('./thresholds.txt').read_text()",
        "P(__file__).with_name('thresholds.txt/').read_text()",
        "P(__file__).with_name('../checks/thresholds.txt').read_text()",
        r"P(__file__).with_name('thresholds.txt\x00').read_text()",
        "P(__file__).with_name('thresholds.txt', extra=True).read_text()",
        "P('another.py').with_name('thresholds.txt').read_text()",
        "P(__file__).resolve(strict=True).with_name('thresholds.txt').read_text()",
        "(P(__file__).parent.parent.parent / 'checks/thresholds.txt').read_text()",
        "(P(__file__).parent / filename / 'thresholds.txt').read_text()",
        "INPUT.read_text()\nINPUT = P(__file__).with_name('thresholds.txt')",
        "INPUT = P(__file__).with_name('thresholds.txt')\nINPUT = other\nINPUT.read_text()",
        "if cond:\n    INPUT = P(__file__).with_name('thresholds.txt')\nINPUT.read_text()",
        "def f():\n    INPUT = P(__file__).with_name('thresholds.txt')\nINPUT.read_text()",
    ],
)
def test_module_relative_reads_require_an_admitted_path_and_prior_bindings(
    source: str,
) -> None:
    imports = "from pathlib import Path as P\n"
    reader = "checks/reader.py"
    target = "checks/thresholds.txt"
    control = ast.parse(imports + "P(__file__).with_name('thresholds.txt').read_text()")
    assert (
        len(literal_repository_file_reads(control, reader, target, tests_only=False))
        == 1
    )
    assert (
        literal_repository_file_reads(
            ast.parse(imports + source), reader, target, tests_only=False
        )
        == []
    )


def test_module_alias_is_bound_before_a_module_relative_read() -> None:
    read = "files.Path(__file__).with_name('thresholds.txt').read_text()"
    imported = "import pathlib as files"
    reader = "checks/reader.py"
    target = "checks/thresholds.txt"
    before = ast.parse(read + "\n" + imported)
    after = ast.parse(imported + "\n" + read)
    assert literal_repository_file_reads(before, reader, target, tests_only=False) == []
    assert (
        len(literal_repository_file_reads(after, reader, target, tests_only=False)) == 1
    )


@pytest.mark.parametrize("tests_only", [True, False])
def test_deferred_function_can_read_an_initialized_module_root(
    tests_only: bool,
) -> None:
    source = (
        "early = (ROOT / 'docs/guide.md').read_bytes()\n"
        "def test_later():\n"
        "    return P(ROOT / 'docs/guide.md').read_bytes()\n"
        "from pathlib import Path as P\n"
        "ROOT = P(__file__).resolve().parents[1]\n"
    )
    (read,) = literal_repository_file_reads(
        ast.parse(source), _READER, _TARGET, tests_only=tests_only
    )
    assert (read["line"], read["test_symbol" if tests_only else "reader_symbol"]) == (
        3,
        "test_later",
    )


def test_late_module_resource_constant_does_not_bind_an_earlier_expression() -> None:
    source = (
        "from pathlib import Path\n"
        "def test_early(): return RULES.read_text()\n"
        "RULES = Path(__file__).with_name('rules.txt')\n"
        "def test_later(): return RULES.read_text()\n"
    )
    (read,) = literal_repository_file_reads(
        ast.parse(source), _READER, "tests/rules.txt"
    )
    assert read["test_symbol"] == "test_later"


@pytest.mark.parametrize(
    ("decorator", "expected"), [("", True), ("@provider()\n", False)]
)
def test_literal_file_reads_respect_nonunderscore_test_names_and_fixture_bindings(
    tmp_path: Path, decorator: str, expected: bool
) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / _TARGET).write_text("hello")
    (tmp_path / "tests").mkdir()
    (tmp_path / _READER).write_text(
        _PREFIX
        + "from pytest import fixture as provider\n"
        + decorator
        + "def testGuide():\n    "
        + _READ
        + "\n"
        + "def test_control(): pass\n"
    )
    with CodeMap(tmp_path) as native:
        native.index.sync()
        changed = native.verification.changed_set((_TARGET,))
    assert bool(changed["targets"]) is expected


@pytest.mark.parametrize(
    "body",
    [
        pytest.param("document = 'docs/guide.md'\nassert document", id="lexical-only"),
        pytest.param("Path = object()\n" + _READ, id="path-shadow"),
        pytest.param("ROOT = Path('/tmp')\n" + _READ, id="root-shadow"),
        pytest.param("__file__ = '/tmp/fake.py'\n" + _READ, id="file-shadow"),
        pytest.param(
            "try:\n    pass\nexcept ValueError as Path:\n    " + _READ,
            id="except-binding",
        ),
        pytest.param(
            "match object():\n    case ROOT:\n        " + _READ, id="match-binding"
        ),
        pytest.param("if 0:\n    " + _READ, id="false-zero"),
        pytest.param("if None:\n    " + _READ, id="false-none"),
        pytest.param("if '':\n    " + _READ, id="false-empty-string"),
        pytest.param(
            "from typing import TYPE_CHECKING as TC\nif TC:\n    " + _READ,
            id="type-alias",
        ),
        pytest.param("deferred = lambda: " + _READ, id="deferred-lambda"),
        pytest.param("return\n" + _READ, id="post-return"),
        pytest.param("(ROOT / '/docs/guide.md').read_text()", id="absolute"),
        pytest.param("(ROOT / '../docs/guide.md').read_text()", id="parent-escape"),
        pytest.param(
            "(ROOT / suffix / 'docs/guide.md').read_text()", id="dynamic-segment"
        ),
        pytest.param(
            "(prefix / ROOT / 'docs/guide.md').read_text()", id="unknown-prefix"
        ),
        pytest.param("Path('docs/guide.md').read_text()", id="cwd-dependent"),
        pytest.param(
            "(ROOT / r'docs\\guide.md').read_text()", id="backslash-semantics"
        ),
    ],
)
def test_unqualified_literal_reads_do_not_establish_verifier_ownership(
    body: str,
) -> None:
    baseline = literal_repository_file_reads(
        ast.parse(_source(_READ)), _READER, _TARGET
    )
    assert len(baseline) == 1 and baseline[0]["source_path"] == _TARGET
    assert (
        literal_repository_file_reads(ast.parse(_source(body)), _READER, _TARGET) == []
    )


@pytest.mark.parametrize(
    ("header", "value", "expected"),
    [
        ("", f"data: str = {_READ}", True),
        ("from __future__ import annotations\n", f"data: str = {_READ}", True),
        ("", f"data: {_READ} = 1", sys.version_info < (3, 14)),
        ("from __future__ import annotations\n", f"data: {_READ} = 1", False),
    ],
)
def test_module_reads_distinguish_initializers_from_deferred_annotations(
    header: str, value: str, expected: bool
) -> None:
    source = header + _PREFIX + value + "\n"
    reads = literal_repository_file_reads(
        parse_python_ast(source), _READER, _TARGET, tests_only=False
    )
    assert bool(reads) is expected


@pytest.mark.parametrize("annotated", [False, True])
@pytest.mark.parametrize(
    "body",
    [
        pytest.param(
            _FINITE_BINDING + "alias = documents\nalias.clear()\n" + _FINITE_LOOP,
            id="mutated-list-alias",
        ),
        pytest.param(
            _FINITE_BINDING + "documents[1] = ROOT / 'docs/other.md'\n" + _FINITE_LOOP,
            id="mutated-list-member",
        ),
        pytest.param(
            _FINITE_BINDING + "mutate(documents)\n" + _FINITE_LOOP,
            id="escaped-list",
        ),
        pytest.param(
            _FINITE_BINDING
            + "for document in documents:\n"
            + "    document = ROOT / 'docs/other.md'\n"
            + "    assert document.read_text()",
            id="rebound-loop-target",
        ),
        pytest.param(
            "ROOT = Path('/tmp')\n" + _FINITE_BINDING + _FINITE_LOOP,
            id="shadowed-root",
        ),
        pytest.param(
            "documents = [ROOT / 'docs/guide.md', caller_path]\n" + _FINITE_LOOP,
            id="dynamic-member",
        ),
        pytest.param(
            "documents = [ROOT / name for name in ['docs/guide.md']]\n" + _FINITE_LOOP,
            id="comprehension",
        ),
        pytest.param(
            _FINITE_LOOP + "\n" + _FINITE_BINDING,
            id="read-before-collection-binding",
        ),
        pytest.param(
            "documents = [ROOT / 'docs/guide.md', ROOT / 'docs/other.md']\n"
            "for document in documents:\n    pass\n"
            "assert document.read_text()",
            id="target-escapes-loop",
        ),
        pytest.param(
            _FINITE_BINDING + _FINITE_LOOP + "\n    return",
            id="return-before-later-member",
        ),
        pytest.param(
            _FINITE_BINDING + _FINITE_LOOP + "\n    break",
            id="break-before-later-member",
        ),
        pytest.param(
            _FINITE_BINDING
            + "for document in documents:\n"
            + "    continue\n    assert document.read_text()",
            id="continue-before-read",
        ),
        pytest.param(
            _FINITE_BINDING + _FINITE_LOOP + "\n    raise RuntimeError()",
            id="raise-before-later-member",
        ),
        pytest.param(
            _FINITE_BINDING + _FINITE_LOOP + "\n    assert False",
            id="assert-before-later-member",
        ),
        pytest.param(
            "for document in []:\n    assert " + _READ,
            id="empty-iteration",
        ),
        pytest.param(
            "documents = ["
            + ", ".join(
                ["ROOT / 'docs/guide.md'"]
                + [
                    f"ROOT / 'docs/member-{index}.md'"
                    for index in range(
                        VERIFICATION_RELEVANCE_DEFAULTS.literal_file_read_sites
                    )
                ]
            )
            + "]\n"
            + _FINITE_LOOP,
            id="collection-bound",
        ),
    ],
)
def test_unqualified_finite_iteration_does_not_establish_file_read(
    body: str, annotated: bool
) -> None:
    binding = _FINITE_BINDING
    if annotated:
        binding = binding.replace("documents =", "documents: list[Path] =")
        body = body.replace("documents =", "documents: list[Path] =")
    baseline = literal_repository_file_reads(
        parse_python_ast(_source(binding + _FINITE_LOOP)), _READER, _TARGET
    )
    assert len(baseline) == 1 and baseline[0]["source_path"] == _TARGET
    assert (
        literal_repository_file_reads(parse_python_ast(_source(body)), _READER, _TARGET)
        == []
    )


@pytest.mark.parametrize("tests_only", [True, False])
def test_module_iteration_does_not_bind_a_deferred_function_reader(
    tests_only: bool,
) -> None:
    baseline = literal_repository_file_reads(
        ast.parse(_source(_FINITE_BINDING + _FINITE_LOOP)),
        _READER,
        _TARGET,
        tests_only=tests_only,
    )
    assert len(baseline) == 1 and baseline[0]["source_path"] == _TARGET
    source = (
        _PREFIX
        + "for document in (ROOT / 'docs/guide.md', ROOT / 'docs/other.md'):\n"
        + "    def test_commands():\n"
        + "        return document.read_text()\n"
    )
    assert (
        literal_repository_file_reads(
            ast.parse(source), _READER, _TARGET, tests_only=tests_only
        )
        == []
    )


@pytest.mark.parametrize("tests_only", [True, False])
def test_iteration_does_not_bind_a_deferred_generator_reader(
    tests_only: bool,
) -> None:
    baseline = literal_repository_file_reads(
        ast.parse(_source(_FINITE_BINDING + _FINITE_LOOP)),
        _READER,
        _TARGET,
        tests_only=tests_only,
    )
    assert len(baseline) == 1 and baseline[0]["source_path"] == _TARGET
    body = (
        "documents = [ROOT / 'docs/guide.md', ROOT / 'docs/other.md']\n"
        "for document in documents:\n"
        "    pending = (document.read_text() for _ in (0,))\n"
        "assert next(pending)\n"
    )
    assert (
        literal_repository_file_reads(
            ast.parse(_source(body)), _READER, _TARGET, tests_only=tests_only
        )
        == []
    )


def _document_owner(graph: dict[str, object]) -> bool:
    owners = graph["verification_owners"]
    assert isinstance(owners, list)
    return any(
        isinstance(row, dict)
        and row.get("path") == _READER
        and row.get("covers_edit_candidates") == [_TARGET]
        for row in owners
    )


def test_warm_repository_pathlib_shadow_revokes_structural_file_read(
    tmp_path: Path,
) -> None:
    document = tmp_path / _TARGET
    document.parent.mkdir()
    document.write_text("# Repository guide\n")
    reader = tmp_path / _READER
    reader.parent.mkdir()
    reader.write_text(_source(_READ))
    with CodeMap(tmp_path) as codemap:
        codemap.index.sync()
        assert _document_owner(
            codemap.tasks.verification_ownership_graph("Verify docs/guide.md")
        )
        (tmp_path / "pathlib.py").write_text("class Path:\n    pass\n")
        codemap.index.sync()
        assert not _document_owner(
            codemap.tasks.verification_ownership_graph("Verify docs/guide.md")
        )
