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


class ObservedCallerRows:
    """Group qualified caller references without dropping distinct observed lines."""

    _LINE_LIMIT = 8

    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], dict[str, object]] = {}
        self.lines: dict[tuple[str, str], set[int]] = {}

    def add(self, ref: Mapping[str, object]) -> None:
        key = (str(ref.get("path") or ""), str(ref.get("source") or "<module>"))
        line = ref.get("line")
        self.rows[key] = {
            "path": key[0],
            "source": None if key[1] == "<module>" else key[1],
            "line": line,
            "confidence": ref.get("confidence"),
        }
        if isinstance(line, int) and not isinstance(line, bool) and line > 0:
            self.lines.setdefault(key, set()).add(line)

    def result(self) -> list[dict[str, object]]:
        result = []
        for key in sorted(self.rows):
            row = self.rows[key]
            lines = sorted(self.lines.get(key, ()))
            if len(lines) > 1:
                shown = lines[: self._LINE_LIMIT]
                # Preserve the legacy representative line and include it in
                # the bounded locator list even when the tail is omitted.
                line = row["line"]
                if isinstance(line, int) and line in lines and line not in shown:
                    shown = sorted([*shown[:-1], line])
                row = {
                    **row,
                    "observed_call_lines": shown,
                    "observed_call_line_count": len(lines),
                    "omitted_call_lines": len(lines) - len(shown),
                }
            result.append(row)
        return result


def displayed_caller_lines(row: Mapping[str, object]) -> list[object]:
    """The represented lines, never an invocation or coverage count."""
    lines = row.get("observed_call_lines")
    return list(lines) if isinstance(lines, list) else [row.get("line")]
