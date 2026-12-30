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
syntax cannot authorize negative structural evidence. See `tests/test_parse_error_causes.py` and `tests/test_ecmascript_index_ssot.py`.

## Independently repeated current-main qualification (#697)

An earlier local qualification was lost with its raw receipts during an
execution-environment reset. The following is a **fresh** qualification;
no earlier timings or receipts were recreated or substituted. It is also
not a replay of `993c2f6`. The observed standalone clean Git checkout is
`3b4425543a6d2bb4e38631f0451280713e797d7e` (tree
`806da7388dbdc1ab3887b36f2576b3f5b8f8e578`), 1,780 indexed files and
30,825,357 source bytes. The separately clean base implementation is
`cb01f11c3fe4c3b6f4fead7615ccec4c503550c7` (tree
`6792417f036830e7d5d81cfe6af49d808ec6909e`); diagnostic-only candidate
`99787c70aef6e4e33abbcfdfef7ef478fa03c8ee` (tree
`83445ae5a04db4cb71b4d35c74a7c1ce0c80827a`). This commit is the producer
identity even after the evidence is merged. A failed initial checkout
lacking one Git blob was replaced by a clean public clone before
measurement; no incomplete checkout entered the sample.

CPython 3.14.8, Hashmarks 0.39.1, MCP 2.2.0; absent optional native provider
for the first two trials, then locked Tree-sitter 0.26.0 and language pack
0.13.0. All timed processes had exactly two logical CPUs, affinity 6,7;
no exclusive host reservation or page-cache flushing was performed. The
[repository-only evidence directory](https://github.com/Hugloss/Hashmarks/tree/main/docs/qualification/evidence/cold-sync-697)
contains exact structured native packets, raw stdout/stderr (its SHA-256
matches the recorded digest), CPU conditions, per-file coverage inventory,
producer/corpus, lock and driver identities and the repeated baseline.

The outside-checkout
[capture driver](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/cold-sync-697-driver.py.txt)
invokes the native CLI with `HASHMARKS_NO_UPDATE_CHECK=1`, separate XDG
cache and state roots outside the observed standalone Git checkout:

```sh
taskset -c 6,7 PRODUCER/.venv/bin/python DRIVER PRODUCER CORPUS RECEIPTS LABEL variants
# Later, with the locked native provider installed:
taskset -c 6,7 PRODUCER/.venv/bin/python DRIVER PRODUCER CORPUS RECEIPTS LABEL profile
# Real CLI diagnostics on/off and cursor parity, after candidate-provider-r1:
taskset -c 6,7 CANDIDATE/.venv/bin/python DRIVER CANDIDATE CORPUS RECEIPTS candidate-parity parity
```

The measured native command is `navigation-profile
hashmarks/codemap/git_observation.py::git_base_identity --diagnostics`.
Every call is a fresh CLI process. Its sync excludes Git base snapshots.
The same-map pass uses the original state; artifact-only uses a fresh map
and the same XDG cache, where no base file yet exists. Explicit `map sync`
creates the base entry. A fresh map using that shared cache tests artifacts
plus base. A fresh cache containing **only** the copied base metadata file
tests base alone. Thus the base-snapshot cache is not conflated with the
artifact cache or same-map reuse; no linked-worktree/disposable corpus-cache
ambiguity.

| Provider absent state | Wall seconds, r1 / r2 | Index seconds, r1 / r2 | Parsed / reused / writes |
| --- | ---: | ---: | ---: |
| Cold | 38.667 / 42.803 | 35.440 / 39.102 | 1710 / 70 / 1780 |
| Same map | 2.197 / 2.311 | 0.186 / 0.137 | 0 / 1780 / 0 |
| Artifact only, fresh map | 29.729 / 31.838 | 26.488 / 27.915 | 0 / 1780 / 1780 |
| Explicit same-map sync | 1.516 / 1.582 | 0.170 / 0.155 | 0 / 1780 / 0 |
| Artifacts and base, fresh map | 34.662 / 33.006 | 31.793 / 29.666 | 0 / 1780 / 1780 |
| Base only, fresh map | 45.549 / 41.829 | 42.147 / 38.435 | 1710 / 70 / 1780 |

Base-only reuse counters report 70 same-pass duplicate hits; the base
metadata alone did not authorize artifact reconstruction. Artifacts+base
reported 1,780 hits. Artifact reuse does not avoid projection writes.
First native observation took 0.659/0.729 s on cold sync,
0.705/0.792 s on same map and 0.681/0.676 s on artifact-only map. These
observation spans are separate from index cost. The persisted map count
of 24 errors is not the pass error count: base-only explicit sync reports
12 newly encountered errors, even though all 24 map rows remain in error.

### Parse coverage and authority

Both absent-provider runs had exactly the same 24 persisted
`native-syntax-unavailable` TypeScript files, classified by the native
aggregate as `provider-unavailable`. Seventeen had fixture surface and
seven had source surface (benchmark samples). They retained 355 lexical
occurrences and zero symbols/edges; lack of structural evidence is not
absence. With the locked provider installed, a separate fresh state and
cache for every trial, and the same corpus, all four provider-enabled
base and candidate runs mapped the same 24 paths successfully: 355 lexical
occurrences unchanged, 50 symbols and 12 edges restored. Zero parse errors
remained. This is a causal provider-availability contrast, not proof that
all historical errors had this cause. Historical #712 identified 24
unavailable-provider errors on `993c2f6`, a separate corpus.

No invalid fixture, unsupported input, changed-provider, traversal-bound
failure or unexpected parser defect was observed in this current sample.
Existing focused synthetic tests cover Python syntax and encoding, invalid
UTF-8/null bytes, native-provider absence/change/failure, traversal bounds
and negative-evidence policy. The new synthetic test uses one valid and one
invalid Python file to verify cause projection and native timing bounds;
no speculative parser change was introduced.

### Native diagnostic attribution, provider installed

Interleaved base/candidate/candidate/base clean starts, each followed by a
same-map request; same target, corpus, packages and scope. All four cold
runs: 1,710 parsed, 70 reused, 1,780 persisted writes, zero errors/skips.
All four warm runs: zero parsed/writes and 1,780 reused. Cold digest batches
were four attempted, zero failed/fallback; artifact full reads reported
1,779 queries, 70 payload rows and decodes. Accepted first observation had
one source-read miss on each run; sync reads and accepted-read counters
are separate.

| Trial | Cold wall / child CPU s | Sync / index s | First observation s | Same-map wall s |
| --- | ---: | ---: | ---: | ---: |
| Base r1 | 47.019 / 46.281 | 45.305 / 42.950 | 0.252 | 1.689 |
| Candidate r1 | 42.141 / 41.451 | 41.027 / 39.196 | 0.237 | 1.122 |
| Candidate r2 | 39.235 / 38.653 | 38.399 / 37.061 | 0.243 | 1.166 |
| Base r2 | 49.133 / 48.469 | 47.281 / 45.423 | 0.306 | 2.334 |

The existing reconciliation cost owner now decomposes its previously
combined file-reconciliation timer into monotonic elapsed **seconds**
occupying disjoint spans within that parent. These values are not additive
to index or sync time and are not CPU-time decomposition. Native JSON
sync diagnostics also projects existing persisted `parse_error_causes`
without reclassifying the data. A pass-local context preserves the earlier
single-member reconciliation and ordinary profile contracts.

| Candidate reconciliation work | r1 s | r2 s |
| --- | ---: | ---: |
| Artifact identity, lookup, decode, binding validation | 0.083 | 0.081 |
| Stable source read | 0.149 | 0.145 |
| Parse | 10.338 | 9.808 |
| Artifact write | 3.960 | 3.678 |
| Map projection/write (includes derivation) | 24.051 | 22.769 |
| Unattributed parent residual | 0.397 | 0.402 |
| Parent reconciliation | 38.977 | 36.883 |

Map projection accounts for about 61.7% in both trials, substantiated by
the artifact-only controls. Inner projection subphases and transaction
boundaries outside `set_file` are not separately attributed. Parent residual
includes unmeasured loop/map-reuse/fallback/batch overhead. No timer was
assigned a fabricated owner. Current discovery, digest, reuse-row and
reconciliation phases are disjoint; nested component timers must not be
summed with them. Child process CPU is OS user+system time, not an attribution
of individual elapsed spans or a claim about detached services.

| Unattributed interval, seconds | Base r1 | Candidate r1 | Candidate r2 | Base r2 |
| --- | ---: | ---: | ---: | ---: |
| Sync − index | 2.354 | 1.832 | 1.338 | 1.858 |
| Index − disjoint phase sum | 0.053 | 0.063 | 0.044 | 0.061 |
| CLI wall − native total | 1.462 | 0.877 | 0.593 | 1.546 |
| Accepted read − disjoint navigation phase sum | 0.014 | 0.014 | 0.016 | 0.013 |
| Observation − accepted read | 0.005 | 0.006 | 0.006 | 0.006 |

An observation timer is not an end-to-end CLI timer. Do not silently
attribute remaining gaps to parsing or persistence. This is a diagnostic
qualification, not a speed promotion: the small shared-host sample does
not establish performance improvement. #718's 296-file subtree and threshold
are a separate comparable protocol, not a magnitude baseline for this corpus.

### Diagnostic parity and native sync

For both interleaved trial pairs, cold **and** warm native base/candidate
profile fields matched exactly except the expected implementation/evidence
identity change. Independently the actual instrumented CLI emitted an
ordinary profile exactly equal to the diagnostic envelope's `profile` on
`navigation-profile --path hashmarks/codemap --limit 2 --overlap
--overlap-file-limit 24`; a source-bound `symbol_names` continuation cursor
from that first page gave the same exact profile and freshness with and
without diagnostics. Both wire outputs and all native packets are retained.
The existing diagnostic read-count and cursor invalidation tests instrument
actual source member calls; ordinary CLI output intentionally has no
read-count telemetry. No unobserved ordinary CLI counters were inferred.

Explicit base/candidate warm `map sync` on their respective existing
provider-r1 maps compared exactly for every top-level field except `seconds`
and economics; within economics, only elapsed/phase/rates and the additive
nested cost field differed. Counts, authority, base/freshness identities,
map size and fingerprints remained exact. This preserves ordinary navigation
output and existing map-sync semantics; new evidence is diagnostics only.

### Independent baseline and verification

The existing clean-checkout benchmark ran unchanged on the provider-enabled
base, the same corpus and two CPUs:

```sh
PYTHONPATH=. python benchmarks/baseline_receipt.py --workspace CORPUS \
  --scope hashmarks/codemap/git_observation.py --limit 3 \
  --overlap-file-limit 16 --output RECEIPT
```

Independent baseline cold sync 49,387.69 ms (1,710 parsed, 70 reused);
first warm profile 0.371 s; body-observation median process CPU 1,276.34 ms
across six trials, 5,199 bodies; lexical-record median process CPU 1,175.90 ms
across five trials, 318 files. That receipt uses a separate temporary map and
artifact database, and is not substituted for the native CLI measurements.
Its exact JSON and host load conditions are retained.

The diagnostic-only measured producer passed 176 focused tests on two CPUs
(navigation diagnostics, parse causes, ECMAScript index, worktree overlay,
coverage, overlap preview, interrupted generation, large-repository warm
reconciliation, digest reuse, state isolation and index component). Changed
file Ruff checks and formatting passed. The cost context preserves existing
`_parse_or_reuse` call contracts; an interrupted publication is still not an
accepted map. Diagnostic-only evidence remains bound to its measured producer,
not subsequently merged production changes.

After adding the durable receipt files, report and explicit failed-pass
context-reset test, 283 focused/architecture/documentation/sdist tests
passed, full Ruff and format passed (1,307 files), and the project debt
check found zero rule findings, excess complexity or oversized files.
`_workspace_map_bytes` now has only its private cost-owner definition and
caller; no caller of the former index method remains. Test-only additions
and this report do not change the measured production code.

### Integrated main smoke and final qualification

The historical A/B above remains bound to its producer `99787c70`; nothing
is reinterpreted as a measurement of the later independent optimization.
After #769 merged, its verified main `54e5b097169dc273989703aae2132d7954fc8930`
(tree `4a2fce4385d17f8bcbec3f9c40efa41d08d38e8c`) was merged into the
isolated candidate. Integration producer `332075a690207bac1519f89bae352ef306138e8f`,
tree `d058cbe03464ab05ef668c0ede66b81c64c3173f`, includes the unchanged
#689 symbol-publication nomination and projection inside the new elapsed
span. `indexing_lifecycle.py` is 1,571 lines, below the existing cap.

The existing `benchmarks/symbol_publication_skip.py --mode candidate
--instrument --fallback` synthetic work check was run with the actual
merged main implementation and then the integrated producer, both on two
CPUs (32 files, 128 functions per file, 16 edits). Exact table hashes,
fingerprints, SQL trace, parsed/reused/persisted/preserved counters and
SQLite change totals matched in all six stages:

| Stage | Identical SQL total changes | Identical exact-symbol probes |
| --- | ---: | ---: |
| Cold build | 39,554 | 0 |
| Cold body edit | 34,168 | 16 |
| Warm body edit | 34,168 | 16 |
| Warm no-change | 18 | 0 |
| Cold line shift | 38,280 | 0 |
| Warm line shift | 38,280 | 0 |

This is semantic and work-count parity, not a new speed comparison.
The original #689 timing and negative controls retain their own provenance.
The integrated public-corpus native smoke started with an empty map/cache
and the locked provider: 1,780 indexed, 1,710 parsed, 70 reused, 1,780
persisted, zero parse errors. Warm replay: 0 parsed/writes, 1,780 reused;
all five measured child span categories are zero, with the remaining parent
elapsed cost explicitly unattributed. The integrated cold and warm profiles
match the historically instrumented candidate exactly apart from expected
implementation/evidence identities. Fresh real CLI initial and `symbol_names`
continuation profiles again match with/without diagnostics, including
freshness. Native smoke wire outputs and the synthetic work receipts are
preserved in the evidence directory above, separately from historical A/B.

Before integration, full native `ty` and locked Pyright passed (the first ty
invocation had an incorrect explicit Python path, corrected without code
changes); full compilation, source hygiene and both runtime import orders
passed without loading the upper engine. On the exact combined tree,
365 focused tests passed and one existing Windows-only cache-root test was
skipped on POSIX. Full Ruff, format (1,309 files), zero debt, full ty and
affected Pyright passed, including architecture, docs and sdist tests. The
final report/receipt-only update does not alter production source; required
integrated repository CI remains the final merge gate.
