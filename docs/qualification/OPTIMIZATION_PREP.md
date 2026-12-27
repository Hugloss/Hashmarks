# Measuring navigation and indexing costs

Use a clean Hashmarks checkout for the implementation and a clean Git
workspace for the corpus. Keep receipts outside both checkouts. A receipt
includes commit IDs and the requested scope. Review these fields before
sharing a receipt for any other corpus.

## Baseline receipt

`benchmarks/baseline_receipt.py` records, bound to the implementation
commit, Python version and CPU affinity:

- cold sync wall time and `phase_seconds` economics (fresh state dir);
- warm first `navigation-profile` diagnostics (`phase_seconds`,
  `targets_reused`, `overlap_reused`);
- `observe_python_body` over every package function body (median of 6);
- `lexical_records` over every package file (median of 5).

The Linux harness selects two permitted CPUs before measurement.
Process CPU includes user and system time. The body and lexical trials
use the implementation package. Sync and navigation use the workspace.
The first profile follows a cold sync in the same CodeMap. Repeated
lexical trials can benefit from the process cache.

Run from the implementation root with a sibling output file.

```sh
PYTHONPATH=. python benchmarks/baseline_receipt.py --workspace . \
  --output ../optimization-baseline.json
```

A single receipt is indicative only — machine load moves cold sync by
±3 s. Speed claims require interleaved A/B pairs in **both** orders, not
one baseline and one candidate run.

## Bottleneck inventory (3.14, self-profile, cProfile)

Cold sync (~40 s, first index only; warm sync is ~0.14 s):

| Cost | Where | Nature |
| --- | --- | --- |
| `executemany` 14.7 s | `set_file` inserting ~2.9M lexical rows + symbols/edges | Inherent index volume; WAL + `synchronous=NORMAL` already set; whole sync is one publication transaction |
| `parse_python` 15.2 s | `python_ast.py` visitor + `lexical_records` | Inherent per-file parse; `identifier_terms` now cached process-locally |
| `execute` 5.1 s | Per-file DELETE/INSERT in `set_file` | Inherent row maintenance |

Warm first `navigation-profile` (~6–12 s depending on load):

- `overlap_analysis`: per-file `observe_python_body` (facts walk +
  `try_body_dump` + shape walk). Repeated in-session requests reuse the
  overlap/target snapshots (~0.8 s replay).
- `target_measurement`: caller resolution and binding observation;
  parses are mostly distinct files, not repeats.

## Admission criteria for an optimization

Ship only when all of these hold:

1. **Equivalence first.** Differential check against the independent
   generic observer over every package body (0 mismatches), plus the
   focused suites on Python 3.11 and 3.14.
2. **Repeatable gain.** Interleaved A/B pairs in both orders, candidate
   faster in the large majority of pairs. A single pair or a loaded
   machine is not evidence.
3. **End-to-end corroboration** for navigation work: five randomized
   pairs via `benchmarks/navigation_profile_e2e_pair.py` (first-request
   gain corroborated by CPU, peak RSS unchanged, zero shape mismatches).
4. **Qualification.** `make agent-finish`, `make agent-preflight`, and
   the relevant `dev-check` batches.
5. **No blind retries.** Log rejected experiments below so the next
   round does not repeat them.

## Rejected experiments (do not repeat without new intel)

- SQLite `cache_size=-65536` in `configure_sqlite_connection`: cold sync
  40.3 s / 43.0 s vs 43.3 s baseline — no repeatable gain.
- `_bounded_body_facts` locals + `known_python_children` identity
  fast-path: A/B within noise (±2.5% mean). Reverted.
- Lexical-only deferral (collect rows, one globally `(token, path,
  line)`-sorted flush): equivalence proven (identical lexical table),
  but `file_reconciliation` was unchanged (24.7 s vs 24.8 s mean over
  five interleaved cold-sync pairs). Wall-time wins tracked machine
  load, not the phase. Reverted.

## Further investigation

The lexical record loop now appends directly. Reprofile before proposing
another change. See [the index experiment](INDEX_DEFER_DESIGN.md) for
the publication and rollback questions that remain open.
