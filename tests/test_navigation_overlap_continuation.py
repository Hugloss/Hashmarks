"""Continuation exposes bounded overlap facts without changing observation scope."""

from __future__ import annotations

import base64
import json
from collections import Counter
from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest
from contract_assertions import (
    assert_integer,
    assert_object,
    assert_records,
    assert_text,
)
from test_structural_locality import _codemap, _write

from hashmarks.codemap import navigation_overlap
from hashmarks.codemap.navigation_overlap_projection import parse_overlap_cursor


def _settings(root: Path, *, files: int = 2, count: int = 13) -> None:
    source = "".join(f"SETTING_{n:02d} = 'undisclosed-value'\n" for n in range(count))
    for n in range(files):
        _write(root, f"src/settings{n}.py", source)


def _family(packet: dict[str, object], name: str) -> dict[str, object]:
    return assert_object(assert_object(packet["overlap"])[name])


def _cursor(packet: dict[str, object], family: str = "python_defaults") -> str:
    return assert_text(_family(packet, family)["next_cursor"])


def test_group_pages_recover_every_observed_group_without_widening_scope(
    tmp_path: Path,
) -> None:
    _settings(tmp_path, count=19)
    with _codemap(tmp_path) as cm:
        page = cm.structure.navigation_profile(path="src", overlap=True)
        initial = page
        keys = []
        offsets = []
        while True:
            family = _family(page, "python_defaults")
            keys.extend(group["key"] for group in assert_records(family["groups"]))
            offsets.append(family["group_offset"])
            assert family["observed_groups"] == 19
            assert assert_integer(family["groups_shown"]) <= 8
            assert family["groups_omitted"] == 19 - assert_integer(
                family["groups_shown"]
            )
            assert (
                assert_object(page["overlap"])["observation_identity"]
                == assert_object(initial["overlap"])["observation_identity"]
            )
            if family["next_cursor"] is None:
                break
            page = cm.structure.navigation_profile(
                path="src", overlap=True, overlap_cursor=_cursor(page)
            )
            assert _family(page, "file_names")["groups"] == []
            assert page["evidence_identity"] != initial["evidence_identity"]
            assert (
                page["measurement_configuration_identity"]
                != initial["measurement_configuration_identity"]
            )
    assert keys == [f"setting_{n:02d}" for n in range(19)]
    assert offsets == [0, 8, 16]
    assert "undisclosed-value" not in json.dumps(initial)
    assert assert_object(page["overlap"])["negative_evidence_admissible"] is False


def test_site_pages_preserve_same_line_occurrences_and_distinct_file_preview(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "a.py", "TIMEOUT = 1; TIMEOUT = 2\n")
    for name in ("b", "c", "d", "e", "f"):
        _write(tmp_path, f"{name}.py", "TIMEOUT = 2\n")
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(overlap=True)
        group = assert_records(_family(first, "python_defaults")["groups"])[0]
        first_sites = assert_records(group["sites"])
        assert [site["path"] for site in first_sites] == [
            "a.py",
            "b.py",
            "c.py",
            "d.py",
        ]
        second = cm.structure.navigation_profile(
            overlap=True, overlap_cursor=assert_text(group["next_sites_cursor"])
        )
    group = assert_records(_family(second, "python_defaults")["groups"])[0]
    assert group["site_offset"] == 4
    assert group["site_count"] == 7 and group["sites_shown"] == 3
    assert group["sites_omitted"] == 4
    assert group["next_sites_cursor"] is None
    sites = first_sites + assert_records(group["sites"])
    assert Counter(
        (site["path"], site["line"], site["name"]) for site in sites
    ) == Counter(
        [("a.py", 1, "TIMEOUT")] * 2
        + [(f"{name}.py", 1, "TIMEOUT") for name in ("b", "c", "d", "e", "f")]
    )


def test_body_group_pages_need_no_body_digest_or_source_disclosure(
    tmp_path: Path,
) -> None:
    for name in ("left", "right"):
        source = "".join(
            f"def {name}_{n}(value):\n    result = value + {n}\n    return result\n\n"
            for n in range(11)
        )
        _write(tmp_path, f"{name}.py", source)
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(overlap=True)
        cursor = _cursor(first, "python_bodies")
        second = cm.structure.navigation_profile(overlap=True, overlap_cursor=cursor)
    groups = assert_records(_family(first, "python_bodies")["groups"]) + assert_records(
        _family(second, "python_bodies")["groups"]
    )
    assert [group["group_index"] for group in groups] == list(range(11))
    assert all(group["site_count"] == 2 for group in groups)
    decoded = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
    assert "result =" not in decoded and "left.py" not in decoded
    assert all("digest" not in key for group in groups for key in group)


@pytest.mark.parametrize("change", ["source", "policy", "bounds", "provider", "scope"])
def test_cursor_rejects_changed_observation_or_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(path="src", overlap=True)
        path = "src"
        if change == "source":
            _write(tmp_path, "src/settings0.py", "SETTING_00 = 'changed'\n")
        elif change == "policy":
            _write(
                tmp_path,
                ".hashmarks-context.toml",
                '[[rule]]\npattern="src/settings0.py"\nvisibility="deny"\n',
            )
        elif change == "bounds":
            monkeypatch.setattr(navigation_overlap, "_MAX_FILES", 128)
        elif change == "provider":
            monkeypatch.setattr(
                navigation_overlap,
                "native_producer_implementation_identity",
                lambda: "sha256:" + "0" * 64,
            )
        else:
            path = "."
        with pytest.raises(ValueError, match="no longer matches"):
            cm.structure.navigation_profile(
                path=path, overlap=True, overlap_cursor=_cursor(first)
            )


def test_group_pages_cannot_recover_files_excluded_by_the_observation_bound(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _settings(tmp_path, files=3)
    monkeypatch.setattr(navigation_overlap, "_MAX_FILES", 2)
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(path="src", overlap=True)
        second = cm.structure.navigation_profile(
            path="src", overlap=True, overlap_cursor=_cursor(first)
        )
    for page in (first, second):
        overlap = assert_object(page["overlap"])
        assert overlap["files_observed"] == 2 and overlap["more_files"] is True
        assert assert_object(overlap["bounds"])["files"] == 2
        for group in assert_records(_family(page, "python_defaults")["groups"]):
            assert group["site_count"] == 2
            assert "settings2.py" not in json.dumps(group)


def test_cursor_rejects_changed_native_provider_signature(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(overlap=True)
        original_signature = cm.index.range_provider.signature
        monkeypatch.setattr(
            cm.index.range_provider,
            "signature",
            lambda language: str(original_signature(language)) + ":changed",
        )
        with pytest.raises(ValueError, match="no longer matches"):
            cm.structure.navigation_profile(overlap=True, overlap_cursor=_cursor(first))


@pytest.mark.parametrize("offset", [0, 1, 2000])
def test_tampered_group_offset_rejects_instead_of_returning_empty_facts(
    tmp_path: Path, offset: int
) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(overlap=True)
        cursor = parse_overlap_cursor(_cursor(first))
        assert cursor is not None
        invalid = replace(cursor, group_offset=offset).encode()
        with pytest.raises(ValueError, match="cursor.*offset"):
            cm.structure.navigation_profile(overlap=True, overlap_cursor=invalid)


@pytest.mark.parametrize(
    "value", ["", "=", "a" * 1025, "not-a-cursor", 4, True, [], {}]
)
def test_invalid_cursor_transport_is_rejected_without_observing_repository(
    value: object,
) -> None:
    with pytest.raises(ValueError, match="cursor"):
        parse_overlap_cursor(cast("str", value))


def test_cursor_encoding_rejects_duplicate_fields(tmp_path: Path) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm:
        initial = cm.structure.navigation_profile(overlap=True)
    cursor = _cursor(initial)
    raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
    repeated = raw.replace('{"family":', '{"v":1,"family":')
    encoded = base64.urlsafe_b64encode(repeated.encode()).decode().rstrip("=")
    with pytest.raises(ValueError, match="original encoding"):
        parse_overlap_cursor(encoded)
