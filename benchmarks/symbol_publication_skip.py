"""Paired #689 consumer assessment: native CodeMap sync with synthetic inputs.

Execute the same script with PYTHONPATH set to each pinned checkout and exactly
two available CPU cores. Alternate base/candidate order; run --instrument
 separately because SQLite trace callbacks themselves have a cost.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import sqlite3
import sys
import time
from collections import Counter
from functools import wraps
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, ParamSpec, TypeVar
from unittest.mock import patch

from hashmarks.codemap import CodeMap

if TYPE_CHECKING:
    from collections.abc import Callable

_P = ParamSpec("_P")
_R = TypeVar("_R")

_TABLES = ("file_map", "symbol", "edge", "lexical", "derived_node")
_FILES = 32
_FUNCTIONS = 128
_EDITED = 16


def _write(ws: Path, variant: int, names: range, *, header: str = "") -> None:
    for i in names:
        (ws / f"file{i}.py").write_text(
            header
            + "".join(
                f"def fn_{i}_{j}(x: int) -> int:\n    return x + {variant}\n\n"
                for j in range(_FUNCTIONS)
            ),
            encoding="utf-8",
        )


def _snapshot(cm: CodeMap) -> dict[str, tuple[int, str]]:
    state = {}
    for table in _TABLES:
        rows = sorted(
            map(tuple, cm.store._db.execute(f"SELECT * FROM {table}")), key=repr
        )
        state[table] = (len(rows), hashlib.sha256(repr(rows).encode()).hexdigest())
    return state


def _timed_store_call(
    method: Callable[_P, _R], times: dict[str, float]
) -> Callable[_P, _R]:
    @wraps(method)
    def measured(*args: _P.args, **kwargs: _P.kwargs) -> _R:
        start, cpu = time.perf_counter(), time.process_time()
        try:
            return method(*args, **kwargs)
        finally:
            times["seconds"] += time.perf_counter() - start
            times["cpu_seconds"] += time.process_time() - cpu

    return measured


def _sync(
    cm: CodeMap, paths: list[str] | None, *, instrument: bool
) -> dict[str, object]:
    counts: Counter[str] = Counter()

    def trace(sql: str) -> None:
        for table in _TABLES:
            if sql.startswith(f"INSERT INTO {table}("):
                counts[f"{table}_insert"] += 1
            elif sql.startswith(f"DELETE FROM {table} WHERE"):
                counts[f"{table}_delete"] += 1
        if sql.startswith("SELECT * FROM symbol WHERE path="):
            counts["symbol_exact_row_probe"] += 1

    db = cm.store._db
    before = db.total_changes
    if instrument:
        db.set_trace_callback(trace)
    store_times = {"seconds": 0.0, "cpu_seconds": 0.0}
    try:
        with patch.object(
            cm.store, "set_file", _timed_store_call(cm.store.set_file, store_times)
        ):
            started, cpu_started = time.perf_counter(), time.process_time()
            result = cm.index.sync(paths)
            elapsed = time.perf_counter() - started
            cpu_elapsed = time.process_time() - cpu_started
    finally:
        db.set_trace_callback(None)
    return {
        "seconds": elapsed,
        "sync_seconds": result.seconds,
        "cpu_seconds": cpu_elapsed,
        "set_file": store_times,
        "phases": result.economics["phase_seconds"],
        "parsed": result.parsed_artifacts,
        "reused": result.reused_artifacts,
        "preserved": result.derived_surfaces_preserved,
        "persisted_file_writes": result.economics["persisted_file_writes"],
        "fingerprint": result.workspace_fingerprint,
        "sql_total_changes": db.total_changes - before,
        "trace": dict(counts),
        "snapshot": _snapshot(cm),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instrument", action="store_true")
    parser.add_argument(
        "--fallback", action="store_true", help="Include coordinate-rewrite controls"
    )
    parser.add_argument("--mode", required=True, choices=("base", "candidate"))
    options = parser.parse_args()
    affinity = sorted(os.sched_getaffinity(0))
    if len(affinity) != 2:
        raise RuntimeError("Run with exactly two CPU cores")
    load_start = os.getloadavg()
    with TemporaryDirectory() as directory:
        root = Path(directory)
        ws = root / "repo"
        ws.mkdir()
        _write(ws, 1, range(_FILES))
        paths = [f"file{i}.py" for i in range(_EDITED)]
        with CodeMap(
            ws, state_dir=root / "state", artifact_db=root / "artifacts.db"
        ) as cm:
            stages = {"cold_build": _sync(cm, None, instrument=options.instrument)}
            _write(ws, 2, range(_EDITED))
            stages["cold_body_edit"] = _sync(cm, paths, instrument=options.instrument)
            _write(ws, 1, range(_EDITED))
            stages["warm_body_edit"] = _sync(cm, paths, instrument=options.instrument)
            stages["warm_no_change"] = _sync(cm, None, instrument=options.instrument)
            if options.fallback:
                _write(ws, 1, range(_EDITED), header="# shifted\n")
                stages["cold_line_shift"] = _sync(
                    cm, paths, instrument=options.instrument
                )
                _write(ws, 1, range(_EDITED))
                stages["warm_line_shift"] = _sync(
                    cm, paths, instrument=options.instrument
                )
    sys.stdout.write(
        json.dumps(
            {
                "mode": options.mode,
                "instrument": options.instrument,
                "affinity": affinity,
                "python": platform.python_version(),
                "sqlite": sqlite3.sqlite_version,
                "load_start": load_start,
                "load_end": os.getloadavg(),
                "files": _FILES,
                "functions_per_file": _FUNCTIONS,
                "edited_files": _EDITED,
                "stages": stages,
            }
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
