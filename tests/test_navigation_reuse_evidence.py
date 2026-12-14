"""Shared-method scouting exposes syntax differences and precise inspection sites."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records, assert_text
from test_structural_locality import _codemap, _write

from hashmarks.cli import main


def _callback(name: str, argument: str, local: str, message: str) -> str:
    return (
        f"def {name}({argument}):\n"
        "    failed = False\n"
        f"    {local} = None\n"
        "    try:\n"
        f"        {local} = {argument}()\n"
        "    except Exception:\n"
        "        failed = True\n"
        "    if failed:\n"
        f"        raise ValueError({message!r})\n"
        f"    return {local}\n"
    )


def _family(packet: dict[str, object], key: str) -> dict[str, object]:
    return assert_object(assert_object(packet["overlap"])[key])


def test_renamed_methods_retain_literal_differences_without_source_disclosure(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "first.py",
        _callback("run_first", "callback", "result", "secret first"),
    )
    _write(
        tmp_path,
        "second.py",
        _callback("invoke_second", "operation", "output", "secret second"),
    )
    with _codemap(tmp_path) as cm:
        packet = cm.structure.navigation_profile(overlap=True)
    group = assert_records(_family(packet, "python_body_shapes")["groups"])[0]
    assert group["site_count"] == 2
    assert group["identifier_spellings"] == "different"
    assert group["literal_values"] == "different"
    assert group["semantic_equivalence"] == "not-established"
    assert _family(packet, "python_bodies")["observed_groups"] == 0
    wire = json.dumps(packet)
    assert "secret first" not in wire and "secret second" not in wire
    assert "failed = False" not in wire
    assert all("digest" not in key for key in group)


def test_single_return_predicates_are_observed_but_trivial_getters_are_not(
    tmp_path: Path,
) -> None:
    for path in ("first.py", "second.py"):
        _write(
            tmp_path,
            path,
            "def validate(value):\n"
            "    return isinstance(value, str) and value.isascii() and len(value) > 2\n"
            "def getter(value):\n    return value\n",
        )
    with _codemap(tmp_path) as cm:
        packet = cm.structure.navigation_profile(overlap=True)
    groups = assert_records(_family(packet, "python_bodies")["groups"])
    assert len(groups) == 1
    assert {site["name"] for site in assert_records(groups[0]["sites"])} == {"validate"}
    assert assert_object(packet["overlap"])["body_shape_exclusions"] == {"trivial": 2}


def test_method_sites_feed_existing_qualified_locality_consumer(tmp_path: Path) -> None:
    for path, owner, method in (
        ("one.py", "One", "compute"),
        ("two.py", "Two", "calculate"),
    ):
        _write(
            tmp_path,
            path,
            f"class {owner}:\n"
            f"    def {method}(self, value):\n"
            "        answer = value + 1\n"
            "        return answer\n",
        )
    with _codemap(tmp_path) as cm:
        packet = cm.structure.navigation_profile(overlap=True)
        group = assert_records(_family(packet, "python_bodies")["groups"])[0]
        sites = assert_records(group["sites"])
        assert {site["qualname"] for site in sites} == {"One.compute", "Two.calculate"}
        for site in sites:
            target = assert_text(site["target"])
            locality = cm.structure.locality(target, max_depth=1)
            assert assert_records(locality["nodes"])[0]["symbol_id"] == target


def test_shape_site_continuation_is_bound_to_source_and_retains_variation(
    tmp_path: Path,
) -> None:
    for number in range(5):
        _write(
            tmp_path,
            f"source_{number}.py",
            _callback("run", "callback", "result", f"private message {number}"),
        )
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(overlap=True)
        group = assert_records(_family(first, "python_body_shapes")["groups"])[0]
        overlap = assert_object(first["overlap"])
        cursor = assert_text(overlap["cursor_prefix"]) + assert_text(
            group["next_sites_cursor"]
        )
        second = cm.structure.navigation_profile(overlap=True, overlap_cursor=cursor)
        continued = assert_records(_family(second, "python_body_shapes")["groups"])[0]
        assert continued["site_count"] == 5
        assert continued["literal_values"] == "different"
        assert len(assert_records(continued["sites"])) == 1
        assert assert_object(second["bounds"])["overlap_continuation"] == {
            "family": "python_body_shapes",
            "group_offset": 0,
            "site_offset": 4,
        }
        _write(
            tmp_path, "source_4.py", _callback("run", "callback", "result", "changed")
        )
        with pytest.raises(ValueError, match="cursor"):
            cm.structure.navigation_profile(overlap=True, overlap_cursor=cursor)


def test_terminal_shape_evidence_keeps_uncertainty_visible(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _write(tmp_path, "a.py", _callback("run", "callback", "result", "one"))
    _write(tmp_path, "b.py", _callback("run", "operation", "output", "two"))
    assert (
        main(
            ["--workspace", str(tmp_path), "navigation-profile", "--overlap", "--table"]
        )
        == 0
    )
    table = capsys.readouterr().out
    assert "Similar Python body syntax" in table
    assert "literals different" in table
    assert "semantic equivalence not established" in table


def test_shape_exclusions_and_file_sample_are_visible_in_the_table(
    tmp_path: Path,
) -> None:
    from hashmarks.navigation_table import navigation_table

    arguments = ",".join(f"a{i}" for i in range(513))
    for name in ("left", "right"):
        _write(
            tmp_path,
            name + ".py",
            "def collect(items):\n    values = [i for i in items]\n    return values\n"
            f"def wide({arguments}):\n    value = a0\n    return value\n",
        )
    with _codemap(tmp_path) as cm:
        packet = cm.structure.navigation_profile(overlap=True, overlap_file_limit=2)
    detail = assert_object(packet["overlap"])
    assert detail["body_shape_exclusions"] == {
        "parameter-limit": 2,
        "unsupported-scope": 2,
    }
    assert detail["body_limit_count"] == 0
    table = navigation_table(packet)
    assert "2 parameter-limit" in table and "2 unsupported-scope" in table
    assert "--overlap-file-limit 2" in table
    assert "absence" in table.lower()
