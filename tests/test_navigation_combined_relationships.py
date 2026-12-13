"""CommonJS relationships preserve root-directory and authored-spelling bounds."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records
from test_relationship_visibility import _codemap
from test_relationship_visibility import native_syntax as native_syntax

from hashmarks.codemap.providers import TreeSitterRangeProvider


@pytest.mark.parametrize(
    ("owner", "specifier", "related"),
    [
        ("index.ts", "..", True),
        ("index.ts", " ..", False),
        ("tests/.owner.ts", ".owner", False),
        ("tests/.owner.ts", "./.owner.ts", True),
        ("tests/decoy.ts", "./owner.ts?variant/../decoy.ts", False),
        ("tests/decoy.ts", "./owner.ts#variant/../decoy.ts", False),
        ("tests/%6fwner.ts", "./%6fwner.ts", False),
    ],
    ids=[
        "root-directory",
        "leading-space",
        "bare-dot-name",
        "relative-dot-name",
        "query-marker",
        "fragment-marker",
        "percent-marker",
    ],
)
def test_commonjs_navigation_composes_relative_paths_and_binding_qualification(
    tmp_path: Path,
    native_syntax: TreeSitterRangeProvider,
    owner: str,
    specifier: str,
    related: bool,
) -> None:
    consumer = "tests/owner.test.cjs"
    files = {
        owner: "export function owner() { return 1; }\n",
        consumer: f"const api = require({json.dumps(specifier)});\n",
        "decoy.py": "def ts(): pass\ndef owner(): pass\n",
    }
    expected_consumers = [consumer] if related else []
    with _codemap(tmp_path, files, provider=native_syntax) as cm:
        cm.index.sync()
        (edge,) = assert_records(cm.relationships.deps(consumer)["edges"])
        assert edge["target"] == specifier
        assert edge["confidence"] == "source-binding"
        assert edge["resolved_paths"] == ([owner] if related else [])
        assert edge["resolved_symbols"] == []
        assert edge["symbol_resolution"] == "unresolved"
        assert cm.relationships.affected(owner)["affected_files"] == expected_consumers
        assert cm.relationships.tests(owner)["tests"] == expected_consumers

        packet = cm.structure.navigation_profile([f"{owner}::owner"])
        (target,) = assert_records(packet["targets"])
        assert target["verification_paths"] == expected_consumers
        assert target["verification_path_reasons"] == [
            ["file-impact"] for _ in expected_consumers
        ]
        assert target["exact_test_caller_files"] == 0
        assert assert_object(target["dimensions"])["verifier_file_count"] == len(
            expected_consumers
        )
        assert assert_object(target["coverage"])["call_analysis"] == "unavailable"
        assert packet["negative_evidence_admissible"] is False
