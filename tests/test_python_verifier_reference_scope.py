"""Python verifier selection retains the lexical binding and enclosing test."""

from __future__ import annotations

import sys
from pathlib import Path
from textwrap import indent

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks import CodeMap
from hashmarks.codemap.query_router import normalize_task_query
from hashmarks.codemap.verification_relevance_model import VerificationRequest


def _repository(root: Path, test: str) -> CodeMap:
    (root / "tests").mkdir()
    (root / "owner.py").write_text("def calculate_tax(): return 2\n")
    (root / "other.py").write_text("def calculate_tax(): return 3\n")
    (root / "tests/test_amounts.py").write_text(test)
    return CodeMap(root)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (
            "def helper():\n    from owner import calculate_tax as len\n"
            "def test_amount(): assert len([1]) == 1\n",
            False,
        ),
        (
            "from owner import calculate_tax\n"
            "def identity(calculate_tax): return calculate_tax\n"
            "def test_amount(): assert calculate_tax() == 2\n",
            True,
        ),
        (
            "def helper():\n    from owner import calculate_tax as amount\n"
            "def test_amount():\n    from other import calculate_tax as amount\n"
            "    assert amount() == 3\n",
            False,
        ),
    ],
)
def test_changed_set_qualifies_each_python_use_in_its_own_scope(
    tmp_path: Path, source: str, expected: bool
) -> None:
    with _repository(tmp_path, source) as repository:
        repository.index.sync()
        changed = repository.verification.changed_set(["owner.py"])
    assert bool(changed["targets"]) is expected
    assert changed["negative_evidence_admissible"] is False


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (
            "from owner import calculate_tax\n"
            "def testAmount(): assert calculate_tax() == 2\n",
            "testAmount",
        ),
        (
            "from owner import calculate_tax\nimport pytest\n"
            "@pytest.fixture\ndef test_amount(): return calculate_tax()\n"
            "def test_other(): assert True\n",
            None,
        ),
        (
            "from owner import calculate_tax\n"
            "def test_calculate_tax(): assert True\n"
            "def test_charges(): assert calculate_tax() == 2\n",
            "test_charges",
        ),
        (
            "import owner as amounts\n"
            "def test_calculate_tax(): assert True\n"
            "async def test_charges(): assert amounts.calculate_tax() == 2\n",
            "test_charges",
        ),
        (
            "from owner import calculate_tax\n"
            "class TestProduct:\n    def test_calculate_tax(self): assert calculate_tax() == 2\n",
            None,
        ),
        (
            "from owner import calculate_tax\n"
            "def charged(): return calculate_tax()\n"
            "def test_calculate_tax(): assert charged() == 2\n",
            None,
        ),
        (
            "from owner import calculate_tax\n"
            "def test_charges(): assert calculate_tax() == 2\n"
            "def test_charges(): assert True\n",
            None,
        ),
    ],
)
def test_task_packet_narrows_to_a_source_witnessed_test_node(
    tmp_path: Path, source: str, expected: str | None
) -> None:
    with _repository(tmp_path, source) as repository:
        repository.index.sync()
        verify = repository.tasks.evidence("Change calculate_tax in owner.py")[
            "verification"
        ]
    selected = assert_object(verify["relevance"]["selected"])
    assert selected["direct_reference"] is True
    assert selected["test_symbol"] == expected
    assert assert_object(verify["selected"])["qualname"] == expected
    plan = assert_object(verify["plan"])
    assert plan["test_symbol"] == expected
    assert plan["scope"] == ("test-node" if expected else "test-file")


def test_method_reference_ignores_use_of_a_same_named_free_function(
    tmp_path: Path,
) -> None:
    with _repository(
        tmp_path,
        "from owner import calculate_tax, Amounts\n"
        "def test_calculate_tax(): assert calculate_tax() == 9\n"
        "def test_charges(): assert Amounts.calculate_tax(None) == 2\n",
    ) as repository:
        (tmp_path / "owner.py").write_text(
            "def calculate_tax(): return 9\n"
            "class Amounts:\n    def calculate_tax(self): return 2\n"
        )
        repository.index.sync()
        with repository.reads.session() as session:
            relevance = repository.verification.for_owner(
                VerificationRequest(
                    session,
                    normalize_task_query("calculate_tax"),
                    "nominated",
                    {
                        "path": "owner.py",
                        "name": "calculate_tax",
                        "qualname": "Amounts.calculate_tax",
                    },
                    None,
                    (),
                )
            )
    assert assert_object(relevance["selected"])["test_symbol"] == "test_charges"


@pytest.mark.parametrize(
    ("prefix", "guard", "body_has_use", "direct"),
    [
        (
            "from typing import TYPE_CHECKING as static_only\n",
            "static_only",
            True,
            False,
        ),
        ("import typing as hints\n", "not hints.TYPE_CHECKING", False, False),
        (
            "from typing import TYPE_CHECKING as static_only\n",
            "not static_only",
            True,
            True,
        ),
        ("TYPE_CHECKING = True\n", "TYPE_CHECKING", True, True),
        ("class Flags:\n    TYPE_CHECKING = True\n", "Flags.TYPE_CHECKING", True, True),
        (
            "import typing as hints\nhints.TYPE_CHECKING = True\n",
            "hints.TYPE_CHECKING",
            True,
            True,
        ),
        ("", "True", False, False),
    ],
)
def test_only_qualified_typing_guard_removes_a_test_reference(
    tmp_path: Path, prefix: str, guard: str, body_has_use: bool, direct: bool
) -> None:
    use = "assert calculate_tax() == 2"
    source = (
        "from owner import calculate_tax\n"
        + prefix
        + f"def test_amount():\n    if {guard}: {use if body_has_use else 'pass'}\n"
        f"    else: {'pass' if body_has_use else use}\n"
    )
    with _repository(tmp_path, source) as repository:
        repository.index.sync()
        evidence = repository.tasks.verification_relevance(
            "Change calculate_tax in owner.py"
        )
        changed = repository.verification.changed_set(["owner.py"])
    row = next(
        row for row in evidence["candidates"] if row["path"] == "tests/test_amounts.py"
    )
    assert row.get("direct_reference") is direct
    assert bool(changed["targets"]) is direct
    assert changed["negative_evidence_admissible"] is False


def test_shadowed_type_checking_parameter_preserves_sibling_test_identity(
    tmp_path: Path,
) -> None:
    with _repository(
        tmp_path,
        "from typing import TYPE_CHECKING\nfrom owner import calculate_tax\n"
        "def test_type_only():\n    if TYPE_CHECKING: assert calculate_tax() == 9\n"
        "def test_charges(TYPE_CHECKING):\n    if TYPE_CHECKING: assert calculate_tax() == 2\n",
    ) as repository:
        repository.index.sync()
        evidence = repository.tasks.verification_relevance(
            "Change calculate_tax in owner.py"
        )
    assert assert_object(evidence["selected"])["test_symbol"] == "test_charges"


def test_repository_typing_module_withdraws_external_guard_semantics(
    tmp_path: Path,
) -> None:
    with _repository(
        tmp_path,
        "from typing import TYPE_CHECKING as flag\nfrom owner import calculate_tax\n"
        "def test_charges():\n    if flag: assert calculate_tax() == 2\n",
    ) as repository:
        repository.index.sync()
        assert repository.verification.changed_set(["owner.py"])["targets"] == []
        local = tmp_path / "typing.py"
        local.write_text("TYPE_CHECKING = True\n")
        repository.index.sync()
        changed = repository.verification.changed_set(["owner.py"])
        local.unlink()
        repository.index.sync()
        assert repository.verification.changed_set(["owner.py"])["targets"] == []
    change = assert_records(changed["changes"])[0]
    relation = assert_records(change["relationships"])[0]
    assert relation["relation_kind"] == "direct-reference"
    assert "typing.py" in {
        row["path"] for row in assert_records(relation["supporting_source_members"])
    }
    assert changed["negative_evidence_admissible"] is False


def test_local_annotation_call_syntax_does_not_displace_a_real_verifier(
    tmp_path: Path,
) -> None:
    with _repository(
        tmp_path,
        "from owner import calculate_tax\n"
        "def test_calculate_tax():\n    preview: calculate_tax()\n    assert True\n"
        "def test_charges(): assert calculate_tax() == 2\n",
    ) as repository:
        repository.index.sync()
        packet = repository.tasks.evidence("Change calculate_tax in owner.py")
    assert (
        assert_object(packet["verification"]["plan"])["test_symbol"] == "test_charges"
    )


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("preview: calculate_tax()", False),
        ("preview: calculate_tax() = 2", False),
        ("preview: int = calculate_tax()", True),
        ("calculate_tax().value: int", True),
    ],
)
def test_verification_distinguishes_local_annotation_from_evaluated_expressions(
    tmp_path: Path, body: str, expected: bool
) -> None:
    with _repository(
        tmp_path,
        "from owner import calculate_tax\ndef test_charges():\n    " + body + "\n",
    ) as repository:
        repository.index.sync()
        packet = repository.verification.changed_set(["owner.py"])
    relevance = assert_object(assert_records(packet["changes"])[0]["relevance"])
    candidate = assert_records(relevance["candidates"])[0]
    assert bool(packet["targets"]) is expected
    assert candidate["reference_strength"] == (
        "reachable-symbol-use" if expected else "reachable-import"
    )
    assert packet["negative_evidence_admissible"] is False


def test_indexed_calls_and_annotation_evidence_agree_with_verification(
    tmp_path: Path,
) -> None:
    test_path = "tests/test_amounts.py"
    with _repository(
        tmp_path,
        "from owner import calculate_tax\n"
        "def test_calculate_tax():\n    preview: calculate_tax()\n    assert True\n"
        "def test_charges():\n    value: int = calculate_tax()\n"
        "def test_target():\n    calculate_tax().amount: int\n",
    ) as repository:
        repository.index.sync()
        reverse = repository.structure.locality("owner.py::calculate_tax", max_depth=0)
        callers = assert_records(assert_records(reverse["nodes"])[0]["exact_callers"])
        assert {(row["source"], row["line"]) for row in callers} == {
            ("test_charges", 6),
            ("test_target", 8),
        }
        for name, lines in (
            ("test_calculate_tax", []),
            ("test_charges", [6]),
            ("test_target", [8]),
        ):
            forward = repository.structure.locality(f"{test_path}::{name}", max_depth=1)
            assert [
                (row["resolved_symbol_id"], row["line"])
                for row in assert_records(forward["edges"])
            ] == [("owner.py::calculate_tax", line) for line in lines]
        deps = repository.relationships.deps("test_calculate_tax")
    assert [
        (row["kind"], row["confidence"])
        for row in assert_records(deps["edges"])
        if row["source"] == "test_calculate_tax" and row["target"] == "calculate_tax"
    ] == [("attribute-type", "annotation")]


@pytest.mark.parametrize("future_import", [True, False])
def test_verifier_and_call_graph_follow_module_annotation_semantics(
    tmp_path: Path, future_import: bool
) -> None:
    header = '"""Example module."""\n'
    if future_import:
        header += (
            "from __future__ import division\nfrom __future__ import annotations\n"
        )
    source = (
        header + "from owner import calculate_tax\n"
        "tag: calculate_tax()\n"
        "class Value:\n    amount: calculate_tax()\n"
        "def test_types(value: calculate_tax()) -> calculate_tax():\n"
        "    async def inner(*args: calculate_tax(), **kwargs: calculate_tax()) -> calculate_tax(): pass\n"
        "    assert True\n"
    )
    with _repository(tmp_path, source) as repository:
        repository.index.sync()
        targets = repository.verification.changed_set(["owner.py"])
        reverse = repository.structure.locality("owner.py::calculate_tax", max_depth=0)
        inner = repository.relationships.deps("test_types.inner")
        cls = repository.relationships.deps("Value")
        outer = repository.structure.locality(
            "tests/test_amounts.py::test_types", max_depth=1
        )
    eager = not future_import and sys.version_info < (3, 14)
    callers = assert_records(assert_records(reverse["nodes"])[0]["exact_callers"])
    if eager:
        assert {None, "test_types"} <= {r["source"] for r in callers}
    else:
        assert callers == []
    class_edges = {
        r["kind"]
        for r in assert_records(cls["edges"])
        if r["source"] == "Value" and r["target"] == "calculate_tax"
    }
    assert class_edges == ({"call", "attribute-type"} if eager else {"attribute-type"})
    assert bool(outer["edges"]) is eager
    assert bool(targets["targets"]) is eager
    assert targets["negative_evidence_admissible"] is False
    assert {
        row["kind"]
        for row in assert_records(inner["edges"])
        if row["source"] == "test_types.inner"
        and row["target"] == "calculate_tax"
        and row["confidence"] == "annotation"
    } == {"parameter-type", "return-type"}


def test_postponement_preserves_decorators_defaults_and_initializers(
    tmp_path: Path,
) -> None:
    with _repository(
        tmp_path,
        "from __future__ import annotations\nfrom owner import calculate_tax\n"
        "def keep(value): return lambda f: f\n"
        "def test_amount():\n"
        "    @keep(calculate_tax())\n"
        "    def local(\n"
        "        amount: calculate_tax() =\n"
        "            calculate_tax(),\n"
        "        *, fee=calculate_tax(),\n"
        "    ) -> calculate_tax(): pass\n"
        "    result: calculate_tax() = calculate_tax()\n",
    ) as repository:
        repository.index.sync()
        relevance = repository.tasks.verification_relevance(
            "Change calculate_tax in owner.py"
        )
        reverse = repository.structure.locality("owner.py::calculate_tax", max_depth=0)
        forward = repository.structure.locality(
            "tests/test_amounts.py::test_amount", max_depth=1
        )
    assert assert_object(relevance["selected"])["test_symbol"] == "test_amount"
    callers = assert_records(assert_records(reverse["nodes"])[0]["exact_callers"])
    assert [row["source"] for row in callers] == ["test_amount"]
    assert {
        row["line"]
        for row in assert_records(forward["edges"])
        if row["resolved_symbol_id"] == "owner.py::calculate_tax"
    } == {5, 8, 9, 11}


@pytest.mark.skipif(
    sys.version_info < (3, 12), reason="Native PEP 695 grammar required"
)
@pytest.mark.parametrize(
    "declaration",
    [
        "def local[T: calculate_tax()](): pass",
        "async def local[T: (str, calculate_tax())](): pass",
        "class View[T: calculate_tax()]: pass",
        "type Alias[T: calculate_tax()] = list[T]",
        "type Alias = calculate_tax()",
        pytest.param(
            "def local[T = calculate_tax()](): pass",
            marks=pytest.mark.skipif(
                sys.version_info < (3, 13), reason="PEP 696 default"
            ),
        ),
    ],
)
def test_lazy_type_declaration_is_not_an_immediate_verifier_call(
    tmp_path: Path, declaration: str
) -> None:
    source = (
        "from owner import calculate_tax\ndef test_amount():\n    "
        + declaration
        + "\n    assert True\n"
    )
    with _repository(tmp_path, source) as repository:
        repository.index.sync()
        changed = repository.verification.changed_set(["owner.py"])
        forward = repository.structure.locality(
            "tests/test_amounts.py::test_amount", max_depth=1
        )
        reverse = repository.structure.locality("owner.py::calculate_tax", max_depth=0)
        deps = repository.relationships.deps("test_amount")
    assert forward["edges"] == []
    assert assert_records(reverse["nodes"])[0]["exact_callers"] == []
    assert not any(row["kind"] == "call" for row in assert_records(deps["edges"]))
    candidate = assert_records(
        assert_object(assert_records(changed["changes"])[0]["relevance"])["candidates"]
    )[0]
    assert candidate["reference_strength"] == "reachable-import"
    assert changed["targets"] == []
    assert changed["negative_evidence_admissible"] is False


@pytest.mark.skipif(
    sys.version_info < (3, 12), reason="Native PEP 695 grammar required"
)
def test_generic_defaults_bases_and_alias_declarations_keep_their_evidence(
    tmp_path: Path,
) -> None:
    with _repository(
        tmp_path,
        "from owner import calculate_tax\n"
        "type Amount = calculate_tax()\n"
        "def test_amount():\n"
        "    def local[\n"
        "        T: calculate_tax(),\n"
        "    ](value=calculate_tax()): pass\n"
        "    class View[\n"
        "        T: calculate_tax(),\n"
        "    ](calculate_tax()): pass\n",
    ) as repository:
        (tmp_path / "owner.py").write_text("def calculate_tax(): return object\n")
        repository.index.sync()
        target = repository.structure.locality(
            "tests/test_amounts.py::test_amount", max_depth=1
        )
        changed = repository.verification.changed_set(["owner.py"])
        outline = repository.source.outline("tests/test_amounts.py")
    assert [
        (r["resolved_symbol_id"], r["line"]) for r in assert_records(target["edges"])
    ] == [("owner.py::calculate_tax", 6), ("owner.py::calculate_tax", 9)]
    assert [row["path"] for row in assert_records(changed["targets"])] == [
        "tests/test_amounts.py"
    ]
    assert ("Amount", "type") in {
        (row["qualname"], row["kind"]) for row in assert_records(outline["symbols"])
    }


@pytest.mark.parametrize(
    ("expression", "observed"),
    [
        ("(calculate_tax() for _ in (1,))", False),
        ("lambda: calculate_tax()", False),
        ("assert (calculate_tax() for _ in (1,)), calculate_tax()", False),
        ("assert lambda: calculate_tax()", False),
        ("(item for item in (calculate_tax() for _ in (1,)))", False),
        ("lambda callback=(lambda: calculate_tax()): callback", False),
        ("(item for item in calculate_tax())", True),
        ("lambda *, value=calculate_tax(): value", True),
        ("(lambda: calculate_tax())()", True),
        ("list(calculate_tax() for _ in (1,))", True),
        ("[calculate_tax() for _ in (1,)]", True),
        ("callback = lambda: calculate_tax()\n    assert callback() == (1, 2)", True),
        (
            "checks = (calculate_tax() for _ in (1,))\n    assert next(checks) == (1, 2)",
            True,
        ),
    ],
)
def test_discarded_and_consumed_python_expressions(
    tmp_path: Path, expression: str, observed: bool
) -> None:
    test_path = "tests/test_amounts.py"
    source = (
        "from owner import calculate_tax\ndef test_amount():\n    " + expression + "\n"
    )
    with _repository(tmp_path, source) as repository:
        (tmp_path / "owner.py").write_text("def calculate_tax(): return (1, 2)\n")
        repository.index.sync()
        changed = repository.verification.changed_set(["owner.py"])
        locality = repository.structure.locality("owner.py::calculate_tax", max_depth=0)
        forward = repository.structure.locality(
            f"{test_path}::test_amount", max_depth=1
        )
    relevance = assert_object(assert_records(changed["changes"])[0]["relevance"])
    candidate = assert_records(relevance["candidates"])[0]
    assert candidate["reference_strength"] == (
        "reachable-symbol-use" if observed else "reachable-import"
    )
    assert candidate["direct_reference"] is observed
    assert bool(changed["targets"]) is observed
    assert changed["negative_evidence_admissible"] is False
    callers = assert_records(assert_records(locality["nodes"])[0]["exact_callers"])
    assert [(row["path"], row["source"]) for row in callers] == (
        [(test_path, "test_amount")] if observed else []
    )
    assert (
        any(
            row["resolved_symbol_id"] == "owner.py::calculate_tax"
            for row in assert_records(forward["edges"])
        )
        is observed
    )


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("[calculate_tax() for _ in [1, 2]]", "test_charges"),
        ("{calculate_tax() for _ in (1, 2)}", "test_charges"),
        ("{index: calculate_tax() for index in {1, 2}}", "test_charges"),
        ("[[calculate_tax() for _ in (1,)] for _ in (1,)]", "test_charges"),
        ("[calculate_tax() for _ in ()]", None),
        ("[calculate_tax() for left, right in (1,)]", None),
        ("[calculate_tax() for _ in (1,) if visible]", None),
        ("(calculate_tax() for _ in (1,))", None),
        ("lambda: [calculate_tax() for _ in (1,)]", None),
        ("([calculate_tax() for _ in (1,)] for _ in (1,))", None),
    ],
)
def test_only_qualified_eager_comprehension_uses_narrow_the_test_node(
    tmp_path: Path, expression: str, expected: str | None
) -> None:
    source = (
        "from owner import calculate_tax\n"
        "def test_calculate_tax(): assert True\n"
        "def test_charges():\n    observed = " + expression + "\n"
    )
    with _repository(tmp_path, source) as repository:
        repository.index.sync()
        packet = repository.tasks.evidence("Change calculate_tax in owner.py")
    verify = packet["verification"]
    assert assert_object(verify["plan"])["test_symbol"] == expected
    assert assert_object(verify["relevance"]["selected"])["test_symbol"] == expected


@pytest.mark.parametrize("generator", [False, True])
def test_outermost_iterable_retains_its_import_despite_a_shadowed_body(
    tmp_path: Path, generator: bool
) -> None:
    delimiters = ("(", ")") if generator else ("[", "]")
    source = (
        "from owner import calculate_tax\n"
        f"def test_charges():\n    values = {delimiters[0]}\n"
        "        calculate_tax()\n"
        "        for calculate_tax in calculate_tax()\n"
        f"    {delimiters[1]}\n"
    )
    with _repository(tmp_path, source) as repository:
        (tmp_path / "owner.py").write_text("def calculate_tax(): return (lambda: 1,)\n")
        repository.index.sync()
        changed = repository.verification.changed_set(["owner.py"])
        forward = repository.structure.locality(
            "tests/test_amounts.py::test_charges", max_depth=1
        )
    candidate = assert_records(
        assert_object(assert_records(changed["changes"])[0]["relevance"])["candidates"]
    )[0]
    assert candidate["direct_reference"] is True
    assert candidate["test_symbol"] == "test_charges"
    assert {
        (r["line"], r["resolved_symbol_id"]) for r in assert_records(forward["edges"])
    } == {(4, None), (5, "owner.py::calculate_tax")}


def test_only_a_shadowed_comprehension_name_cannot_supply_a_verifier(
    tmp_path: Path,
) -> None:
    with _repository(
        tmp_path,
        "from owner import calculate_tax\n"
        "def test_charges(): assert [calculate_tax for calculate_tax in (1,)] == [1]\n",
    ) as repository:
        repository.index.sync()
        changed = repository.verification.changed_set(["owner.py"])
    candidate = assert_records(
        assert_object(assert_records(changed["changes"])[0]["relevance"])["candidates"]
    )[0]
    assert candidate["reference_strength"] == "reachable-import"
    assert candidate["direct_reference"] is False
    assert changed["targets"] == []
    assert changed["negative_evidence_admissible"] is False


@pytest.mark.parametrize(
    ("declaration", "expected"),
    [
        ("def quoted(value=calculate_tax): pass", "test_charges"),
        ("@calculate_tax\n    def quoted(): pass", "test_charges"),
        ("class Example(calculate_tax()): pass", "test_charges"),
        (
            "class Example:\n        def quote(self, *, value=calculate_tax()): pass",
            "test_charges",
        ),
        (
            "class Example:\n        @calculate_tax\n        async def quote(self): pass",
            "test_charges",
        ),
        ("class Example:\n        class Nested(calculate_tax()): pass", "test_charges"),
        ("class Example:\n        def quote(self): return calculate_tax()", None),
        (
            "def helper():\n        class Example:\n            mark = calculate_tax()",
            None,
        ),
        ("class Example(metaclass=type):\n        mark = calculate_tax()", None),
    ],
)
def test_nested_definition_headers_retain_the_qualified_test_witness(
    tmp_path: Path, declaration: str, expected: str | None
) -> None:
    source = (
        "from owner import calculate_tax\n"
        "def test_calculate_tax(): assert True\n"
        "def test_charges():\n    " + declaration + "\n"
    )
    with _repository(tmp_path, source) as repository:
        (tmp_path / "owner.py").write_text(
            "def calculate_tax(value=None): return object if value is None else value\n"
        )
        repository.index.sync()
        packet = repository.tasks.evidence("Change calculate_tax in owner.py")
        changed = repository.verification.changed_set(["owner.py"])
    verify = packet["verification"]
    row = assert_object(verify["relevance"]["selected"])
    assert row["direct_reference"] is True
    assert row["test_symbol"] == expected
    assert assert_object(verify["plan"])["scope"] == (
        "test-node" if expected else "test-file"
    )
    assert assert_object(verify["plan"])["test_symbol"] == expected
    change = assert_records(changed["changes"])[0]
    candidate = assert_records(assert_object(change["relevance"])["candidates"])[0]
    assert candidate["test_symbol"] == expected
    assert [r["path"] for r in assert_records(changed["targets"])] == [
        "tests/test_amounts.py"
    ]


def test_class_namespace_shadow_keeps_a_method_header_from_becoming_a_witness(
    tmp_path: Path,
) -> None:
    with _repository(
        tmp_path,
        "from owner import calculate_tax\n"
        "def test_charges():\n"
        "    class Example:\n"
        "        calculate_tax = lambda: 5\n"
        "        def quote(self, value=calculate_tax()): pass\n",
    ) as repository:
        repository.index.sync()
        changed = repository.verification.changed_set(["owner.py"])
    candidate = assert_records(
        assert_object(assert_records(changed["changes"])[0]["relevance"])["candidates"]
    )[0]
    assert candidate["direct_reference"] is False
    assert changed["targets"] == []
    assert changed["negative_evidence_admissible"] is False


@pytest.mark.parametrize(
    "body",
    [
        "return\n    calculate_tax()",
        "raise RuntimeError()\n    calculate_tax()",
        "assert not True\n    calculate_tax()",
        "for item in (1,):\n        break\n        calculate_tax()",
        "for item in (1,):\n        continue\n        calculate_tax()",
    ],
)
def test_dead_use_after_a_direct_exit_cannot_supply_a_verifier(
    tmp_path: Path, body: str
) -> None:
    with _repository(
        tmp_path,
        "from owner import calculate_tax\n"
        "def test_calculate_tax():\n    " + body + "\n",
    ) as repository:
        active = "tests/test_live.py"
        (tmp_path / active).write_text(
            "from owner import calculate_tax\ndef test_charges(): return calculate_tax()\n"
        )
        repository.index.sync()
        changed = repository.verification.changed_set(["owner.py"])
        packet = repository.tasks.evidence("Change calculate_tax in owner.py")
        callers = repository.structure.locality("owner.py::calculate_tax", max_depth=0)
    rows = {
        row["path"]: row for row in packet["verification"]["relevance"]["candidates"]
    }
    dead = rows["tests/test_amounts.py"]
    assert dead.get("reference_strength") == "reachable-import"
    assert dead.get("direct_reference") is False
    assert dead.get("test_symbol") is None
    assert rows[active].get("test_symbol") == "test_charges"
    assert [r["path"] for r in assert_records(changed["targets"])] == [active]
    assert (
        assert_object(packet["verification"]["plan"])["test_symbol"] == "test_charges"
    )
    assert changed["negative_evidence_admissible"] is False
    # Static source navigation still exposes both authored call sites.
    assert {
        r["source"]
        for r in assert_records(assert_records(callers["nodes"])[0]["exact_callers"])
    } == {"test_calculate_tax", "test_charges"}


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("assert False\nUSE", False),
        ("assert not True\nUSE", False),
        ("assert False and flag\nUSE", False),
        ("assert True\nUSE", True),
        ("assert flag\nUSE", True),
        ("try: assert not True\nexcept AssertionError: pass\nelse: USE", False),
        ("try: assert False and flag\nexcept* AssertionError: pass\nelse: USE", False),
        ("try: assert True\nexcept AssertionError: pass\nelse: USE", True),
        ("try: assert flag\nexcept AssertionError: pass\nelse: USE", True),
        ("try: assert False\nexcept AssertionError: USE", True),
        ("try: assert False\nfinally: USE", True),
        ("try: assert False\nexcept AssertionError: pass\nUSE", True),
        ("try: assert False\nexcept AssertionError: raise\nUSE", False),
        ("if flag: assert False\nelse: raise ValueError\nUSE", False),
        ("if flag: assert False\nUSE", True),
        ("assert not True, USE", True),
        ("assert True, USE", False),
        ("assert flag, USE", True),
        ("assert False, (lambda: USE)", False),
        ("assert False, (lambda default=USE: default)", True),
        ("assert False, (USE for value in (1,))", False),
        ("assert False, (value for value in USE)", True),
    ],
)
def test_assertion_exit_agrees_for_imported_references_and_literal_reads(
    tmp_path: Path, body: str, expected: bool
) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/guide.md").write_text("# Guide\n")
    use = "(calculate_tax(), (ROOT / 'docs/guide.md').read_text())"
    test = (
        "from pathlib import Path\nfrom owner import calculate_tax\n"
        "ROOT = Path(__file__).resolve().parents[1]\n"
        "def test_amount(flag):\n" + indent(body.replace("USE", use), "    ") + "\n"
    )
    with _repository(tmp_path, test) as repository:
        repository.index.sync()
        for target in ("owner.py", "docs/guide.md"):
            changed = repository.verification.changed_set([target])
            assert [row["path"] for row in assert_records(changed["targets"])] == (
                ["tests/test_amounts.py"] if expected else []
            ), target
            assert changed["negative_evidence_admissible"] is False
            assert changed["execution_authority"] == "external"


@pytest.mark.parametrize(
    "body",
    [
        "return calculate_tax()",
        "raise RuntimeError(calculate_tax())",
        "raise RuntimeError() from calculate_tax()",
        "if flag:\n        return\n    calculate_tax()",
        "if flag:\n        raise RuntimeError()\n    else:\n        calculate_tax()",
        "try:\n        raise RuntimeError()\n    except RuntimeError:\n        calculate_tax()",
        "try:\n        return\n    finally:\n        calculate_tax()",
        "def helper():\n        return\n    calculate_tax()",
        "while calculate_tax():\n        break",
        "for _ in (calculate_tax(),):\n        continue",
        "for _ in (1,):\n        if flag: break\n        calculate_tax()",
        "for _ in (1,):\n        continue\n    for _ in (1,):\n        calculate_tax()",
        "for _ in flag:\n        break\n    else:\n        calculate_tax()",
        "for _ in (1,):\n        try: continue\n        finally: calculate_tax()",
        "for _ in (1,):\n        for inner in (1,): break\n        calculate_tax()",
    ],
)
def test_direct_exit_keeps_evaluated_operands_and_independent_suites(
    tmp_path: Path, body: str
) -> None:
    with _repository(
        tmp_path,
        "from owner import calculate_tax\ndef test_amount(flag):\n    " + body + "\n",
    ) as repository:
        repository.index.sync()
        relevance = repository.tasks.verification_relevance(
            "Change calculate_tax in owner.py"
        )
    selected = assert_object(relevance["selected"])
    assert selected["direct_reference"] is True
    assert selected["test_symbol"] == "test_amount"


@pytest.mark.parametrize(
    "body",
    [
        "return; calculate_tax()",
        "if flag:\n        return\n        calculate_tax()",
        "try:\n        pass\n    finally:\n        return\n        calculate_tax()",
        "try:\n        raise RuntimeError()\n    except RuntimeError:\n        raise\n        calculate_tax()",
        "for item in (1,):\n        return\n        calculate_tax()",
        "while flag:\n        break; calculate_tax()",
        "for item in (1,):\n        if flag:\n            continue\n            calculate_tax()",
        "return\n    def helper(value=calculate_tax()): pass",
        "calculate_tax()\n    return\n    calculate_tax = lambda: 2",
    ],
)
def test_exit_preserves_suite_and_lexical_binding_boundaries(
    tmp_path: Path, body: str
) -> None:
    with _repository(
        tmp_path,
        "from owner import calculate_tax\ndef test_amount(flag):\n    " + body + "\n",
    ) as repository:
        repository.index.sync()
        changed = repository.verification.changed_set(["owner.py"])
    assert changed["targets"] == []
    assert changed["negative_evidence_admissible"] is False


def test_import_after_direct_return_retains_its_dead_syntax(tmp_path: Path) -> None:
    with _repository(
        tmp_path,
        "def test_amount():\n    return\n    from owner import calculate_tax\n    calculate_tax()\n",
    ) as repository:
        repository.index.sync()
        changed = repository.verification.changed_set(["owner.py"])
    relevance = assert_object(assert_records(changed["changes"])[0]["relevance"])
    row = assert_records(relevance["candidates"])[0]
    assert row["syntactic_reference"] is True
    assert row["reference_strength"] == "statically-dead"
    assert row["direct_reference"] is False
    assert changed["targets"] == []


@pytest.mark.parametrize(
    "dead", ["False and calculate_tax()", "True or calculate_tax()"]
)
def test_literal_short_circuit_cannot_nominate_a_decoy_test(
    tmp_path: Path, dead: str
) -> None:
    with _repository(
        tmp_path,
        "from owner import calculate_tax\ndef test_calculate_tax():\n    result = "
        + dead
        + "\n",
    ) as repository:
        live = "tests/test_live.py"
        (tmp_path / live).write_text(
            "from owner import calculate_tax\ndef test_charges(): assert calculate_tax() == 2\n"
        )
        repository.index.sync()
        packet = repository.tasks.evidence("Change calculate_tax in owner.py")
        changed = repository.verification.changed_set(["owner.py"])
        callers = repository.structure.locality("owner.py::calculate_tax", max_depth=0)
    verify = packet["verification"]
    row = next(
        r
        for r in verify["relevance"]["candidates"]
        if r["path"] == "tests/test_amounts.py"
    )
    assert (
        row.get("reference_strength") == "reachable-import"
        and row.get("direct_reference") is False
    )
    assert row.get("test_symbol") is None
    assert assert_object(verify["plan"])["test_symbol"] == "test_charges"
    assert [r["path"] for r in assert_records(changed["targets"])] == [live]
    assert changed["negative_evidence_admissible"] is False
    assert {
        r["source"]
        for r in assert_records(assert_records(callers["nodes"])[0]["exact_callers"])
    } == {"test_charges", "test_calculate_tax"}


@pytest.mark.parametrize(
    ("expression", "direct"),
    [
        ("flag and False and calculate_tax()", False),
        ("flag or not False or calculate_tax()", False),
        ("None and calculate_tax()", False),
        ("'always' or calculate_tax()", False),
        ("flag and calculate_tax() and False", True),
        ("flag or calculate_tax() or True", True),
        ("True and calculate_tax()", True),
        ("False or calculate_tax()", True),
        ("(False and unknown()) or calculate_tax()", True),
    ],
)
def test_boolean_operands_keep_possible_uses_in_evaluation_order(
    tmp_path: Path, expression: str, direct: bool
) -> None:
    with _repository(
        tmp_path,
        "from owner import calculate_tax\ndef test_amount(flag): return "
        + expression
        + "\n",
    ) as repository:
        repository.index.sync()
        changed = repository.verification.changed_set(["owner.py"])
    assert bool(changed["targets"]) is direct
    assert changed["negative_evidence_admissible"] is False


@pytest.mark.parametrize(
    "expression", ["calculate_tax() if False else 1", "1 if True else calculate_tax()"]
)
def test_inactive_conditional_arm_cannot_become_a_selected_test(
    tmp_path: Path, expression: str
) -> None:
    with _repository(
        tmp_path,
        "from owner import calculate_tax\ndef test_calculate_tax():\n    value = "
        + expression
        + "\n",
    ) as repository:
        live = "tests/test_live.py"
        (tmp_path / live).write_text(
            "from owner import calculate_tax\ndef test_charges(): assert calculate_tax() == 2\n"
        )
        repository.index.sync()
        verify = repository.tasks.evidence("Change calculate_tax in owner.py")[
            "verification"
        ]
        changed = repository.verification.changed_set(["owner.py"])
        callers = repository.structure.locality("owner.py::calculate_tax", max_depth=0)
    decoy = next(
        r
        for r in verify["relevance"]["candidates"]
        if r["path"] == "tests/test_amounts.py"
    )
    assert decoy.get("reference_strength") == "reachable-import"
    assert decoy.get("test_symbol") is None
    assert assert_object(verify["plan"])["test_symbol"] == "test_charges"
    assert [r["path"] for r in assert_records(changed["targets"])] == [live]
    assert changed["negative_evidence_admissible"] is False
    assert {
        r["source"]
        for r in assert_records(assert_records(callers["nodes"])[0]["exact_callers"])
    } == {"test_charges", "test_calculate_tax"}


@pytest.mark.parametrize(
    ("expression", "direct"),
    [
        ("1 if calculate_tax() else 2", True),
        ("calculate_tax() if flag else None", True),
        ("None if flag else calculate_tax()", True),
        ("calculate_tax() if not False else None", True),
        ("calculate_tax() if None else 2", False),
        ("None if 'present' else calculate_tax()", False),
        ("calculate_tax() if only_types else None", False),
        ("None if not only_types else calculate_tax()", False),
        ("None if only_types else calculate_tax()", True),
        ("(calculate_tax() if False else None) if flag else None", False),
    ],
)
def test_conditional_expression_uses_qualified_test_and_arms(
    tmp_path: Path, expression: str, direct: bool
) -> None:
    source = (
        "from typing import TYPE_CHECKING as only_types\nfrom owner import calculate_tax\ndef test_value(flag): return "
        + expression
        + "\n"
    )
    with _repository(tmp_path, source) as repository:
        repository.index.sync()
        changed = repository.verification.changed_set(["owner.py"])
    row = assert_records(
        assert_object(assert_records(changed["changes"])[0]["relevance"])["candidates"]
    )[0]
    assert row["direct_reference"] is direct
    assert bool(changed["targets"]) is direct
    assert changed["negative_evidence_admissible"] is False


def test_empty_for_body_cannot_displace_a_verifier_in_loop_else(tmp_path: Path) -> None:
    with _repository(
        tmp_path,
        "from owner import calculate_tax\n"
        "def test_calculate_tax():\n    for item in []:\n        assert calculate_tax() == item\n",
    ) as repository:
        live = "tests/test_live.py"
        (tmp_path / live).write_text(
            "from owner import calculate_tax\ndef test_amount():\n"
            "    for item in ():\n        pass\n    else:\n        assert calculate_tax() == 2\n"
        )
        repository.index.sync()
        packet = repository.tasks.evidence("Change calculate_tax in owner.py")
        changed = repository.verification.changed_set(["owner.py"])
        calls = repository.structure.locality("owner.py::calculate_tax", max_depth=0)
    verification = packet["verification"]
    dead = next(
        r
        for r in verification["relevance"]["candidates"]
        if r["path"] == "tests/test_amounts.py"
    )
    assert dead.get("reference_strength") == "reachable-import"
    assert dead.get("direct_reference") is False
    assert dead.get("test_symbol") is None
    assert assert_object(verification["plan"])["test_symbol"] == "test_amount"
    assert [r["path"] for r in assert_records(changed["targets"])] == [live]
    assert changed["negative_evidence_admissible"] is False
    assert {
        r["source"]
        for r in assert_records(assert_records(calls["nodes"])[0]["exact_callers"])
    } == {"test_amount", "test_calculate_tax"}


@pytest.mark.parametrize(
    ("body", "direct"),
    [
        ("for item in {}: calculate_tax()", False),
        ("for item in '': calculate_tax()", False),
        ("for item in b'': calculate_tax()", False),
        ("for calculate_tax().item in (): pass", False),
        ("for item in (): pass\n    calculate_tax()", True),
        ("for item in [calculate_tax()]: pass", True),
        ("for item in [*items]: calculate_tax()", True),
        ("for item in (1,): calculate_tax()", True),
        ("for item in items: calculate_tax()", True),
        ("for calculate_tax in (): pass\n    calculate_tax()", False),
    ],
)
def test_empty_for_preserves_eager_headers_bindings_and_possible_iterations(
    tmp_path: Path, body: str, direct: bool
) -> None:
    with _repository(
        tmp_path,
        "from owner import calculate_tax\ndef test_amount(items):\n    " + body + "\n",
    ) as repository:
        repository.index.sync()
        changed = repository.verification.changed_set(["owner.py"])
    assert bool(changed["targets"]) is direct
    assert changed["negative_evidence_admissible"] is False


@pytest.mark.parametrize(
    ("body", "reachable"),
    [
        ("for _ in (): pass\n    else: return\n    OBSERVE", False),
        ("for _ in []: pass\n    else: raise ValueError\n    OBSERVE", False),
        (
            "try:\n        for _ in (): pass\n        else: return\n        OBSERVE\n    finally: pass",
            False,
        ),
        (
            "try:\n        for _ in (): pass\n        else: raise ValueError\n        OBSERVE\n    except ValueError: pass",
            False,
        ),
        (
            "try:\n        for _ in (): pass\n        else: return\n    finally: OBSERVE",
            True,
        ),
        (
            "try:\n        for _ in (): pass\n        else: raise ValueError\n    except ValueError: OBSERVE",
            True,
        ),
        (
            "try:\n        for _ in (): pass\n        else: raise ValueError\n    except ValueError: pass\n    OBSERVE",
            True,
        ),
        ("for _ in (): pass\n    else:\n        if flag: return\n    OBSERVE", True),
        ("for _ in rows: break\n    else: return\n    OBSERVE", True),
        ("for _ in (): pass\n    else: return OBSERVE", True),
    ],
)
def test_empty_loop_else_exit_affects_only_the_surrounding_suite(
    tmp_path: Path, body: str, reachable: bool
) -> None:
    uses = "(calculate_tax(), (ROOT / 'docs/guide.md').read_text())"
    source = (
        "from pathlib import Path\nfrom owner import calculate_tax\n"
        "ROOT = Path(__file__).resolve().parents[1]\n"
        "def test_amount(flag, rows):\n    " + body.replace("OBSERVE", uses) + "\n"
    )
    with _repository(tmp_path, source) as repository:
        (tmp_path / "docs").mkdir()
        (tmp_path / "docs/guide.md").write_text("example")
        repository.index.sync()
        for path in ("owner.py", "docs/guide.md"):
            changed = repository.verification.changed_set([path])
            assert bool(changed["targets"]) is reachable, path
            assert changed["negative_evidence_admissible"] is False
        verify = repository.tasks.evidence("Change calculate_tax in owner.py")[
            "verification"
        ]
        assert assert_object(verify["plan"]).get("test_symbol") == (
            "test_amount" if reachable else None
        )


def test_literal_while_condition_cannot_select_inactive_body_or_else(
    tmp_path: Path,
) -> None:
    with _repository(
        tmp_path,
        "from owner import calculate_tax\n"
        "def test_calculate_tax():\n"
        "    while False: calculate_tax()\n"
        "    while True: break\n"
        "    else: calculate_tax()\n",
    ) as repository:
        active = "tests/test_live.py"
        (tmp_path / active).write_text(
            "from owner import calculate_tax\ndef test_amount():\n"
            "    while not True: pass\n    else: assert calculate_tax() == 2\n"
        )
        repository.index.sync()
        result = repository.tasks.evidence("Change calculate_tax in owner.py")
        changed = repository.verification.changed_set(["owner.py"])
        callers = repository.structure.locality("owner.py::calculate_tax", max_depth=0)
    verify = result["verification"]
    decoy = next(
        row
        for row in verify["relevance"]["candidates"]
        if row["path"] == "tests/test_amounts.py"
    )
    assert decoy.get("reference_strength") == "reachable-import"
    assert decoy.get("direct_reference") is False
    assert decoy.get("test_symbol") is None
    assert assert_object(verify["plan"])["test_symbol"] == "test_amount"
    assert [r["path"] for r in assert_records(changed["targets"])] == [active]
    assert changed["negative_evidence_admissible"] is False
    assert {
        r["source"]
        for r in assert_records(assert_records(callers["nodes"])[0]["exact_callers"])
    } == {"test_amount", "test_calculate_tax"}


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("while 0: calculate_tax()", False),
        ("while not False: break\n    else: calculate_tax()", False),
        ("while True:\n        calculate_tax()\n        break", True),
        ("while flag:\n        flag = False\n    else: calculate_tax()", True),
        (
            "import typing\n    while not typing.TYPE_CHECKING: flag()\n    else: calculate_tax()",
            True,
        ),
        ("while calculate_tax(): break", True),
        ("while False: pass\n    else: return\n    calculate_tax()", False),
        ("while True: break\n    else: return\n    calculate_tax()", True),
        (
            "try:\n        while False: pass\n        else: raise ValueError\n    except ValueError: calculate_tax()",
            True,
        ),
        (
            "try:\n        while False: pass\n        else: return\n    finally: calculate_tax()",
            True,
        ),
    ],
)
def test_literal_while_qualifies_only_proven_arms(
    tmp_path: Path, body: str, expected: bool
) -> None:
    with _repository(
        tmp_path,
        "from owner import calculate_tax\ndef test_amount(flag):\n    " + body + "\n",
    ) as repository:
        repository.index.sync()
        changed = repository.verification.changed_set(["owner.py"])
    assert bool(changed["targets"]) is expected
    assert changed["negative_evidence_admissible"] is False


def test_always_true_assert_message_cannot_nominate_a_decoy(tmp_path: Path) -> None:
    with _repository(
        tmp_path,
        "from owner import calculate_tax\ndef test_calculate_tax():\n"
        "    assert True, calculate_tax()\n    assert not False, calculate_tax()\n",
    ) as repository:
        live = "tests/test_live.py"
        (tmp_path / live).write_text(
            "from owner import calculate_tax\ndef test_amount():\n    value = calculate_tax()\n    assert value == 2\n"
        )
        repository.index.sync()
        verify = repository.tasks.evidence("Change calculate_tax in owner.py")[
            "verification"
        ]
        changed = repository.verification.changed_set(["owner.py"])
        calls = repository.structure.locality("owner.py::calculate_tax", max_depth=0)
    decoy = next(
        r
        for r in verify["relevance"]["candidates"]
        if r["path"] == "tests/test_amounts.py"
    )
    assert decoy.get("reference_strength") == "reachable-import"
    assert decoy.get("test_symbol") is None
    assert assert_object(verify["plan"])["test_symbol"] == "test_amount"
    assert [r["path"] for r in assert_records(changed["targets"])] == [live]
    assert changed["negative_evidence_admissible"] is False
    assert {
        r["source"]
        for r in assert_records(assert_records(calls["nodes"])[0]["exact_callers"])
    } == {"test_calculate_tax", "test_amount"}


@pytest.mark.parametrize(
    ("test", "direct"),
    [
        ("'success'", False),
        ("not not 1", False),
        ("False", True),
        ("not True", True),
        ("flag", True),
        ("(lambda: calculate_tax())", False),
        ("(lambda value=calculate_tax(): value)", True),
        ("(calculate_tax() for item in (1,))", False),
        ("(item for item in calculate_tax())", True),
    ],
)
def test_assertion_guard_inputs_and_possible_failure_messages_keep_their_evidence(
    tmp_path: Path, test: str, direct: bool
) -> None:
    with _repository(
        tmp_path,
        "from owner import calculate_tax\ndef test_value(flag):\n    assert "
        + test
        + ", calculate_tax()\n",
    ) as repository:
        (tmp_path / "owner.py").write_text("def calculate_tax(): return (1,)\n")
        repository.index.sync()
        changed = repository.verification.changed_set(["owner.py"])
    assert bool(changed["targets"]) is direct
    assert changed["negative_evidence_admissible"] is False


def test_empty_comprehension_cannot_displace_the_actual_test_caller(
    tmp_path: Path,
) -> None:
    with _repository(
        tmp_path,
        "from owner import calculate_tax\ndef test_calculate_tax():\n"
        "    assert [calculate_tax() for _ in []] == []\n",
    ) as repository:
        active = "tests/test_live.py"
        (tmp_path / active).write_text(
            "from owner import calculate_tax\ndef test_amount():\n"
            "    assert [calculate_tax() for _ in (1,)] == [2]\n"
        )
        repository.index.sync()
        verify = repository.tasks.evidence("Change calculate_tax in owner.py")[
            "verification"
        ]
        changed = repository.verification.changed_set(["owner.py"])
        calls = repository.structure.locality("owner.py::calculate_tax", max_depth=0)
    decoy = next(
        r
        for r in verify["relevance"]["candidates"]
        if r["path"] == "tests/test_amounts.py"
    )
    assert decoy.get("reference_strength") == "reachable-import"
    assert decoy.get("direct_reference") is False
    assert assert_object(verify["plan"])["test_symbol"] == "test_amount"
    assert [r["path"] for r in assert_records(changed["targets"])] == [active]
    assert changed["negative_evidence_admissible"] is False
    assert {
        r["source"]
        for r in assert_records(assert_records(calls["nodes"])[0]["exact_callers"])
    } == {"test_amount", "test_calculate_tax"}


@pytest.mark.parametrize(
    ("expression", "direct"),
    [
        ("{calculate_tax() for _ in {}}", False),
        ("{calculate_tax(): item for item in ()}", False),
        ("{item: calculate_tax() for item in ()}", False),
        ("list(calculate_tax() for _ in b'')", False),
        ("[True for calculate_tax()[0] in ()]", False),
        ("[True for calculate_tax()[0] in (1,)]", True),
        ("[item for item in () if calculate_tax()]", False),
        ("[item for _ in () for item in calculate_tax()]", False),
        ("[calculate_tax() for _ in rows if not True]", False),
        ("[item for item in rows if False if calculate_tax()]", False),
        ("[calculate_tax() for _ in rows for item in ()]", False),
        ("[item for _ in calculate_tax() for item in ()]", True),
        ("[item for _ in rows if calculate_tax() for item in ()]", True),
        ("[item for item in rows if calculate_tax() if False]", True),
        ("[calculate_tax() for _ in [*rows]]", True),
        ("[calculate_tax() for _ in rows if flag]", True),
    ],
)
def test_comprehension_reachability_respects_clause_order(
    tmp_path: Path, expression: str, direct: bool
) -> None:
    with _repository(
        tmp_path,
        "from owner import calculate_tax\ndef test_values(rows, flag):\n    result = "
        + expression
        + "\n",
    ) as repository:
        (tmp_path / "owner.py").write_text("def calculate_tax(): return [1]\n")
        repository.index.sync()
        changed = repository.verification.changed_set(["owner.py"])
    assert bool(changed["targets"]) is direct
    assert changed["negative_evidence_admissible"] is False


def test_compound_typing_guard_cannot_displace_the_real_verifier(
    tmp_path: Path,
) -> None:
    with _repository(
        tmp_path,
        "from typing import TYPE_CHECKING as only_types\nfrom owner import calculate_tax\n"
        "def test_calculate_tax():\n"
        "    if only_types and calculate_tax(): pass\n"
        "    if only_types and some_condition(): calculate_tax()\n",
    ) as repository:
        active = "tests/test_live.py"
        (tmp_path / active).write_text(
            "from owner import calculate_tax\ndef test_amount(): assert calculate_tax() == 2\n"
        )
        repository.index.sync()
        verification = repository.tasks.evidence("Change calculate_tax in owner.py")[
            "verification"
        ]
        changed = repository.verification.changed_set(["owner.py"])
        callers = repository.structure.locality("owner.py::calculate_tax", max_depth=0)
    decoy = next(
        r
        for r in verification["relevance"]["candidates"]
        if r["path"] == "tests/test_amounts.py"
    )
    assert decoy.get("reference_strength") == "reachable-import"
    assert decoy.get("test_symbol") is None
    assert assert_object(verification["plan"])["test_symbol"] == "test_amount"
    assert [r["path"] for r in assert_records(changed["targets"])] == [active]
    assert changed["negative_evidence_admissible"] is False
    assert {
        r["source"]
        for r in assert_records(assert_records(callers["nodes"])[0]["exact_callers"])
    } == {"test_calculate_tax", "test_amount"}


@pytest.mark.parametrize(
    ("body", "possible"),
    [
        ("if True and only_types and flag: calculate_tax()", False),
        ("if not only_types or calculate_tax(): pass", False),
        ("if not (only_types and flag): pass\n    else: calculate_tax()", False),
        ("if only_types or False: calculate_tax()", False),
        ("result = calculate_tax() if only_types and flag else None", False),
        ("if only_types or calculate_tax(): pass", True),
        ("if only_types and flag: pass\n    else: calculate_tax()", True),
        ("if calculate_tax() and only_types: pass", True),
        ("if flag() and only_types: calculate_tax()", True),
        ("while not only_types or flag: break\n    else: calculate_tax()", True),
    ],
)
def test_compound_guard_only_qualifies_decisive_source_prefixes(
    tmp_path: Path, body: str, possible: bool
) -> None:
    source = (
        "from typing import TYPE_CHECKING as only_types\nfrom owner import calculate_tax\ndef test_value(flag):\n    "
        + body
        + "\n"
    )
    with _repository(tmp_path, source) as repository:
        repository.index.sync()
        changed = repository.verification.changed_set(["owner.py"])
    assert bool(changed["targets"]) is possible
    assert changed["negative_evidence_admissible"] is False


def test_compound_typing_guard_rechecks_repository_shadow_and_provenance(
    tmp_path: Path,
) -> None:
    with _repository(
        tmp_path,
        "import typing as hints\nfrom owner import calculate_tax\n"
        "def test_value(flag):\n    if hints.TYPE_CHECKING and flag: calculate_tax()\n",
    ) as repository:
        repository.index.sync()
        assert repository.verification.changed_set(["owner.py"])["targets"] == []
        (tmp_path / "typing.py").write_text("TYPE_CHECKING = True\n")
        repository.index.sync()
        changed = repository.verification.changed_set(["owner.py"])
    assert [r["path"] for r in assert_records(changed["targets"])] == [
        "tests/test_amounts.py"
    ]
    relation = assert_records(assert_records(changed["changes"])[0]["relationships"])[0]
    assert "typing.py" in {
        r["path"] for r in assert_records(relation["supporting_source_members"])
    }


@pytest.mark.parametrize(
    ("prefix", "arguments", "condition"),
    [
        ("from typing import TYPE_CHECKING as flag", "flag", "flag"),
        (
            "import typing as hints\nhints.TYPE_CHECKING = True",
            "",
            "hints.TYPE_CHECKING",
        ),
    ],
)
def test_shadowed_or_rebound_flag_does_not_suppress_compound_reference(
    tmp_path: Path, prefix: str, arguments: str, condition: str
) -> None:
    source = (
        prefix
        + "\nfrom owner import calculate_tax\n"
        + f"def test_value({arguments}):\n    if {condition} and calculate_tax(): pass\n"
    )
    with _repository(tmp_path, source) as repository:
        repository.index.sync()
        changed = repository.verification.changed_set(["owner.py"])
    assert [row["path"] for row in assert_records(changed["targets"])] == [
        "tests/test_amounts.py"
    ]
