"""Assignment sites in overlap retain their lexical scope and qualification."""

from __future__ import annotations

import json
from pathlib import Path
from textwrap import indent

import pytest
from contract_assertions import assert_object, assert_records, assert_text
from test_structural_locality import _codemap, _write

from hashmarks import overlap_evidence_page
from hashmarks.navigation_table import navigation_table


def _defaults(packet: dict[str, object]) -> dict[str, dict[str, object]]:
    return {
        str(g["key"]): g
        for g in overlap_evidence_page(packet, "python_defaults").groups
    }


def test_conditional_defaults_precede_group_and_site_limits(tmp_path: Path) -> None:
    source = (
        "RETRIES = 2\n"
        "if fast:\n"
        "    RETRIES = 1\n"
        "    MODE = OTHER = 3\n"
        "class Config:\n"
        "    size: int = 1\n"
        "    if flag:\n"
        "        size: int = 4\n"
        "    else:\n"
        "        size: int = private_expression()\n"
    )
    _write(tmp_path, "a.py", source)
    _write(tmp_path, "b.py", "RETRIES = 2\nMODE = OTHER = 2\nsize: int = 1\n")
    with _codemap(tmp_path) as cm:
        packet = cm.structure.navigation_profile(overlap=True, limit=1)
    groups = _defaults(packet)
    assert set(groups) == {"retries", "mode", "other", "size"}
    assert groups["retries"]["syntax"] == "different-literals"
    assert groups["retries"]["site_count"] == 3
    assert groups["mode"]["syntax"] == groups["other"]["syntax"] == "different-literals"
    assert groups["size"]["syntax"] == "expression-present"
    assert groups["size"]["site_count"] == 4
    settings = assert_records(groups["size"]["sites"])
    assert [
        (s["line"], s["owner"], s["kind"]) for s in settings if s["path"] == "a.py"
    ] == [
        (6, "Config", "class-member"),
        (8, "Config", "class-member"),
        (10, "Config", "class-member"),
    ]
    assert "private_expression" not in json.dumps(packet)
    assert "private_expression" not in navigation_table(packet)
    assert packet["negative_evidence_admissible"] is False


@pytest.mark.parametrize(
    "suite",
    [
        "if flag:\n    pass\nelif other:\n    VALUE = 2\n",
        "for item in items:\n    VALUE = 2\n",
        "while cond:\n    pass\nelse:\n    VALUE = 2\n",
        "with manager():\n    VALUE = 2\n",
        "try:\n    read()\nexcept Error:\n    VALUE = 2\n",
        "try:\n    read()\nexcept* Error:\n    VALUE = 2\n",
        "try:\n    pass\nfinally:\n    VALUE = 2\n",
        "match config:\n    case 3:\n        VALUE = 2\n",
    ],
)
def test_control_flow_does_not_change_default_ownership(
    tmp_path: Path,
    suite: str,
) -> None:
    # Identically spelled class/function owners do not identify the same suite.
    text = (
        suite
        + "class Settings:\n"
        + indent(suite, "    ")
        + "def Settings():\n"
        + indent(suite, "    ")
    )
    _write(tmp_path, "one.py", text)
    _write(tmp_path, "two.py", "VALUE = 1\n")
    with _codemap(tmp_path) as cm:
        packet = cm.structure.navigation_profile(overlap=True)
    (group,) = _defaults(packet).values()
    assert group["site_count"] == 3
    assert group["syntax"] == "different-literals"
    assert [
        (s["owner"], s["kind"])
        for s in assert_records(group["sites"])
        if s["path"] == "one.py"
    ] == [(None, "module-assignment"), ("Settings", "class-member")]


def test_scope_redirects_and_nested_scopes_cannot_manufacture_class_fields(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "a.py",
        "class Outer:\n"
        "    if True:\n"
        "        global MODE\n"
        "    MODE = 3\n"
        "    def method(self):\n"
        "        LOCAL = 1\n"
        "        class Inner:\n"
        "            if flag:\n"
        "                nonlocal LOCAL\n"
        "                LOCAL = 2\n"
        "                size: int = 7\n"
        "class Outer:\n"
        "    MODE = 2\n"
        "def local():\n"
        "    if flag:\n"
        "        PRIVATE = 4\n",
    )
    _write(tmp_path, "b.py", "MODE = LOCAL = PRIVATE = 1\nsize: int = 3\n")
    with _codemap(tmp_path) as cm:
        groups = _defaults(cm.structure.navigation_profile(overlap=True))
    assert set(groups) == {"mode", "size"}
    assert [
        (s["kind"], s["owner"])
        for s in assert_records(groups["mode"]["sites"])
        if s["path"] == "a.py"
    ] == [("module-assignment", None), ("class-member", "Outer")]
    assert assert_records(groups["size"]["sites"])[0]["owner"] == "Outer.method.Inner"


def test_continuation_keeps_hidden_late_difference_and_rechecks_edits(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "a.py", "LIMIT = 1\n" * 4 + "if flag:\n    LIMIT = 7\n")
    _write(tmp_path, "b.py", "LIMIT = 1\n")
    _write(tmp_path, "c.py", "if flag:\n    LIMIT = unseen()\n")
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern="c.py"\nvisibility="outline"\n',
    )
    with _codemap(tmp_path) as cm:
        read = cm.structure.navigation_profile
        first = read(overlap=True)
        page = overlap_evidence_page(first, "python_defaults")
        assert page.groups[0]["syntax"] == "different-literals"
        assert page.groups[0]["site_count"] == 6
        cursor = assert_text(page.site_cursor(0))
        following = read(overlap=True, overlap_cursor=cursor)
        last = _defaults(following)["limit"]
        assert last["syntax"] == "different-literals"
        assert [s["line"] for s in assert_records(last["sites"])] == [4, 6]
        assert read(overlap=True) == first
        assert assert_object(first["overlap"])["files_observed"] == 2
        _write(tmp_path, "a.py", "LIMIT = 1\n" * 4 + "if flag:\n    LIMIT = 1\n")
        with pytest.raises(ValueError, match="no longer matches"):
            read(overlap=True, overlap_cursor=cursor)
        assert _defaults(read(overlap=True))["limit"]["syntax"] == "matching-literals"
