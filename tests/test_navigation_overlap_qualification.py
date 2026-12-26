"""A continuation must cover the same qualified members of the bounded sample."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_records, assert_text
from test_structural_locality import _codemap, _write

from hashmarks import overlap_evidence_page
from hashmarks.digest import Digest
from hashmarks.file_store import FileReadBoundError


@pytest.mark.parametrize("both_skipped", [False, True])
def test_continuations_bind_skip_reasons_to_their_sample_positions(
    tmp_path: Path, both_skipped: bool
) -> None:
    settings = "RETRY = 1\n" * 3 + "".join(f"SETTING_{i} = {i}\n" for i in range(10))
    for path in ("a.py", "z.py"):
        _write(tmp_path, path, settings)
    # Neither interior file contributes a group. Changing which one fails
    # preserves the displayed rows, path range and aggregate skip reasons.
    _write(tmp_path, "c.py", "BLUE = 9\n")
    _write(tmp_path, "d.py", "PINK = 8\n")
    with _codemap(tmp_path) as cm:
        cm.index.sync()
        read = cm.file_store.read_bytes_stable
        denied = "c.py"

        def selective_read(
            path: str | Path, *, max_attempts: int = 3, max_bytes: int | None = None
        ) -> tuple[bytes, Digest]:
            name = Path(path).name
            if name == denied:
                raise PermissionError
            if both_skipped and name in {"c.py", "d.py"}:
                raise FileReadBoundError
            return read(path, max_attempts=max_attempts, max_bytes=max_bytes)

        def profile(cursor: str | None = None) -> dict[str, object]:
            return cm.structure.navigation_profile(overlap=True, overlap_cursor=cursor)

        with patch.object(cm.file_store, "read_bytes_stable", selective_read):
            first = profile()
            page = overlap_evidence_page(first, "python_defaults")
            assert page.sample["files_skipped"] == (2 if both_skipped else 1)
            assert page.sample["first_skipped_path"] is None
            assert page.negative_evidence_admissible is False
            assert "c.py" not in json.dumps(first) and "d.py" not in json.dumps(first)
            groups = assert_text(page.next_group_cursor)
            sites = assert_text(page.site_cursor(0))
            following = overlap_evidence_page(profile(groups), page.family)
            assert len(following.groups) == 3 and following.sample == page.sample
            remainder = overlap_evidence_page(profile(sites), page.family)
            assert len(assert_records(remainder.groups[0]["sites"])) == 2
            assert remainder.sample == page.sample

            denied = "d.py"
            changed = overlap_evidence_page(profile(), page.family)
            assert changed.repository_identity == page.repository_identity
            assert changed.sample == page.sample and changed.groups == page.groups
            for cursor in (groups, sites):
                with pytest.raises(ValueError, match="no longer matches"):
                    profile(cursor)
            denied = "c.py"
            assert overlap_evidence_page(profile(groups), page.family) == following
