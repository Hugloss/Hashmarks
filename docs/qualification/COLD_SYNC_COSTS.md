# Cold indexing and parse-error evidence

The earlier observation of 24 errors has no preserved per-member cause
inventory. The current review could not reproduce those errors. It would
be unsafe to label them all invalid fixtures or provider defects.

## Pinned review sample

The observed checkout was clean Hashmarks `993c2f6` (1,712 indexed files).
The review implementation adds the error breakdown on top of `4b56cff`.
Python 3.14.8 used the native range provider 0.13.0 with Tree-sitter 0.26.0,
two CPUs in the process affinity mask and no dedicated machine reservation.
Three trials each started with empty map, artifact and base snapshot roots.
The next sync reused the same map. A third sync used a new state directory
with the trial's artifact and Git base cache.

| State | Median wall seconds | Median process CPU seconds | Parsed | Reused |
| --- | ---: | ---: | ---: | ---: |
| Cold | 32.58 | 32.55 | 1,642 | 70 |
| Same map | 2.03 | 2.01 | 0 | 1,712 |
| New map with warm artifacts and base | 23.67 | 23.65 | 0 | 1,712 |

The cold trial range was 31.66–32.70 seconds. All nine syncs reported
zero skips and zero map parse errors. Reuse within the cold pass includes
identical content. The new-map measurements show the cost of rebuilding
derived data even when parsing is avoided.

Each cold sync was followed by a first navigation request for
`hashmarks/codemap/repository_index_store.py::git_base_identity` with
diagnostics. Median wall time was 0.247 seconds, with one source read miss
per accepted read. The profile matched the subsequent ordinary request in
all three trials. The cold median file-reconciliation timer was 31.82 seconds.
It includes nested work such as four digest batches. Do not add these times.
These samples do not isolate all CPU phases or establish cursor or read-count
parity under every request. Use `benchmarks/baseline_receipt.py` on a clean
implementation checkout for the broader optimization baseline.

## What the counts mean

`SyncResult.parse_errors` describes errors encountered during the pass.
`economics.parse_errors` counts all currently persisted error rows.
`economics.parse_error_causes` covers the latter, including untouched rows
on a partial sync and reused rows on a warm map.

`codemap/parsers.py::classify_parse_error` distinguishes Python syntax and
encoding errors, null bytes, unavailable or changed providers, native parse
failure, traversal limits and other failures. A native parse failure does
not by itself distinguish invalid input from a provider defect. Failed
syntax cannot authorize negative structural evidence. See [warm and partial
sync tests](../../tests/test_parse_error_causes.py) and [native syntax
checks](../../tests/test_ecmascript_index_ssot.py).
