"""Declared native selection cannot be mistaken for an ordinary-source verdict."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import cast

import pytest

from hashmarks import CodeMap
from hashmarks.codemap.verification_defaults import VERIFICATION_RELEVANCE_DEFAULTS


def _mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return cast(dict[str, object], value)


def _role(native: CodeMap, path: str) -> dict[str, object]:
    packet = native.verification.changed_set((path,), limit=2)
    assert packet["negative_evidence_admissible"] is False
    changes = cast(list[dict[str, object]], packet["changes"])
    return _mapping(changes[0]["classification"])


@pytest.mark.parametrize(
    ("config", "content"),
    [
        ("pytest.ini", "[pytest]\naddopts=-ra\n"),
        ("pytest.toml", '[pytest]\naddopts=["-ra"]\n'),
        (".pytest.toml", '[pytest]\naddopts=["-ra"]\n'),
        ("pyproject.toml", '[tool.pytest]\naddopts=["-ra"]\n'),
        ("pyproject.toml", '[tool.pytest.ini_options]\naddopts="-ra"\n'),
    ],
)
def test_changed_pytest_config_retains_the_same_applicability_as_the_test(
    tmp_path: Path, config: str, content: str
) -> None:
    target = "tests/test_amounts.py"
    (tmp_path / "tests").mkdir()
    (tmp_path / target).write_text("def test_amount(): assert True\n")
    (tmp_path / config).write_text(content)
    with CodeMap(tmp_path) as native:
        native.index.sync()
        selection = _mapping(_role(native, target)["native_selection"])
        changed = native.verification.changed_set((config,))
    (declaration,) = cast(list[dict[str, object]], selection["declarations"])
    assert declaration["path"] == config and "addopts" in _mapping(
        declaration["options"]
    )
    (change,) = cast(list[dict[str, object]], changed["changes"])
    assert _mapping(change["classification"])["kind"] == "verification-support"
    (link,) = cast(list[dict[str, object]], change["relationships"])
    assert (link["target"], link["relation_kind"]) == (
        target,
        "pytest-configuration-scope",
    )


@pytest.mark.parametrize(
    ("source", "selector", "collected"),
    [
        ("def testAmount(): assert amount()", "testAmount", True),
        (
            "class TestAmounts:\n    def testAmount(self): assert amount()",
            "TestAmounts::testAmount",
            True,
        ),
        (
            "import pytest as p\n@p.fixture\ndef test_amount(): return amount()",
            "test_amount",
            False,
        ),
        (
            "from pytest import fixture as provider\n@provider()\ndef test_amount(): return amount()",
            "test_amount",
            False,
        ),
        (
            "def fixture(fn): return fn\n@fixture\ndef test_amount(): assert amount()",
            "test_amount",
            True,
        ),
        (
            "import pytest\nclass TestAmounts:\n    @pytest.fixture\n    def test_amount(self): return amount()",
            "TestAmounts::test_amount",
            False,
        ),
    ],
)
def test_authored_pytest_prefix_and_fixture_roles(
    tmp_path: Path, source: str, selector: str, collected: bool
) -> None:
    root = tmp_path / "repo"
    (root / "tests").mkdir(parents=True)
    path = "tests/test_amounts.py"
    (root / "owner.py").write_text("def amount(): return 42\n")
    (root / path).write_text("from owner import amount\n" + source + "\n")
    with CodeMap(root, state_dir=tmp_path / "state") as native:
        native.index.sync()
        role = _role(native, path)
        assert role["kind"] == ("verifier" if collected else "verification-support")
        assert role["native_collection"] == "not-observed"
        targets = cast(
            list[dict[str, object]],
            native.verification.changed_set(("owner.py",))["targets"],
        )
        assert [row["path"] for row in targets] == ([path] if collected else [])
        if "::" not in selector:
            nomination = native.verification.nomination(path, symbol=selector)
            assert nomination["available"] is collected
            if collected:
                assert (
                    _mapping(nomination["verification_target"])["test_symbol"]
                    == selector
                )
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", path],
        cwd=root,
        env={**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"},
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == (0 if collected else 5), result.stdout + result.stderr
    assert (f"{path}::{selector}" in result.stdout.splitlines()) is collected


@pytest.mark.parametrize(
    ("filename", "configuration"),
    [
        ("pyproject.toml", '[tool.pytest.ini_options]\npython_functions=["check_*"]\n'),
        ("pyproject.toml", '[tool.pytest]\npython_functions=["check_*"]\n'),
        ("pytest.toml", '[pytest]\npython_functions=["check_*"]\n'),
        (".pytest.toml", '[pytest]\npython_functions=["check_*"]\n'),
        ("pytest.ini", "[pytest]\npython_functions=check_*\n"),
        (".pytest.ini", "[pytest]\npython_functions=check_*\n"),
        ("tox.ini", "[pytest]\npython_functions=check_*\n"),
        ("setup.cfg", "[tool:pytest]\npython_functions=check_*\n"),
    ],
)
def test_custom_selection_retains_source_options_without_discovering_tests(
    tmp_path: Path, filename: str, configuration: str
) -> None:
    (tmp_path / filename).write_text(configuration)
    (tmp_path / "checks").mkdir()
    (tmp_path / "checks/behavior_cases.py").write_text(
        "def check_answer():\n assert True\n"
    )
    with CodeMap(tmp_path, state_dir=tmp_path / "state") as native:
        role = _role(native, "checks/behavior_cases.py")
    assert role["kind"] == "unknown"
    assert role["reason"] == "pytest-selection-scope-unqualified"
    selection = _mapping(role["native_selection"])
    assert selection["state"] == "declared"
    assert selection["selection_authority"] == "native-pytest"
    assert selection["collection"] == "not-observed"
    assert selection["configuration_resolution"] == "not-performed"
    assert role["native_collection"] == "not-observed"
    assert role["negative_evidence_admissible"] is False
    declarations = cast(list[dict[str, object]], selection["declarations"])
    assert declarations[0]["path"] == filename
    assert "check_*" in str(_mapping(declarations[0]["options"])["python_functions"])
    members = cast(list[dict[str, object]], role["supporting_source_members"])
    assert any(
        row["path"] == filename and row.get("member_revision") for row in members
    )


def test_nearer_unrelated_manifest_cannot_hide_parent_native_options(
    tmp_path: Path,
) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\npython_files=["behavior_*.py"]\n'
    )
    child = tmp_path / "nested"
    child.mkdir()
    (child / "pyproject.toml").write_text('[project]\nname="child"\nversion="1"\n')
    (child / "behavior_cases.py").write_text("def test_answer():\n assert True\n")
    with CodeMap(tmp_path, state_dir=tmp_path / "state") as native:
        role = _role(native, "nested/behavior_cases.py")
    assert role["kind"] == "unknown"
    declarations = cast(
        list[dict[str, object]], _mapping(role["native_selection"])["declarations"]
    )
    assert any(row["path"] == "pyproject.toml" for row in declarations)


def test_test_shaped_helper_flag_is_not_native_collection_absence(
    tmp_path: Path,
) -> None:
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests/test_helper.py").write_text(
        "__test__ = False\ndef test_helper():\n return object()\n"
    )
    with CodeMap(tmp_path, state_dir=tmp_path / "state") as native:
        role = _role(native, "tests/test_helper.py")
    assert role["kind"] == "unknown"
    assert role["reason"] == "pytest-test-flag-not-interpreted"
    assert role["collection_authority"] == "external"


@pytest.mark.parametrize(
    ("source", "collected"),
    [
        ("def test_amount(): assert amount()\ntest_amount.__test__ = False\n", False),
        (
            "class TestAmounts:\n    def test_amount(self): assert amount()\n"
            "TestAmounts.test_amount.__test__ = False\n",
            False,
        ),
        (
            "class TestAmounts:\n    __test__ = False\n"
            "    def test_amount(self): assert amount()\n",
            False,
        ),
        (
            "class TestAmounts:\n    def test_amount(self): assert amount()\n"
            "TestAmounts.__test__ = False\n",
            False,
        ),
        (
            "def helper(meta):\n    __test__ = False\n    return __test__, meta.__test__\n"
            "def test_amount(): assert amount()\n",
            True,
        ),
        (
            "def helper():\n    class Local:\n        __test__ = False\n"
            "    return Local\n"
            "def test_amount(): assert amount()\n"
            "__test__: bool\ntest_amount.__test__: bool\n",
            True,
        ),
    ],
)
def test_changed_verifier_flags_respect_write_scope(
    tmp_path: Path, source: str, collected: bool
) -> None:
    root = tmp_path / "repo"
    tests = root / "tests"
    tests.mkdir(parents=True)
    target = "tests/test_amounts.py"
    (root / "owner.py").write_text("def amount(): return 1\n")
    (root / target).write_text("from owner import amount\n" + source)
    with CodeMap(root, state_dir=tmp_path / "state") as native:
        native.index.sync()
        role = _role(native, target)
        owner = native.verification.changed_set(("owner.py",), limit=2)
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", target],
        cwd=root,
        env={**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"},
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert result.returncode == (0 if collected else 5), result.stdout + result.stderr
    assert role["kind"] == ("verifier" if collected else "unknown")
    assert role["reason"] == (
        "python-test-declaration" if collected else "pytest-test-flag-not-interpreted"
    )
    targets = cast(list[dict[str, object]], owner["targets"])
    assert [row["path"] for row in targets] == ([target] if collected else [])
    assert role["native_collection"] == "not-observed"


@pytest.mark.parametrize("explicit", [False, True])
def test_ini_defaults_do_not_supply_unauthored_pytest_options(
    tmp_path: Path, explicit: bool
) -> None:
    (tmp_path / "pytest.ini").write_text(
        "[DEFAULT]\npython_functions=check_*\n[pytest]\n"
        + ("python_functions=check_*\n" if explicit else "")
    )
    (tmp_path / "source.py").write_text("def ordinary():\n return 1\n")
    with CodeMap(tmp_path, state_dir=tmp_path / "state") as native:
        role = _role(native, "source.py")
    selection = _mapping(role["native_selection"])
    declarations = cast(list[dict[str, object]], selection["declarations"])
    if explicit:
        assert role["kind"] == "unknown"
        assert _mapping(declarations[0]["options"])["python_functions"] == "check_*"
    else:
        assert role["kind"] == "source"
        assert declarations == []
        assert selection["state"] == "not-observed"
    assert role["negative_evidence_admissible"] is False


def test_addopts_are_retained_without_manufacturing_native_non_test_evidence(
    tmp_path: Path,
) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\naddopts="-o python_files=behavior_*.py"\n'
    )
    (tmp_path / "source.py").write_text("def ordinary():\n return 1\n")
    with CodeMap(tmp_path, state_dir=tmp_path / "state") as native:
        role = _role(native, "source.py")
    assert role["kind"] == "source"
    assert role["negative_evidence_admissible"] is False
    assert role["native_collection"] == "not-observed"
    selection = _mapping(role["native_selection"])
    assert selection["custom_name_patterns"] is False
    declaration = cast(list[dict[str, object]], selection["declarations"])[0]
    assert (
        _mapping(declaration["options"])["addopts"] == "-o python_files=behavior_*.py"
    )


def test_denied_selection_config_cannot_restore_ordinary_source_role(
    tmp_path: Path,
) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\npython_functions=["check_*"]\n'
    )
    (tmp_path / "source.py").write_text("def check_answer():\n assert True\n")
    (tmp_path / ".hashmarks-context.toml").write_text(
        '[[rule]]\npattern="pyproject.toml"\nindex=false\n'
    )
    with CodeMap(tmp_path, state_dir=tmp_path / "state") as native:
        role = _role(native, "source.py")
    assert role["kind"] == "unknown"
    assert _mapping(role["native_selection"])["state"] == "unknown"


@pytest.mark.parametrize(
    ("filename", "configuration"),
    [
        ("pyproject.toml", '[tool]\npytest="invalid"\n'),
        ("pytest.toml", 'pytest="invalid"\n'),
        ("pytest.ini", "[pytest\npython_functions=check_*\n"),
    ],
)
def test_invalid_native_options_do_not_restore_a_source_verdict(
    tmp_path: Path, filename: str, configuration: str
) -> None:
    (tmp_path / filename).write_text(configuration)
    (tmp_path / "source.py").write_text("def check_answer():\n assert True\n")
    with CodeMap(tmp_path, state_dir=tmp_path / "state") as native:
        role = _role(native, "source.py")
    assert role["kind"] == "unknown"
    assert _mapping(role["native_selection"])["state"] == "unknown"


def test_oversized_configuration_keeps_unavailable_member_ledger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "source.py").write_text("def ordinary():\n return 1\n")
    (tmp_path / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\npython_functions=["check_*"]\n#'
        + "x" * VERIFICATION_RELEVANCE_DEFAULTS.source_member_bytes
    )
    with CodeMap(tmp_path, state_dir=tmp_path / "state") as native:
        ensure_current = native.source.ensure_current
        manifest_options = native.verification._pytest_manifest_options

        def reject_oversized_refresh(path: str) -> None:
            assert path != "pyproject.toml", (
                "oversized config reconciled before its bound"
            )
            ensure_current(path)

        def bounded_manifest_options(raw: bytes) -> object:
            assert len(raw) <= VERIFICATION_RELEVANCE_DEFAULTS.source_member_bytes
            return manifest_options(raw)

        monkeypatch.setattr(native.source, "ensure_current", reject_oversized_refresh)
        monkeypatch.setattr(
            native.verification, "_pytest_manifest_options", bounded_manifest_options
        )
        role = _role(native, "source.py")
    assert role["kind"] == "unknown"
    assert _mapping(role["native_selection"])["state"] == "unknown"
    supporting = cast(list[dict[str, object]], role["supporting_source_members"])
    assert any(
        row["path"] == "pyproject.toml"
        and row["state"] == "unknown"
        and row.get("reason") == "source-size-bound"
        for row in supporting
    )


def test_native_options_rebind_after_equal_size_source_change(tmp_path: Path) -> None:
    manifest = tmp_path / "pytest.ini"
    manifest.write_text("[pytest]\npython_functions=check_*\n")
    (tmp_path / "source.py").write_text("def check_answer():\n assert True\n")
    with CodeMap(tmp_path, state_dir=tmp_path / "state") as native:
        before = _role(native, "source.py")
        manifest.write_text("[pytest]\npython_functions=proof_*\n")
        after = _role(native, "source.py")
    assert before["evidence_identity"] != after["evidence_identity"]
    assert before["kind"] == after["kind"] == "unknown"
    assert (
        _mapping(before["native_selection"])["declarations"]
        != _mapping(after["native_selection"])["declarations"]
    )


def test_native_collector_can_find_a_case_while_repository_role_stays_unknown(
    tmp_path: Path,
) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\ntestpaths=["checks"]\n'
        'python_files=["behavior_*.py"]\npython_functions=["check_*"]\n'
    )
    (tmp_path / "checks").mkdir()
    source = tmp_path / "checks/behavior_cases.py"
    source.write_text("def check_answer():\n assert True\n")
    with CodeMap(tmp_path, state_dir=tmp_path / "state") as native:
        role = _role(native, "checks/behavior_cases.py")
    collected = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q"],
        cwd=tmp_path,
        env={**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"},
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert collected.returncode == 0, collected.stdout + collected.stderr
    assert "behavior_cases.py::check_answer" in collected.stdout
    assert role["kind"] == "unknown"
    assert _mapping(role["native_selection"])["collection"] == "not-observed"
