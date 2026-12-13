"""Forward dependency disclosure preserves raw resolution uncertainty."""

from __future__ import annotations

from pathlib import Path

import pytest
from contract_assertions import assert_records
from test_relationship_visibility import _codemap, _policy
from test_relationship_visibility import native_syntax as native_syntax

from hashmarks.codemap.providers import TreeSitterRangeProvider


@pytest.mark.parametrize("visibility", ["source", "outline", "deny"])
def test_python_dependencies_qualify_locations_after_resolving_imports(
    tmp_path: Path, visibility: str
) -> None:
    files = {
        "hidden.py": "def hidden(): return 1\n",
        "consumer.py": (
            "def run():\n    from hidden import hidden\n    return hidden()\n"
        ),
        ".hashmarks-context.toml": _policy(
            denied=("hidden.py",) if visibility == "deny" else (),
            outlined=("hidden.py",) if visibility == "outline" else (),
        ),
    }
    with _codemap(tmp_path, files) as cm:
        cm.index.sync()
        packets = [cm.relationships.deps(query) for query in ("consumer.py", "run")]
    for packet in packets:
        edges = assert_records(packet["edges"])
        imports = [edge for edge in edges if edge["kind"] == "import"]
        assert len(imports) == 1
        edge = imports[0]
        # This spelling is authored in the visible consumer; its indexed owner
        # is a separate disclosure claim and may be withheld.
        assert edge["target"] == "hidden.hidden"
        assert edge["resolved_paths"] == ([] if visibility == "deny" else ["hidden.py"])
        assert edge["symbol_resolution"] == (
            "qualified-import" if visibility == "source" else "unresolved"
        )
        if visibility == "deny":
            assert all(edge["resolved_symbols"] == [] for edge in edges)


@pytest.mark.parametrize("visibility", ["source", "outline", "deny"])
def test_script_dependencies_keep_authored_specifier_without_denied_location(
    tmp_path: Path, native_syntax: TreeSitterRangeProvider, visibility: str
) -> None:
    files = {
        "hidden.js": "export function hidden() { return 1; }\n",
        "consumer.js": "import {hidden} from './hidden.js';\nhidden();\n",
        ".hashmarks-context.toml": _policy(
            denied=("hidden.js",) if visibility == "deny" else (),
            outlined=("hidden.js",) if visibility == "outline" else (),
        ),
    }
    with _codemap(tmp_path, files, provider=native_syntax) as cm:
        cm.index.sync()
        packet = cm.relationships.deps("consumer.js")
    (edge,) = assert_records(packet["edges"])
    assert edge["target"] == "./hidden.js"
    assert edge["resolved_paths"] == ([] if visibility == "deny" else ["hidden.js"])


def test_hidden_module_candidates_cannot_strengthen_forward_resolution(
    tmp_path: Path,
) -> None:
    files = {
        "pkg/__init__.py": "",
        "pkg/api.py": "def owner(): return 1\n",
        "pkg/api.pyi": "def owner(): ...\n",
        "pkg/private.py": "def private(): return 1\n",
        "consumer.py": "import pkg.api\nimport pkg.private\n",
        ".hashmarks-context.toml": _policy(denied=("pkg/api.pyi", "pkg/private.py")),
    }
    with _codemap(tmp_path, files) as cm:
        cm.index.sync()
        packet = cm.relationships.deps("consumer.py")
    edges = assert_records(packet["edges"])
    assert {edge["target"]: edge["resolved_paths"] for edge in edges} == {
        "pkg.api": [],
        "pkg.private": [],
    }
    assert all(edge["symbol_resolution"] == "module-import" for edge in edges)


@pytest.mark.parametrize("language", ["python", "javascript"])
def test_forward_dependency_visibility_tracks_warm_policy_changes(
    tmp_path: Path, native_syntax: TreeSitterRangeProvider, language: str
) -> None:
    if language == "python":
        target, consumer = "hidden.py", "consumer.py"
        files = {
            target: "def hidden(): return 1\n",
            consumer: "from hidden import hidden\n",
        }
    else:
        target, consumer = "hidden.js", "consumer.js"
        files = {
            target: "export function hidden() { return 1; }\n",
            consumer: "import {hidden} from './hidden.js';\n",
        }
    with _codemap(tmp_path, files, provider=native_syntax) as cm:
        cm.index.sync()
        policy = cm.workspace / ".hashmarks-context.toml"
        for visibility in ("source", "deny", "outline", "source"):
            policy.write_text(
                _policy(
                    denied=(target,) if visibility == "deny" else (),
                    outlined=(target,) if visibility == "outline" else (),
                )
            )
            packet = cm.relationships.deps(consumer)
            (edge,) = assert_records(packet["edges"])
            assert edge["resolved_paths"] == ([] if visibility == "deny" else [target])
