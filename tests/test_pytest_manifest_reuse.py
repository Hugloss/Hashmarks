"""Shared pytest configuration still qualifies each verifier separately."""

import os
import tomllib
from pathlib import Path
from unittest.mock import call, patch

import pytest
from contract_assertions import assert_array, assert_object, assert_records

from hashmarks import CodeMap
from hashmarks.codemap import verification_plan
from hashmarks.codemap.verification_plan import (
    VerificationPlanMixin,
    _UnqualifiedNominationMember,
)


def test_pythonpath_and_runner_nomination_parse_one_manifest_once(
    tmp_path: Path,
) -> None:
    manifest = "[tool.pytest.ini_options]\npythonpath = ['billing_src']\n"
    (tmp_path / "pyproject.toml").write_text(manifest)
    (tmp_path / "billing_src").mkdir()
    (tmp_path / "billing_src/ledger.py").write_text("def overdue(): return True\n")
    (tmp_path / "tests").mkdir()
    for name in ("invoice", "payment"):
        (tmp_path / f"tests/test_{name}.py").write_text(
            f"from ledger import overdue\ndef test_{name}(): assert overdue()\n"
        )

    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        with patch.object(tomllib, "loads", wraps=tomllib.loads) as parse:
            result = cm.tasks.verification_relevance(
                "Change overdue in billing_src/ledger.py"
            )

    assert {row["path"] for row in result["candidates"]} == {
        "tests/test_invoice.py",
        "tests/test_payment.py",
    }
    for row in result["candidates"]:
        assert row.get("direct_reference") is True
        assert assert_object(row)["runner_available"] is True
        context = assert_object(row.get("import_context"))
        assert context["roots"] == ["billing_src"]
        assert context["declaration"] == {
            "path": "pyproject.toml",
            "options": {"pythonpath": ["billing_src"]},
        }
    assert parse.call_args_list.count(call(manifest)) == 1


@pytest.mark.parametrize("ini_first", [False, True])
def test_native_table_is_visible_only_to_full_selection(ini_first: bool) -> None:
    raw = f"[tool.pytest]\npythonpath=['app']\n# order {ini_first}".encode()
    options = VerificationPlanMixin._pytest_manifest_options
    with patch.object(tomllib, "loads", wraps=tomllib.loads) as parse:
        for ini_only in (ini_first, not ini_first, ini_first):
            expected = None if ini_only else {"pythonpath": ["app"]}
            assert options(raw, ini_options_only=ini_only) == expected
    assert parse.call_count == 1


def test_nested_pytest_values_are_private_to_each_projection() -> None:
    raw = (
        b"[tool.pytest.ini_options]\npythonpath=['src']\n"
        b"markers=[{name='network', tags=['local']}]\n"
    )
    options = VerificationPlanMixin._pytest_manifest_options
    first = assert_object(options(raw))
    assert_array(first["pythonpath"]).append("other")
    marker = assert_records(first["markers"])[0]
    assert_array(marker["tags"]).clear()
    first.clear()
    for mode in (True, False):
        assert options(raw, ini_options_only=mode) == {
            "pythonpath": ["src"],
            "markers": [{"name": "network", "tags": ["local"]}],
        }


def test_nomination_rechecks_replaced_manifest_and_restoration(tmp_path: Path) -> None:
    target = "tests/test_fee.py"
    (tmp_path / "tests").mkdir()
    (tmp_path / target).write_text("def test_fee(): pass\n")
    path = tmp_path / "pyproject.toml"
    raw = b"[tool.pytest.ini_options]\naddopts='-q'\n"
    path.write_bytes(raw)
    original = path.stat()

    def replace_manifest(content: bytes) -> None:
        replacement = tmp_path / "replacement"
        replacement.write_bytes(content)
        os.utime(replacement, ns=(original.st_atime_ns, original.st_mtime_ns))
        replacement.replace(path)

    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        first = cm.verification.nomination(target)
        assert first["confidence"] == "high"
        replace_manifest(raw.replace(b"pytest", b"custom"))
        cm.index.sync(["pyproject.toml"])
        changed = cm.verification.nomination(target)
        assert changed["confidence"] == "medium"
        assert first["nomination_identity"] != changed["nomination_identity"]
        replace_manifest(raw.replace(b"'-q'", b"'bad"))
        cm.index.sync(["pyproject.toml"])
        invalid = cm.verification.nomination(target)
        assert invalid["available"] is False
        assert invalid["reason"] == "source-evidence-unqualified"
        replace_manifest(raw)
        cm.index.sync(["pyproject.toml"])
        assert cm.verification.nomination(target) == first


@pytest.mark.parametrize(
    "raw",
    [
        b"[tool.pytest]\nini_options = 1\n",
        b"[tool.pytest]\naddopts = '-q'\n[tool.pytest.ini_options]\n",
        b"[tool.pytest.ini_options]\naddopts = '\xff'\n",
    ],
)
def test_failed_parse_or_qualification_cannot_supply_either_mode(raw: bytes) -> None:
    for mode in (True, False):
        with pytest.raises(_UnqualifiedNominationMember):
            VerificationPlanMixin._pytest_manifest_options(raw, ini_options_only=mode)


def test_large_admitted_manifest_bypasses_retention(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = b"[tool.pytest.ini_options]\npython_files=['custom_*.py']\n"
    monkeypatch.setattr(verification_plan, "_MAX_RETAINED_MANIFEST_BYTES", len(raw) - 1)
    with patch.object(tomllib, "loads", wraps=tomllib.loads) as parse:
        for mode in (False, True):
            assert VerificationPlanMixin._pytest_manifest_options(
                raw, ini_options_only=mode
            ) == {"python_files": ["custom_*.py"]}
    assert parse.call_count == 2


def test_deep_dotted_options_do_not_hide_qualified_settings() -> None:
    raw = (
        b"[tool.pytest.ini_options]\naddopts='-q'\n" + b"extra." * 600 + b"flag=true\n"
    )
    first = assert_object(VerificationPlanMixin._pytest_manifest_options(raw))
    assert_object(first["extra"]).clear()
    second = assert_object(VerificationPlanMixin._pytest_manifest_options(raw))
    assert second["addopts"] == "-q"
    assert "extra" in assert_object(second["extra"])
