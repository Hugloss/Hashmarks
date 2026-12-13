"""Terminal overlap previews retain grouping reasons and display boundaries."""

from __future__ import annotations

import json

from hashmarks.navigation_table import navigation_table


def _packet(groups: dict[str, list[dict[str, object]]]) -> dict[str, object]:
    return {
        "selection": {},
        "summary": {},
        "freshness": {},
        "targets": [],
        "overlap": {
            "files_observed": 6,
            "files_skipped": 0,
            "more_files": False,
            "body_limit_count": 0,
            **{
                family: {
                    "observed_groups": len(groups.get(family, [])),
                    "groups": groups.get(family, []),
                }
                for family in (
                    "file_names",
                    "symbol_names",
                    "python_bodies",
                    "python_defaults",
                )
            },
        },
    }


def test_table_distinguishes_group_terms_and_shows_site_omissions() -> None:
    sites = [{"path": f"file{n}.py", "line": 1, "name": "run"} for n in range(4)]
    packet = _packet(
        {
            "symbol_names": [
                {"shared_terms": terms, "site_count": 6, "sites": sites}
                for terms in ("invoice load", "invoice save")
            ],
            "python_defaults": [
                {
                    "key": "timeout",
                    "syntax": "different-literals",
                    "site_count": 6,
                    "sites": sites,
                }
            ],
        }
    )
    before = json.dumps(packet, sort_keys=True)
    table = navigation_table(packet)
    assert 'terms: "invoice load"' in table
    assert 'terms: "invoice save"' in table
    assert 'key: "timeout"' in table
    assert "different-literals" in table
    assert table.count("showing 4 of 6 sites") == 3
    assert json.dumps(packet, sort_keys=True) == before


def test_table_escapes_group_terms_keys_and_site_identifiers() -> None:
    unsafe = 'control\n\r\t\x1b[31m"\\'
    site = {"path": unsafe, "line": 1, "name": unsafe}
    packet = _packet(
        {
            "file_names": [{"shared_terms": unsafe, "site_count": 1, "sites": [site]}],
            "python_defaults": [
                {
                    "key": unsafe,
                    "syntax": "matching-literals",
                    "site_count": 1,
                    "sites": [site],
                }
            ],
        }
    )
    table = navigation_table(packet)
    assert f"terms: {json.dumps(unsafe)}" in table
    assert f"key: {json.dumps(unsafe)}" in table
    assert unsafe not in table
    assert all(char not in table for char in ("\r", "\t", "\x1b"))
    assert table.count("1 site") == 2


def test_table_keeps_empty_group_counts_explicit() -> None:
    table = navigation_table(_packet({}))
    assert table.count("(showing 0 of 0)") == 4
    assert "No eligible indexed" in table
    assert "Overlap in 6 files, 0 skipped" in table


def test_table_shares_only_identical_labels_and_keeps_each_position() -> None:
    sites = [
        {"path": "src/a.py", "line": 1, "name": "a"},
        {"path": "src/b.py", "line": 1, "name": "b"},
    ]
    settings = [dict(site, name="MAX_SIZE", kind="module-assignment") for site in sites]
    data = _packet(
        {
            "file_names": [{"kind": "file", "site_count": 2, "sites": sites}],
            "python_defaults": [
                {"key": "max_size", "site_count": 2, "sites": settings}
            ],
        }
    )
    table = navigation_table(data)
    assert "src/a.py, src/b.py" in table
    assert "MAX_SIZE (module-assignment) at src/a.py:1, src/b.py:1" in table
    settings[1].update(kind="class-member", owner="Limits")
    changed = navigation_table(data)
    assert "src/a.py:1 MAX_SIZE (module-assignment)" in changed
    assert "src/b.py:1 MAX_SIZE (class-member in Limits)" in changed
