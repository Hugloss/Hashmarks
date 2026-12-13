"""Field evidence can change independently of the literal edit candidate."""

from pathlib import Path

import pytest
from contract_assertions import assert_present

from hashmarks import CodeMap
from hashmarks.codemap.task_evidence_types import TaskEvidencePacket
from hashmarks.evidence_inspection import post_change_view

_CLASS = "class Client:\n    timeout: int = 42\n"
_TASK = "Inspect Client.timeout in settings.py"


def _field_detail(packet: TaskEvidencePacket, key: str = "state") -> object:
    for row in packet["retrieval"]["results"]:
        if "field_declarations" in row:
            return row["field_declarations"].get(key)
    return None


@pytest.mark.parametrize(
    ("source", "expected_state"),
    [
        (_CLASS.replace("42", "43"), "observed"),
        ("class Client:\n    pass\n", None),
        (_CLASS + "".join(f"    field{i}: str\n" for i in range(25)), "unavailable"),
    ],
    ids=["new-member-bytes", "no-observation", "provider-limit"],
)
def test_changed_field_disclosure_stays_an_invalidation_not_an_absence_claim(
    tmp_path: Path, source: str, expected_state: str | None
) -> None:
    member = tmp_path / "settings.py"
    member.write_text(_CLASS)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        previous = cm.tasks.evidence(_TASK)
        member.write_text(source)
        delta, current = cm.changes.task_delta_observation(
            _TASK, ["settings.py"], previous_evidence=previous
        )
    assert _field_detail(previous) == "observed"
    assert _field_detail(current) == expected_state
    assert "field-declarations" in delta["invalidated"]
    assert "field-declarations" not in delta["reused"]
    assert "replacement" not in delta
    view = post_change_view(delta)
    assert view["invalidated"] == delta["invalidated"]
    assert view["negative_evidence_admissible"] is False


def test_unrelated_generation_does_not_invalidate_or_claim_reuse_of_fields(
    tmp_path: Path,
) -> None:
    (tmp_path / "settings.py").write_text(_CLASS)
    other = tmp_path / "other.py"
    other.write_text("class Other: pass\n")
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        previous = cm.tasks.evidence(_TASK)
        other.write_text("class Other:\n    age: int\n")
        delta, current = cm.changes.task_delta_observation(
            _TASK, ["other.py"], previous_evidence=previous
        )
    assert _field_detail(previous) == _field_detail(current) == "observed"
    assert delta["generation_after"] > delta["generation_before"]
    assert "field-declarations" not in delta["invalidated"]
    assert "field-declarations" not in delta["reused"]
    assert "replacement" not in delta


@pytest.mark.parametrize("change", ["target", "reroute", "lost", "unrelated"])
def test_imported_field_changes_preserve_the_consumer_role(
    tmp_path: Path, change: str
) -> None:
    (tmp_path / "pkg").mkdir()
    facade = "pkg/__init__.py"
    target = "pkg/settings.py"
    (tmp_path / "consumer.py").write_text("from pkg import Config as Settings\n")
    (tmp_path / facade).write_text("from .settings import Client as Config\n")
    (tmp_path / target).write_text(_CLASS)
    (tmp_path / "other.py").write_text(_CLASS)
    task = "Inspect Settings.timeout in consumer.py"
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        previous = cm.tasks.evidence(task)
        path, text = {
            "target": (target, _CLASS.replace("42", "70")),
            "reroute": (facade, "from other import Client as Config\n"),
            "lost": (target, "class Client: pass\n"),
            "unrelated": ("other.py", _CLASS.replace("42", "70")),
        }[change]
        (tmp_path / path).write_text(text)
        delta, current = cm.changes.task_delta_observation(
            task, [path], previous_evidence=previous
        )
        fresh = cm.tasks.evidence(task)
    assert _field_detail(previous, "declaration_path") == target
    assert _field_detail(current) == ("unavailable" if change == "lost" else "observed")
    if change == "reroute":
        assert _field_detail(current, "declaration_path") == "other.py"
        assert _field_detail(previous, "source_revision") == _field_detail(
            current, "source_revision"
        )
    assert current["retrieval"]["results"] == fresh["retrieval"]["results"]
    assert assert_present(current["ownership"]["owner"])["path"] == "consumer.py"
    assert "owner" in delta["reused"]
    assert "candidate-source-revision" in delta["reused"]
    assert ("field-declarations" in delta["invalidated"]) is (change != "unrelated")
    assert "field-declarations" not in delta["reused"]
    assert "replacement" not in delta
