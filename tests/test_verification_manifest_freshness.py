"""Pytest configuration can change during a single read scope."""

import os
from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks import CodeMap
from hashmarks.codemap.decision_session import DecisionRefreshRequired

_TEST = "tests/test_fee.py"
_NEAR = "tests/pyproject.toml"


def _repository(root: Path) -> None:
    (root / "tests").mkdir()
    (root / "lib").mkdir()
    (root / "lib/owner.py").write_text("def quote_fee(): return 10\n")
    (root / _TEST).write_text(
        "from owner import quote_fee\ndef test_fee(): assert quote_fee()\n"
    )
    (root / "pyproject.toml").write_text(
        "[tool.pytest.ini_options]\npythonpath=['lib']\n"
    )


def test_new_nearer_manifest_requires_reconciliation_inside_read(
    tmp_path: Path,
) -> None:
    _repository(tmp_path)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        with cm.reads.session():
            earlier = cm.verification.nomination(_TEST)
            assert earlier["confidence"] == "high"
            assert {"path": _NEAR, "state": "known-absent"} in assert_records(
                earlier["supporting_source_members"]
            )
            (tmp_path / _NEAR).write_text("[tool.pytest]\naddopts=['-q']\n")
            with pytest.raises(DecisionRefreshRequired) as refresh:
                cm.verification.nomination(_TEST)
            assert refresh.value.path == _NEAR

        current = cm.verification.nomination(_TEST)
        assert current["confidence"] == "medium"
        members = assert_records(current["supporting_source_members"])
        assert [row["path"] for row in members] == [_TEST, _NEAR]
        assert members[1]["state"] == "known-present"
        assert current["nomination_identity"] != earlier["nomination_identity"]


@pytest.mark.parametrize("target", ["../pyproject.toml", "missing.toml"])
def test_nearer_symlink_blocks_previously_qualified_parent(
    tmp_path: Path, target: str
) -> None:
    _repository(tmp_path)
    nearer = tmp_path / _NEAR
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        with cm.reads.session():
            earlier = cm.verification.nomination(_TEST)
            assert earlier["confidence"] == "high"
            nearer.symlink_to(target)
            blocked = cm.verification.nomination(_TEST)
            assert blocked["available"] is False
            assert blocked["reason"] == "source-evidence-unqualified"
            nearer.unlink()
            assert cm.verification.nomination(_TEST) == earlier


@pytest.mark.parametrize("filename", ["tests/pytest.ini", _NEAR])
def test_identical_task_rechecks_a_nearer_config_and_its_removal(
    tmp_path: Path, filename: str
) -> None:
    _repository(tmp_path)
    task = "Change quote_fee in lib/owner.py"
    nearer = tmp_path / filename
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        with cm.reads.session():
            earlier = cm.tasks.verification_relevance(task)
            (qualified,) = earlier["candidates"]
            assert assert_object(qualified.get("import_context"))["roots"] == ["lib"]
            assert qualified.get("direct_reference") is True
            if filename == _NEAR:
                nearer.write_text("[tool.pytest.ini_options]\npythonpath=['app']\n")
            else:
                nearer.symlink_to("missing.ini")
            current = cm.tasks.verification_relevance(task)
            (uncertain,) = current["candidates"]
            assert uncertain["path"] == _TEST
            assert "import_context" not in uncertain
            assert uncertain.get("direct_reference") is False
            assert current.get("negative_evidence_admissible") is False
            assert current == cm.tasks.verification_relevance(
                task + " to handle discounts"
            )

            nearer.unlink()
            assert cm.tasks.verification_relevance(task) == earlier


@pytest.mark.parametrize(
    "freeze_metadata", [False, True], ids=["restored-mtime", "same-metadata"]
)
def test_identical_task_rechecks_same_size_pythonpath_rewrite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, freeze_metadata: bool
) -> None:
    _repository(tmp_path)
    task = "Change quote_fee in lib/owner.py"
    manifest = tmp_path / "pyproject.toml"
    original = manifest.read_bytes()
    before = manifest.stat()
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        if freeze_metadata:
            # Simulate a filesystem whose metadata cannot distinguish the two writes.
            metadata = cm.file_store._metadata
            sample = metadata(manifest)
            monkeypatch.setattr(
                cm.file_store,
                "_metadata",
                lambda path: sample if path == manifest else metadata(path),
            )
        with cm.reads.session():
            earlier = cm.tasks.verification_relevance(task)
            (qualified,) = earlier["candidates"]
            assert qualified.get("direct_reference") is True
            assert earlier.get("negative_evidence_admissible") is True
            assert cm.tasks.verification_relevance(task) == earlier
            assert cm.reads.stats()["task_action_hit"] == 1

            manifest.write_bytes(original.replace(b"'lib'", b"'app'"))
            os.utime(manifest, ns=(before.st_atime_ns, before.st_mtime_ns))
            current = cm.tasks.verification_relevance(task)
            (uncertain,) = current["candidates"]
            assert "import_context" not in uncertain
            assert uncertain.get("direct_reference") is False
            assert current.get("negative_evidence_admissible") is False

            manifest.write_bytes(original)
            assert cm.tasks.verification_relevance(task) == earlier


def test_hidden_verifier_configuration_can_withdraw_action_authority(
    tmp_path: Path,
) -> None:
    _repository(tmp_path)
    original = tmp_path / _TEST
    content = original.read_bytes()
    original.unlink()
    paths = {f"tests/case_{i}/test_fee.py" for i in range(12)}
    for path in paths:
        (tmp_path / path).parent.mkdir()
        (tmp_path / path).write_bytes(content)

    task = "Change quote_fee in lib/owner.py"
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        with cm.reads.session():
            earlier = cm.tasks.action_map(task)
            relevance = earlier["verification_relevance"]
            visible = {row["path"] for row in relevance["candidates"]}
            assert visible < paths
            assert relevance.get("negative_evidence_admissible") is True
            assert cm.tasks.action_map(task) == earlier
            assert cm.reads.stats()["task_action_hit"] == 1

            hidden = min(paths - visible)
            config = (tmp_path / hidden).with_name("pytest.ini")
            config.symlink_to("missing.ini")
            changed = cm.tasks.action_map(task)
            current = changed["verification_relevance"]
            assert current.get("verifier_identity_ambiguous") is True
            assert current.get("negative_evidence_admissible") is False
            assert (
                changed["ambiguity"]["reason"] == "unresolved-qualified-import-identity"
            )
            assert cm.reads.stats()["task_action_miss"] == 2
            config.unlink()
            assert cm.tasks.action_map(task) == earlier


def test_initially_missing_pythonpath_can_qualify_the_same_task(tmp_path: Path) -> None:
    _repository(tmp_path)
    config = tmp_path / "pyproject.toml"
    raw = config.read_bytes()
    config.unlink()
    task = "Change quote_fee in lib/owner.py"
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        with cm.reads.session():
            original = cm.tasks.verification_relevance(task)
            assert "import_context" not in original["candidates"][0]
            assert original.get("negative_evidence_admissible") is False
            config.write_bytes(raw)
            current = cm.tasks.verification_relevance(task)
            (row,) = current["candidates"]
            assert row.get("direct_reference") is True
            assert assert_object(row.get("import_context"))["roots"] == ["lib"]
            # A pinned index cannot refresh the newly added runner input.
            assert assert_object(row)["runner_available"] is False
            config.unlink()
            assert cm.tasks.verification_relevance(task) == original
