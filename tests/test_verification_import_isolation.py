"""A resolved Python import cannot qualify a separate reference by spelling."""

from pathlib import Path

import pytest

from hashmarks.codemap import CodeMap
from hashmarks.codemap.task_evidence_types import VerificationRelevance

_TASK = "Change ember_snow in owner.py"
# Place the unresolved verifier first so the peer can otherwise look unique
# and displace it in the one-candidate projection.
_UNKNOWN = "tests/test_extra.py"
_KNOWN = "tests/test_known.py"


def _assert_uncertain(relevance: VerificationRelevance) -> None:
    assert "unique" not in relevance["selection_reason"]
    assert relevance.get("qualified_identity_ambiguous") is True
    assert relevance.get("verifier_identity_ambiguous") is True
    assert relevance.get("negative_evidence_admissible") is False
    assert _UNKNOWN in (
        *relevance.get("unresolved_reference_identity_paths", []),
        *relevance.get("unresolved_import_identity_paths", []),
    )


@pytest.mark.parametrize("indirect", [False, True])
@pytest.mark.parametrize("matching", [False, True])
def test_unresolved_import_survives_adding_and_removing_a_resolved_peer(
    tmp_path: Path, indirect: bool, matching: bool
) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "owner.py").write_text("def ember_snow(): return 1\n")
    if indirect:
        (tmp_path / "bridge.py").write_text(
            "from owner import ember_snow\ndef relay(): return ember_snow()\n"
        )
    module, symbol = ("bridge", "relay") if indirect else ("owner", "ember_snow")
    (tmp_path / "other.py").write_text(f"def {symbol}(): return 2\n")
    (tmp_path / _UNKNOWN).write_text(
        f"from missing import {symbol}\ndef test_unknown(): {symbol}()\n"
    )
    peer = tmp_path / _KNOWN
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        _assert_uncertain(cm.tasks.verification_relevance(_TASK))
        peer.write_text(
            f"from {module if matching else 'other'} import {symbol} as observed\n"
            "def test_known(): observed()\n"
        )
        cm.index.sync()
        action = cm.tasks.action_map(_TASK)
        narrow = cm.tasks.verification_relevance(_TASK, candidate_limit=1)
        peer.unlink()
        cm.index.sync([_KNOWN])
        _assert_uncertain(cm.tasks.verification_relevance(_TASK))

    relevance = action["verification_relevance"]
    candidates = {row["path"]: row for row in relevance["candidates"]}
    assert candidates[_UNKNOWN].get("direct_reference") is False
    assert candidates[_UNKNOWN].get("indirect_reference") is False
    assert candidates[_KNOWN].get("direct_reference") is (matching and not indirect)
    assert candidates[_KNOWN].get("indirect_reference") is (matching and indirect)
    assert len(narrow["candidates"]) == 1
    _assert_uncertain(relevance)
    _assert_uncertain(narrow)
    assert action["admitted_edit"] is None


@pytest.mark.parametrize("matching", [False, True])
@pytest.mark.parametrize("missing_first", [False, True])
def test_distinct_aliased_import_sites_in_one_verifier_keep_their_own_identity(
    tmp_path: Path, matching: bool, missing_first: bool
) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "owner.py").write_text("def ember_snow(): return 1\n")
    (tmp_path / "other.py").write_text("def ember_snow(): return 2\n")
    imports = [
        "from missing import ember_snow as pending\n",
        f"from {'owner' if matching else 'other'} import ember_snow as observed\n",
    ]
    if not missing_first:
        imports.reverse()
    (tmp_path / _UNKNOWN).write_text(
        "".join(imports)
        + "def test_pending(): pending()\ndef test_observed(): observed()\n"
    )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        relevance = cm.tasks.verification_relevance(_TASK)

    (candidate,) = relevance["candidates"]
    assert candidate.get("direct_reference") is matching
    if matching:
        assert candidate.get("test_symbol") == "test_observed"
    _assert_uncertain(relevance)


@pytest.mark.parametrize("module", ["owner", "other"])
@pytest.mark.parametrize(
    ("alias", "test", "uses_import"),
    [
        (" as hidden", "(ember_snow): ember_snow()", False),
        (" as hidden", "(ember_snow): hidden(); ember_snow()", True),
        # Two calls with the same spelling and line have different bindings.
        ("", "(): ember_snow(); (lambda ember_snow: ember_snow())(lambda: 0)", True),
    ],
)
def test_bare_call_needs_its_own_binding_even_with_a_resolved_import_in_the_file(
    tmp_path: Path, module: str, alias: str, test: str, uses_import: bool
) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "owner.py").write_text("def ember_snow(): return 1\n")
    (tmp_path / "other.py").write_text("def ember_snow(): return 2\n")
    (tmp_path / _KNOWN).write_text(
        "from owner import ember_snow\ndef test_known(): ember_snow()\n"
    )
    (tmp_path / _UNKNOWN).write_text(
        f"from {module} import ember_snow{alias}\ndef test_extra{test}\n"
    )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        relevance = cm.tasks.verification_relevance(_TASK)

    candidates = {row["path"]: row for row in relevance["candidates"]}
    assert candidates[_KNOWN].get("direct_reference") is True
    assert candidates[_UNKNOWN].get("direct_reference") is (
        uses_import and module == "owner"
    )
    _assert_uncertain(relevance)


@pytest.mark.parametrize(
    "foreign",
    [
        "from other import set_file\n",
        "from other import set_file as another\ndef test_other(): another()\n",
        "from other import set_file\ndef test_other(): set_file()\n",
    ],
)
def test_disjoint_top_level_import_does_not_obscure_a_qualified_method(
    tmp_path: Path, foreign: str
) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "owner.py").write_text("class Store:\n    def set_file(self): pass\n")
    (tmp_path / "other.py").write_text("def set_file(): pass\n")
    (tmp_path / _KNOWN).write_text(
        "from owner import Store\ndef test_known(): Store.set_file(None)\n"
    )
    (tmp_path / "tests/test_other.py").write_text(foreign)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        action = cm.tasks.action_map("Change Store.set_file in owner.py")

    relevance = action["verification_relevance"]
    candidates = {row["path"]: row for row in relevance["candidates"]}
    assert candidates[_KNOWN].get("direct_reference") is True
    assert not candidates.get("tests/test_other.py", {}).get("direct_reference")
    assert relevance.get("verifier_identity_ambiguous") is False
    assert action["admitted_edit"] is not None
    assert action["admitted_edit"]["path"] == "owner.py"


@pytest.mark.parametrize("shadow", [False, True])
def test_local_declaration_is_not_a_verifier_import_or_an_unresolved_receiver(
    tmp_path: Path, shadow: bool
) -> None:
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg/test_metrics.py").write_text(
        "def record_count(): return 1\n"
        f"def total({'record_count' if shadow else ''}): return record_count()\n"
    )
    (tmp_path / "probe.py").write_text(
        "from pkg.test_metrics import record_count\ndef probe(): return record_count()\n"
    )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        relevance = cm.tasks.verification_relevance(
            "Change record_count in pkg/test_metrics.py"
        )
    assert relevance.get("verifier_identity_ambiguous") is shadow
    assert not any(row.get("direct_reference") for row in relevance["candidates"])
