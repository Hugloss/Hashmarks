"""Navigation profiles must not caller-scan discarded depth-1 nodes."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from contract_assertions import assert_records

from hashmarks.codemap import CodeMap


def _fixture(root: Path) -> None:
    (root / "a.py").write_text(
        "def helper():\n    return 1\n\n\ndef root():\n    return helper()\n"
    )
    (root / "b.py").write_text(
        "from a import root\n\n\ndef caller():\n    return root()\n"
    )


def test_navigation_profile_scans_callers_only_for_roots(tmp_path: Path) -> None:
    _fixture(tmp_path)
    with CodeMap(
        tmp_path,
        state_dir=tmp_path / ".hashmarks-test-state",
        artifact_db=tmp_path / ".hashmarks-test-artifacts.sqlite3",
    ) as cm:
        with patch.object(
            cm.structure, "_locality_callers", wraps=cm.structure._locality_callers
        ) as callers:
            packet = cm.structure.navigation_profile(["a.py::root"])
        assert assert_records(packet["targets"])[0]["target"] == "a.py::root"
        # One scan for the root; the depth-1 callee's callers are discarded.
        assert callers.call_count == 1
        with patch.object(
            cm.structure, "_locality_callers", wraps=cm.structure._locality_callers
        ) as callers:
            locality = cm.structure.locality("a.py::root", max_depth=1)
        # locality() publishes every node's callers, so both are scanned.
        assert callers.call_count == 2
        assert any(
            node["symbol_id"] == "a.py::helper" and node["exact_caller_count"]
            for node in assert_records(locality["nodes"])
        )
