"""Literal-only body evidence remains inspectable and source-bound."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records, assert_text
from test_structural_locality import _codemap, _write

from hashmarks.navigation_table import navigation_table


def _validation(expression: str, message: str, check: str = "any") -> str:
    return (
        "def validate(items):\n"
        f"    if {check}({expression}):\n"
        f"        raise ValueError({message!r})\n"
        "    return items\n"
    )


def _family(packet: dict[str, object], key: str) -> dict[str, object]:
    return assert_object(assert_object(packet["overlap"])[key])


def _prefix(packet: dict[str, object]) -> str:
    return assert_text(assert_object(packet["overlap"])["cursor_prefix"])


def _assert_literal_group(group: dict[str, object]) -> None:
    assert group["syntax"] == "literal-normalized"
    assert group["identifier_spellings"] == "matching"
    assert group["literal_values"] == "different"
    assert group["semantic_equivalence"] == "not-established"


@pytest.mark.parametrize(
    "expression",
    [
        "item < 0 for item in items",
        "[item < 0 for item in items]",
        "{item < 0 for item in items}",
        "{item: item < 0 for item in items}",
    ],
)
def test_comprehension_literal_evidence_preserves_targets_and_uncertainty(
    tmp_path: Path, expression: str
) -> None:
    for path in ("first.py", "second.py"):
        _write(tmp_path, path, _validation(expression, "private " + path))
    with _codemap(tmp_path) as cm:
        packet = cm.structure.navigation_profile(overlap=True)
        assert _family(packet, "python_bodies")["observed_groups"] == 0
        groups = assert_records(_family(packet, "python_body_shapes")["groups"])
        assert len(groups) == 1
        _assert_literal_group(groups[0])
        assert groups[0]["site_count"] == 2
        for site in assert_records(groups[0]["sites"]):
            target = assert_text(site["target"])
            locality = cm.structure.locality(target, max_depth=1)
            assert assert_records(locality["nodes"])[0]["symbol_id"] == target
    table = navigation_table(packet)
    assert "literal-normalized" in table
    assert "literals different" in table
    assert "semantic equivalence not established" in table
    wire = json.dumps(packet)
    assert "private first.py" not in wire and "private second.py" not in wire
    assert not any("digest" in key for key in groups[0])


def test_literal_group_and_site_pages_keep_mode_and_invalidate_after_edit(
    tmp_path: Path,
) -> None:
    expression = "item < 0 for item in items"
    for number in range(9):
        for site in range(5):
            _write(
                tmp_path,
                f"family_{number}/source_{site}.py",
                _validation(expression, f"private {site}", f"check_{number}"),
            )
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(overlap=True)
        first_family = _family(first, "python_body_shapes")
        assert first_family["observed_groups"] == 9
        assert len(assert_records(first_family["groups"])) == 8
        next_group = cm.structure.navigation_profile(
            overlap=True,
            overlap_cursor=_prefix(first) + assert_text(first_family["next_cursor"]),
        )
        groups = assert_records(_family(next_group, "python_body_shapes")["groups"])
        assert len(groups) == 1
        group = groups[0]
        _assert_literal_group(group)
        assert group["site_count"] == 5
        initial_sites = assert_records(group["sites"])
        assert len(initial_sites) == 4
        cursor = _prefix(next_group) + assert_text(group["next_sites_cursor"])
        last_page = cm.structure.navigation_profile(overlap=True, overlap_cursor=cursor)
        last = assert_records(_family(last_page, "python_body_shapes")["groups"])[0]
        _assert_literal_group(last)
        remaining_sites = assert_records(last["sites"])
        assert len(remaining_sites) == 1
        paths = {site["path"] for site in initial_sites + remaining_sites}
        assert len(paths) == 5
        assert assert_object(last_page["bounds"])["overlap_continuation"] == {
            "family": "python_body_shapes",
            "group_offset": 8,
            "site_offset": 4,
        }
        path = assert_text(remaining_sites[0]["path"])
        _write(tmp_path, path, _validation(expression, "changed private message"))
        with pytest.raises(ValueError, match="cursor"):
            cm.structure.navigation_profile(overlap=True, overlap_cursor=cursor)
