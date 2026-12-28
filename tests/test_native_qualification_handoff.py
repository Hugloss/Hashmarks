import json
import subprocess
import sys
import textwrap

import pytest
from contract_assertions import assert_array, assert_object, assert_text

from hashmarks.qualification_units import _native_qualification_handoff_from_plan


def test_pure_handoff_validation_loads_no_developer_plan_construction(
    repository_qualification_handoff: dict[str, object],
) -> None:
    code = textwrap.dedent(
        """
        import json
        import sys
        from hashmarks.qualification_handoff import validate_native_qualification_handoff
        assert "hashmarks.qualification_units" not in sys.modules
        from hashmarks.qualification_units import validate_native_qualification_handoff as public
        assert public is validate_native_qualification_handoff
        from hashmarks.consumer_conformance import _bundle_handoff_reasons
        handoff = json.load(sys.stdin)
        producer = handoff["producer"]["implementation_identity"]
        assert public(handoff)["valid"]
        assert _bundle_handoff_reasons(handoff, producer) == []
        handoff["units"][0]["kind"] = []
        assert "invalid-qualification-unit-kind" in public(handoff)["reasons"]
        assert "handoff:invalid-qualification-unit-kind" in _bundle_handoff_reasons(handoff, producer)
        assert validate_native_qualification_handoff({})["valid"] is False
        loaded = [
            name
            for name in (
                "hashmarks._development.qualification_economics",
                "hashmarks.qualification_classification",
                "hashmarks._development.test_shards",
                "hashmarks.test_shards",
            )
            if name in sys.modules
        ]
        assert loaded == [], loaded
        """
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        input=json.dumps(repository_qualification_handoff),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_native_handoff_is_provenance_bound_without_execution_layout_authority(
    repository_qualification_plan: dict[str, object],
) -> None:
    first = _native_qualification_handoff_from_plan(repository_qualification_plan)
    second = _native_qualification_handoff_from_plan(repository_qualification_plan)
    assert first == second
    assert assert_text(
        assert_object(first["producer"])["implementation_identity"]
    ).startswith("sha256:")
    assert first["repository_identity"]
    assert assert_text(first["membership_identity"]).startswith("sha256:")
    assert assert_text(first["classification_identity"]).startswith("sha256:")
    assert assert_text(first["classification_policy_identity"]).startswith("sha256:")
    assert assert_text(first["plan_identity"]).startswith("sha256:")
    assert assert_text(first["handoff_identity"]).startswith("sha256:")
    assert first["execution_authority"] == "external"
    assert first["result_authority"] == "external"
    assert first["certification_authority"] == "external"
    assert first["may_regroup"] is True
    assert all(
        "preferred_granularity" in assert_object(unit)
        for unit in assert_array(first["units"])
    )
    forbidden = {
        "workers",
        "timeout",
        "retry",
        "ordering",
        "subprocesses",
        "bisection",
        "resume",
    }
    assert forbidden.isdisjoint(first)


@pytest.mark.parametrize(
    ("field", "reason"),
    [
        ("kind", "invalid-qualification-unit-kind"),
        ("preferred_granularity", "invalid-qualification-unit-granularity"),
    ],
)
@pytest.mark.parametrize("value", [[], {}])
def test_malformed_unit_fields_are_validation_failures(
    field: str, reason: str, value: object
) -> None:
    from hashmarks.qualification_handoff import validate_native_qualification_handoff

    result = validate_native_qualification_handoff({"units": [{field: value}]})
    assert not result["valid"]
    assert reason in result["reasons"]
