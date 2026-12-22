"""Share qualified navigation target calculations, but never skip source authority."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_object, assert_records, assert_text
from test_navigation_overlap_preview import _family, _group_pages, _settings
from test_structural_locality import _codemap, _write

from hashmarks import NavigationTargetEvidence, navigation_target_evidence
from hashmarks.codemap import navigation_overlap, navigation_profile


def _fixture(root: Path) -> None:
    _settings(root)
    _write(
        root,
        "src/worker.py",
        "".join(
            f"def worker_{i}(value):\n"
            f"    answer = value + {i}\n"
            "    return answer * 2\n\n"
            for i in range(3)
        ),
    )


def test_group_pagination_reuses_measured_targets_but_rechecks_source(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path)
    with _codemap(tmp_path) as cm:
        with (
            patch.object(
                navigation_profile, "_measure", wraps=navigation_profile._measure
            ) as measure,
            patch.object(cm.index, "sync", wraps=cm.index.sync) as sync,
            patch.object(cm.source, "member", wraps=cm.source.member) as member,
        ):
            pages = _group_pages(cm, None)
    assert len(pages) == 7
    assert measure.call_count == 3  # First page only, not 21 measurements.
    assert sync.call_count == 7
    read_paths = [
        call.args[0]
        for call in member.call_args_list
        if call.kwargs.get("include_bytes") is True
    ]
    assert read_paths.count("src/worker.py") >= 7  # Fresh proof per request.
    assert len(assert_records(pages[0]["targets"])) == 3
    assert all(
        page["targets"] == pages[0]["targets"]
        and page["summary"] == pages[0]["summary"]
        for page in pages
    )
    assert all(
        assert_object(page["overlap"])["negative_evidence_admissible"] is False
        for page in pages
    )


def test_repeated_target_measurements_preserve_exact_public_packet(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path)
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(path="src", overlap=True)
        with patch.object(
            navigation_profile, "_measure", wraps=navigation_profile._measure
        ) as measure:
            cached = cm.structure.navigation_profile(path="src", overlap=True)
            assert measure.call_count == 0
            cm.structure._navigation_target_snapshot = None
            fresh = cm.structure.navigation_profile(path="src", overlap=True)
            assert measure.call_count == 3
    assert first == cached == fresh


def test_warm_profile_batches_rows_once_and_still_checks_every_source(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path)
    _write(tmp_path, "src/other.py", "def other():\n    return 42\n")
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(path="src", overlap=True)
        with (
            patch.object(cm.store, "file_rows", wraps=cm.store.file_rows) as batches,
            patch.object(cm.store, "file_row", wraps=cm.store.file_row) as singles,
            patch.object(cm.source, "member", wraps=cm.source.member) as member,
            patch.object(
                cm.source, "ensure_current", wraps=cm.source.ensure_current
            ) as current,
        ):
            repeated = cm.structure.navigation_profile(path="src", overlap=True)
    assert repeated == first
    targets = ["src/other.py", "src/worker.py"]
    settings = ["src/settings_0.py", "src/settings_1.py"]
    assert [call.args[0] for call in batches.call_args_list] == [targets, settings]
    assert [call.args[0] for call in member.call_args_list] == targets + settings
    # Each target is checked again when overlap reuses the admitted bytes.
    assert [call.args[0] for call in current.call_args_list] == targets * 2
    assert singles.call_args_list == current.call_args_list


def test_edit_after_overlap_row_batch_rejects_stale_groups(tmp_path: Path) -> None:
    _fixture(tmp_path)
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(path="src", overlap=True)
        lookup = cm.store.file_rows

        def edit_after_lookup(paths: list[str]) -> dict[str, dict[str, object]]:
            rows = lookup(paths)
            if "src/settings_0.py" in rows:
                path = tmp_path / "src/settings_0.py"
                path.write_bytes(path.read_bytes().replace(b" = 0", b" = 9"))
            return rows

        with patch.object(cm.store, "file_rows", side_effect=edit_after_lookup):
            changed = cm.structure.navigation_profile(path="src", overlap=True)
    overlap = assert_object(changed["overlap"])
    assert overlap["skip_reasons"] == {"member-revision-mismatch": 1}
    assert overlap["negative_evidence_admissible"] is False
    assert _family(first)["observed_groups"] == 54
    assert _family(changed)["observed_groups"] == 0


def test_source_edit_invalidates_target_cache_and_old_overlap_cursor(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path)
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(path="src", overlap=True)
        previous_row = assert_records(first["targets"])[0]
        _write(
            tmp_path,
            "src/worker.py",
            "def worker_0(value):\n    return value * 11\n"
            "def worker_1(value):\n    return value - 11\n"
            "def worker_2(value):\n    return value + 11\n",
        )
        with patch.object(
            navigation_profile, "_measure", wraps=navigation_profile._measure
        ) as measure:
            changed = cm.structure.navigation_profile(path="src", overlap=True)
            assert measure.call_count == 3
    assert changed["repository_identity"] != first["repository_identity"]
    assert assert_records(changed["targets"])[0] != previous_row


def test_caller_mutation_cannot_change_retained_target_rows(tmp_path: Path) -> None:
    _fixture(tmp_path)
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(path="src", overlap=True)
        original = deepcopy(first["targets"])
        assert_records(first["targets"])[0]["target"] = "forged"
        with patch.object(
            navigation_profile, "_measure", wraps=navigation_profile._measure
        ) as measure:
            second = cm.structure.navigation_profile(path="src", overlap=True)
            assert measure.call_count == 0
    assert second["targets"] == original


def test_oversized_contributors_retain_uncached_original_path(tmp_path: Path) -> None:
    _fixture(tmp_path)
    with (
        _codemap(tmp_path) as cm,
        patch.object(navigation_profile, "_MAX_CACHED_TARGET_FILES", 0),
        patch.object(
            navigation_profile, "_measure", wraps=navigation_profile._measure
        ) as measure,
    ):
        cm.structure.navigation_profile(path="src", overlap=True)
        cm.structure.navigation_profile(path="src", overlap=True)
        assert measure.call_count == 6
        assert cm.structure._navigation_target_snapshot is None


def test_validation_failure_falls_back_to_new_measurements(tmp_path: Path) -> None:
    _fixture(tmp_path)
    with _codemap(tmp_path) as cm:
        cm.structure.navigation_profile(path="src", overlap=True)
        with (
            patch.object(
                navigation_profile, "_validated_target_snapshot", return_value=None
            ),
            patch.object(
                navigation_profile, "_measure", wraps=navigation_profile._measure
            ) as measure,
        ):
            cm.structure.navigation_profile(path="src", overlap=True)
            assert measure.call_count == 3


def test_first_overlap_pass_reuses_verified_line_bounds(tmp_path: Path) -> None:
    _fixture(tmp_path)
    with _codemap(tmp_path) as cm:
        with patch.object(
            navigation_overlap,
            "indexed_line_count",
            wraps=navigation_overlap.indexed_line_count,
        ) as lines:
            first = cm.structure.navigation_profile(path="src", overlap=True)
    assert lines.call_count == 2  # Two settings; worker line count is already known.
    assert _family(first)["observed_groups"] == 54
    assert len(assert_records(first["targets"])) == 3


def test_public_target_evidence_reuses_packet_without_reobservation(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path)
    with _codemap(tmp_path) as cm:
        packet = cm.structure.navigation_profile(path="src", overlap=True)
        with (
            patch.object(cm.index, "sync", wraps=cm.index.sync) as sync,
            patch.object(cm.source, "member", wraps=cm.source.member) as member,
        ):
            view = navigation_target_evidence(packet)
            assert isinstance(view, NavigationTargetEvidence)
            assert len(view.targets) == 3
            assert view.evidence_identity == packet["evidence_identity"]
            assert view.bounds == packet["bounds"]
            assert view.negative_evidence_admissible is False
            selector = assert_text(assert_records(packet["targets"])[0]["target"])
            selected = view.target(selector)
            assert selected is not None and selected["target"] == selector
            assert view.target("missing.py::unknown") is None
            assert view.target_records() == packet["targets"]
        sync.assert_not_called()
        member.assert_not_called()


def test_public_target_evidence_is_detached_and_fails_closed(tmp_path: Path) -> None:
    _fixture(tmp_path)
    with _codemap(tmp_path) as cm:
        packet = cm.structure.navigation_profile(path="src")
    view = navigation_target_evidence(packet)
    view.targets[0]["target"] = "forged"
    view.summary["file_count"] = -1
    view.bounds["call_limit_per_symbol"] = -1
    selected = view.target_records()
    selected[0]["target"] = "another-forgery"
    new_view = navigation_target_evidence(packet)
    assert new_view.targets[0]["target"] != "forged"
    assert new_view.summary["file_count"] != -1
    assert new_view.bounds["call_limit_per_symbol"] == 64
    legacy = dict(packet)
    del legacy["bounds"]
    assert navigation_target_evidence(legacy).bounds == {}

    with pytest.raises(ValueError):
        view.target("")
    for invalid in (
        {"schema": "unknown"},
        {"targets": 0},
        {"negative_evidence_admissible": True},
        {"freshness": None},
        {"bounds": None},
    ):
        changed = deepcopy(packet)
        changed.update(invalid)
        with pytest.raises(ValueError):
            navigation_target_evidence(changed)


def test_target_evidence_binds_packet_to_its_request(tmp_path: Path) -> None:
    _fixture(tmp_path)
    with _codemap(tmp_path) as cm:
        packet = cm.structure.navigation_profile(path="src")
        explicit = cm.structure.navigation_profile(["src/worker.py::worker_0"])
    view = navigation_target_evidence(packet, path="src", limit=5)
    assert view.selection["path"] == "src"
    with pytest.raises(ValueError):
        navigation_target_evidence(packet, path="other")
    with pytest.raises(ValueError):
        navigation_target_evidence(packet, path="src", limit=3)
    with pytest.raises(ValueError):
        navigation_target_evidence(
            packet, path="src", targets=["src/worker.py::worker_0"]
        )
    with pytest.raises(ValueError):
        navigation_target_evidence(packet, limit=3)
    bound = navigation_target_evidence(explicit, targets=["src/worker.py::worker_0"])
    assert bound.selection["basis"] == "explicit"
    tampered = deepcopy(explicit)
    assert_object(tampered["selection"])["omitted_count"] = 1
    with pytest.raises(ValueError):
        navigation_target_evidence(tampered, targets=["src/worker.py::worker_0"])


def test_request_binding_uses_the_producer_selector_and_basis(tmp_path: Path) -> None:
    _fixture(tmp_path)
    with _codemap(tmp_path) as cm:
        automatic = cm.structure.navigation_profile(path="./src/", limit=1)
        targets = ["./src/worker.py::worker_0"]
        explicit = cm.structure.navigation_profile(targets)
    navigation_target_evidence(automatic, path="./src/", limit=1)
    navigation_target_evidence(explicit, targets=targets)
    with pytest.raises(ValueError):
        navigation_target_evidence(explicit, limit=1)
    for key, value in (("limit", True), ("selected_count", True), ("path", "other")):
        changed = deepcopy(automatic)
        assert_object(changed["selection"])[key] = value
        with pytest.raises(ValueError):
            navigation_target_evidence(changed, limit=1)
    for value in (["bad"], "../other.py::worker", "src/other.py"):
        changed = deepcopy(automatic)
        assert_records(changed["targets"])[0]["target"] = value
        with pytest.raises(ValueError):
            navigation_target_evidence(changed, limit=1)
