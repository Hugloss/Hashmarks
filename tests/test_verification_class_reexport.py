"""Verifier member references need an exact class and its import witnesses."""

from pathlib import Path

import pytest
from contract_assertions import assert_records
from test_changed_set_verification import _repository

_TASK = "Change Store.write_value in owner.py"
_VERIFIER = "tests/test_writer.py"
_OWNER = "class Store:\n    def write_value(self): return 42\n"


@pytest.mark.parametrize(
    ("binding", "receiver", "facades"),
    [
        ("from owner import Store as Actual", "Actual", {}),
        (
            "import facade as api",
            "api.Store",
            {"facade.py": "from owner import Store\n"},
        ),
        (
            "from facade import Store as Actual",
            "Actual",
            {"facade.py": "from owner import Store\n"},
        ),
        (
            "import facade as api",
            "api.Writer",
            {
                "bridge.py": "from owner import Store as Public\n",
                "facade.py": "from bridge import Public as Writer\n",
            },
        ),
    ],
)
def test_imported_class_member_keeps_each_reexport_witness(
    tmp_path: Path, binding: str, receiver: str, facades: dict[str, str]
) -> None:
    files = {
        "owner.py": _OWNER,
        **facades,
        _VERIFIER: f"{binding}\ndef test_writer(): {receiver}.write_value(None)\n",
    }
    with _repository(tmp_path, files) as cm:
        relevance = cm.tasks.verification_relevance(_TASK)
        candidate = next(
            row for row in relevance["candidates"] if row["path"] == _VERIFIER
        )
        assert candidate.get("direct_reference") is True
        assert candidate.get("reference_symbols") == ["write_value"]
        assert candidate.get("test_symbol") == "test_writer"
        assert relevance.get("verifier_identity_ambiguous") is False
        members = assert_records(candidate.get("supporting_source_members"))
        revisions = {m["path"]: m["member_revision"] for m in members}
        for path in files:
            member, _ = cm.source.member(path)
            assert revisions[path] == member["member_revision"]


@pytest.mark.parametrize(
    ("facade", "verifier"),
    [
        (
            "if enabled:\n    from owner import Store\n",
            "import facade as api\ndef test_writer(): api.Store.write_value(None)\n",
        ),
        (
            "from owner import Store\nfrom other import Store\n",
            "from facade import Store as Actual\ndef test_writer(): Actual.write_value(None)\n",
        ),
        (
            "from owner import Store\n",
            "import facade as api\ndef test_writer(api): api.Store.write_value(None)\n",
        ),
        (
            "from owner import Store\n",
            "from facade import Store as Actual\nfrom other import Store as Actual\n"
            "def test_writer(): Actual.write_value(None)\n",
        ),
    ],
)
def test_unqualified_class_member_cannot_prove_a_verifier_or_its_absence(
    tmp_path: Path, facade: str, verifier: str
) -> None:
    files = {
        "owner.py": _OWNER,
        "other.py": "class Store:\n    def write_value(self): return 0\n",
        "facade.py": facade,
        _VERIFIER: verifier,
    }
    with _repository(tmp_path, files) as cm:
        relevance = cm.tasks.verification_relevance(_TASK)
    candidate = next(row for row in relevance["candidates"] if row["path"] == _VERIFIER)
    assert candidate.get("direct_reference") is False
    assert candidate.get("reference_symbols") == []
    assert relevance.get("negative_evidence_admissible") is False
    assert relevance.get("verifier_identity_ambiguous") is True


@pytest.mark.parametrize(
    ("owner", "facade"),
    [
        (_OWNER + "    write_value = None\n", "from owner import Store\n"),
        (
            "class Store:\n    if enabled:\n        def write_value(self): return 42\n",
            "from owner import Store\n",
        ),
        (
            _OWNER,
            "from owner import Store as Parent\nclass Store(Parent): pass\n",
        ),
        (_OWNER + "    def write_value(self): return 0\n", "from owner import Store\n"),
    ],
)
def test_class_origin_cannot_prove_a_specific_method_occurrence(
    tmp_path: Path, owner: str, facade: str
) -> None:
    files = {
        "owner.py": owner,
        "facade.py": facade,
        _VERIFIER: "import facade as api\ndef test_writer(): api.Store.write_value(None)\n",
    }
    with _repository(tmp_path, files) as cm:
        action = cm.tasks.action_map(_TASK)
        edit = action["edit"]
        assert edit is not None and edit.get("qualname") == "Store.write_value"
        relevance = action["verification_relevance"]
    candidate = next(row for row in relevance["candidates"] if row["path"] == _VERIFIER)
    assert candidate.get("direct_reference") is False
    assert candidate.get("reference_symbols") == []
    assert relevance.get("negative_evidence_admissible") is False
    assert relevance.get("verifier_identity_ambiguous") is True


def test_same_line_shadowed_receiver_cannot_borrow_module_identity(
    tmp_path: Path,
) -> None:
    files = {
        "owner.py": _OWNER,
        "facade.py": "from owner import Store\n",
        _VERIFIER: (
            "import facade as api\n"
            "def test_writer(other):\n"
            "    api.Store.write_value(None); (lambda api: api.Store.write_value(None))(other)\n"
        ),
    }
    with _repository(tmp_path, files) as cm:
        relevance = cm.tasks.verification_relevance(_TASK)
    assert relevance.get("negative_evidence_admissible") is False
    assert relevance.get("verifier_identity_ambiguous") is True
