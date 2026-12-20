"""The admission component owns state and works without a CodeMap or database."""

import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from hashmarks.codemap import repository_file_discovery as discovery
from hashmarks.codemap.model import EvidenceVisibility
from hashmarks.codemap.repository_file_discovery import RepositoryFiles


def test_files_component_import_does_not_load_the_facade() -> None:
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from hashmarks.codemap.repository_file_discovery import RepositoryFiles; assert 'hashmarks.codemap.engine' not in sys.modules; assert 'hashmarks.codemap.repository_index_store' not in sys.modules",
        ],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def test_standalone_files_component_owns_admission_and_format_neutral_traversal(
    tmp_path: Path,
) -> None:
    for name in (
        "src/owner.py",
        "src/contract.proto",
        "cache/result.py",
        "cache2/kept.py",
        ".venv/foreign.py",
        "nested/.git/config",
        "nested/private.py",
    ):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("fixture\n")
    (tmp_path / "linked.py").symlink_to(tmp_path / "src/owner.py")
    files = RepositoryFiles(tmp_path, internal_state_path="cache")
    assert {item.rel for item in files.iter_files()} == {
        "src/owner.py",
        "src/contract.proto",
        "cache2/kept.py",
    }
    assert files.visible_file("src/contract.proto") is not None
    assert files.is_internal("cache/result.py")
    assert not files.is_internal("cache2/kept.py")
    assert not hasattr(files, "store")
    assert not hasattr(files, "codemap")
    assert not (tmp_path / ".hashmarks").exists()


def test_component_policy_reload_owns_semantic_change_and_invalid_input(
    tmp_path: Path,
) -> None:
    source = tmp_path / "owner.py"
    source.write_text("def owner(): pass\n")
    policy = tmp_path / ".hashmarks-context.toml"
    files = RepositoryFiles(tmp_path)
    before = files.policy_fingerprint()
    assert files.visible_file("owner.py") is not None
    policy.write_text("[[rule]]\npattern='owner.py'\nvisibility='outline'\n")
    assert files.refresh_policy()
    assert files.policy_fingerprint() != before
    assert files.decide("owner.py").evidence_visibility is EvidenceVisibility.OUTLINE
    policy.write_text("[[rule]]\npattern = 'owner.py'\nvisibility = 'outline'\n")
    assert not files.refresh_policy()
    policy.write_text("[[rule]]\npattern='owner.py'\nindex=false\n")
    assert files.refresh_policy()
    assert files.visible_file("owner.py") is None
    policy.write_text("this is not valid TOML")
    with pytest.raises(ValueError):
        files.refresh_policy()


def test_walk_checks_ancestors_again_when_an_environment_appears_mid_walk(
    tmp_path: Path,
) -> None:
    directory = tmp_path / "tools"
    (directory / "bin").mkdir(parents=True)
    for name in ("before.py", "later.py"):
        (directory / name).write_text("value = 1\n")
    files = RepositoryFiles(tmp_path)
    walking = files.iter_files()
    assert next(walking).rel == "tools/before.py"
    marker = directory / "pyvenv.cfg"
    marker.write_text("home = /external/python\n")
    assert list(walking) == []
    assert files.visible_file("tools/before.py") is None
    marker.unlink()
    assert files.visible_file("tools/later.py") is not None


@pytest.mark.skipif(sys.platform == "win32", reason="literal POSIX backslash")
@pytest.mark.parametrize("change", ["checkout", "environment", "link"])
def test_walk_rechecks_literal_directory_between_siblings(
    tmp_path: Path, change: str
) -> None:
    root = tmp_path / "repo"
    directory = root / r"src\pkg"
    (directory / "bin").mkdir(parents=True)
    for name in ("a.py", "b.py"):
        (directory / name).write_text("pass\n")
    files = RepositoryFiles(root)
    walking = files.iter_files()
    assert next(walking).rel == r"src\pkg/a.py"
    if change == "checkout":
        (directory / ".git").write_text("gitdir: ../nested\n")
    elif change == "environment":
        (directory / "pyvenv.cfg").write_text("home = /external/python\n")
    else:
        moved = directory.rename(tmp_path / "moved")
        directory.symlink_to(moved, target_is_directory=True)
    assert list(walking) == []
    assert list(files.iter_files()) == []


def test_walk_reuses_child_path_for_pre_descent_stamp(tmp_path: Path) -> None:
    child = tmp_path / "pkg"
    child.mkdir()
    files = RepositoryFiles(tmp_path)
    with (
        patch.object(
            Path, "is_symlink", autospec=True, side_effect=Path.is_symlink
        ) as links,
        patch.object(
            discovery, "_directory_stamp", wraps=discovery._directory_stamp
        ) as stamps,
    ):
        assert list(files.iter_files(directories={})) == []
    [checked] = [call.args[0] for call in links.call_args_list if call.args[0] == child]
    [sampled] = [
        call.args[0] for call in stamps.call_args_list if call.args[0] == child
    ]
    assert checked is sampled


def test_relative_path_requires_whole_workspace_components(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    files = RepositoryFiles(root)
    assert files.relative_path(root) == ""
    assert files.relative_path(root / "Δ/ name.py") == "Δ/ name.py"
    assert files.relative_path(tmp_path / "repo-other/name.py") is None
    assert files.relative_path(Path("relative.py")) is None


@pytest.mark.parametrize("prefix", ["", "src/package"])
def test_walk_projects_directory_paths_once_and_preserves_member_spelling(
    tmp_path: Path, prefix: str
) -> None:
    directory = tmp_path / "src/package"
    directory.mkdir(parents=True)
    names = (" first.py", "alpha.py", "file copy.py", "shared.py")
    for name in names:
        (directory / name).write_text("value = 1\n")
    (tmp_path / "shared.py").write_text("outside = 2\n")
    files = RepositoryFiles(tmp_path)
    with patch.object(files, "relative_path", wraps=files.relative_path) as relative:
        members = list(files.iter_files(prefix))
    expected = ([] if prefix else ["shared.py"]) + [
        f"src/package/{name}" for name in names
    ]
    assert [item.rel for item in members] == expected
    assert all(item.path == tmp_path / item.rel for item in members)
    assert [call.args[0] for call in relative.call_args_list] == (
        [directory] if prefix else [tmp_path, tmp_path / "src", directory]
    )


@pytest.mark.skipif(sys.platform == "win32", reason="Requires literal POSIX names")
def test_subtree_preserves_distinct_backslash_and_directory_members(
    tmp_path: Path,
) -> None:
    (tmp_path / "src/pkg").mkdir(parents=True)
    names = [r"src/pkg\entry.py", "src/pkg/entry.py"]
    for name in names:
        (tmp_path / name).write_text("value = 1\n")
    members = list(RepositoryFiles(tmp_path).iter_files("src"))
    assert [item.rel for item in members] == names
    assert [item.path for item in members] == [tmp_path / name for name in names]


@pytest.mark.parametrize("marker", [".git", "pyvenv.cfg"])
def test_subtree_rechecks_ancestors_above_walk_root_between_members(
    tmp_path: Path, marker: str
) -> None:
    parent = tmp_path / "src"
    (parent / "bin").mkdir(parents=True)
    directory = parent / "package"
    directory.mkdir()
    for name in ("before.py", "later.py"):
        (directory / name).write_text("value = 1\n")
    files = RepositoryFiles(tmp_path)
    walking = files.iter_files("src/package")
    assert next(walking).rel == "src/package/before.py"
    (parent / marker).write_text("fixture\n")
    assert list(walking) == []
    assert list(files.iter_files("src/package")) == []
    (parent / marker).unlink()
    assert [item.rel for item in files.iter_files("src/package")] == [
        "src/package/before.py",
        "src/package/later.py",
    ]


def test_relative_workspace_and_policy_stay_bound_after_chdir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "repository"
    workspace.mkdir()
    (workspace / "owner.py").write_text("def owner(): pass\n")
    (workspace / "policy.toml").write_text(
        "[[rule]]\npattern='owner.py'\nvisibility='outline'\n"
    )
    monkeypatch.chdir(tmp_path)
    files = RepositoryFiles(Path("repository"), policy_path=Path("policy.toml"))
    monkeypatch.chdir(workspace)

    admitted = files.visible_file("owner.py")
    assert admitted is not None
    assert admitted.path == workspace / "owner.py"
    assert admitted.visibility is EvidenceVisibility.OUTLINE
    assert not files.refresh_policy()


def test_workspace_alias_is_canonical_but_member_symlinks_remain_excluded(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "repository"
    workspace.mkdir()
    (workspace / "owner.py").write_text("def owner(): pass\n")
    (workspace / "linked.py").symlink_to(workspace / "owner.py")
    alias = tmp_path / "alias"
    alias.symlink_to(workspace, target_is_directory=True)
    files = RepositoryFiles(alias)

    admitted = files.visible_file("owner.py")
    assert admitted is not None
    assert admitted.path == workspace / "owner.py"
    assert {item.rel for item in files.iter_files()} == {"owner.py"}
    assert files.visible_file("linked.py") is None


def test_facade_files_reference_is_read_only(tmp_path: Path) -> None:
    from hashmarks.codemap import CodeMap

    with CodeMap(
        tmp_path,
        state_dir=tmp_path / "state",
        artifact_db=tmp_path / "artifacts.sqlite3",
    ) as repository:
        files = repository.files
        with pytest.raises(AttributeError):
            object.__setattr__(repository, "files", RepositoryFiles(tmp_path))
        assert repository.files is files


@pytest.mark.parametrize(
    "path", ["../outside.py", "/outside.py", "src/../../outside.py"]
)
def test_component_rejects_paths_outside_repository_scope(
    tmp_path: Path, path: str
) -> None:
    with pytest.raises(ValueError):
        RepositoryFiles(tmp_path).is_admitted(path)
    with pytest.raises(ValueError):
        RepositoryFiles(tmp_path).discovery_prefix(path)


def test_facade_does_not_keep_retired_admission_aliases() -> None:
    from hashmarks.codemap import CodeMap

    assert not hasattr(CodeMap, "_path_admitted_for_analysis")
    assert not hasattr(CodeMap, "_iter_admitted_repository_files")
    assert not hasattr(CodeMap, "_visible_repository_manifests")


@pytest.mark.skipif(sys.platform == "win32", reason="Requires literal POSIX names")
@pytest.mark.parametrize(
    "name", [r"\entry.py", r"pkg\..\entry.py", "a:b.py", r"\dir/entry.py", r".\a:b.py"]
)
def test_unrepresentable_discovered_name_cannot_abort_valid_sibling_scan(
    tmp_path: Path, name: str
) -> None:
    unexpected = tmp_path / name
    unexpected.parent.mkdir(parents=True, exist_ok=True)
    unexpected.write_text("OTHER = 1\n")
    (tmp_path / "entry.py").write_text("VALID = 1\n")

    files = RepositoryFiles(tmp_path)
    assert [item.rel for item in files.iter_files()] == ["entry.py"]
    with pytest.raises(ValueError):
        files.is_admitted(name)


def test_each_discovery_uses_one_current_policy_decision_per_canonical_member(
    tmp_path: Path,
) -> None:
    policy = tmp_path / ".hashmarks-context.toml"
    policy.write_text('[[rule]]\npattern="owner.py"\nvisibility="outline"\n')
    (tmp_path / "owner.py").write_text("def owner(): pass\n")
    files = RepositoryFiles(tmp_path)
    with patch.object(files, "decide", wraps=files.decide) as decide:
        first = {item.rel: item.visibility for item in files.iter_files()}
        assert first["owner.py"] is EvidenceVisibility.OUTLINE
        policy.write_text('[[rule]]\npattern="owner.py"\nvisibility="source"\n')
        assert files.refresh_policy()
        second = {item.rel: item.visibility for item in files.iter_files()}
        assert second["owner.py"] is EvidenceVisibility.SOURCE
        assert sum(c.args == ("owner.py",) for c in decide.call_args_list) == 2
