"""Reusing repository path spellings must leave live admission checks intact."""

import os
from pathlib import Path, PureWindowsPath
from unittest.mock import patch

import pytest

from hashmarks import CodeMap, paths
from hashmarks.codemap import repository_file_discovery as discovery
from hashmarks.codemap.repository_file_discovery import RepositoryFiles
from hashmarks.paths import normalize_relative_path


def test_admission_and_stable_reads_share_only_the_lexical_leaf(tmp_path: Path) -> None:
    rel = "pyproject.toml"
    path = tmp_path / rel
    path.write_bytes(b"[project]\n")
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        with (
            cm.reads.session(),
            patch.object(
                discovery, "_tree_exclusion", wraps=discovery._tree_exclusion
            ) as leaves,
            patch.object(
                cm.source.file_store, "_metadata", wraps=cm.source.file_store._metadata
            ) as probes,
        ):
            _, raw = cm.source.member(rel, include_bytes=True, max_bytes=1024)
            assert raw == b"[project]\n"
            path.write_bytes(b"[changed]\n")
            changed, raw = cm.source.member(rel, include_bytes=True, max_bytes=1024)
            assert changed["reason"] == "member-revision-mismatch" and raw is None
            assert leaves.call_count == 2 and probes.call_count == 4
            first = leaves.call_args_list[0].args[0]
            assert all(call.args[0] is first for call in leaves.call_args_list)
            assert all(call.args[0] is first for call in probes.call_args_list)


def test_leaf_reuse_preserves_workspace_spelling_and_path_validation(
    tmp_path: Path,
) -> None:
    left = RepositoryFiles(tmp_path / "left")
    right = RepositoryFiles(tmp_path / "right")
    leaf = left._member_path("src/Widget.py")
    assert left._member_path("./src/Widget.py") is leaf
    assert right._member_path("src/Widget.py") == right.workspace / "src/Widget.py"
    assert left._member_path("src/widget.py").name == "widget.py"
    assert leaf.name == "Widget.py"
    for invalid in ("", ".", "../src/Widget.py", "C:/outside.py"):
        with pytest.raises(ValueError):
            left._member_path(invalid)
    long_name = "dir/" * 260 + "owner.py"
    assert left._member_path(long_name) == left.workspace / long_name


def test_direct_admission_normalizes_once_per_request(tmp_path: Path) -> None:
    directory = tmp_path / "pkg"
    directory.mkdir()
    leaf = directory / "名.py"
    leaf.write_bytes(b"pass\n")
    files = RepositoryFiles(tmp_path)
    raw = r"./pkg\\名.py"
    with patch.object(paths, "_raw_path", wraps=paths._raw_path) as normalize:
        assert files.is_admitted(raw)
        item = files.visible_file(raw)
        assert item is not None and item.path == leaf and item.rel == "pkg/名.py"
        assert list(files.iter_files(raw)) == [item]
        assert files.has_visible_file(raw)
        assert [call.args[0] for call in normalize.call_args_list] == [raw] * 4


def test_walk_normalizes_each_name_once_but_probes_parents_per_file(
    tmp_path: Path,
) -> None:
    directory = tmp_path / "pkg"
    directory.mkdir()
    for name in ("a.py", "b.py"):
        (directory / name).write_bytes(b"pass\n")
    files = RepositoryFiles(tmp_path)
    with (
        patch.object(paths, "_raw_path", wraps=paths._raw_path) as normalize,
        patch.object(
            files, "_directory_ancestors", wraps=files._directory_ancestors
        ) as parents,
        patch.object(
            discovery, "_tree_exclusion", wraps=discovery._tree_exclusion
        ) as probes,
    ):
        walking = files.iter_files()
        assert next(walking).rel == "pkg/a.py"
        (directory / ".git").write_text("gitdir: ../nested\n")
        assert list(walking) == []
    parents.assert_called_once_with("pkg")
    assert [call.args[0] for call in normalize.call_args_list] == [
        "",
        "pkg",
        "pkg/a.py",
        "pkg/b.py",
    ]
    assert [call.args[0].directory for call in probes.call_args_list] == [
        str(directory),
        str(directory),
    ]


def test_deep_walk_restarts_parent_probes_for_each_sibling(tmp_path: Path) -> None:
    directory = tmp_path.joinpath(*(f"d{i}" for i in range(18)))
    directory.mkdir(parents=True)
    for name in ("a.py", "b.py"):
        (directory / name).write_bytes(b"pass\n")
    files = RepositoryFiles(tmp_path)
    walking = files.iter_files()
    assert next(walking).path == directory / "a.py"
    (tmp_path / "d0/.git").write_text("gitdir: ../nested\n")
    assert list(walking) == []
    assert list(files.iter_files()) == []


@pytest.mark.skipif(os.name != "posix", reason="literal backslash names")
def test_walk_checks_extra_lookup_components_and_pruned_leaves(tmp_path: Path) -> None:
    directory = tmp_path / "pkg"
    nested = directory / "nested"
    nested.mkdir(parents=True)
    (nested / ".git").write_text("gitdir: ../nested\n")
    for name in ("a.py", ".coverage", r"nested\b.py", r".venv\c.py", "z.py"):
        (directory / name).write_bytes(b"pass\n")
    files = RepositoryFiles(tmp_path)
    assert [item.rel for item in files.iter_files()] == ["pkg/a.py", "pkg/z.py"]


def test_sibling_probes_share_parents_and_skip_impossible_leaf_markers(
    tmp_path: Path,
) -> None:
    parent = tmp_path / "tests"
    parent.mkdir()
    (parent / "pytest.ini").write_text("[pytest]\n")
    files = RepositoryFiles(tmp_path)
    with (
        patch.object(
            discovery, "_directory_chain", wraps=discovery._directory_chain
        ) as chains,
        patch.object(
            discovery, "_marker_exists", wraps=discovery._marker_exists
        ) as markers,
    ):
        for name in ("pyproject.toml", "pytest.ini", ".pytest.ini"):
            assert files.is_admitted(f"tests/{name}")

    assert chains.call_count == 1
    assert [call.args for call in markers.call_args_list] == [
        (str(parent / ".git"),),
        (str(parent / "pyvenv.cfg"),),
    ] * 3


def test_absent_leaf_can_become_a_separate_tree(tmp_path: Path) -> None:
    files = RepositoryFiles(tmp_path)
    assert files.is_admitted("tools")
    tools = tmp_path / "tools"
    tools.mkdir()
    (tools / ".git").write_text("gitdir: ../nested\n")
    assert not files.is_admitted("tools")
    (tools / ".git").unlink()
    (tools / "pyvenv.cfg").write_text("home = /example\n")
    assert files.is_admitted("tools")
    (tools / "bin").mkdir()
    assert not files.is_admitted("tools")


def test_parent_checks_survive_marker_permission_and_symlink_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rel = "tests/pytest.ini"
    parent = tmp_path / "tests"
    parent.mkdir()
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        with cm.reads.session():
            earlier, _ = cm.source.member(rel)
            assert earlier["state"] == "known-absent"
            marker = parent / ".git"
            marker.mkdir()
            excluded, _ = cm.source.member(rel)
            assert excluded["reason"] == "repository-evidence-not-admitted"
            marker.rmdir()
            assert cm.source.member(rel)[0] == earlier

            lstat = os.lstat

            def blocked(path: str | Path) -> os.stat_result:
                if Path(path) == parent:
                    raise PermissionError("cannot inspect current parent")
                return lstat(path)

            with monkeypatch.context() as limited:
                limited.setattr(os, "lstat", blocked)
                assert cm.source.member(rel)[0]["state"] == "unknown"
            parent.rmdir()
            parent.symlink_to("missing", target_is_directory=True)
            assert cm.source.member(rel)[0]["reason"] == "symlink-evidence-not-observed"


def test_qualification_rechecks_policy_after_a_missing_member(tmp_path: Path) -> None:
    rel = "tests/pytest.ini"
    with CodeMap(tmp_path) as cm:
        absent, _ = cm.source.member(rel)
        assert absent["state"] == "known-absent"
        policy = tmp_path / ".hashmarks-context.toml"
        policy.write_text(f"[[rule]]\npattern='{rel}'\nindex=false\n")
        denied, _ = cm.source.member(rel)
        assert denied["reason"] == "repository-evidence-denied"
        policy.unlink()
        assert cm.source.member(rel)[0] == absent


def test_directory_prefixes_keep_the_workspace_drive() -> None:
    root = PureWindowsPath("C:/workspace")
    assert tuple(discovery._directory_chain(root, "src/d:child")) == (
        root / "src",
        root / "src/d:child",
    )


def test_path_reuse_does_not_change_validation_or_truncate_deep_inputs(
    tmp_path: Path,
) -> None:
    assert normalize_relative_path("./") == ""
    with pytest.raises(ValueError, match="must not be empty"):
        normalize_relative_path("./", allow_root=False)
    assert normalize_relative_path(Path("Tests/test.py")) == "Tests/test.py"
    assert normalize_relative_path(Path("tests/test.py")) == "tests/test.py"
    files = RepositoryFiles(tmp_path)
    with pytest.raises(ValueError, match="must not contain"):
        files.is_admitted("tests/../test.py")
    parent = "/".join(["x" * 60] * 18)
    path = f"{parent}/pytest.ini"
    assert normalize_relative_path(path) == path
    ancestors = tuple(files._directory_ancestors(parent))
    assert len(ancestors) == 18
    assert ancestors[-1].directory == str(tmp_path / parent)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("src/équipe/名.py", "src/équipe/名.py"),
        ("tests/.../ .hidden", "tests/.../ .hidden"),
        (r"src\pkg\module.py", "src/pkg/module.py"),
        ("./src//pkg/./file.py/", "src/pkg/file.py"),
        ("src/d:child/path", "src/d:child/path"),
    ],
)
def test_discovery_spelling_preserves_literal_components(
    raw: str, expected: str
) -> None:
    assert normalize_relative_path(raw) == expected


@pytest.mark.parametrize(
    "raw", ["./C:/drive", "//server/share", "/absolute", "a/../b", r"a\..\b", "a\x00b"]
)
def test_discovery_spelling_cannot_bypass_path_validation(raw: str) -> None:
    with pytest.raises(ValueError):
        normalize_relative_path(raw)


def test_sibling_marker_spellings_reuse_paths_but_recheck_membership(
    tmp_path: Path,
) -> None:
    parent = tmp_path / "pkg"
    parent.mkdir()
    files = RepositoryFiles(tmp_path)
    marker = parent / ".git"
    with patch.object(os.path, "join", wraps=os.path.join) as join:
        assert files.is_admitted("pkg/first.py")
        marker.write_text("gitdir: ../nested\n")
        assert not files.is_admitted("pkg/second.py")
        marker.unlink()
        assert files.is_admitted("pkg/third.py")
    assert (
        sum(
            str(call.args[0]) == str(parent) and call.args[1:] == (".git",)
            for call in join.call_args_list
        )
        == 1
    )


def test_warm_walk_reuses_spellings_and_rechecks_each_parent(tmp_path: Path) -> None:
    directory = tmp_path / "src/pkg"
    directory.mkdir(parents=True)
    for name in ("first.py", "second.py"):
        (directory / name).write_bytes(b"pass\n")
    files = RepositoryFiles(tmp_path)
    first, second = files.iter_files()
    (directory / "first.py").write_bytes(b"changed\n")
    with patch.object(os, "lstat", wraps=os.lstat) as probes:
        repeated = list(files.iter_files())
    assert repeated[0].path is first.path
    assert repeated[1].path is second.path
    assert repeated[0].size == len(b"changed\n")
    for parent in (tmp_path / "src", directory):
        assert (
            sum(str(call.args[0]) == str(parent) for call in probes.call_args_list) >= 2
        )


def test_warm_subtree_stops_before_probing_markers_through_link(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    directory = root / "src/pkg"
    directory.mkdir(parents=True)
    for name in ("first.py", "second.py"):
        (directory / name).write_bytes(b"pass\n")
    files = RepositoryFiles(root)
    assert len(list(files.iter_files("src/pkg"))) == 2
    walking = files.iter_files("src/pkg")
    assert next(walking).rel == "src/pkg/first.py"
    moved = tmp_path / "moved"
    (root / "src").rename(moved)
    (root / "src").symlink_to(moved, target_is_directory=True)
    with patch.object(discovery, "_marker_exists", side_effect=AssertionError):
        assert list(walking) == []


def test_filename_parts_are_lexical_bounded_and_shared_across_readers() -> None:
    from hashmarks.codemap.index_surfaces import index_surface_for_path
    from hashmarks.codemap.providers import source_grammar

    member = "src/équipe/filename_probe.tsx"
    long_path = "directory/" * 64 + "filename_probe.tsx"
    paths._cached_name_and_suffix.cache_clear()
    with patch.object(paths, "PurePath", wraps=paths.PurePath) as parse:
        assert index_surface_for_path(member) == "source"
        assert source_grammar(member) == "tsx"
        assert paths.member_name_and_suffix(member) == ("filename_probe.tsx", ".tsx")
        assert parse.call_count == 1
        assert source_grammar(long_path) == source_grammar(long_path) == "tsx"
        assert parse.call_count == 3
    for raw in ("src/Foo.TSX", "src/foo.tsx", "src/name.", ".tsx", "dir.with.dot/file"):
        expected = Path(raw)
        assert paths.member_name_and_suffix(raw) == (expected.name, expected.suffix)
