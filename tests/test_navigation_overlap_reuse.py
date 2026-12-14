"""Revision-qualified in-memory overlap reuse without stale-page authority."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_object, assert_records
from test_navigation_overlap_preview import (
    _cursor,
    _family,
    _group_pages,
    _keys,
    _settings,
)
from test_structural_locality import _codemap, _write

from hashmarks.codemap import navigation_overlap, navigation_overlap_projection
from hashmarks.codemap.structural_locality import RepositoryStructure


@pytest.mark.parametrize(("preview", "expected_pages"), [(None, 7), ("wide", 2)])
def test_pages_reuse_grouping_and_digest_but_recheck_current_source(
    tmp_path: Path, preview: str | None, expected_pages: int
) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm:
        with (
            patch.object(cm.index, "sync", wraps=cm.index.sync) as sync,
            patch.object(
                navigation_overlap,
                "_observe_file",
                wraps=navigation_overlap._observe_file,
            ) as observe,
            patch.object(
                navigation_overlap,
                "_source_sample_still_current",
                wraps=navigation_overlap._source_sample_still_current,
            ) as revalidate,
            patch.object(
                navigation_overlap_projection,
                "_prefix",
                wraps=navigation_overlap_projection._prefix,
            ) as digest,
            patch.object(
                cm.structure.source, "member", wraps=cm.structure.source.member
            ) as source_member,
        ):
            pages = _group_pages(cm, preview)

    assert len(pages) == expected_pages
    assert _keys(pages) == [f"option_{n:02d}" for n in range(54)]
    assert sync.call_count == expected_pages  # Fresh index qualification stays.
    assert observe.call_count == 2  # Groups computed only for the first page.
    assert revalidate.call_count == expected_pages - 1
    assert digest.call_count == 1  # The complete-sample cursor is also reused.
    # Reuse avoids derived computation, NOT authoritative byte observations.
    byte_reads = [
        call
        for call in source_member.call_args_list
        if call.kwargs.get("include_bytes") is True
    ]
    assert len(byte_reads) >= 2 * expected_pages
    assert all(assert_object(page["overlap"])["files_observed"] == 2 for page in pages)
    assert all(
        assert_object(page["overlap"])["negative_evidence_admissible"] is False
        for page in pages
    )


def test_source_edit_rejects_reuse_and_old_cursor(tmp_path: Path) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(path="src", overlap=True)
        old_cursor = _cursor(first)
        updated = "".join(
            f"OPTION_{n:02d} = {999 if n == 0 else n}\n" for n in range(54)
        )
        _write(tmp_path, "src/settings_1.py", updated)
        with patch.object(
            navigation_overlap,
            "_observe_file",
            wraps=navigation_overlap._observe_file,
        ) as observe:
            with pytest.raises(ValueError, match="no longer matches"):
                cm.structure.navigation_profile(
                    path="src", overlap=True, overlap_cursor=old_cursor
                )
        assert observe.call_count == 2
        # A fresh request establishes new, revision-qualified evidence.
        fresh = cm.structure.navigation_profile(path="src", overlap=True)
        assert _family(fresh)["observed_groups"] == 54


def test_change_during_revalidation_cannot_replay_stale_group(tmp_path: Path) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(path="src", overlap=True)
        old_cursor = _cursor(first)
        original = navigation_overlap._source_sample_still_current

        def change_before_validation(
            structure: RepositoryStructure, sample: list[str]
        ) -> bool:
            updated = "".join(
                f"OPTION_{n:02d} = {999 if n == 0 else n}\n" for n in range(54)
            )
            _write(tmp_path, "src/settings_1.py", updated)
            return original(structure, sample)

        with patch.object(
            navigation_overlap,
            "_source_sample_still_current",
            side_effect=change_before_validation,
        ):
            with pytest.raises(ValueError, match="no longer matches"):
                cm.structure.navigation_profile(
                    path="src", overlap=True, overlap_cursor=old_cursor
                )


def test_bounded_cache_falls_back_to_original_observer(tmp_path: Path) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm:
        with (
            patch.object(navigation_overlap, "_REUSE_MAX_SITES", 0),
            patch.object(
                navigation_overlap,
                "_observe_file",
                wraps=navigation_overlap._observe_file,
            ) as observe,
        ):
            pages = _group_pages(cm, None)
        assert cm.structure._navigation_overlap_snapshot is None

    assert len(pages) == 7
    assert observe.call_count == 14
    assert _keys(pages) == [f"option_{n:02d}" for n in range(54)]


def test_parser_authority_change_forces_new_observation(tmp_path: Path) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(path="src", overlap=True)
        old_cursor = _cursor(first)
        with (
            patch.object(
                navigation_overlap,
                "_provider_signatures",
                return_value={"python": "changed-parser-signature"},
            ),
            patch.object(
                navigation_overlap,
                "_observe_file",
                wraps=navigation_overlap._observe_file,
            ) as observe,
        ):
            with pytest.raises(ValueError, match="no longer matches"):
                cm.structure.navigation_profile(
                    path="src", overlap=True, overlap_cursor=old_cursor
                )
            assert observe.call_count == 2


def test_revalidation_failure_falls_back_to_full_observation(tmp_path: Path) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(path="src", overlap=True)
        with (
            patch.object(
                navigation_overlap, "_source_sample_still_current", return_value=False
            ),
            patch.object(
                navigation_overlap,
                "_observe_file",
                wraps=navigation_overlap._observe_file,
            ) as observe,
        ):
            continued = cm.structure.navigation_profile(
                path="src", overlap=True, overlap_cursor=_cursor(first)
            )
        assert observe.call_count == 2
        assert len(assert_records(_family(continued)["groups"])) == 8


def test_policy_change_cannot_replay_prior_sample(tmp_path: Path) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(path="src", overlap=True)
        old_cursor = _cursor(first)
        with (
            patch.object(
                cm.structure.files,
                "policy_fingerprint",
                return_value="changed-policy-fingerprint",
            ),
            patch.object(
                navigation_overlap,
                "_observe_file",
                wraps=navigation_overlap._observe_file,
            ) as observe,
        ):
            with pytest.raises(ValueError, match="no longer matches"):
                cm.structure.navigation_profile(
                    path="src", overlap=True, overlap_cursor=old_cursor
                )
            assert observe.call_count == 2


def test_preview_change_rejects_old_cursor_without_reobserving(tmp_path: Path) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(path="src", overlap=True)
        old_cursor = _cursor(first)
        with patch.object(
            navigation_overlap,
            "_observe_file",
            wraps=navigation_overlap._observe_file,
        ) as observe:
            with pytest.raises(ValueError, match="no longer matches"):
                cm.structure.navigation_profile(
                    path="src",
                    overlap=True,
                    overlap_preview="wide",
                    overlap_cursor=old_cursor,
                )
            assert observe.call_count == 0


def test_public_packet_mutation_cannot_poison_retained_evidence(tmp_path: Path) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(path="src", overlap=True)
        old_cursor = _cursor(first)
        first_overlap = assert_object(first["overlap"])
        first_bounds = assert_object(first_overlap["bounds"])
        first_bounds["files"] = -1
        scanned = first_overlap["scanned_path_range"]
        assert isinstance(scanned, list)
        scanned.append("injected/path.py")
        with patch.object(
            navigation_overlap,
            "_observe_file",
            wraps=navigation_overlap._observe_file,
        ) as observe:
            next_page = cm.structure.navigation_profile(
                path="src", overlap=True, overlap_cursor=old_cursor
            )
        assert observe.call_count == 0
        next_overlap = assert_object(next_page["overlap"])
        assert assert_object(next_overlap["bounds"])["files"] == 256
        assert next_overlap["scanned_path_range"] == [
            "src/settings_0.py",
            "src/settings_1.py",
        ]


@pytest.mark.parametrize(
    ("first_preview", "next_preview"), [(None, "wide"), ("wide", None)]
)
def test_cross_preview_reuses_groups_but_rebinds_cursor(
    tmp_path: Path, first_preview: str | None, next_preview: str | None
) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(
            path="src", overlap=True, overlap_preview=first_preview
        )
        with (
            patch.object(
                navigation_overlap,
                "_observe_file",
                wraps=navigation_overlap._observe_file,
            ) as observe,
            patch.object(
                navigation_overlap,
                "_source_sample_still_current",
                wraps=navigation_overlap._source_sample_still_current,
            ) as revalidate,
            patch.object(
                navigation_overlap_projection,
                "_prefix",
                wraps=navigation_overlap_projection._prefix,
            ) as digest,
        ):
            second = cm.structure.navigation_profile(
                path="src", overlap=True, overlap_preview=next_preview
            )
            assert observe.call_count == 0
            assert revalidate.call_count == 1
            assert digest.call_count == 1
        assert first["repository_identity"] == second["repository_identity"]
        assert (
            first["measurement_configuration_identity"]
            != second["measurement_configuration_identity"]
        )
        assert _family(first)["observed_groups"] == _family(second)["observed_groups"]
        assert len(assert_records(_family(second)["groups"])) == (
            32 if next_preview == "wide" else 8
        )
        with pytest.raises(ValueError, match="no longer matches"):
            cm.structure.navigation_profile(
                path="src",
                overlap=True,
                overlap_preview=next_preview,
                overlap_cursor=_cursor(first),
            )
        following = cm.structure.navigation_profile(
            path="src",
            overlap=True,
            overlap_preview=next_preview,
            overlap_cursor=_cursor(second),
        )
        assert len(assert_records(_family(following)["groups"])) == (
            22 if next_preview == "wide" else 8
        )


def test_different_target_preview_limits_reuse_same_source_sample(
    tmp_path: Path,
) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(path="src", overlap=True, limit=1)
        with (
            patch.object(
                navigation_overlap,
                "_observe_file",
                wraps=navigation_overlap._observe_file,
            ) as observe,
            patch.object(
                navigation_overlap_projection,
                "_prefix",
                wraps=navigation_overlap_projection._prefix,
            ) as digest,
        ):
            second = cm.structure.navigation_profile(path="src", overlap=True, limit=2)
            assert observe.call_count == 0
            assert digest.call_count == 1
        assert (
            first["measurement_configuration_identity"]
            == second["measurement_configuration_identity"]
        )
        # Selection participates in the cursor even though the same sample was reused.
        assert _cursor(first) != _cursor(second)
        with pytest.raises(ValueError, match="no longer matches"):
            cm.structure.navigation_profile(
                path="src", overlap=True, limit=2, overlap_cursor=_cursor(first)
            )


def test_bounded_derived_payload_falls_back_without_truncating_groups(
    tmp_path: Path,
) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm:
        with (
            patch.object(navigation_overlap, "_REUSE_MAX_DERIVED_BYTES", 0),
            patch.object(
                navigation_overlap,
                "_observe_file",
                wraps=navigation_overlap._observe_file,
            ) as observed,
        ):
            pages = _group_pages(cm, None)
        assert cm.structure._navigation_overlap_snapshot is None
    assert len(pages) == 7
    assert observed.call_count == 14
    assert _keys(pages) == [f"option_{n:02d}" for n in range(54)]


def test_retention_rejects_long_unicode_site_even_when_counts_fit() -> None:
    group = navigation_overlap.OverlapGroup(
        [navigation_overlap.OverlapSite("path.py", 1, "x" * 800)],
        {"kind": "name"},
    )
    with patch.object(navigation_overlap, "_REUSE_MAX_DERIVED_BYTES", 300):
        assert not navigation_overlap._bounded_reuse({"file_names": [group]})
    with patch.object(navigation_overlap, "_REUSE_MAX_DERIVED_BYTES", 4096):
        assert navigation_overlap._bounded_reuse({"file_names": [group]})


@pytest.mark.parametrize(
    ("first_preview", "next_preview"), [(None, "wide"), ("wide", None)]
)
def test_rebinding_cursor_does_not_rehash_groups(
    tmp_path: Path, first_preview: str | None, next_preview: str | None
) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(
            path="src", overlap=True, overlap_preview=first_preview
        )
        assert _family(first)["observed_groups"] == 54

        with (
            patch.object(
                navigation_overlap_projection,
                "packet_digest",
                wraps=navigation_overlap_projection.packet_digest,
            ) as hashed,
            patch.object(
                navigation_overlap,
                "_observe_file",
                wraps=navigation_overlap._observe_file,
            ) as observed,
        ):
            switched = cm.structure.navigation_profile(
                path="src", overlap=True, overlap_preview=next_preview
            )
            assert observed.call_count == 0
            domains = [call.args[0] for call in hashed.call_args_list]
            assert domains == ["navigation-overlap.v1"]

        # A forced uncached re-observation must produce the exact same
        # cursor and public evidence identity.
        cm.structure._navigation_overlap_snapshot = None
        with patch.object(
            navigation_overlap_projection,
            "packet_digest_with_size",
            wraps=navigation_overlap_projection.packet_digest_with_size,
        ) as hashed:
            recomputed = cm.structure.navigation_profile(
                path="src", overlap=True, overlap_preview=next_preview
            )
            domains = [call.args[0] for call in hashed.call_args_list]
            assert domains.count("navigation-overlap-group.v1") >= 54
        assert switched == recomputed
        assert first["repository_identity"] == switched["repository_identity"]


def test_rebinding_target_limit_uses_existing_group_digests(tmp_path: Path) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(path="src", limit=1, overlap=True)
        with patch.object(
            navigation_overlap_projection,
            "packet_digest",
            wraps=navigation_overlap_projection.packet_digest,
        ) as hashed:
            second = cm.structure.navigation_profile(path="src", limit=2, overlap=True)
        assert [call.args[0] for call in hashed.call_args_list] == [
            "navigation-overlap.v1"
        ]
        assert _cursor(first) != _cursor(second)
        with pytest.raises(ValueError, match="no longer matches"):
            cm.structure.navigation_profile(
                path="src", limit=2, overlap=True, overlap_cursor=_cursor(first)
            )


def test_name_grouping_sorts_sites_only_once() -> None:
    facts = navigation_overlap._Observations()
    site = navigation_overlap.OverlapSite
    facts.names["symbol", "shared key"] = [
        site("b.py", 2, "useSharedKey"),
        site("a.py", 3, "useSharedKey"),
        site("a.py", 1, "useSharedKey"),
    ]
    with (
        patch.object(
            navigation_overlap,
            "_group",
            side_effect=AssertionError("name groups must not re-sort sites"),
        ),
        patch.object(
            navigation_overlap,
            "_group_ordered",
            wraps=navigation_overlap._group_ordered,
        ) as ordered,
    ):
        groups = navigation_overlap._names(facts, "symbol")
        ordered.assert_called_once()
    assert len(groups) == 1
    assert [(s.path, s.line) for s in groups[0].sites] == [
        ("a.py", 1),
        ("b.py", 2),
        ("a.py", 3),
    ]


def test_first_group_serialization_supplies_retention_bytes_without_second_walk(
    tmp_path: Path,
) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm:
        with (
            patch.object(
                navigation_overlap,
                "_estimated_group_bytes",
                side_effect=AssertionError("group strings were walked twice"),
            ),
            patch.object(
                navigation_overlap_projection,
                "packet_digest_with_size",
                wraps=navigation_overlap_projection.packet_digest_with_size,
            ) as serialized,
        ):
            first = cm.structure.navigation_profile(path="src", overlap=True)
            assert _family(first)["observed_groups"] == 54
            assert cm.structure._navigation_overlap_snapshot is not None
        assert serialized.call_count >= 54


def test_canonical_encoded_sizes_keep_cursor_digest_and_memory_gate() -> None:
    from hashmarks.codemap.repository_observation import (
        packet_digest,
        packet_digest_with_size,
    )

    group = navigation_overlap.OverlapGroup(
        [navigation_overlap.OverlapSite("p.py", 1, "ångström" * 100)],
        {"kind": "name"},
    )
    digest, size = packet_digest_with_size("navigation-overlap-group.v1", group)
    assert digest == packet_digest("navigation-overlap-group.v1", group)
    assert size > len("ångström" * 100)
    family = {"file_names": [group]}
    with patch.object(navigation_overlap, "_REUSE_MAX_DERIVED_BYTES", 300):
        assert not navigation_overlap._bounded_reuse(
            family, encoded_group_sizes={"file_names": [size]}
        )
    with patch.object(navigation_overlap, "_REUSE_MAX_DERIVED_BYTES", 10000):
        assert navigation_overlap._bounded_reuse(
            family, encoded_group_sizes={"file_names": [size]}
        )
    assert not navigation_overlap._bounded_reuse(
        family, encoded_group_sizes={"file_names": []}
    )
