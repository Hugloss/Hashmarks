"""Direct Python imports distinguish unindexed names from uncertain local bindings."""

from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records
from test_structural_locality import _codemap, _write

from hashmarks.codemap import structural_locality


def test_unindexed_absolute_imports_match_module_calls_and_refresh(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "service_extra.py", "def publish(): pass\n")
    _write(
        tmp_path,
        "caller.py",
        "from service.api import publish\n"
        "import service.api as api\n"
        "def invoke():\n"
        "    from service.api import publish as send\n"
        "    return publish(), send(), api.publish()\n",
    )
    target = "caller.py::invoke"
    with _codemap(tmp_path) as cm:
        initial = cm.structure.locality(target, max_depth=1)
        assert initial["unresolved_calls"] == []
        calls = assert_records(initial["external_or_unindexed_calls"])
        assert {row["target_text"] for row in calls} == {
            "publish",
            "send",
            "api.publish",
        }
        assert all(row["resolved_symbol_id"] is None for row in calls)
        direct = next(row for row in calls if row["target_text"] == "publish")
        assert direct["candidate_symbol_ids"] == ["service_extra.py::publish"]
        reverse = cm.structure.locality("service_extra.py::publish", max_depth=0)
        (node,) = assert_records(reverse["nodes"])
        assert node["exact_callers"] == []
        assert node["caller_reference_bound_complete"] is False

        _write(tmp_path, "service/api.py", "def publish(): pass\n")
        indexed = cm.structure.locality(target, max_depth=1)
        assert indexed["external_or_unindexed_calls"] == []
        assert [
            row["resolved_symbol_id"] for row in assert_records(indexed["edges"])
        ] == ["service/api.py::publish"] * 3

        (tmp_path / "service/api.py").unlink()
        removed = cm.structure.locality(target, max_depth=1)
        assert removed["external_or_unindexed_calls"] == calls


@pytest.mark.parametrize(
    ("module", "files"),
    [
        (".missing", {}),
        ("service.api", {"service.py": ""}),
        ("service.api", {"service/other.py": ""}),
        ("service", {"service/emit.py": ""}),
        ("service", {"service.py": "emit = object()\n"}),
        ("service", {"service.py": "def other(): pass\n"}),
        ("service", {"service.py": "def emit(:\n"}),
        ("service", {"service.py": "from service import emit\n"}),
        ("service", {"service.py": "", "service/__init__.py": ""}),
        ("service", {"service.py": "from unindexed import emit\n"}),
        (
            "service",
            {
                ".hashmarks-context.toml": "[[rule]]\npattern='pkg/caller.py'\nvisibility='outline'\n"
            },
        ),
        (
            "service",
            {
                "service/other.pyi": "def emit(): ...\n",
                ".hashmarks-context.toml": "[[rule]]\npattern='service/other.pyi'\nvisibility='deny'\n",
            },
        ),
    ],
)
def test_relative_and_indexed_from_imports_preserve_uncertainty(
    tmp_path: Path, module: str, files: dict[str, str]
) -> None:
    for path, content in files.items():
        _write(tmp_path, path, content)
    _write(
        tmp_path,
        "pkg/caller.py",
        f"from {module} import emit\ndef invoke(): return emit()\n",
    )
    with _codemap(tmp_path) as cm:
        packet = cm.structure.locality("pkg/caller.py::invoke", max_depth=1)
    assert packet["external_or_unindexed_calls"] == []
    (call,) = assert_records(packet["unresolved_calls"])
    assert call["target_text"] == "emit"
    assert call["resolved_symbol_id"] is None


def test_unindexed_import_retains_caller_alias_writes(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "caller.py",
        "import service.api as api\n"
        "alias = api\n"
        "alias.publish = replacement\n"
        "from service.api import publish as send, receive\n"
        "def invoke(): return send(), receive()\n",
    )
    with _codemap(tmp_path) as cm:
        packet = cm.structure.locality("caller.py::invoke", max_depth=1)
    (changed,) = assert_records(packet["unresolved_calls"])
    assert changed["target_text"] == "send"
    (untouched,) = assert_records(packet["external_or_unindexed_calls"])
    assert untouched["target_text"] == "receive"


def test_unindexed_import_does_not_close_bounded_candidate_search(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write(
        tmp_path, "caller.py", "from service import emit\ndef invoke(): return emit()\n"
    )
    for path in ("a.py", "b.py"):
        _write(tmp_path, path, "def emit(): pass\n")
    monkeypatch.setattr(structural_locality, "_LOCALITY_SYMBOL_CANDIDATE_LIMIT", 1)
    with _codemap(tmp_path) as cm:
        packet = cm.structure.locality("caller.py::invoke", max_depth=1)
    assert packet["external_or_unindexed_calls"] == []
    (call,) = assert_records(packet["unresolved_calls"])
    assert assert_object(call["candidate_search"])["completeness"] == "incomplete"


@pytest.mark.parametrize(
    "obstacle", ["namespace", "parent", "mutation", "deleted-alias"]
)
def test_missing_module_does_not_override_repository_or_write_evidence(
    tmp_path: Path, obstacle: str
) -> None:
    prefix = "import service.api as api\n"
    if obstacle == "deleted-alias":
        prefix += "patch = api\npatch.publish = replacement\ndel patch\n"
    elif obstacle == "mutation":
        prefix += "patch = api\npatch.publish = replacement\n"
    elif obstacle == "namespace":
        _write(tmp_path, "service/other.py", "def publish(): pass\n")
    else:
        _write(tmp_path, "service/__init__.py", "")
    _write(
        tmp_path,
        "caller.py",
        prefix + "from service.api import publish\n"
        "def invoke(): return api.publish(), publish()\n",
    )
    with _codemap(tmp_path) as cm:
        packet = cm.structure.locality("caller.py::invoke")
    assert packet["external_or_unindexed_calls"] == []
    assert {
        row["target_text"] for row in assert_records(packet["unresolved_calls"])
    } == {"api.publish", "publish"}


def test_repeated_import_root_checks_share_only_the_current_observation(
    tmp_path: Path,
) -> None:
    from unittest.mock import patch

    _write(
        tmp_path,
        "caller.py",
        "from service import fetch\nimport service as api\n"
        "def use(): return fetch(), fetch(), api.fetch()\n",
    )
    with _codemap(tmp_path) as cm:
        with patch.object(
            cm.store, "has_python_import_root", wraps=cm.store.has_python_import_root
        ) as read:
            first = cm.structure.locality("caller.py::use")
            assert first["unresolved_calls"] == []
            read.assert_called_once_with("service")
            _write(tmp_path, "service/other.py", "")
            second = cm.structure.locality("caller.py::use")
            assert second["external_or_unindexed_calls"] == []
            assert read.call_count == 2
