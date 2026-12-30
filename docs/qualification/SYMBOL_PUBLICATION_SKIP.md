# #689: bounded downstream symbol-row publication saving

## Scope and decision

The integrated refactor base is `cb01f11c3fe4c3b6f4fead7615ccec4c503550c7`;
#688 is closed. **Keep the existing symbol publication owner**: bulk
`RepositoryIndex._sync_index_file` admits the current full artifact and derives
nodes, and `WorkspaceMapStore.set_file` owns the atomic write. The consumer
under assessment is the `symbol` table's unconditional per-member delete and
reinsert (including its SQLite indexes). This does not skip parsing, artifact
qualification, file-map updates, source-byte reads, lexical/relationship rows,
derived-node updates, generation publication, or any consumer query. Direct
single-member reconciliation continues to use the ordinary write path.

The `symbol_surface` identity hashes name, qualname, kind, signature and
parent, not live line/byte bounds or signature/body token counts. Likewise
`relationship_surface` omits edge line numbers. Derived-node identity alone is
not permission to reuse stored rows, even when a prior generation was complete.

The candidate nominates reuse only for an edited, parsed, nonempty symbol
artifact when the prior file digest addresses its existing artifact under the
current parser/grammar/configuration. It requires the complete prior five-node
lineage (producer, node IDs, dependency IDs and corresponding input values),
binding the old content identity to the old digest/current parser. Symbol and
relationship identities must match. Lexical identity must also match as a
**conservative nomination filter**: it encodes token and line pairs and cheaply
rejects line shifts. It is not proof of byte columns, token counts, or complete
symbol values. The previous file must still have the nominated artifact key,
no parse error, the same language, module, visibility and index surface.

Under the existing store lock and publication transaction, compare the exact
current normalized symbol-row projection (the tuples the ordinary write would
insert: path, name, qualname, kind, signature, qualified spans, signature/body
counts, parent and qualified byte columns) against the actual stored rows.
Fetch at most the new row count plus one, in insertion order. Extra/missing
rows, drift, order differences and incomplete prior evidence cannot authorize
reuse. Invalid coordinate values remain the ordinary stored invalid sentinels,
never stronger evidence. Tied-line queries can be bounded without a qualname
tiebreaker, so set equality alone is insufficient. Every other table is written
as before and interrupted writes roll back together. No new cache, schema,
producer, read authority, query bound, or persistent reuse state is introduced.

This is strictly a local symbol-table optimization. Repository-wide dependency
resolution still reads the current relationships and source state; a changed
outgoing call, packaging-derived module, visibility, parser configuration or
signature cannot reuse this projection. A lexical change deliberately loses
some otherwise safe opportunities. The existing unchanged-exact-file fast path
and arbitrary on-disk database repair are not the subject of this assessment.

## Provenance and recovered source

The initial investigation ran on `3b4425543a6d2bb4e38631f0451280713e797d7e`
(Python 3.14.8 / SQLite 3.53.1). The cloud workspace reset before its staged
raw artifacts were published. The original source, tests and benchmark were
restored from the recorded changes; their SHA-256 digests match the original
observed values exactly. The new base differs from the original solely in
#768's documentation/benchmark/evidence. The recovered checkpoint is
`a1121e699dc4c2150e3d686affaddcfc3fd5e5d7` (tree
`4f6b4ee4b08a10066c6846cd7d5b4895b56d33cf`). Production patch SHA-256 against
either parent is
`184a1689e837a0b71bd9c06f46d00f44a6e46b411d351c1dc8dd8dbab6129a56`.
Exact frozen test bytes SHA-256 is
`da27590c957095fd363a62d928f055c60c2c3f2216abfbd1745534d1712ae18e`;
benchmark SHA-256 is
`675620affca9dfbb5e4d1c98cc4464273607acf637648f66ea0adf6e6d2af5d3`.

The previous reported findings are historical observations, not current
qualification receipts. **Their raw artifacts are unavailable**; they have not
been invented or reconstructed. The previous ordered-row prototype showed
only 1.27% whole warm-body median improvement in nine pairs; a later prototype
without lexical nomination saved body-edit work but incurred +12.47% warm
store CPU / +9.16% whole warm-sync median overhead on a five-pair line-shift
fallback control. The prior final guard reduced that observed fallback cost to
+2.48% warm store CPU and showed −11.81% warm body-edit store CPU across 11
pairs; those earlier values remain reported-but-unreplayable evidence, not
inputs to the decision. The new independent runs below preserve every new
observation, including negative controls and slower pairs. Exact production
source and newly recorded raw evidence were checkpointed remotely before
further tests to avoid repeating the workspace-loss failure.

## Fresh native work and timing

The [benchmark source](https://github.com/Hugloss/Hashmarks/blob/main/benchmarks/symbol_publication_skip.py)
and [raw receipts](https://github.com/Hugloss/Hashmarks/tree/main/docs/qualification/evidence/symbol-publication-skip-689)
are outside the installed distribution. All inputs are synthetic: 32 Python
files with 128 functions each, 16 edited files, 2,048 affected symbol rows.
Each arm starts with new workspace state and artifact store, runs a cold
build, a body-constant edit with cold parsed artifacts, restores old content
with warm artifacts, performs a no-change full sync, then adds and removes a
header line to force coordinate rewrites (cold/warm artifacts respectively).
Cold here describes the application cache, not flushed OS page caches.

Linux, Python 3.14.11, SQLite 3.55.0, exactly two CPU cores (0, 1); 11 alternating
base/candidate pairs, one independent instrumented pair; 1-minute host load
0.22–0.66. The instrumented arm records native `sqlite3.total_changes` and
SQLite trace statement counts (tracing is disabled in timing arms). A symmetric
wrapper measures only `set_file` elapsed and process CPU time, while `sync`
wall time and native reconciliation phases are also recorded. All 22 runs have
identical fingerprints and complete file-map, symbol, edge, lexical and
constructed-derived row digests at each corresponding stage. The new raw
receipts are committed at `b7e2c2ab14cb0b0c37ebcaee2c2316c5b74e557d`, tree
`1c1bd9bc3ae706f9d825cbd9a683891634c55b87`.

| Stage | Base → candidate SQLite row changes | Base → candidate symbol deletes / inserts / exact probes |
| --- | ---: | --- |
| Cold build | 39,554 → 39,554 | 32 / 4,096 / 0 → same |
| Cold body edit | 38,264 → 34,168 | 16 / 2,048 / 0 → 0 / 0 / 16 |
| Warm body edit | 38,264 → 34,168 | 16 / 2,048 / 0 → 0 / 0 / 16 |
| No change, warm | 18 → 18 | 0 / 0 / 0 → same |
| Cold line shift | 38,280 → 38,280 | 16 / 2,048 / 0 → same |
| Warm line shift | 38,280 → 38,280 | 16 / 2,048 / 0 → same |

Each qualifying edit eliminates 4,096 physical row changes (delete and insert
for each of 2,048 symbols), a **10.70%** workspace-DB row change reduction.
The other statement counts match. Parsed/reused artifacts, persisted file
writes and preserved-derived counters are identical on both arms: the cold
body edit parses 16 artifacts; the warm edit reuses 16; both preserve 64 nodes
and still publish all 16 files. The savings are actual SQL work, not the
preserved-node count. Cold/line-shift controls still write their full rows.

Median elapsed milliseconds; percent improvement is positive when faster:

| Stage | Whole sync wall, base → candidate | Store CPU, base → candidate | Store CPU faster pairs |
| --- | ---: | ---: | ---: |
| Cold build | 423.66 → 411.11 (+2.96%) | 139.48 → 136.68 (+2.00%) | 5/11 |
| Cold body edit | 222.46 → 211.95 (+4.72%) | 93.56 → 82.09 (+12.26%) | 11/11 |
| Warm body edit | 144.54 → 133.61 (+7.56%) | 94.34 → 80.82 (+14.33%) | 11/11 |
| No change, warm | 4.18 → 4.07 (+2.62%) | 0 → 0 (no store call) | n/a |
| Cold line shift | 249.05 → 249.97 (−0.37%) | 96.44 → 94.72 (+1.77%) | 6/11 |
| Warm line shift | 143.64 → 135.92 (+5.37%) | 93.49 → 89.39 (+4.38%) | 6/11 |

Store elapsed medians for body edits are 93.55 → 82.09 ms cold and 94.33 →
80.85 ms warm. Whole-sync warm-body wall time improves in all eleven pairs.
Cold-build and coordinate controls fluctuate despite identical native work;
for warm line shift only four of eleven whole-sync pairs improve even though
its median is lower. These are bounded synthetic measurements, not universal
speedups or a general cold-build improvement. Savings depend on edit mix.
The final guard avoids all extra exact-row probes on these coordinate changes.
The evidence supports shipping the narrowly gated actual saving, not
generalizing to arbitrary unchanged signatures or other consumers.

## Reproduction

Use the installed project's locked development and runtime dependencies; keep
base and candidate checkout state separate. Run the same benchmark script
with each exact checkout import path, alternating order for 11 pairs, and take
one separate instrumented pair:

```sh
uv sync --python 3.14 --frozen --group typing --group lint --extra mcp
# BASE points to the pinned parent; CAND points to this candidate checkout.
for round in $(seq 1 11); do
  if [ $((round % 2)) = 1 ]; then arms='base candidate'; else arms='candidate base'; fi
  for arm in $arms; do
    if [ "$arm" = base ]; then src="$BASE"; else src="$CAND"; fi
    PYTHONPATH="$src" taskset -c 0,1 .venv/bin/python \
      benchmarks/symbol_publication_skip.py --mode "$arm" --fallback
  done
done
# Repeat both arms with --instrument for native work, not comparison timing.
```

## Reproduced negative fallback and safety controls

The separate `prototype-no-lexical.patch.json` removes only the conservative
lexical nomination filter from the recovered candidate checkpoint; it is not
shipping code. Fresh [negative raw receipts](https://github.com/Hugloss/Hashmarks/tree/main/docs/qualification/evidence/symbol-publication-skip-689)
contain five alternating paired timings and a separate instrumented pair.
Coordinate shifts preserve signature identity but require actual row rewrites.
The prototype does all the same 38,280 SQLite row changes and additionally
issues 16 exact row read probes per shift. The fresh warm line-shift median
store CPU rises from 89.43 to 102.12 ms (+14.19%, 0/5 faster), with whole sync
138.30 to 153.79 ms (+11.20%, 0/5 faster). Cold line-shift time is noisy, and
both rows and fingerprints match. The negative control is durably preserved at
`9a715520469de9db96df986a2c6e1ea48dd8d66b`. The shipping guard eliminates these
unnecessary probes without equating lexical or symbol identity with complete
row evidence. This is a reproduced limiting input, not a promoted optimization.

The direct regression `tests/test_codemap_derived_graph.py` compares full
independent clean builds after normal, generated/seeded, stale/missing/extra,
visibility, parser and dependency-module changes, line and byte-only shifts,
changed outgoing calls, deletes and reopening. The interrupt trigger aborts
lexical insertion after symbol nomination and verifies the previous generation
and all tables remain intact before a successful reopen/reconcile. A tied-row
control reverses insertion order without changing row values and must rewrite.
Trace assertions separate the nominated bounded probe from unconditional writes.

Fresh frozen regression results: base 23 pass/8 expected fail (missing new
work/probe assertions), deliberately unsafe signature-only guard 14 pass/17
expected fail, exact recovered candidate 31 pass. Four original coordinate and
generated clean-build parity tests fail under identity-only, independently of
new work assertions. The unsafe run is isolated from shipping code. The
structured `controls.json` records exact test hashes, all failing test IDs,
and the unsafe method body for reproduction.

## Local qualification boundary

The affected direct ring passes 420/420 under the two-core affinity, including
existing sdist policy, reproducible extracted-sdist wheel, source-byte,
relationship, publication, architecture and store contracts. Fresh tests on
both integrated parent and exact candidate reproduce
`test_codemap_concurrency.py::test_shared_service_pressure_keeps_one_generation_and_one_sync`
and `test_codemap_service.py::test_codemap_service_shares_one_warm_authority`
failures (two each, identical underlying AF_UNIX `PermissionError: [Errno 1]
Operation not permitted`). This is sandbox-specific, not a bypass or a new
failure attributable to this patch. The ordinary qualification workflow must
still exercise the native transport tests. The direct affected ring is:

```sh
taskset -c 0,1 .venv/bin/pytest -q \
  tests/test_codemap.py tests/test_codemap_derived_graph.py \
  tests/test_codemap_state_isolation.py tests/test_codemap_state_binding.py \
  tests/test_codemap_publication_authority.py \
  tests/test_codemap_enrichment_publication_authority.py \
  tests/test_codemap_relationship_cache.py tests/test_codemap_source_revision_binding.py \
  tests/test_codemap_worktree_overlay.py tests/test_store_queries.py \
  tests/test_python_statement_source.py tests/test_python_symbol_disclosure.py \
  tests/test_source_symbol_column_qualification.py \
  tests/test_source_language_scope_convergence.py tests/test_source_read_owner_contract.py \
  tests/test_component_architecture_contract.py tests/test_sdist_policy.py
```

Full Ruff and format (1,309 Python files), zero complexity/size debt, source
hygiene, compileall and full `ty check .` pass. Configured Pyright for all
changed Python files reports zero errors, warnings or information.
