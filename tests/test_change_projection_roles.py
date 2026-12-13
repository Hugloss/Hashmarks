"""The same repository role and ownership facts feed both bounded projections."""

from __future__ import annotations

import pytest

from hashmarks.codemap.change_relationship_projection import change_impact_roles
from hashmarks.codemap.freshness_map import ownership_projection


@pytest.mark.parametrize(
    ("path", "roles"),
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
    ],
)
def test_ordered_domain_roles(path: str, roles: tuple[str, ...]) -> None:
    assert change_impact_roles(path) == roles


def test_summary_preserves_ambiguity_order_and_missing_fields() -> None:
    assert ownership_projection({}) is None
    assert ownership_projection({"ownership_resolution": None}) is None
    ambiguous = ownership_projection(
        {
            "ownership_resolution": {
                "owner_path": [],
                "selected": None,
                "status": "ambiguous",
                "extra": False,
            }
        }
    )
    assert ambiguous is not None
    assert list(ambiguous.items()) == [
        ("status", "ambiguous"),
        ("selected", None),
        ("owner_path", []),
    ]
    fact = {
        "status": "resolved",
        "selected": "src/engine.py",
        "via": "exact",
        "owner_path": [
            {
                "from": "tests/test_engine.py",
                "to": "src/engine.py",
                "relation": "imports",
            }
        ],
    }
    assert ownership_projection({"ownership_resolution": fact}) == fact
