"""Impact evidence cannot disclose or traverse denied indexed members."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks.codemap import CodeMap
from hashmarks.codemap.providers import TreeSitterRangeProvider


def _codemap(
    root: Path,
    files: Mapping[str, str],
    *,
    provider: TreeSitterRangeProvider | None = None,
) -> CodeMap:
    workspace = root / "repository"
    for path, text in files.items():
        member = workspace / path
        member.parent.mkdir(parents=True, exist_ok=True)
        member.write_text(text)
    return CodeMap(
        workspace,
        state_dir=root / "state",
        artifact_db=root / "artifacts.sqlite3",
        range_provider=TreeSitterRangeProvider() if provider is None else provider,
    )


def _policy(*, denied: tuple[str, ...], outlined: tuple[str, ...] = ()) -> str:
    return "".join(
        f'[[rule]]\npattern="{path}"\nvisibility="{visibility}"\n'
        for visibility, paths in (("deny", denied), ("outline", outlined))
        for path in paths
    )


@pytest.fixture
def native_syntax() -> TreeSitterRangeProvider:
    pytest.importorskip("tree_sitter_language_pack")
    provider = TreeSitterRangeProvider.auto()
    assert provider.available
    return provider


@pytest.mark.parametrize("relative", [False, True])
def test_python_impact_withholds_denied_tests_and_intermediate_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, relative: bool
) -> None:
    prefix = "." if relative else "pkg."
    direct = f"from {prefix}owner import owner\ndef test_owner(): owner()\n"
    files = {
        "pkg/__init__.py": "",
        "pkg/owner.py": "def owner(): return 1\n",
        "pkg/test_visible.py": direct,
        "pkg/test_outline.py": direct,
        "pkg/test_denied.py": direct,
        "pkg/bridge.py": f"from {prefix}owner import owner\n",
        "pkg/test_through_bridge.py": f"from {prefix}bridge import owner\n",
        ".hashmarks-context.toml": _policy(
            denied=("pkg/test_denied.py", "pkg/bridge.py"),
            outlined=("pkg/test_outline.py",),
        ),
    }
    expected = ["pkg/test_outline.py", "pkg/test_visible.py"]
    with _codemap(tmp_path, files) as cm:
        # Exercise the optimized frontier, not a full-graph fallback.
        def unexpected_full_graph(**_kwargs: object) -> dict[str, set[str]]:
            raise AssertionError("Python impact unexpectedly materialized the graph")

        with monkeypatch.context() as patch:
            patch.setattr(cm.relationships, "_file_graph", unexpected_full_graph)
            packet = cm.structure.navigation_profile(["pkg/owner.py::owner"])
            impact = cm.relationships.affected("pkg/owner.py", max_depth=3)
        target = assert_records(packet["targets"])[0]
        assert target["verification_paths"] == [
            "pkg/test_visible.py",
            "pkg/test_outline.py",
        ]
        assert target["verification_path_reasons"] == [
            ["file-impact", "exact-caller"],
            ["file-impact"],
        ]
        assert assert_object(target["dimensions"])["verifier_file_count"] == 2
        assert assert_object(packet["summary"])["verifier_file_count"] == 2
        assert impact["affected_files"] == expected
        assert impact["levels"] == [expected]
        graph = cm.relationships._file_graph(native_edges=[])
        assert "pkg/test_denied.py" not in graph
        assert "pkg/bridge.py" not in graph
        assert {
            path for path, targets in graph.items() if "pkg/owner.py" in targets
        } == set(expected)
        assert graph["pkg/test_through_bridge.py"] == set()


@pytest.mark.parametrize("native_edges", [False, True])
def test_script_and_native_impact_preserve_outline_without_denied_vertices(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    native_syntax: TreeSitterRangeProvider,
    native_edges: bool,
) -> None:
    imports = {
        "visible.test.js": "owner.js",
        "outline.test.js": "owner.js",
        "denied.test.js": "owner.js",
        "bridge.js": "owner.js",
        "through-bridge.test.js": "bridge.js",
    }
    files = {
        "owner.js": "export function owner() { return 1; }\n",
        **{
            path: (
                "export const value = 1;\n"
                if native_edges
                else f"import './{target}';\n"
            )
            for path, target in imports.items()
        },
        ".hashmarks-context.toml": _policy(
            denied=("denied.test.js", "bridge.js"),
            outlined=("outline.test.js",),
        ),
    }
    expected = ["outline.test.js", "visible.test.js"]
    with _codemap(tmp_path, files, provider=native_syntax) as cm:
        if native_edges:
            # Qualified retained native edges join at this existing owner seam.
            # The graph must still enforce endpoint disclosure independently.
            monkeypatch.setattr(
                cm.native,
                "_fresh_native_file_edges",
                lambda: [
                    {"source": path, "target": target}
                    for path, target in imports.items()
                ],
            )
        packet = cm.structure.navigation_profile(["owner.js::owner"])
        impact = cm.relationships.affected("owner.js", max_depth=3)
    target = assert_records(packet["targets"])[0]
    assert target["verification_paths"] == expected
    assert assert_object(target["dimensions"])["verifier_file_count"] == 2
    assert impact["affected_files"] == expected
    assert impact["levels"] == [expected]


@pytest.mark.parametrize("path", ["owner.py", "contract.proto"])
@pytest.mark.parametrize("denial", ['visibility="deny"', "index=false"])
def test_explicit_denied_impact_root_is_rejected(
    tmp_path: Path, path: str, denial: str
) -> None:
    files = {
        "owner.py": "def owner(): return 1\n",
        "contract.proto": "message Contract {}\n",
        ".hashmarks-context.toml": f'[[rule]]\npattern="{path}"\n{denial}\n',
    }
    with _codemap(tmp_path, files) as cm:
        cm.index.sync()
        if path == "contract.proto":
            assert cm.store.file_row(path) is None
        for query in (cm.relationships.affected, cm.relationships.tests):
            with pytest.raises(PermissionError, match="denied"):
                query(path)


def test_outline_root_and_admitted_unindexed_root_remain_queryable(
    tmp_path: Path,
) -> None:
    files = {
        "owner.py": "def owner(): return 1\n",
        "test_owner.py": "from owner import owner\n",
        "package.json": '{"name":"specimen"}\n',
        "contract.proto": "message Contract {}\n",
        ".hashmarks-context.toml": _policy(denied=(), outlined=("owner.py",)),
    }
    with _codemap(tmp_path, files) as cm:
        cm.index.sync()
        assert cm.relationships.tests("owner.py")["tests"] == ["test_owner.py"]
        assert cm.relationships.affected("package.json")["roots"] == ["package.json"]
        assert cm.store.file_row("contract.proto") is None
        assert cm.relationships.affected("contract.proto")["roots"] == [
            "contract.proto"
        ]


def test_hidden_python_owners_do_not_strengthen_visible_module_resolution(
    tmp_path: Path,
) -> None:
    files = {
        "pkg/__init__.py": "",
        "pkg/api.py": "def owner(): return 1\n",
        "pkg/api.pyi": "def owner(): ...\n",
        "pkg/private.py": "def private(): return 1\n",
        "test_api.py": "from pkg.api import owner\n",
        "test_private.py": "from pkg.private import private\n",
        ".hashmarks-context.toml": _policy(denied=("pkg/api.pyi", "pkg/private.py")),
    }
    with _codemap(tmp_path, files) as cm:
        cm.index.sync()
        # A denied competitor cannot establish unique ownership of api.py;
        # a denied longer module cannot fall back to the visible package.
        for path in ("pkg/api.py", "pkg/__init__.py"):
            assert cm.relationships.affected(path)["affected_files"] == []
        graph = cm.relationships._file_graph(native_edges=[])
        assert graph["test_api.py"] == set()
        assert graph["test_private.py"] == set()


@pytest.mark.parametrize("language", ["python", "javascript"])
def test_warm_impact_converges_when_visibility_is_denied_and_restored(
    tmp_path: Path, native_syntax: TreeSitterRangeProvider, language: str
) -> None:
    if language == "python":
        owner, test = "owner.py", "test_owner.py"
        files = {
            owner: "def owner(): return 1\n",
            test: "from owner import owner\n",
        }
    else:
        owner, test = "owner.js", "owner.test.js"
        files = {
            owner: "export function owner() { return 1; }\n",
            test: "import './owner.js';\n",
        }
    with _codemap(tmp_path, files, provider=native_syntax) as cm:
        cm.index.sync()
        assert cm.relationships.tests(owner)["tests"] == [test]
        policy = cm.workspace / ".hashmarks-context.toml"
        policy.write_text(_policy(denied=(test,)))
        assert cm.relationships.tests(owner)["tests"] == []
        policy.write_text("")
        assert cm.relationships.tests(owner)["tests"] == [test]


@pytest.mark.parametrize("rule", ['visibility="deny"', "index=false"])
def test_reported_denied_root_does_not_break_other_changes_or_reveal_its_revision(
    tmp_path: Path, rule: str
) -> None:
    from hashlib import sha256

    hidden = "def private_marker(): return 42\n"
    files = {
        "hidden.py": hidden,
        "visible.py": "def public_fn(): return 1\n",
        "test_visible.py": "from visible import public_fn\n",
        "test_secret.py": "from hidden import private_marker\n",
        ".hashmarks-context.toml": f'[[rule]]\npattern="hidden.py"\n{rule}\n',
    }
    paths = ["hidden.py", "visible.py"]
    with _codemap(tmp_path, files) as cm:
        cm.index.sync()
        impact = cm.changes.task_impact("find public_fn", paths)
        brief = cm.changes.brief("find public_fn", paths)
        freshness = cm.changes.freshness_map("find public_fn", paths)
        with pytest.raises(PermissionError):
            cm.relationships.tests("hidden.py")
    assert assert_object(impact["changed_evidence"])["states"] == {
        "excluded": 1,
        "indexed": 1,
        "missing": 0,
    }
    assert "test_visible.py" in str(impact["surfaces"])
    assert "test_secret.py" not in str(impact["surfaces"])
    excluded, visible = assert_records(brief["changed"])
    assert excluded["state"] == "excluded" and excluded["revision"] is None
    assert "symbols" not in excluded
    assert visible["symbols"] == ["public_fn"] and visible["revision"]
    fact = next(
        entry
        for entry in assert_records(freshness["entries"])
        if entry["kind"] == "impact"
    )
    assert assert_records(fact["changed_revisions"])[0] == {
        "path": "hidden.py",
        "state": "excluded",
        "revision": None,
    }
    for packet in (impact, brief, freshness):
        assert "private_marker" not in str(packet)
        assert sha256(hidden.encode()).hexdigest() not in str(packet)
