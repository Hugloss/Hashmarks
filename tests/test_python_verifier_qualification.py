"""Verify Python test identity and reachable source evidence across projections."""

import ast
from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks import CodeMap
from hashmarks.codemap.verification_reference_syntax import literal_truth

_PATH = "tests/test_amounts.py"
_TASK = "Change calculate_tax in owner.py"
_IMPORT = "from owner import calculate_tax\n"
_TEST = "test_calculate_tax"


def _repository(root: Path, source: str) -> CodeMap:
    (root / "tests").mkdir()
    (root / "owner.py").write_text("def calculate_tax(): return 2\n")
    (root / _PATH).write_text(source)
    return CodeMap(root)


@pytest.mark.parametrize(
    "body",
    [
        "if True: return",
        "if not False: return",
        "if True and True: return",
        "if False: pass\n    else: raise RuntimeError",
        "if flag: return\n    else: raise RuntimeError",
        "if flag: return\n    elif True: return",
        "try: return\n    finally: pass",
        "try: pass\n    finally: return",
        "try: raise OSError\n    except OSError: return",
        "for _ in ():\n        pass\n    else:\n        if True: return",
    ],
)
def test_closed_branch_does_not_displace_a_live_verifier(
    tmp_path: Path, body: str
) -> None:
    source = _IMPORT + f"def {_TEST}(flag):\n    {body}\n    calculate_tax()\n"
    with _repository(tmp_path, source) as cm:
        live = "tests/test_live.py"
        (tmp_path / live).write_text(
            _IMPORT + "def test_charges(): return calculate_tax()\n"
        )
        cm.index.sync()
        verified = cm.tasks.evidence(_TASK)["verification"]
        changed = cm.verification.changed_set(["owner.py"])
        locality = cm.structure.locality("owner.py::calculate_tax", max_depth=0)

    assert assert_object(verified["plan"])["test_symbol"] == "test_charges"
    assert [row["path"] for row in assert_records(changed["targets"])] == [live]
    assert changed["negative_evidence_admissible"] is False
    dead = next(
        row for row in verified["relevance"]["candidates"] if row["path"] == _PATH
    )
    assert dead.get("reference_strength") == "reachable-import"
    assert dead.get("direct_reference") is False
    assert dead.get("test_symbol") is None
    callers = assert_records(assert_records(locality["nodes"])[0]["exact_callers"])
    assert {row["source"] for row in callers} == {_TEST, "test_charges"}


@pytest.mark.parametrize(
    ("body", "possible"),
    [
        ("if flag: return\n    OBSERVE", True),
        ("if not flag: return\n    else: pass\n    OBSERVE", True),
        ("if False: return\n    OBSERVE", True),
        ("if not False: OBSERVE", True),
        ("if flag: return\n    else: raise RuntimeError\n    OBSERVE", False),
        ("if not False: return\n    OBSERVE", False),
        ("if True and True: return\n    OBSERVE", False),
        ("if True: return OBSERVE\n    else: raise RuntimeError", True),
        ("try: return\n    finally: OBSERVE", True),
        ("try: raise OSError\n    except OSError: OBSERVE", True),
        ("try: raise OSError\n    except OSError: pass\n    OBSERVE", True),
        ("try: return\n    finally: pass\n    OBSERVE", False),
        ("try: return\n    except ValueError: pass\n    else: OBSERVE", False),
        ("try: pass\n    except ValueError: return\n    else: OBSERVE", True),
        ("try: pass\n    finally: return\n    OBSERVE", False),
    ],
)
def test_import_and_literal_read_share_exit_boundaries(
    tmp_path: Path, body: str, possible: bool
) -> None:
    use = "(calculate_tax(), (ROOT / 'docs/guide.md').read_text())"
    source = (
        _IMPORT
        + "from pathlib import Path\nROOT = Path(__file__).parent.parent\n"
        + f"def test_charges(flag):\n    {body.replace('OBSERVE', use)}\n"
    )
    with _repository(tmp_path, source) as cm:
        (tmp_path / "docs").mkdir()
        (tmp_path / "docs/guide.md").write_text("example")
        cm.index.sync()
        for path in ("owner.py", "docs/guide.md"):
            packet = cm.verification.changed_set([path])
            assert bool(packet["targets"]) is possible, path
            assert packet["negative_evidence_admissible"] is False


@pytest.mark.parametrize(
    ("suffix", "qualified"),
    [
        ("test_calculate_tax = None", False),
        ("del test_calculate_tax", False),
        ("if flag: test_calculate_tax = replacement", False),
        ("from other import replacement as test_calculate_tax", False),
        (
            "def helper():\n    global test_calculate_tax\n    test_calculate_tax = None",
            False,
        ),
        ("test_calculate_tax.__test__ = False", False),
        ("alias = test_calculate_tax\nalias.__test__ = False", False),
        ("__test__ = False", False),
        ("test_calculate_tax: object", True),
        ("alias = test_calculate_tax", True),
        ("def helper(test_calculate_tax): return test_calculate_tax", True),
        ("def helper():\n    test_calculate_tax = None", True),
        ("def helper():\n    __test__ = False", True),
        ("test_calculate_tax.__test__: bool", True),
        ("def test_other(): pass\ntest_other.__test__ = False", True),
        ("class TestOther:\n    __test__ = False", True),
        ("class Other: pass\nOther.__test__ = False", True),
        ("def helper(test_calculate_tax): test_calculate_tax.__test__ = False", True),
    ],
)
def test_flat_nomination_and_task_locator_agree_on_module_binding(
    tmp_path: Path, suffix: str, qualified: bool
) -> None:
    source = _IMPORT + f"def {_TEST}(): return calculate_tax()\n{suffix}\n"
    with _repository(tmp_path, source) as cm:
        cm.index.sync()
        node = cm.verification.nomination(_PATH, symbol=_TEST)
        file = cm.verification.nomination(_PATH)
        packet = cm.tasks.evidence(_TASK)
    assert node["available"] is qualified
    assert file["scope"] == "test-file"
    assert node["execution_authority"] == "external"
    if not qualified:
        assert node["reason"] == "source-evidence-unqualified"
    verify = packet["verification"]
    assert assert_object(verify["plan"]).get("test_symbol") == (
        _TEST if qualified else None
    )


def test_flagged_candidate_cannot_hide_a_distinct_live_test(tmp_path: Path) -> None:
    source = (
        _IMPORT
        + f"def {_TEST}(): return calculate_tax()\n"
        + "def test_charges(): return calculate_tax()\n"
        + f"disabled = {_TEST}\ndisabled.__test__ = False\n"
    )
    with _repository(tmp_path, source) as cm:
        cm.index.sync()
        assert cm.verification.nomination(_PATH, symbol=_TEST)["available"] is False
        assert (
            cm.verification.nomination(_PATH, symbol="test_charges")["available"]
            is True
        )
        task = cm.tasks.evidence(_TASK)
        changed = cm.verification.changed_set(["owner.py"])
    assert assert_object(task["verification"]["plan"])["test_symbol"] == "test_charges"
    # The file's changed-set role still needs an external collection observation.
    assert changed["targets"] == []
    assert changed["negative_evidence_admissible"] is False


@pytest.mark.parametrize(
    ("guard", "args", "reachable"),
    [
        ("if not flag: return", "", False),
        ("if flag: pass\n    else: raise RuntimeError", "", False),
        ("if not flag: return", "flag", True),
        ("if flag: return", "", True),
        ("if condition and not flag: return", "condition", True),
    ],
)
def test_conditional_exit_requires_a_qualified_typing_flag(
    tmp_path: Path, guard: str, args: str, reachable: bool
) -> None:
    source = (
        "from typing import TYPE_CHECKING as flag\n"
        + _IMPORT
        + f"def test_charges({args}):\n    {guard}\n    calculate_tax()\n"
    )
    with _repository(tmp_path, source) as cm:
        cm.index.sync()
        observed = cm.verification.changed_set(["owner.py"])
        assert bool(observed["targets"]) is reachable
        (tmp_path / "typing.py").write_text("TYPE_CHECKING = True\n")
        cm.index.sync()
        changed = cm.verification.changed_set(["owner.py"])
        assert [row["path"] for row in assert_records(changed["targets"])] == [_PATH]


def test_boolean_depth_bound_cannot_manufacture_a_terminal_branch() -> None:
    expression: ast.expr = ast.Constant(value=True)
    for _ in range(1500):
        expression = ast.BoolOp(
            op=ast.And(), values=[ast.Constant(value=True), expression]
        )
    assert literal_truth(expression) is None
