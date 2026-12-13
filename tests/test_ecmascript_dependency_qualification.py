"""Module references retain exact spelling without inventing symbol owners."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from contract_assertions import assert_records
from test_relationship_visibility import _codemap, _policy
from test_relationship_visibility import native_syntax as native_syntax

from hashmarks.codemap.providers import TreeSitterRangeProvider


def _reference(syntax: str, specifier: str) -> str:
    literal = json.dumps(specifier)
    if syntax == "esm":
        return f"import {{owner}} from {literal};\n"
    return f"const {{owner}}=require({literal});\n"


@pytest.mark.parametrize("syntax", ["commonjs", "esm"])
@pytest.mark.parametrize(
    ("specifier", "expected"),
    [
        ("./owner.cjs", ["owner.cjs"]),
        ("./owner.js", ["owner.js"]),
        ("./owner", ["owner.js", "owner.cjs"]),
        ("./missing.js", []),
        ("owner", []),
        ("external.owner", []),
    ],
)
def test_module_imports_cannot_gain_unrelated_short_name_symbols(
    tmp_path: Path,
    native_syntax: TreeSitterRangeProvider,
    syntax: str,
    specifier: str,
    expected: list[str],
) -> None:
    consumer = "consumer.cjs" if syntax == "commonjs" else "consumer.mjs"
    files = {
        "owner.cjs": "function owner(){ return 1; }\nexports.owner=owner;\n",
        "owner.js": "export function owner(){ return 1; }\n",
        "decoy.py": "def cjs(): pass\ndef js(): pass\ndef owner(): pass\n",
        consumer: _reference(syntax, specifier),
    }
    with _codemap(tmp_path, files, provider=native_syntax) as cm:
        cm.index.sync()
        packet = cm.relationships.deps(consumer)
    (edge,) = assert_records(packet["edges"])
    assert edge["target"] == specifier
    assert edge["resolved_paths"] == expected
    assert edge["resolved_symbols"] == []
    assert edge["symbol_resolution"] == "unresolved"


@pytest.mark.parametrize("syntax", ["commonjs", "esm"])
@pytest.mark.parametrize(
    ("specifier", "expected"),
    [
        ("./owner.js", ["owner.js"]),
        (" ./owner.js", []),
        ("./owner.js ", []),
        ("./folder name/owner.js", ["folder name/owner.js"]),
        ("./package ", ["package /index.js"]),
    ],
)
def test_module_specifier_whitespace_is_part_of_forward_and_reverse_identity(
    tmp_path: Path,
    native_syntax: TreeSitterRangeProvider,
    syntax: str,
    specifier: str,
    expected: list[str],
) -> None:
    consumer = "consumer.test.cjs" if syntax == "commonjs" else "consumer.test.mjs"
    owners = (
        "owner.js",
        "folder name/owner.js",
        "package/index.js",
        "package /index.js",
    )
    files = {
        **{path: "export function owner(){ return 1; }\n" for path in owners},
        consumer: _reference(syntax, specifier),
    }
    with _codemap(tmp_path, files, provider=native_syntax) as cm:
        cm.index.sync()
        (edge,) = assert_records(cm.relationships.deps(consumer)["edges"])
        assert edge["target"] == specifier
        assert edge["resolved_paths"] == expected
        for owner in owners:
            expected_consumers = [consumer] if owner in expected else []
            assert (
                cm.relationships.affected(owner)["affected_files"] == expected_consumers
            )
            assert cm.relationships.tests(owner)["tests"] == expected_consumers


@pytest.mark.parametrize("syntax", ["commonjs", "esm"])
@pytest.mark.parametrize("visibility", ["source", "outline", "deny"])
def test_module_symbol_uncertainty_preserves_file_disclosure_boundaries(
    tmp_path: Path,
    native_syntax: TreeSitterRangeProvider,
    syntax: str,
    visibility: str,
) -> None:
    consumer = "consumer.cjs" if syntax == "commonjs" else "consumer.mjs"
    files = {
        "owner.cjs": "function owner(){ return 1; }\nexports.owner=owner;\n",
        "decoy.py": "def cjs(): pass\n",
        consumer: _reference(syntax, "./owner.cjs"),
        ".hashmarks-context.toml": _policy(
            denied=("owner.cjs",) if visibility == "deny" else (),
            outlined=("owner.cjs",) if visibility == "outline" else (),
        ),
    }
    with _codemap(tmp_path, files, provider=native_syntax) as cm:
        cm.index.sync()
        (edge,) = assert_records(cm.relationships.deps(consumer)["edges"])
    assert edge["target"] == "./owner.cjs"
    assert edge["resolved_paths"] == ([] if visibility == "deny" else ["owner.cjs"])
    assert edge["resolved_symbols"] == []
    assert edge["symbol_resolution"] == "unresolved"


def test_tsx_module_imports_keep_symbol_identity_unresolved(
    tmp_path: Path, native_syntax: TreeSitterRangeProvider
) -> None:
    files = {
        "owner.js": "export function owner(){ return 1; }\n",
        "decoy.py": "def js(): pass\n",
        "consumer.tsx": "import {owner} from './owner.js';\nconst view=<div/>;\n",
    }
    with _codemap(tmp_path, files, provider=native_syntax) as cm:
        cm.index.sync()
        (edge,) = assert_records(cm.relationships.deps("consumer.tsx")["edges"])
    assert edge["resolved_paths"] == ["owner.js"]
    assert edge["resolved_symbols"] == []
    assert edge["symbol_resolution"] == "unresolved"


def test_python_call_candidate_disclosure_keeps_its_existing_contract(
    tmp_path: Path,
) -> None:
    files = {
        "owner.py": "def owner(): return 1\n",
        "consumer.py": "from owner import owner\ndef run(): return owner()\n",
    }
    with _codemap(tmp_path, files) as cm:
        cm.index.sync()
        (edge,) = assert_records(cm.relationships.deps("run")["edges"])
    assert edge["kind"] == "call"
    assert edge["resolved_symbols"] == [
        {"path": "owner.py", "qualname": "owner", "signature": "def owner()"}
    ]
