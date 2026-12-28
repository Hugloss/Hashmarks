"""Literal source paths disclose declared defaults without runtime authority."""

from __future__ import annotations

import json
from collections.abc import Mapping
from copy import deepcopy
from pathlib import Path
from typing import cast

import pytest
from contract_assertions import assert_integer, assert_object, assert_records

from hashmarks.codemap import CodeMap
from hashmarks.codemap.static_python_backend_declarations import (
    StaticPythonBackendDeclarations,
)
from hashmarks.codemap.task_evidence_contract import (
    read_initial_projection,
    read_task_evidence,
)
from hashmarks.codemap.task_evidence_initial import (
    decode_initial_packet,
    encode_initial_packet,
    initial_packet_identity,
)
from hashmarks.digest import FILE_DOMAIN, hash_file
from hashmarks.evidence_inspection import task_first_look
from hashmarks.evidence_presentation import FORMATS
from hashmarks.evidence_presentation_response import presentation_response

TASK = "Default provider configuration in settings.py constructs a separate provider."


def _repository(root: Path, *, provider: str = "build_provider") -> None:
    (root / "settings.py").write_text(
        "from declarations import Field\n"
        "from providers import build_provider, shared_provider\n\n"
        "class Settings:\n"
        f"    provider: object = Field(default_factory={provider})\n"
    )
    (root / "providers.py").write_text(
        "def build_provider(): return object()\nshared_provider = object()\n"
    )
    (root / "declarations.py").write_text("def Field(**options): return options\n")


def _context(packet: Mapping[str, object]) -> dict[str, object]:
    if "encoding" in packet:
        packet = decode_initial_packet(packet)
    retrieval = cast("dict[str, object]", packet["retrieval"])
    rows = cast("list[dict[str, object]]", retrieval["results"])
    return cast(
        "dict[str, object]",
        next(row for row in rows if row["path"] == "settings.py")["field_declarations"],
    )


def _larger_declaration_file(root: Path) -> None:
    (root / "settings.py").write_text(
        "from declarations import Field\n"
        "from providers import build_provider\n"
        "class DeclarationRecord:\n"
        "    original: object\n    wrapped: object\n    reference: object\n"
        "class Settings:\n"
        "    enabled: bool = False\n"
        "    provider: object = Field(default_factory=build_provider)\n"
        "    serializer: object = Field(default_factory=object)\n"
        "    context: object = Field(default_factory=build_provider)\n"
        "    decorators: list = ()\n    get_dependency: object = None\n"
    )


def test_first_look_reuses_initial_field_positions_without_expanding_the_owner(
    tmp_path: Path,
) -> None:
    _larger_declaration_file(tmp_path)
    task = "Inspect Settings.provider in settings.py"
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        full = cm.tasks.evidence(task)
        initial = cm.tasks.evidence(task, result_mode="initial")
        unrelated = cm.tasks.evidence("Inspect settings.py")
    original = deepcopy(full)
    view = task_first_look(full)
    assert view == task_first_look(initial)
    assert full == original
    fields = assert_object(view["field_declarations"])
    assert fields["ownership_authority"] is False
    assert fields["negative_evidence_admissible"] is False
    assert fields["coverage"] == "incomplete"
    assert fields["omitted_fields"] == 5
    assert fields["omitted_groups"] == 1
    assert fields["source_revision"] == _context(full)["source_revision"]
    shown = assert_records(fields["shown"])
    assert len(shown) == 1
    assert shown[0]["path"] == "settings.py"
    assert shown[0]["class_name_syntax"] == "Settings"
    assert shown[0]["class_line"] == 7
    assert shown[0]["name"] == "provider"
    assert shown[0]["line"] == 9
    assert shown[0]["runtime_binding"] == "not-established"
    assert "build_provider" in json.dumps(shown[0]["default"])
    assert "serializer" not in json.dumps(fields)
    assert "field_declarations" not in task_first_look(unrelated)


@pytest.mark.parametrize("visibility", ["source", "outline", "deny"])
def test_first_look_separates_an_imported_field_from_the_requested_member(
    tmp_path: Path, visibility: str
) -> None:
    (tmp_path / "consumer.py").write_text(
        "from config import Record as Settings\nclass Local:\n    timeout: int = 0\n"
    )
    (tmp_path / "config.py").write_text(
        "class Record:\n    timeout: int = 5\n    secret: str = 'internal'\n"
    )
    if visibility != "source":
        (tmp_path / ".hashmarks-context.toml").write_text(
            f'[[rule]]\npattern = "config.py"\nvisibility = "{visibility}"\n'
        )
    task = "Inspect Settings.timeout in consumer.py"
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        full = cm.tasks.evidence(task)
        wire = cm.tasks.evidence(task, result_mode="initial")
    view = task_first_look(wire)
    assert view == task_first_look(full)
    assert (
        assert_object(assert_object(view["ownership"])["owner"])["path"]
        == "consumer.py"
    )
    fields = assert_object(view["field_declarations"])
    assert fields["requested_path"] == "consumer.py"
    assert fields["ownership_authority"] is False
    assert fields["negative_evidence_admissible"] is False
    assert fields["selector"] == "Settings.timeout"
    if visibility != "source":
        assert fields["state"] == "unavailable"
        assert "shown" not in fields
        assert "config.py" not in json.dumps(fields)
        return
    (field,) = assert_records(fields["shown"])
    assert field["path"] == "config.py"
    assert field["class_name_syntax"] == "Record"
    assert field["name"] == "timeout"
    assert field["line"] == 2
    assert field["default"] == {"state": "literal-kind-only", "kind": "integer"}
    assert "secret" not in json.dumps(fields)


def test_large_field_defaults_keep_their_locations_and_explicit_omissions(
    tmp_path: Path,
) -> None:
    keywords = ", ".join(f"option{i}=provider_{i}_{'x' * 110}" for i in range(8))
    (tmp_path / "settings.py").write_text(
        "".join(
            f"class Client{i}:\n    config: str = Field({keywords})\n" for i in range(3)
        )
    )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        task = "Inspect config in settings.py"
        full = cm.tasks.evidence(task)
        wire = cm.tasks.evidence(task, result_mode="initial")
    view = task_first_look(full)
    assert task_first_look(wire) == view
    fields = assert_object(view["field_declarations"])
    shown = assert_records(fields["shown"])
    assert [row["line"] for row in shown] == [2, 4, 6]
    assert assert_object(fields["shared"])["default"] == {
        "state": "direct-call-syntax",
        "details_omitted": True,
    }
    assert "provider_7" not in json.dumps(fields)
    assert "provider_7" in json.dumps(_context(wire))


@pytest.mark.parametrize("mode", ["default", "initial"])
@pytest.mark.parametrize("limit", [1, 3, 20])
def test_literal_file_exposes_declared_default_without_changing_authority(
    tmp_path: Path, mode: str, limit: int
) -> None:
    _repository(tmp_path)
    with CodeMap(tmp_path) as repository:
        repository.index.sync()
        action = repository.tasks.action_map(TASK, limit=limit)
        packet = repository.tasks.evidence(TASK, result_mode=mode, limit=limit)
    logical = (
        read_initial_projection(decode_initial_packet(packet))
        if mode == "initial"
        else read_task_evidence(packet)
    )
    context = _context(packet)
    assert context["state"] == "observed"
    assert context["ownership_authority"] is False
    assert context["negative_evidence_admissible"] is False
    assert (
        context["source_revision"]
        == hash_file(tmp_path / "settings.py", domain=FILE_DOMAIN).hash
    )
    groups = cast("list[dict[str, object]]", context["groups"])
    assert len(groups) == 1
    value = cast("dict[str, object]", groups[0]["value"])
    assert value["runtime_binding"] == "not-established"
    assert value["inherited_fields"] == "not-established"
    assert value["coverage"] == "incomplete"
    fields = cast("list[dict[str, object]]", value["fields"])
    assert fields[0]["name"] == "provider"
    assert (fields[0]["line"], fields[0]["end_line"]) == (5, 5)
    default = cast("dict[str, object]", fields[0]["default"])
    assert default["keyword_references"] == [
        {
            "keyword": "default_factory",
            "reference": {"state": "name-syntax", "name": "build_provider"},
        }
    ]
    owner = logical["ownership"]["owner"]
    admitted_owner = action["admitted_edit"]
    assert owner is not None and admitted_owner is not None
    for key in ("path", "qualname", "start_line", "end_line"):
        assert owner.get(key) == admitted_owner.get(key)
    assert (
        logical["ownership"]["authority_proof_identity"]
        == (action["ownership_authority"]["authority_proof_identity"])
    )
    assert (
        logical["ownership"]["ambiguity"]["ambiguous"]
        == (action["ambiguity"]["ambiguous"])
    )
    selected = logical["verification"]["selected"]
    admitted = action["verify"]
    assert (selected or {}).get("path") == (admitted or {}).get("path")
    for format in FORMATS:
        response = presentation_response(
            "task_evidence", packet, result_mode=mode, format=format
        )
        native = cast("dict[str, object]", response.get("result", response))
        assert _context(native) == context
        if format != "none":
            assert "default_factory" in json.dumps(response["presentation"])


@pytest.mark.parametrize("visibility", ["deny", "outline"])
def test_declared_defaults_require_source_visibility(
    tmp_path: Path, visibility: str
) -> None:
    _repository(tmp_path)
    (tmp_path / ".hashmarks-context.toml").write_text(
        f'[[rule]]\npattern = "settings.py"\nvisibility = "{visibility}"\n'
    )
    with CodeMap(tmp_path) as repository:
        repository.index.sync()
        packet = repository.tasks.evidence(TASK, result_mode="initial")
    assert "default_factory" not in json.dumps(decode_initial_packet(packet))


def test_reopened_configuration_does_not_replay_the_old_default(tmp_path: Path) -> None:
    _repository(tmp_path)
    state = tmp_path / ".hashmarks" / "state"
    with CodeMap(tmp_path, state_dir=state) as repository:
        repository.index.sync()
        before = _context(repository.tasks.evidence(TASK))
    _repository(tmp_path, provider="shared_provider")
    with CodeMap(tmp_path, state_dir=state) as repository:
        after = _context(repository.tasks.evidence(TASK, result_mode="initial"))
    assert before["source_revision"] != after["source_revision"]
    assert "build_provider" not in json.dumps(after)
    assert "shared_provider" in json.dumps(after)


def test_field_group_bound_preserves_explicit_omissions_and_unknown_absence(
    tmp_path: Path,
) -> None:
    (tmp_path / "settings.py").write_text(
        "".join(f"class Config{i}:\n    field{i}: int = {i}\n" for i in range(5))
    )
    with CodeMap(tmp_path) as repository:
        repository.index.sync()
        context = _context(repository.tasks.evidence(TASK, result_mode="initial"))
    assert (context["observed"], context["returned"], context["omitted"]) == (5, 3, 2)
    assert context["coverage"] == "incomplete"
    assert context["negative_evidence_admissible"] is False
    assert all(
        assert_object(group["absence"])["state"] == "unknown"
        for group in assert_records(context["groups"])
    )


def test_task_matches_field_before_limiting_classes(tmp_path: Path) -> None:
    (tmp_path / "settings.py").write_text(
        "class Red:\n    red: int = 1\n"
        "class Blue:\n    blue: int = 2\n"
        "class Green:\n    green: int = 3\n"
        "class Timeouts:\n    retry_interval: int = 9\n"
    )
    task = "Inspect retry_interval in settings.py"
    with CodeMap(tmp_path) as repository:
        repository.index.sync()
        full = _context(repository.tasks.evidence(task))
        initial = _context(repository.tasks.evidence(task, result_mode="initial"))
    for context in (full, initial):
        assert (context["observed"], context["returned"], context["omitted"]) == (
            4,
            3,
            1,
        )
        assert context["coverage"] == "incomplete"
        assert context["negative_evidence_admissible"] is False
    fields = [
        assert_records(assert_object(group["value"])["fields"])
        for group in assert_records(full["groups"])
    ]
    assert [[field["name"] for field in group] for group in fields] == [
        ["red"],
        ["blue"],
        ["retry_interval"],
    ]
    displayed = assert_records(initial["groups"])
    assert len(displayed) == 1
    assert assert_object(displayed[0]["value"])["fields"] == fields[2]
    assert assert_object(initial["initial_field_projection"])[
        "source_field_indexes"
    ] == [[2, 0]]


@pytest.mark.parametrize("mode", ["default", "initial"])
@pytest.mark.parametrize("selector", ["Client.timeout", "settings.Client.timeout"])
def test_dotted_field_uses_declaring_class_before_the_group_limit(
    tmp_path: Path, mode: str, selector: str
) -> None:
    (tmp_path / "settings.py").write_text(
        "class Batch:\n    timeout: int = 1\n"
        "class Database:\n    timeout: int = 2\n"
        "class Proxy:\n    timeout: int = 3\n"
        "class Client:\n    timeout: int = 15\n    attempts: int = 2\n"
    )
    with CodeMap(tmp_path) as cm:
        ctx = _context(
            cm.tasks.evidence(f"Inspect {selector} in settings.py", result_mode=mode)
        )
        bare = _context(
            cm.tasks.evidence("Inspect timeout in settings.py", result_mode=mode)
        )
        unknown = [
            _context(
                cm.tasks.evidence(
                    f"Inspect {expression} in settings.py", result_mode=mode
                )
            )
            for expression in (
                "instance.timeout",
                "items[0].Client.timeout",
                "store.current().Client.timeout",
            )
        ]
    assert (ctx["observed"], ctx["returned"], ctx["omitted"]) == (4, 1, 3)
    assert (
        ctx["coverage"] == "incomplete" and ctx["negative_evidence_admissible"] is False
    )
    (group,) = assert_records(ctx["groups"])
    assert assert_object(group["scope"])["class_name_syntax"] == "Client"
    fields = assert_records(assert_object(group["value"])["fields"])
    assert [f["name"] for f in fields] == (
        ["timeout", "attempts"] if mode == "default" else ["timeout"]
    )
    assert fields[0]["line"] == 8
    choice = assert_object(ctx["initial_field_selection"])
    assert choice["fields"] == [[0, 0]] and choice["selection_authority"] is False
    for fallback in (bare, *unknown):
        assert [
            assert_object(g["scope"])["class_name_syntax"]
            for g in assert_records(fallback["groups"])
        ] == ["Batch", "Database", "Proxy"]


def test_nested_and_repeated_qualified_fields_keep_each_real_occurrence(
    tmp_path: Path,
) -> None:
    (tmp_path / "settings.py").write_text(
        "class First:\n    class Options:\n        timeout: int = 1\n"
        "class Second:\n    class Options:\n        timeout: int = 2\n"
        "class Second:\n    class Options:\n        timeout: int = 3\n"
        "class Café:\n    retries: int = 4\n"
    )
    with CodeMap(tmp_path) as cm:
        for task in (
            "Second.Options.timeout and Café.retries",
            "Second.Options.timeout and retries",
        ):
            ctx = _context(
                cm.tasks.evidence(
                    f"Inspect {task} in settings.py", result_mode="initial"
                )
            )
            assert [
                (f["name"], f["line"])
                for g in assert_records(ctx["groups"])
                for f in assert_records(assert_object(g["value"])["fields"])
            ] == [("timeout", 6), ("timeout", 9), ("retries", 11)]
        decomposed = _context(
            cm.tasks.evidence(
                "Inspect Cafe\u0301.retries in settings.py", result_mode="initial"
            )
        )
        assert (decomposed["returned"], decomposed["omitted"]) == (1, 3)


def test_literal_field_survives_competing_partial_class_and_field_matches(
    tmp_path: Path,
) -> None:
    (tmp_path / "settings.py").write_text(
        "class Count:\n    retry_count: int\n    retry_window: int\n"
        "class Policy:\n    retry_policy: str\n"
        "class Delay:\n    retry_delay: int\n"
        "class Timeouts:\n    interval_seconds: int\n    retry_interval: int\n"
    )
    with CodeMap(tmp_path) as repository:
        repository.index.sync()
        context = _context(
            repository.tasks.evidence(
                "Inspect retry_interval in settings.py", result_mode="initial"
            )
        )
    assert (context["observed"], context["returned"], context["omitted"]) == (4, 3, 1)
    assert assert_object(context["initial_field_selection"])["matched"] == 6
    assert [
        [
            field["name"]
            for field in assert_records(assert_object(group["value"])["fields"])
        ]
        for group in assert_records(context["groups"])
    ] == [["retry_count", "retry_window"], ["retry_interval"]]
    projection = assert_object(context["initial_field_projection"])
    assert projection["source_group_indexes"] == [0, 2]
    assert projection["source_field_indexes"] == [[0, 0], [0, 1], [2, 1]]
    assert (
        projection["observed_fields"],
        projection["returned_fields"],
        projection["omitted_fields"],
    ) == (5, 3, 2)


def test_provider_bound_failure_is_incomplete_disclosure_not_absent_fields(
    tmp_path: Path,
) -> None:
    (tmp_path / "settings.py").write_text(
        "class Settings:\n" + "".join(f"    field{i}: int = {i}\n" for i in range(25))
    )
    with CodeMap(tmp_path) as repository:
        repository.index.sync()
        packet = repository.tasks.evidence(TASK, result_mode="initial")
    context = _context(packet)
    assert context["state"] == "unavailable"
    assert context["coverage"] == "incomplete"
    assert context["negative_evidence_admissible"] is False
    assert "groups" not in context
    assert "observed" not in context


def test_empty_syntax_observation_does_not_establish_field_absence(
    tmp_path: Path,
) -> None:
    (tmp_path / "settings.py").write_text("class Settings:\n    pass\n")
    with CodeMap(tmp_path) as repository:
        repository.index.sync()
        packet = repository.tasks.evidence(TASK)
    assert all(
        "field_declarations" not in row for row in packet["retrieval"]["results"]
    )
    assert packet["retrieval"]["ownership_authority"] is False


def test_task_fields_retain_canonical_declaration_values_and_qualifiers(
    tmp_path: Path,
) -> None:
    _repository(tmp_path)
    with CodeMap(tmp_path) as repository:
        repository.index.sync()
        discovery = repository.declarations.discover(
            [
                StaticPythonBackendDeclarations(
                    paths=("settings.py",),
                    include_model_fields=False,
                    include_environment_reads=False,
                    include_class_fields=True,
                )
            ]
        )
        context = _context(repository.tasks.evidence(TASK))
    assert context["repository"] == discovery["repository"]
    assert context["discovery_identity"] == discovery["observation_identity"]
    canonical = assert_records(assert_object(discovery["declarations"])["groups"])[0]
    actual = assert_records(context["groups"])[0]
    declaration = assert_records(canonical["declarations"])[0]
    for key in (
        "value",
        "value_state",
        "semantic_value_authority",
        "evidence_state",
        "producer",
    ):
        assert actual[key] == declaration[key]
    for key in ("scope", "coverage", "correspondence", "absence"):
        assert actual[key] == canonical[key]


def test_initial_fields_preserve_target_syntax_and_account_for_other_fields(
    tmp_path: Path,
) -> None:
    _repository(tmp_path)
    _larger_declaration_file(tmp_path)
    with CodeMap(tmp_path) as repository:
        repository.index.sync()
        full = repository.tasks.evidence(TASK)
        wire = repository.tasks.evidence(TASK, result_mode="initial")
    initial = decode_initial_packet(wire)
    all_fields = [
        field
        for group in assert_records(_context(full)["groups"])
        for field in assert_records(assert_object(group["value"])["fields"])
    ]
    displayed = [
        field
        for group in assert_records(_context(wire)["groups"])
        for field in assert_records(assert_object(group["value"])["fields"])
    ]
    assert len(all_fields) == 9
    assert displayed == [field for field in all_fields if field["name"] == "provider"]
    omissions = assert_object(assert_object(initial["initial_projection"])["omissions"])
    collections = assert_object(omissions["collections"])
    field_bounds = [
        assert_object(value)
        for path, value in collections.items()
        if "/field_declarations/" in path and path.endswith("/fields")
    ]
    assert sum(assert_integer(bound["omitted"]) for bound in field_bounds) == 8
    assert _context(wire)["negative_evidence_admissible"] is False


def _pointer(value: object, pointer: str) -> object:
    for part in pointer.lstrip("/").split("/") if pointer else []:
        key = part.replace("~1", "/").replace("~0", "~")
        value = (
            value[int(key)] if isinstance(value, list) else assert_object(value)[key]
        )
    return value


def _read_field_scope(
    native: Mapping[str, object], view: Mapping[str, object], base: str
) -> dict[str, object]:
    result = deepcopy(assert_object(_pointer(native, base + str(view["metadata_ref"]))))
    for key, value in view.items():
        if key in {"metadata_ref", "metadata_ref_base"}:
            continue
        if key == "groups":
            result[key] = [
                _read_field_scope(native, group, base)
                for group in assert_records(value)
            ]
        elif key == "value":
            result[key] = _read_field_scope(native, assert_object(value), base)
        else:
            result[key] = deepcopy(value)
    return result


@pytest.mark.parametrize("format", ["compact", "text"])
def test_field_display_recovers_all_native_qualifiers_and_future_metadata(
    tmp_path: Path, format: str
) -> None:
    _repository(tmp_path)
    with CodeMap(tmp_path) as repository:
        repository.index.sync()
        logical = decode_initial_packet(
            repository.tasks.evidence(TASK, result_mode="initial")
        )
    context = _context(logical)
    context["future/key~"] = {"false": False, "zero": 0, "unknown": None}
    groups = assert_records(context["groups"])
    groups[0]["future_qualification"] = False
    assert_object(groups[0]["value"])["future_qualification"] = 0
    logical["evidence_packet_identity"] = initial_packet_identity(logical)
    response = presentation_response(
        "task_evidence",
        encode_initial_packet(logical),
        result_mode="initial",
        format=format,
    )
    projection = assert_object(response["presentation"])
    if format == "compact":
        group = next(
            group
            for group in assert_records(projection["groups"])
            if group["family"] == "retrieval_evidence"
        )
        finding = next(
            finding
            for finding in assert_records(group["findings"])
            if "field_declarations" in assert_object(finding["details"])
        )
        view = assert_object(assert_object(finding["details"])["field_declarations"])
    else:
        line = next(
            line
            for line in str(projection["text"]).splitlines()
            if line.startswith("Declared field syntax @ ")
        )
        view = assert_object(json.loads(line.partition(": ")[2]))
    assert _read_field_scope(logical, view, str(view["metadata_ref_base"])) == context
    assert "default_factory" in json.dumps(view)
    assert decode_initial_packet(assert_object(response["result"])) == logical


@pytest.mark.parametrize(
    "transport", ["cli", pytest.param("mcp", marks=pytest.mark.host_mcp_sdk)]
)
def test_initial_field_syntax_survives_real_transports(
    tmp_path: Path, transport: str
) -> None:
    from scripts.repository_evaluation.backend_transport import capture_cli, capture_mcp

    _repository(tmp_path)
    _larger_declaration_file(tmp_path)
    state = tmp_path / ".hashmarks"
    with CodeMap(tmp_path, state_dir=state) as repository:
        repository.index.sync()
        expected = _context(repository.tasks.evidence(TASK, result_mode="initial"))
    case = {
        "operation": "task_evidence",
        "inputs": {"task": TASK, "result_mode": "initial"},
    }
    capture = capture_cli if transport == "cli" else capture_mcp
    observations = capture(tmp_path, state, case)
    assert len(observations) == len(FORMATS)
    for observation in observations:
        response = observation["response"]
        assert _context(response.get("result", response)) == expected
        if observation["format"] != "none":
            assert "default_factory" in observation["consumer_visible_response"]
        if observation["format"] in {"compact", "text"}:
            assert observation["estimated_tokens"] <= 4000
