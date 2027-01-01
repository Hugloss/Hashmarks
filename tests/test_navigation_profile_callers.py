"""The opt-in caller preview preserves each measured target's own evidence."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_array, assert_object, assert_records
from test_structural_locality import _codemap, _write

from hashmarks.codemap.structural_caller_preview import caller_preview

_TARGETS = ["core.py::price", "core.py::tax"]
_CORE = "def price(x): return x\ndef tax(x): return x\n"


def _shown(row: dict[str, object]) -> list[dict[str, object]]:
    assert row["negative_evidence_admissible"] is False
    return assert_records(assert_object(row["exact_callers"])["shown"])


def test_same_count_replacement_refreshes_only_the_opt_in_locations(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "core.py", _CORE)
    source = "from core import price\ndef old(): return price(1)\n"
    _write(tmp_path, "a.py", source)
    with _codemap(tmp_path) as cm:
        plain = cm.structure.navigation_profile(_TARGETS)
        first = cm.structure.navigation_profile(_TARGETS, callers=True)
        again = cm.structure.navigation_profile(_TARGETS)
        assert plain["targets"] == again["targets"]
        assert all(
            "exact_callers" not in row for row in assert_records(again["targets"])
        )
        (tmp_path / "a.py").unlink()
        _write(tmp_path, "b.py", source.replace("old", "new"))
        second = cm.structure.navigation_profile(_TARGETS, callers=True)
    assert first["repository_identity"] != second["repository_identity"]
    for packet, path, source_name in ((first, "a.py", "old"), (second, "b.py", "new")):
        price, tax = assert_records(packet["targets"])
        assert [price["target"], tax["target"]] == _TARGETS
        assert assert_object(price["dimensions"])["target_exact_caller_count"] == 1
        (caller,) = _shown(price)
        assert (caller["path"], caller["source"], caller["line"]) == (
            path,
            source_name,
            2,
        )
        assert _shown(tax) == []


@pytest.mark.parametrize("mode", ["default", "caller-brief"])
def test_shared_callers_and_ambiguous_sites_stay_per_target(
    tmp_path: Path, mode: str
) -> None:
    _write(tmp_path, "core.py", _CORE)
    _write(
        tmp_path,
        "shared.py",
        "from core import price, tax\ndef run(): return price(1) + price(2) + tax(3)\n",
    )
    _write(
        tmp_path,
        "maybe.py",
        "from core import price\ndef call(): return price(1)\nprice = other\n",
    )
    with (
        _codemap(tmp_path) as cm,
        patch.object(cm.index, "sync", wraps=cm.index.sync) as sync,
    ):
        packet = cm.structure.navigation_profile(
            _TARGETS, callers=mode == "default", result_mode=mode
        )
        sync.assert_called_once_with(include_base_snapshot=False)
        for target, row in zip(
            _TARGETS, assert_records(packet["targets"]), strict=True
        ):
            detail = cm.structure.locality(target, max_depth=0, refresh=False)
            root = assert_records(detail["nodes"])[0]
            assert packet["repository_identity"] == detail["repository_identity"]
            assert _shown(row) == root["exact_callers"]
            (caller,) = _shown(row)
            assert caller["path"] == "shared.py" and caller["line"] == 2
            assert "observed_call_lines" not in caller
            coverage = assert_object(row["coverage"])
            sites = assert_records(coverage["unresolved_caller_candidate_sites"])
            assert sites == root["unresolved_caller_candidates"]
            assert [site["path"] for site in sites] == (
                ["maybe.py"] if target == _TARGETS[0] else []
            )


@pytest.mark.parametrize("mode", ["default", "caller-brief"])
def test_line_and_file_omissions_are_independent(tmp_path: Path, mode: str) -> None:
    _write(tmp_path, "core.py", _CORE)
    for i in range(18):
        _write(
            tmp_path,
            f"use{i:02}.py",
            "from core import price\ndef run():\n" + "    price(1)\n" * 10,
        )
    with _codemap(tmp_path) as cm:
        packet = cm.structure.navigation_profile(
            _TARGETS[:1], callers=mode == "default", result_mode=mode
        )
        detail = cm.structure.locality(_TARGETS[0], max_depth=0, refresh=False)
    (row,) = assert_records(packet["targets"])
    root = assert_records(detail["nodes"])[0]
    group = assert_object(row["exact_callers"])
    assert group == caller_preview(
        assert_records(root["exact_callers"]), "core.py", limit=8
    )
    assert len(_shown(row)) == 8
    assert group["omitted"] == group["unshown_other_file_count"] == 10
    assert group["unshown_other_files_omitted"] == 2
    for caller in _shown(row):
        assert len(assert_array(caller["observed_call_lines"])) == 8
        assert caller["observed_call_line_count"] == 10
        assert caller["omitted_call_lines"] == 2


def test_callers_requires_a_boolean_before_indexing(tmp_path: Path) -> None:
    with _codemap(tmp_path) as cm, patch.object(cm.index, "sync") as sync:
        for value in json.loads('[0, 1, "true", null]'):
            with pytest.raises(ValueError, match="callers"):
                cm.structure.navigation_profile(_TARGETS, callers=value)
        sync.assert_not_called()


def test_explicit_caller_selection_keeps_existing_limits(tmp_path: Path) -> None:
    _write(tmp_path, "core.py", "".join(f"def f{i}(): pass\n" for i in range(17)))
    targets = [f"core.py::f{i}" for i in reversed(range(17))]
    with _codemap(tmp_path) as cm:
        selected = cm.structure.navigation_profile(targets[:16], callers=True)
        assert [
            row["target"] for row in assert_records(selected["targets"])
        ] == targets[:16]
        for invalid in (targets, targets[:1] * 2, ["invalid"]):
            with pytest.raises(ValueError):
                cm.structure.navigation_profile(invalid, callers=True)


@pytest.mark.parametrize("mode", ["default", "caller-brief"])
def test_hidden_caller_withholds_paths_and_preserves_partial_coverage(
    tmp_path: Path,
    mode: str,
) -> None:
    _write(tmp_path, "core.py", _CORE)
    _write(
        tmp_path,
        "private.py",
        "from core import price\ndef secret(): return price(1)\n",
    )
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern="private.py"\nvisibility="deny"\n',
    )
    with _codemap(tmp_path) as cm:
        packet = cm.structure.navigation_profile(
            _TARGETS[:1], callers=mode == "default", result_mode=mode
        )
    (row,) = assert_records(packet["targets"])
    assert _shown(row) == []
    coverage = assert_object(row["coverage"])
    assert coverage["caller_reference_bound_complete"] is False
    assert coverage["caller_reference_incomplete_reasons"] == ["source-unavailable"]
    assert "private.py" not in json.dumps(packet)


def test_brief_keeps_aliased_callers_and_binds_the_original_profile(
    tmp_path: Path,
) -> None:
    from hashmarks.codemap.structural_locality_model import locality_identity

    _write(tmp_path, "core.py", _CORE)
    _write(
        tmp_path,
        "shop.py",
        "from core import price as cost\nclass Cart:\n    def total(self): return cost(1)\n",
    )
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile
        full = profile(_TARGETS, callers=True)
        brief = profile(_TARGETS, result_mode="caller-brief")
        assert profile(_TARGETS, callers=True) == full
        assert profile(_TARGETS, callers=True, result_mode="caller-brief") == brief
        assert brief["schema"] == "hashmarks.navigation-callers.v1"
        assert brief["profile_evidence_identity"] == full["evidence_identity"]
        assert brief["evidence_identity"] == locality_identity(
            {k: v for k, v in brief.items() if k != "evidence_identity"}
        )
        assert brief["negative_evidence_admissible"] is False
        assert "summary" not in brief
        assert len(json.dumps(brief)) < len(json.dumps(full))
        price, tax = assert_records(brief["targets"])
        assert "dimensions" not in price and "verification_paths" not in price
        (site,) = _shown(price)
        assert site["source"] == "Cart.total" and site["line"] == 3
        assert _shown(tax) == []
        _write(
            tmp_path,
            "shop.py",
            "from core import tax as cost\nclass Cart:\n    def total(self): return cost(1)\n",
        )
        changed = profile(_TARGETS, result_mode="caller-brief")
        assert changed["repository_identity"] != brief["repository_identity"]
        price, tax = assert_records(changed["targets"])
        assert _shown(price) == [] and _shown(tax) == [site]


def test_brief_rejects_automatic_or_overlapping_requests_before_sync(
    tmp_path: Path,
) -> None:
    with _codemap(tmp_path) as cm, patch.object(cm.index, "sync") as sync:
        with pytest.raises(ValueError, match="explicit targets"):
            cm.structure.navigation_profile(result_mode="caller-brief")
        with pytest.raises(ValueError, match="without overlap"):
            cm.structure.navigation_profile(
                _TARGETS, overlap=True, result_mode="caller-brief"
            )
        sync.assert_not_called()
