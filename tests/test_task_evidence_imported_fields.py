"""Imported field locators are source evidence, never runtime or edit authority."""

import json
from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks import CodeMap
from hashmarks.codemap.task_evidence_initial import decode_initial_packet
from hashmarks.digest import FILE_DOMAIN, hash_file
from hashmarks.evidence_presentation import present_repository_evidence

_CLASS = "class Client:\n    timeout: int = 42\n    attempts: int = 2\n"
_DECOYS = "".join(f"class Local{i}:\n    timeout: int = {i}\n" for i in range(3))
_TARGET = "pkg/settings.py"
_FACADE = "pkg/__init__.py"
_TASK = "Inspect Settings.timeout in consumer.py"


def _fixture(root: Path, imports: str = "from pkg import Config as Settings") -> None:
    (root / "pkg").mkdir(parents=True)
    (root / _FACADE).write_text(
        'from .settings import Client as Config\n__all__ = ["Config"]\n'
    )
    (root / _TARGET).write_text(_CLASS)
    (root / "other.py").write_text(_CLASS.replace("42", "99"))
    (root / "consumer.py").write_text(imports + "\n" + _DECOYS)


def _fields(packet: object, path: str = "consumer.py") -> dict[str, object]:
    data = assert_object(packet)
    if "encoding" in data:
        data = decode_initial_packet(data)
    rows = assert_records(assert_object(data["retrieval"])["results"])
    row = next(item for item in rows if item["path"] == path)
    return assert_object(row["field_declarations"])


@pytest.mark.parametrize(
    ("imports", "selector", "facade"),
    [
        ("from pkg.settings import Client", "Client.timeout", False),
        ("from pkg import Config as Settings", "Settings.timeout", True),
        ("import pkg.settings as config", "config.Client.timeout", False),
        ("import pkg.settings", "pkg.settings.Client.timeout", False),
        ("from pkg import *", "Config.timeout", True),
    ],
)
def test_imported_field_uses_qualified_class_before_display_bounds(
    tmp_path: Path, imports: str, selector: str, facade: bool
) -> None:
    _fixture(tmp_path, imports)
    task = f"Inspect {selector} in consumer.py"
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        action = cm.tasks.action_map(task, limit=1)
        full = cm.tasks.evidence(task, limit=1)
        initial = cm.tasks.evidence(task, limit=1, result_mode="initial")
    assert len(full["retrieval"]["results"]) == 1
    assert full["ownership"]["owner"] == action["admitted_edit"]
    assert full["explicit_target"]["path"] == "consumer.py"
    for packet, expected in ((full, ["timeout", "attempts"]), (initial, ["timeout"])):
        ctx = _fields(packet)
        assert ctx["selector"] == selector
        assert ctx["declaration_path"] == _TARGET
        assert (
            ctx["source_revision"]
            == hash_file(tmp_path / _TARGET, domain=FILE_DOMAIN).hash
        )
        assert ctx["coverage"] == "incomplete"
        assert ctx["ownership_authority"] is False
        assert ctx["negative_evidence_admissible"] is False
        members = assert_records(ctx["supporting_source_members"])
        paths = {"consumer.py", _TARGET}
        if facade:
            paths.add(_FACADE)
        assert {item["path"] for item in members} == paths
        for item in members:
            assert (
                item["member_revision"]
                == hash_file(tmp_path / str(item["path"]), domain=FILE_DOMAIN).hash
            )
        (group,) = assert_records(ctx["groups"])
        scope = assert_object(group["scope"])
        assert scope["path"] == _TARGET
        assert scope["class_name_syntax"] == "Client"
        value = assert_object(group["value"])
        assert value["runtime_binding"] == "not-established"
        fields = assert_records(value["fields"])
        assert [field["name"] for field in fields] == expected
        assert fields[0]["line"] == 2
    for format in ("compact", "text"):
        visible = json.dumps(present_repository_evidence(initial, format=format))
        assert selector in visible and _TARGET in visible
        assert '"class_name_syntax": "Local0"' not in visible


@pytest.mark.parametrize("visibility", ["outline", "deny"])
@pytest.mark.parametrize("path", [_FACADE, _TARGET])
def test_imported_field_cannot_bypass_source_visibility(
    tmp_path: Path, path: str, visibility: str
) -> None:
    _fixture(tmp_path)
    (tmp_path / ".hashmarks-context.toml").write_text(
        f'[[rule]]\npattern = "{path}"\nvisibility = "{visibility}"\n'
    )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        context = _fields(cm.tasks.evidence(_TASK))
    assert context["state"] == "unavailable"
    assert context["negative_evidence_admissible"] is False
    assert "groups" not in context
    assert path not in json.dumps(context)


@pytest.mark.parametrize(
    "imports",
    [
        "from pkg import Config as Settings\nSettings = other",
        "from pkg import Config as Settings\nfrom other import Client as Settings",
        "from missing import Client as Settings",
        "from pkg import Config as Settings\nSettings.timeout = 9",
        "from pkg import Config as Settings\nif condition: Settings = other",
        "from pkg import Config as Settings\nglobals()['Settings'] = other",
    ],
)
def test_uncertain_import_identity_has_no_same_name_fallback(
    tmp_path: Path, imports: str
) -> None:
    _fixture(tmp_path, imports)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        ctx = _fields(cm.tasks.evidence(_TASK, result_mode="initial"))
    assert ctx["state"] == "unavailable"
    assert ctx["negative_evidence_admissible"] is False
    assert "groups" not in ctx


def test_missing_imported_field_does_not_select_an_unrelated_field(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        ctx = _fields(cm.tasks.evidence("Inspect Settings.removed in consumer.py"))
    assert ctx["state"] == "unavailable"
    assert "groups" not in ctx
    assert ctx["coverage"] == "incomplete"
    assert ctx["negative_evidence_admissible"] is False


def test_module_qualified_field_uses_the_admitted_module_row(tmp_path: Path) -> None:
    _fixture(tmp_path)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        result = cm.tasks.evidence(
            "Inspect pkg.settings.Client.timeout", result_mode="initial"
        )
    ctx = _fields(result, _TARGET)
    (group,) = assert_records(ctx["groups"])
    assert assert_object(group["scope"])["path"] == _TARGET
    assert ctx["ownership_authority"] is False
    assert ctx["negative_evidence_admissible"] is False


@pytest.mark.parametrize(
    ("path", "source"),
    [
        (_TARGET, "@wrap\n" + _CLASS),
        (_TARGET, _CLASS * 2),
        (_TARGET, _CLASS + "Client.timeout = 9\n"),
        (_TARGET, _CLASS + "globals()['Client'] = other\n"),
        (_FACADE, "from .settings import Client as Config\nConfig.timeout = 9\n"),
        (
            _FACADE,
            "from .settings import Client as Config\nglobals()['Config'] = other\n",
        ),
        (_FACADE, "from consumer import Settings as Config\n"),
    ],
)
def test_target_and_facade_must_retain_the_imported_class_binding(
    tmp_path: Path, path: str, source: str
) -> None:
    _fixture(tmp_path)
    (tmp_path / path).write_text(source)
    with CodeMap(tmp_path) as cm:
        context = _fields(cm.tasks.evidence(_TASK))
    assert context["state"] == "unavailable"
    assert "groups" not in context


@pytest.mark.parametrize("extra", ["Local0.timeout", "Config.timeout"])
def test_mixed_field_scopes_are_never_collapsed_to_one_file(
    tmp_path: Path, extra: str
) -> None:
    _fixture(tmp_path)
    with CodeMap(tmp_path) as cm:
        ctx = _fields(
            cm.tasks.evidence(f"Inspect Settings.timeout and {extra} in consumer.py")
        )
    assert ctx["reason"] == "mixed-field-scopes"
    assert "groups" not in ctx
    assert ctx["negative_evidence_admissible"] is False


def test_many_local_selectors_keep_the_existing_group_and_field_bounds(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path)
    (tmp_path / "consumer.py").write_text(
        _DECOYS + "class Local3:\n    timeout: int = 3\n"
    )
    task = (
        "Inspect "
        + ", ".join(f"Local{i}.timeout" for i in range(4))
        + " in consumer.py"
    )
    with CodeMap(tmp_path) as cm:
        ctx = _fields(cm.tasks.evidence(task, result_mode="initial"))
    assert ctx["state"] == "observed"
    assert ctx["returned"] == 3
    assert ctx["omitted"] == 1


@pytest.mark.parametrize("path", ["other.py", "consumer.py"])
def test_unbound_module_prefix_never_becomes_a_local_class_match(
    tmp_path: Path, path: str
) -> None:
    _fixture(tmp_path)
    with CodeMap(tmp_path) as cm:
        ctx = _fields(
            cm.tasks.evidence(f"Inspect pkg.settings.Client.timeout in {path}"), path
        )
    assert ctx["state"] == "unavailable"
    assert "groups" not in ctx


@pytest.mark.parametrize("depth", [8, 9])
def test_field_import_chain_keeps_the_eight_hop_limit(
    tmp_path: Path, depth: int
) -> None:
    _fixture(tmp_path, "from layer1 import Client as Settings")
    for level in range(1, depth):
        target = f"layer{level + 1}" if level + 1 < depth else "pkg.settings"
        (tmp_path / f"layer{level}.py").write_text(f"from {target} import Client\n")
    with CodeMap(tmp_path) as cm:
        ctx = _fields(cm.tasks.evidence(_TASK))
    assert ctx["state"] == ("observed" if depth == 8 else "unavailable")
    assert ctx["negative_evidence_admissible"] is False


def test_deleted_or_changed_facade_is_not_replayed_on_reopen(tmp_path: Path) -> None:
    root = tmp_path / "source"
    _fixture(root)
    for declaration, expected in (
        ("from .settings import Client as Config\n", _TARGET),
        ("from other import Client as Config\n", "other.py"),
        ("", None),
    ):
        (root / _FACADE).write_text(declaration)
        with CodeMap(root, state_dir=tmp_path / "state") as cm:
            ctx = _fields(cm.tasks.evidence(_TASK))
        assert ctx.get("declaration_path") == expected
        assert ctx["state"] == ("observed" if expected else "unavailable")


def test_imported_field_lines_do_not_suppress_equally_numbered_consumer_reads(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path, "from pkg import Config as Settings\nvalue = Settings.timeout")
    with CodeMap(tmp_path) as cm:
        packet = cm.tasks.evidence(_TASK)
    row = next(
        item for item in packet["retrieval"]["results"] if item["path"] == "consumer.py"
    )
    assert assert_object(row.get("source_observation"))["requested_lines"] == [2]
    context = _fields(packet)
    assert context["declaration_path"] == _TARGET
    (group,) = assert_records(context["groups"])
    fields = assert_records(assert_object(group["value"])["fields"])
    assert fields[0]["line"] == 2
