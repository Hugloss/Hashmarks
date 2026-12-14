"""Continuation exposes bounded overlap facts without changing observation scope."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import cast

import pytest
from contract_assertions import assert_object, assert_records, assert_text
from test_structural_locality import _codemap, _write

from hashmarks import python_ast_cache
from hashmarks.codemap import CodeMap, navigation_overlap
from hashmarks.codemap.navigation_overlap_projection import parse_overlap_cursor
from hashmarks.codemap.providers import TreeSitterRangeProvider


def _settings(root: Path, *, files: int = 2, count: int = 13) -> None:
    source = "".join(f"SETTING_{n:02d} = 'undisclosed-value'\n" for n in range(count))
    for n in range(files):
        _write(root, f"src/settings{n}.py", source)


def _family(packet: dict[str, object], name: str) -> dict[str, object]:
    return assert_object(assert_object(packet["overlap"])[name])


def _cursor(packet: dict[str, object], family: str = "python_defaults") -> str:
    return _prefix(packet) + assert_text(_family(packet, family)["next_cursor"])


def _prefix(packet: dict[str, object]) -> str:
    return assert_text(assert_object(packet["overlap"])["cursor_prefix"])


def _page(packet: dict[str, object]) -> dict[str, object]:
    return assert_object(assert_object(packet["bounds"])["overlap_continuation"])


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
            offsets.append(_page(page)["group_offset"] if page is not initial else 0)
            assert family["observed_groups"] == 19
            assert len(assert_records(family["groups"])) <= 8
            if "next_cursor" not in family:
                assert "cursor_prefix" not in assert_object(page["overlap"])
                break
            assert _prefix(page) == _prefix(initial)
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
            overlap=True,
            overlap_cursor=_prefix(first) + assert_text(group["next_sites_cursor"]),
        )
    group = assert_records(_family(second, "python_defaults")["groups"])[0]
    assert _page(second) == {
        "family": "python_defaults",
        "site_offset": 4,
        "group_offset": 0,
    }
    assert group["site_count"] == 7 and len(assert_records(group["sites"])) == 3
    assert "next_sites_cursor" not in group
    assert all(
        s["kind"] == "module-assignment" and s["owner"] is None
        for s in assert_records(group["sites"])
    )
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
    assert _page(second) == {"family": "python_bodies", "group_offset": 8}
    assert [assert_records(g["sites"])[0]["name"] for g in groups] == [
        f"left_{n}" for n in range(11)
    ]
    assert all(group["site_count"] == 2 for group in groups)
    assert "result =" not in cursor and "left.py" not in cursor
    assert all("digest" not in key for group in groups for key in group)


@pytest.mark.parametrize(
    "change", ["source", "policy", "bounds", "provider", "scope", "limit"]
)
def test_cursor_rejects_changed_observation_or_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(path="src", overlap=True)
        path = "src"
        limit = None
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
        elif change == "limit":
            limit = 2
        else:
            path = "."
        with pytest.raises(ValueError, match="no longer matches"):
            cm.structure.navigation_profile(
                path=path, limit=limit, overlap=True, overlap_cursor=_cursor(first)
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


def test_cursor_rejects_python_runtime_drift_with_unchanged_source_and_groups(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _settings(tmp_path)
    with CodeMap(
        tmp_path,
        state_dir=tmp_path / ".state",
        artifact_db=tmp_path / ".artifacts.sqlite3",
        range_provider=TreeSitterRangeProvider(None),
    ) as cm:
        first = cm.structure.navigation_profile(overlap=True)
        before = cm.store.file_row("src/settings0.py")
        assert before is not None
        control = cm.structure.navigation_profile(
            overlap=True, overlap_cursor=_cursor(first)
        )
        assert len(assert_records(_family(control, "python_defaults")["groups"])) == 5
        changed = python_ast_cache.python_ast_signature() + ":different-runtime"
        monkeypatch.setattr(python_ast_cache, "python_ast_signature", lambda: changed)
        fresh = cm.structure.navigation_profile(overlap=True)
        after = cm.store.file_row("src/settings0.py")
        assert after is not None and before["artifact_key"] != after["artifact_key"]
        assert first["repository_identity"] == fresh["repository_identity"]
        assert _family(first, "python_defaults") == _family(fresh, "python_defaults")
        assert _prefix(first) != _prefix(fresh)
        with pytest.raises(ValueError, match="no longer matches"):
            cm.structure.navigation_profile(overlap=True, overlap_cursor=_cursor(first))


def test_cursor_keeps_tsx_parser_identity_distinct_from_typescript(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _settings(tmp_path)
    _write(tmp_path, "typed.ts", "export function typedValue(): number { return 1; }\n")
    _write(tmp_path, "view.tsx", "export function Panel() { return <section />; }\n")
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(overlap=True)
        original_signature = cm.index.range_provider.signature

        def changed_signature(language: str) -> str | None:
            signature = original_signature(language)
            return f"{signature}:changed" if language == "tsx" else signature

        monkeypatch.setattr(cm.index.range_provider, "signature", changed_signature)
        fresh = cm.structure.navigation_profile(overlap=True)
        assert first["repository_identity"] == fresh["repository_identity"]
        assert _family(first, "python_defaults") == _family(fresh, "python_defaults")
        assert _prefix(first) != _prefix(fresh)
        with pytest.raises(ValueError, match="no longer matches"):
            cm.structure.navigation_profile(overlap=True, overlap_cursor=_cursor(first))


@pytest.mark.parametrize("suffix", ["3.0", "3.1", "3.2000", "3.0.2", "3.0.4"])
def test_tampered_offset_rejects_instead_of_returning_empty_facts(
    tmp_path: Path, suffix: str
) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(overlap=True)
        with pytest.raises(ValueError, match="cursor.*offset"):
            cm.structure.navigation_profile(
                overlap=True, overlap_cursor=_prefix(first) + suffix
            )


@pytest.mark.parametrize(
    "value", ["", "=", "a" * 1025, "not-a-cursor", 4, True, [], {}]
)
def test_invalid_cursor_transport_is_rejected_without_observing_repository(
    value: object,
) -> None:
    with pytest.raises(ValueError, match="cursor"):
        parse_overlap_cursor(cast("str", value))


def test_only_joined_canonical_handles_are_accepted(tmp_path: Path) -> None:
    _settings(tmp_path)
    with _codemap(tmp_path) as cm:
        initial = cm.structure.navigation_profile(overlap=True)
        cursor = _cursor(initial)
        with pytest.raises(ValueError, match="requires overlap"):
            cm.structure.navigation_profile(overlap_cursor=cursor)
    prefix = _prefix(initial)
    for token in (
        _family(initial, "python_defaults")["next_cursor"],
        prefix,
        prefix + "3.08",
        cursor + ".0",
        cursor + " ",
        prefix + "5.8",
    ):
        with pytest.raises(ValueError, match="cursor"):
            parse_overlap_cursor(assert_text(token))


def test_site_continuation_after_group_paging_keeps_exact_owner_and_role(
    tmp_path: Path,
) -> None:
    _settings(tmp_path, files=10, count=8)
    for i in range(10):
        file = tmp_path / f"src/settings{i}.py"
        with file.open("a", encoding="utf-8") as stream:
            stream.write("class Settings:\n    def apply(self, timeout=None): pass\n")
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(path="src", overlap=True)
        page = cm.structure.navigation_profile(
            path="src", overlap=True, overlap_cursor=_cursor(first)
        )
        paths = []
        for offset in (0, 4, 8):
            (group,) = assert_records(_family(page, "python_defaults")["groups"])
            assert group["key"] == "timeout" and group["site_count"] == 10
            assert _page(page)["group_offset"] == 8
            assert _page(page).get("site_offset", 0) == offset
            for site in assert_records(group["sites"]):
                assert site["kind"] == "parameter" and site["owner"] == "Settings.apply"
                paths.append(site["path"])
            if offset < 8:
                page = cm.structure.navigation_profile(
                    path="src",
                    overlap=True,
                    overlap_cursor=_prefix(page)
                    + assert_text(group["next_sites_cursor"]),
                )
        assert "next_sites_cursor" not in group
    assert paths == [f"src/settings{i}.py" for i in range(10)]


def test_reordered_explicit_targets_or_policy_drift_invalidates_cursor(
    tmp_path: Path,
) -> None:
    _settings(tmp_path)
    targets = []
    for i in range(2):
        path = f"src/settings{i}.py"
        with (tmp_path / path).open("a", encoding="utf-8") as stream:
            stream.write("def run(): pass\n")
        targets.append(path + "::run")
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(targets, overlap=True)
        cursor = _cursor(first)
        with pytest.raises(ValueError, match="no longer matches"):
            cm.structure.navigation_profile(
                targets[::-1], overlap=True, overlap_cursor=cursor
            )
        _write(
            tmp_path,
            ".hashmarks-context.toml",
            '[[rule]]\npattern="src/settings0.py"\nvisibility="outline"\n',
        )
        with pytest.raises(PermissionError, match="visibility"):
            cm.structure.navigation_profile(
                targets, overlap=True, overlap_cursor=cursor
            )


def test_external_policy_change_rejects_reuse_even_with_unchanged_files(
    tmp_path: Path,
) -> None:
    root = tmp_path / "source"
    _settings(root)
    policy = tmp_path / "context.toml"
    policy.write_text("", encoding="utf-8")
    with CodeMap(root, state_dir=tmp_path / "state", policy_path=policy) as cm:
        initial = cm.structure.navigation_profile(overlap=True)
        policy.write_text(
            '[[rule]]\npattern="missing.py"\nvisibility="outline"\n', encoding="utf-8"
        )
        fresh = cm.structure.navigation_profile(overlap=True)
        assert initial["repository_identity"] == fresh["repository_identity"]
        assert _prefix(initial) != _prefix(fresh)
        with pytest.raises(ValueError, match="no longer matches"):
            cm.structure.navigation_profile(
                overlap=True, overlap_cursor=_cursor(initial)
            )


def test_one_shared_binding_keeps_many_site_handles_small(tmp_path: Path) -> None:
    _settings(tmp_path, files=6, count=10)
    with _codemap(tmp_path) as cm:
        first = cm.structure.navigation_profile(overlap=True)
    overlap = assert_object(first["overlap"])
    family = _family(first, "python_defaults")
    groups = assert_records(family["groups"])
    prefix = _prefix(first)
    assert json.dumps(overlap).count(prefix) == 1
    suffixes = {assert_text(group["next_sites_cursor"]) for group in groups}
    suffixes.add(assert_text(family["next_cursor"]))
    assert len(suffixes) == len(groups) + 1
    assert all(len(suffix) < 10 and len(prefix + suffix) <= 64 for suffix in suffixes)
