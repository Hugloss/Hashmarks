"""Shared projections retain repository roles and qualified ownership facts."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType

import pytest
from contract_assertions import assert_object, assert_records
from test_evidence_freshness_map import _repo

from hashmarks.codemap import CodeMap
from hashmarks.codemap.change_relationship_projection import change_impact_roles
from hashmarks.codemap.freshness_map import project_ownership_summary


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("src/engine.py", ("implementation",)),
        ("tests/test_engine.py", ("verification",)),
        ("schema.json", ("contract", "build_config")),
        ("AGENTS.md", ("contract", "orientation")),
        ("docs/architecture.md", ("orientation",)),
        ("Makefile", ("build_config",)),
        ("scripts/build.sh", ("build_config",)),
        ("unknown.bin", ("other",)),
        ("src/test_factory.py", ("implementation",)),
        ("src/schema.py", ("contract", "implementation")),
        ("tests/test_schema.py", ("verification", "contract")),
    ],
)
def test_impact_roles_preserve_order_and_nonexclusive_domains(
    path: str, expected: tuple[str, ...]
) -> None:
    assert change_impact_roles(path) == expected


def test_both_impact_views_retain_multi_role_and_missing_paths(tmp_path: Path) -> None:
    (tmp_path / "source.py").write_text("def value(): return 1\n")
    (tmp_path / "schema.py").write_text(
        "from source import value\ndef transform(): return value()\n"
    )
    with CodeMap(tmp_path) as repository:
        relationship = repository.changes.impact("source.py")
        task = repository.changes.task_impact(
            "Change schema.transform", ["schema.py", "missing_schema.json"]
        )

    surfaces = assert_object(relationship["surfaces"])
    for role in ("contract", "implementation"):
        assert [row["path"] for row in assert_records(surfaces[role])] == ["schema.py"]
    changed = {row["path"]: row for row in assert_records(task["changed"])}
    assert changed["schema.py"]["roles"] == ["contract", "implementation"]
    assert changed["missing_schema.json"] == {
        "path": "missing_schema.json",
        "state": "missing",
        "roles": ["contract", "build_config"],
    }


@pytest.mark.parametrize(
    ("action", "expected"),
    [
        ({}, None),
        ({"ownership_resolution": None}, None),
        ({"ownership_resolution": "unknown"}, None),
        ({"ownership_resolution": {}}, {}),
        (
            {"ownership_resolution": {"selected": None, "status": "ambiguous"}},
            {"status": "ambiguous", "selected": None},
        ),
        (
            {
                "ownership_resolution": {
                    "owner_path": [],
                    "via": None,
                    "status": "unresolved",
                    "diagnostic": "not part of the summary",
                }
            },
            {"status": "unresolved", "via": None, "owner_path": []},
        ),
        (
            {
                "ownership_resolution": MappingProxyType(
                    {
                        "via": "import",
                        "selected": "src/engine.py",
                        "status": "resolved",
                        "owner_path": [
                            {
                                "from": "tests/test_engine.py",
                                "to": "src/engine.py",
                                "relation": "imports",
                            }
                        ],
                    }
                )
            },
            {
                "status": "resolved",
                "selected": "src/engine.py",
                "via": "import",
                "owner_path": [
                    {
                        "from": "tests/test_engine.py",
                        "to": "src/engine.py",
                        "relation": "imports",
                    }
                ],
            },
        ),
    ],
)
def test_ownership_summary_preserves_partial_unknown_and_mapping_facts(
    action: Mapping[str, object], expected: dict[str, object] | None
) -> None:
    observed = project_ownership_summary(action)
    assert observed == expected
    if expected is not None:
        assert observed is not None
        assert list(observed) == list(expected)


def test_public_packets_share_selected_ownership_facts(tmp_path: Path) -> None:
    task = _repo(tmp_path)
    with CodeMap(tmp_path) as repository:
        freshness = repository.changes.freshness_map(task, ["src/case/engine.py"])
        cross = repository.cross_repository.packet(task, ["src/case/engine.py"])

    entry = next(
        row
        for row in assert_records(freshness["entries"])
        if row["kind"] == "ownership"
    )
    facts = assert_object(entry["facts"])
    assert facts["selected"] == "src/case/engine.py"
    assert facts["via"] == "import"
    assert "status" not in facts
    assert assert_object(cross["affected_ownership_surface"])["ownership"] == facts
