"""Path-diverse bounded projections over already observed caller rows."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence


def caller_preview(
    rows: Sequence[Mapping[str, object]], target_path: str, *, limit: int
) -> dict[str, object]:
    """Reserve one row per observed path, and name bounded unshown paths."""
    if len(rows) <= limit:
        return {"shown": list(rows), "omitted": 0}
    first: dict[str, int] = {}
    for index, row in enumerate(rows):
        first.setdefault(str(row["path"]), index)
        if len(first) == limit:
            break
    selected = set(first.values())
    for index in range(limit):
        if len(selected) == limit:
            break
        selected.add(index)
    shown = [rows[index] for index in sorted(selected)]
    omitted = [row for index, row in enumerate(rows) if index not in selected]
    shown_paths = {str(row["path"]) for row in shown}
    other = Counter(str(row["path"]) for row in omitted if row["path"] != target_path)
    # This census names only observed paths not represented in the preview.
    # An omitted row in a shown file is not an unshown file.
    unseen = {path: count for path, count in other.items() if path not in shown_paths}
    result: dict[str, object] = {
        "shown": shown,
        "omitted": len(omitted),
        "omitted_from_other_files": other.total(),
    }
    if unseen:
        result.update(
            unshown_other_file_count=len(unseen),
            unshown_other_files=[
                {"path": path, "observed_rows": count}
                for path, count in list(unseen.items())[:limit]
            ],
            unshown_other_files_omitted=max(0, len(unseen) - limit),
        )
    return result
