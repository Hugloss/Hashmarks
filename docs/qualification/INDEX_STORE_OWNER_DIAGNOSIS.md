# Where the historical index store becomes hard to find

For #712, observe a clean Hashmarks checkout at `993c2f6` with the
**separate** `4b56cff` implementation, Python 3.14.8 and the MCP SDK.
The historical source has Git probes in
`hashmarks/codemap/repository_index_store.py`, including `git_base_identity`
and `git_overlay_paths`. The current layout moved those functions to
`hashmarks/codemap/git_observation.py`.

## Discriminating checks

Ask “move git subprocess calls out of the index store” with 20 candidates
and three per role. Compare the following stages on the same workspace.

| Stage | Observation |
| --- | --- |
| Admission | 1,712 files indexed. Exact `find git_base_identity` returns the old store first. |
| Query terms | The base, governance and evidence views all produce `subprocess git calls store index`. |
| Ranked candidates | `codemap.search.explain_retrieval(task, limit=20)` returns the store at path rank 5 with a base contribution of 18.461538. The hit names `RepositoryIndexEconomics`. |
| Full selection | Ownership is ambiguous with no qualified owner. The leading candidate is `RepositoryIndex` in `indexing_lifecycle.py`. The old store is outside the three displayed alternatives. |
| Full CLI and MCP | The store retains canonical rank 5 at `/retrieval/results/5/path` after a supplement. The normal full MCP text mirrors the JSON. |
| Decoded initial CLI and MCP | Four retrieval rows remain and 16 are omitted. The path survives at `/ownership/ambiguity/task_local_structural_owners/4` but disappears from the retrieval rows. |
| Default MCP text | The path is not a displayed locator. The structured initial result still contains the ambiguity evidence. |

The full packet already lacks the expected qualified owner. The bounded
initial projection then loses the retrieval locator **before** encoding.
Running `decode_initial_packet` on the structured result distinguishes that
projection from a broken codec. A search for the filename alone would miss
both the ambiguity and the distinction between the two delivery channels.

To reproduce, use the historical case in the [pilot](PAIRED_AGENT_STUDY.md).
Compare CLI `task-evidence` with explicit `--result-mode initial`, then MCP
`task_evidence` with omitted mode and `result_mode=default`. Check the
ownership status, ranked locators and omission counts separately. Exact
search is the admission control. Use the relocated pilot for the new layout.

The result is bounded by caller, seed, lexical-file, semantic-edge, result
and task-view limits. It does not isolate a causal scoring weight or prove
that a particular ranking change would improve owner selection. #694 still
requires a discriminating correction and independent recall and ambiguity checks.

## Independent native task-evidence latency attribution (#775)

The review's 9–10 s observation motivated a controlled replay, not a latency
target. Its precise producer, command and cache state were not provided.
Use the same short task and bounds as above (limit 20, per role 3, token
budget 1536) with a separately installed, non-editable Hashmarks 0.39.1
producer at `cd0fc18eca26c691fba5d0fa708ac6d30b385b48` (tree
`692f8b69458d098e076e89a5b553af227e23a786`), Python 3.14.8, MCP 2.2.0,
tree-sitter 0.26.0 and language pack 0.13.0. Lock SHA-256:
`7eed233364bf186fbd7632e798750a2c9c767d3290a4503f2881404fda1426c7`.
The two clean, independent observed Git checkouts are:

| Corpus | Tree | Indexed files / parse errors |
| --- | --- | ---: |
| `cd0fc18eca26c691fba5d0fa708ac6d30b385b48` | `692f8b69458d098e076e89a5b553af227e23a786` | 1829 / 0 |
| `993c2f6e407f65dd2567a1aa747f94938a8f2aaa` | `aacaaa488bef0d19b046bfa80a77f531df7f0b1c` | 1712 / 0 |

This is a common-producer, different-corpus experiment, **not** a rerun of
the earlier 4b56cff producer or a comparison of versions' speed. The
provider is available here, unlike historical unavailable-provider
controls. The receipts contain clean-tree evidence, affinity [6, 7] and
host load samples. Exactly two cores were permitted, not exclusive; the
OS page cache was not flushed. Each trial starts a fresh separate
state directory and isolated HOME/XDG cache outside the observed
checkout. Cold means no prior map/artifact state; map-warm CLI means a
new native process against the same trial state. MCP process-warm uses
the same initialized stdio server. No local or host model is involved.

### Reproduce the actual requests

The repository-only [driver](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/task-evidence-latency-775.py.txt)
and [raw receipts](https://github.com/Hugloss/Hashmarks/tree/main/docs/qualification/evidence/task-evidence-latency-775)
are retained with the unmodified packets, stdout/SDK serialization,
native diagnostic records, measured spans, exact driver hash and run
inputs. Use a copy of the named driver and a fresh receipt root;
`PRODUCER` is the producer checkout and its installed venv Python,
`CORPUS` the clean separate corpus checkout; repeat for each corpus.

```sh
taskset -c 6,7 "$PRODUCER/.venv/bin/python" -I "$DRIVER" \
  "$PRODUCER" "$CORPUS" "$RECEIPTS" current-cli-r1 cli plain
taskset -c 6,7 "$PRODUCER/.venv/bin/python" -I "$DRIVER" \
  "$PRODUCER" "$CORPUS" "$RECEIPTS" current-cli-r2 cli instrumented
taskset -c 6,7 "$PRODUCER/.venv/bin/python" -I "$DRIVER" \
  "$PRODUCER" "$CORPUS" "$RECEIPTS" current-mcp-r1 mcp instrumented
```

The first two use native `hashmarks --workspace CORPUS --state-dir STATE
--timeout 300 task-evidence TASK --limit 20 --per-role 3 --budget 1536
--result-mode default|initial` (the plain trial uses its installed
console script; the instrumented trial invokes the same native CLI
`main`). The MCP trial initializes the official SDK stdio client,
checks that `task_evidence` is advertised, and calls native
`task_evidence` with omitted result mode (initial) or explicit
`result_mode=default` (full). It records structured results and SDK
serialization/text, **not** framed traffic (see #713) or host-visible tokens.
Original main-run driver SHA-256:
`2d1be1df49b6bcfff77682efd669b300e0bb8c3d69f464056a729d3f2e86c933`;
the later driver adds an opt-in deep probe, whose distinct SHA-256 is
recorded in each deep receipt.

The existing decision scope is enabled for diagnostics only in its
actual outer session. Benchmark wrappers time existing owner boundaries,
not an alternative retrieval path. Each exclusive span subtracts only
immediate observed children. Unwrapped elapsed work remains residual.
This does not alter production diagnostics, ranking, response mode,
or policy. The original synthetic instrumentation smoke failed due to
a local variable shadowing its diagnostics flag; the driver was
corrected and its tiny native CLI and SDK smokes passed before timing.
The optional deep probe was likewise smoke-tested independently.

### Repeated end-to-end wall time

Seconds, all CLI trials in four fresh processes. These are individual
observations, not a speedup claim or an inferred percentile target.

| Corpus / mode | Cold full | Warm full 1 | Warm initial | Warm full 2 |
| --- | ---: | ---: | ---: | ---: |
| Current, plain | 70.041 | 11.750 | 10.659 | 15.655 |
| Current, instrumented | 76.741 | 11.793 | 10.610 | 10.154 |
| Historical, plain | 74.111 | 11.591 | 11.154 | 12.133 |
| Historical, instrumented | 71.560 | 11.105 | 11.655 | 11.528 |

The plain cold child CPU times are 69.119 and 72.880 s respectively;
per-process CPU results for all CLI requests are retained. The warm
plain CPU is close to wall time. Full current stdout is 57,966 B vs
6,707 B for initial; historical 60,401 vs 6,697 B. Reduced response
size is not reduced evidence-production latency.

| Corpus (instrumented SDK) | Cold initial | Process-warm initial 1 | Process-warm full | Process-warm initial 2 | Session child CPU |
| --- | ---: | ---: | ---: | ---: | ---: |
| Current | 87.436 | 12.283 | 12.611 | 11.229 | 125.428 |
| Historical | 81.829 | 10.333 | 9.676 | 9.882 | 113.876 |

SDK wall includes response processing at the client but starts after
initialization and catalog discovery. CPU is only available for the
whole child session, not assigned to individual SDK requests. The
different cold mode and process lifetime prohibit interpreting the
CLI/SDK wall difference as transport overhead.

All four CLI packets are object-identical between instrumented and plain
within each corpus; all four native SDK structured packets are object-identical
to corresponding CLI full/initial packets. Full packets within each
corpus remain equal across cold and warm runs. The initial result's source
identity points to the same full packet; decoded initial projection retains
the existing bounded ambiguity. Both full packets report
`multiple-task-local-structural-owners`, freshness
`filesystem-continuity-unproven` and 20 ranked retrieval rows, with
qualified bounds. Candidate verifier groups have 3 subjects, 23 candidates,
8 returned, 15 omitted (current), and 4/29/8/21 (historical). The current
map-store path is not a ranked hit; the historical old index store is rank
6 under this producer. Neither observation supersedes #694 or the earlier
4b56cff experiment's rank 5.

### Attribution: sync versus full evidence before encoding

Seconds below are exclusive wall spans from the original probe; small
categories are grouped only for readability. Residual is measured
outer wall minus attributed spans, including process startup and any
unwrapped work. The original supplement boundary included candidate
verification disclosure because its inner stages were not yet observed.
Do not add this table to the later nested measurements.

| CLI corpus / case | Sync | Retrieval incl. supplements | Ownership | Qualification + encoding + projection + readiness/freshness | Unclassified core | Residual |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Current cold full | 48.668 | 20.775 | 5.791 | 0.027 | 0.038 | 1.442 |
| Current warm full 1 | 0 | 5.706 | 4.941 | 0.028 | 0.043 | 1.075 |
| Current warm initial | 0 | 4.847 | 4.548 | 0.041 | 0.200 | 0.973 |
| Current warm full 2 | 0 | 4.777 | 4.355 | 0.028 | 0.043 | 0.951 |
| Historical cold full | 48.783 | 16.357 | 4.838 | 0.037 | 0.042 | 1.502 |
| Historical warm full 1 | 0 | 4.912 | 5.200 | 0.029 | 0.052 | 0.913 |
| Historical warm initial | 0 | 5.262 | 5.008 | 0.041 | 0.069 | 1.275 |
| Historical warm full 2 | 0 | 4.771 | 5.717 | 0.030 | 0.046 | 0.964 |

Rounded summary, exact values in probe records. Cold sync current
indexed 1829, parsed 1759 artifacts and reused 70; historical indexed
1712, parsed 1642 and reused 70; both no skipped/error rows. Existing
`RepositoryIndex.sync` economics preserve discovery, digest batches,
artifact lookup/write, parse, source read, map projection and unattributed
reconciliation work without inventing allocation of nested timers. SDK
cold sync is 57.645 and 60.550 s respectively. Same-process SDK warm
ownership 6.470–7.222 s current and 5.730–5.947 s historical, retrieval
4.653–5.390 and 3.855–4.280 s, with no sync. Initial encoding costs
roughly 8–14 ms; full encoding roughly 1 ms. The SDK residual after
exclusive spans is 9–75 ms. The main cost is **full evidence construction
before projection**, not initial encoding, process startup or transmission.
Existing scope diagnostic spans reached their 256-entry bound; source
statistics and store-work scalar totals are retained, and this limit
does not represent complete fine-grained timing.

### Deep discriminating check: actual owners, duplicate work and its limit

Reuse the original instrumented CLI r2 trial's unchanged map/cache.
Run one further fresh native CLI process per corpus with the deep probe:

```sh
TRIAL="$RECEIPTS/current-cli-r2"
HOME="$TRIAL" USERPROFILE="$TRIAL" XDG_CACHE_HOME="$TRIAL/cache" \
  LOCALAPPDATA="$TRIAL/cache" HASHMARKS_NO_UPDATE_CHECK=1 \
  PYTHONDONTWRITEBYTECODE=1 HASHMARKS_775_DEEP_PROBE=1 \
  taskset -c 6,7 "$PRODUCER/.venv/bin/python" -I "$DRIVER" \
    probe "$DEEP_RECEIPT" --workspace "$CORPUS" \
    --state-dir "$TRIAL/state" --timeout 300 task-evidence \
    "move git subprocess calls out of the index store" \
    --limit 20 --per-role 3 --budget 1536 --result-mode default
```

The two deep full packets exactly match corresponding plain/probe full
packets. No sync was observed. Extra instrumentation and receipt
writing add overhead; deep outer wall/child CPU are 13.844/12.346 s
current and 13.127/11.959 s historical. The deep work records retain
per-operation, nearest measured parent, mode, relative-path hash,
result identity, calls and inclusive ns, split into four consecutive
`work-N.json` arrays. Concatenate those arrays for each corpus to
recover the raw work observations in order. Never sum their inclusive
timers with each other or the exclusive stage budgets.

| Actual nested owner boundary | Current | Historical |
| --- | ---: | ---: |
| `TaskEvidenceScopedMethodMixin._task_evidence_candidate_verifiers` | 3 calls, 5.761 s | 4 calls, 5.393 s |
| `OwnershipCandidateResolutionMixin._task_action_observe_structural_start` | 11 calls, 5.489 s | 14 calls, 5.589 s |
| Whole retrieval supplements (contains verifier boundary) | 5.891 s | 5.546 s |

Thus verifier candidate construction accounts for almost all the earlier
supplement timer; structural start graph observation accounts for almost
all nomination. These are measured inclusive boundaries, not separable
nested cost shares. The candidate verifier code in
[task_evidence_scoped_method.py](https://github.com/Hugloss/Hashmarks/blob/main/hashmarks/codemap/task_evidence_scoped_method.py)
collects subject-specific lexical/source references, test module and
indirect candidate evidence; it checks current source before adding
keyword/syntax or final candidates. Its group owner already shares
keyword observations. The structural start owner in
[ownership_candidate_resolution.py](https://github.com/Hugloss/Hashmarks/blob/main/hashmarks/codemap/ownership_candidate_resolution.py)
calls `relations(task, path, max_depth=3)` for admitted starts, and
checks the current start/owner. It deduplicates structural start paths;
there is no proof that whole subject or graph calls repeat identically.

| Actual work operation | Current calls / distinct path-result pairs / inclusive s | Historical calls / pairs / inclusive s |
| --- | ---: | ---: |
| Durable reconciliation row, point/no-scope | 4920 / 780 / 0.117 | 4525 / 704 / 0.113 |
| `needs_reconcile` | 4920 / 780 / 0.791 | 4525 / 704 / 0.802 |
| Forced digest | 1288 / 591 / 0.146 | 1193 / 524 / 0.152 |
| Metadata-permitted digest | 3835 / 775 / 0.159 | 3564 / 699 / 0.173 |

The same durable point-read result is observed 4140 and 3821 times
beyond its first path/result acquisition respectively, on one accepted
unchanged map in each deep run. Verifier subjects account for 3364
point reads across 579 paths current and 2969/499 historical;
structural graph starts account for 1556/217 and 1556/218 respectively.
The durable-row acquisition cost itself is only about 0.11 s total,
not the observed 10+ s bottleneck. This proves repeated acquisition,
not a material latency win from eliminating it. `WorkspaceMapStore`
owns row reuse; any future positive-row reuse must remain inside its
actual bound and not bypass `RepositoryIndex.needs_reconcile` live
admission, digest, parser, visibility or policy checks. A forced digest
result equalling its previous value does **not** establish permission to
reuse it instead of checking live bytes. Metadata-permitted digest
calls do not establish physical reads either. The existing diagnostic
source-member counters are not evidence of no other source I/O.

**Bounded next measurement ([#782](https://github.com/Hugloss/Hashmarks/issues/782), after #720 target):** profile the actual
subject reference collection and indirect-candidate construction in
`TaskEvidenceScopedMethodMixin` / its verification owner, and
`relations` expansion/import resolution under
`OwnershipCandidateResolutionMixin` and the existing ownership graph
owner. Record exact subject/start, generation, normalized import/edge
key and result, visibility, search-bound outcome and exclusive time
for calls beneath those two dominant boundaries. First establish
whether a costly same-scope work item actually repeats with identical
inputs and results. A repeated point-row lookup alone does not pass
that gate. If no qualifying repeated work is found, preserve that
negative result and stop; do not propose a cache or ranking change.
If proven, any correction belongs to its existing verification or
ownership graph authority and must preserve exact native full and
decoded initial CLI/MCP evidence on both pinned corpora, source
change/race, visibility and parser transitions, omitted candidates,
negative authority and ambiguity. Compare same-task work counts and
independent repeated timings on two cores before any improvement
claim. No numeric first-response target or host/model claim is made
here. This closes attribution, not target selection or optimization.

### Integration verification (not a latency rerun)

The retained measurements are exclusively from the historical pinned
producer and observed corpora above. On the later integration base
`421771ea7ec716593509f745053778fb156fb6f1`, the 28 JSON receipt blobs and
benchmark driver were verified unchanged and the six affected native,
decision, documentation-catalog and sdist test files passed (80 tests)
with the locked Python 3.11.18 environment on two CPUs. Compile,
portable repository hygiene, source hygiene, Ruff checks, formatting,
debt guard, ty and canonical Pyright (0 errors, 0 warnings, 0
informations) also passed. This is a separate correctness and
distribution check; it is not a timing observation or a new producer
performance comparison. Final integration base
`010c9432b7965881f264ee888414eb696144787e` changes only documentation and
retained evidence relative to that qualified base; the production
and test source trees are unchanged.

## Owner-local repeat discrimination (#782)

This follow-up to #775 independently locates the work beneath the two
dominant boundaries. It does not choose a first-response target or
promote any performance correction. #720 remains that authority.
The earlier timings and their producer are unchanged. The new installed
producer is Hashmarks 0.39.1 at
`69092b5f72680ada01791945e9f81b33ac809722` (tree
`0d346adc90850be753a5b8bafd692e69871144e2`), Python 3.14.8, MCP 2.2.0,
tree-sitter 0.26.0, language pack 0.13.0, lock SHA-256
`7eed233364bf186fbd7632e798750a2c9c767d3290a4503f2881404fda1426c7`.
The two independent observed checkouts are the exact #775 corpus
identities: `cd0fc18eca26c691fba5d0fa708ac6d30b385b48` (tree
`692f8b69458d098e076e89a5b553af227e23a786`) and
`993c2f6e407f65dd2567a1aa747f94938a8f2aaa` (tree
`aacaaa488bef0d19b046bfa80a77f531df7f0b1c`). Both clean public
checkouts remain unchanged. Actual map initialization admitted 1829
and 1712 files, no parse errors. No cold task-evidence timing is rerun;
the first fresh-process warm-map probe also populates the existing
reference-index disk cache, and the second reopens that same map with
the now-warm reference cache. The different cold-reference state is
reported, not averaged or treated as a speedup.

### Reproduce and inspect the raw records

The [broad probe](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/task-evidence-owner-work-782.py.txt),
[native runner](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/task-evidence-owner-run-782.py.txt),
[targeted syntax leaf probe](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/task-evidence-owner-leaf-782.py.txt),
[leaf repeat runner](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/task-evidence-owner-leaf-run-782.py.txt),
[analysis](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/task-evidence-owner-analyze-782.py.txt)
and [raw receipts and manifest](https://github.com/Hugloss/Hashmarks/tree/main/docs/qualification/evidence/task-evidence-owner-work-782)
are repository-only. The manifest binds both exact compressed and
decompressed SHA-256 identities. The `.probe.json.gz` files are standard,
deterministically compressed raw JSON; decompress with `gzip -dc`.
The analyzer accepts either the gzip record or its original JSON.
Public path, import spelling, edge input/result and source digest
observations are retained; execution-private paths and file content are
not retained. The source bytes for the parser admission cross-check are
read from the publicly pinned clean Git trees, not a private project.
Driver SHA-256 identities are recorded in the manifest and receipts.

Use installed producer venv Python, separate clean corpus clones, and
two CPUs (actual affinity was [6, 7]); no process exclusivity or OS page
cache flush is assumed. The runner records host load and wall/child CPU
for CLI. SDK wall is actual native stdio client wait; no model, host
presentation, token or framed traffic inference is made. For each
corpus, initialize isolated HOME, cache and state outside the corpus
(the label is `current` or `historical`):

```sh
TRIAL="$RECEIPTS/$LABEL"
mkdir -p "$TRIAL/cache"
export HOME="$TRIAL" USERPROFILE="$TRIAL" XDG_CACHE_HOME="$TRIAL/cache"
export LOCALAPPDATA="$TRIAL/cache" HASHMARKS_NO_UPDATE_CHECK=1
export PYTHONDONTWRITEBYTECODE=1
taskset -c 6,7 "$PRODUCER/.venv/bin/hashmarks" \
  --workspace "$CORPUS" --state-dir "$TRIAL/state" --timeout 300 \
  map sync >"$TRIAL/map-sync.stdout"
taskset -c 6,7 "$PRODUCER/.venv/bin/python" -I "$RUNNER" \
  "$PRODUCER" "$BROAD_PROBE" "$RECEIPTS" "$CORPUS" "$LABEL"
```

The runner invokes the actual native CLI main for two independent
instrumented full requests, and native installed CLI for plain full
and initial requests. The official SDK initializes native stdio,
confirms the advertised tool, and calls default initial and explicit
full. Subsequent targeted leaf repeats use the same warmed map/cache,
each in an independent process (repeat twice per corpus):

```sh
taskset -c 6,7 "$PRODUCER/.venv/bin/python" -I "$LEAF_PROBE" \
  probe "$TRIAL/leaf-full-1.probe.json" --workspace "$CORPUS" \
  --state-dir "$TRIAL/state" --timeout 300 task-evidence \
  "move git subprocess calls out of the index store" \
  --limit 20 --per-role 3 --budget 1536 --result-mode default
```

The first leaf output/second leaf output are separately captured with
native stdout hash, packet object, wall and child CPU. Run the analyzer
against both frozen corpora:
`python "$ANALYZER" "$RECEIPTS" "$CURRENT_CORPUS" "$HISTORICAL_CORPUS"`.
The leaf runner reproduces the original here-document invocation, with an explicit
affinity assertion. The two probes were smoke-tested on a tiny authored synthetic public
fixture before the real trials. Neither probe changes a product
implementation, visibility, freshness check, parser, bounds or cache;
it observes existing owners and actual input/result identities.
Instrumentation records its overhead separately and subtracts observed
child native and instrumentation interval from parent exclusive spans.
Inclusive values below may contain nested work and must not be added.
Unobserved work and instrumentation costs are not a performance budget.

| Corpus | Broad 1 (reference cold) | Broad 2 (reference warm) | Plain full | Plain initial | SDK initial | SDK full | Leaf 1 | Leaf 2 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Current | 36.841 | 18.145 | 10.507 | 9.883 | 9.634 | 8.861 | 23.531 | 22.787 |
| Historical | 30.227 | 18.743 | 12.074 | 12.552 | 9.478 | 9.988 | 24.397 | 26.929 |

All full packets (two broad, plain CLI, native SDK, two leaf) within
each corpus are object-identical; decoded initial CLI and SDK packets
are identical and both carry the full producer identity. The two
corpora have distinct full identities: current
`sha256:71a1623b77df50a5bf552c8b68a6ae8781c83b8409c06a2ee4cb1d6aee60e976`,
historical
`sha256:025b3f0e8fbbfbbfc482ac1ff36342dbb409cf7431796c69c1b2a25d759617e0`.
Both retain `multiple-task-local-structural-owners`, unknown freshness
`filesystem-continuity-unproven`, 20 retrieval rows and two canonical
omissions. Candidate verifier disclosure omits 15 and 21 respectively;
neither owner uniqueness nor negative authority is manufactured. All
11/14 observed structural-start graphs remain incomplete under the
original edge-per-path, node-symbol and symbol-alias bounds. Actual
subject/start, admitted path/line/symbol, generation (accepted read
scope 1, generation 1 in every measured root here), import spelling,
candidate/edge keys, result/visibility, and search-bound outcomes
are available in the raw broad records. No comparison of cross-corpus
or cross-producer speed is inferred.

### Existing verification and ownership work

The observed warm-reference broad probe (second run) attributes
actual owner costs as follows. Timings are seconds, rounded; the
inclusive / exclusive pair is retained in the raw records. A mutating
verification state summary is attribution-only, not a complete cache
key. Native reuse hit/miss and exact pure input/result identities are
recorded separately. Scope identity does not authorize caching a live
source check.

| Existing owner boundary | Current calls / inclusive / exclusive | Historical calls / inclusive / exclusive |
| --- | ---: | ---: |
| `_task_evidence_candidate_verifiers` | 3 / 6.138 / 0.363 | 4 / 5.971 / 0.637 |
| `_verification_collect_direct_references` | 3 / 0.411 / ~0 | 4 / 0.389 / ~0 |
| `_verification_collect_indirect_references` | 3 / 3.726 / 0.101 | 4 / 2.795 / 0.123 |
| `_verification_candidates` | 6 / 1.292 / 0.049 | 8 / 1.869 / 0.040 |
| `_verification_lexical_candidates` | 3 / 0.208 / 0.018 | 4 / 0.801 / 0.019 |
| `relations` | 11 / 5.931 / 0.005 | 14 / 5.975 / 0.011 |
| `_expand_ownership_level` | 39 / 5.923 / 0.320 | 54 / 5.960 / 0.468 |
| `_ownership_import_resolution` | 302 / 5.205 / 0.016 | 514 / 4.872 / 0.025 |
| `_uncached_exact_ownership_import_paths` | 2745 / 5.169 / 0.038 | 2895 / 4.819 / 0.039 |
| `_resolve_import_owner_evidence` (both owners) | 4114 / 6.124 / 0.189 | 4029 / 5.343 / 0.153 |
| `_ownership_targets_for_edge` | 24304 / 0.050 / 0.050 | 42277 / 0.083 / 0.083 |

The current candidate subjects are `RepositoryIndex`,
`FileDigestStore` and `VerificationReferenceIndex`; the historical
ones are `_VerificationReferenceIndexVisitor.visit_Call`,
`_VerificationReferenceIndexVisitor`, `RepositoryIndex` and
`FileDigestStore`. The admitted exact path/line identities and
all scopes are recorded, not reconstructed from the result.
The actual indirect reference collection accounts for most of the
cold-reference verifier time (19.273 / 13.196 s). Its reference-index
calls account for 18.277 / 15.050 s in broad first probe, but only
1.342 / 1.645 s after reference storage warms. This is a different
cache state, not evidence that a new cache is required.

The existing ownership scope reuse is already effective: all
2745 current and 2895 historical *uncached* exact import queries
have distinct input/result keys in each repeat. Repeated lower
`_resolve_import_owner_evidence` observed keys do occur (459 and
374 repeats respectively) but the **entire inclusive cost of all
calls in repeated groups, including the first**, is only 0.162 /
0.162 s in warm broad probes. Repeated edge-resolution inputs
(16596 / 33705 beyond first) similarly account for at most 0.042 /
0.079 s in all their repeated groups. Existing reuse already makes
these cheap; no broader graph, import memo, edge cache or
verification subject merging is justified. The expensive import
boundary on the warm map is the Python AST source path
(`RepositoryImports._read_python_ast`: 4.678 / 3.971 s in the second
broad run), whose source-read and pure parse portions are
discriminated below.

### Positive repeat proof: immutable parser inputs, not live checks

The leaf probe observes the *actual* `python_ast_cache._parse_uncached`
body, which is reached only on an actual parse miss. It records
the existing grammar, exact source argument SHA-256 and kind, path,
same admitted scope, successful AST digest
(`ast.dump(..., include_attributes=True)`), actual parent and
subject/start. It records existing tree-cache occupancy before
that miss without introducing another lookup, parse, source read,
cache or freshness check. The repeat key is
(scope, path, grammar, source argument type and digest, AST result
digest). Occupancy is an observation, not a semantic parser input.
For each repeated key, the conservative repeated-time lower bound
subtracts the largest **whole observed aggregate** from the group
total (if an aggregate contains multiple calls, discard all of
it rather than guessing which was first). This is observed repeated
pure parse cost, **not** a promised end-to-end time saving. The AST
dump and record creation are probe overhead, not native parser
time; leaf overhead is 10–12 s and excluded from nested exclusive
attribution. Source visibility is independently observed in the
broad run's existing generation row cache and matched against the
same unchanged corpus. The analyzer additionally verifies exact
parse-argument raw bytes against the frozen public file for every
admitted repeated key. Unknown visibility groups are excluded rather
than assumed admissible.

| Corpus / leaf repeat | Actual pure parse misses | Distinct exact keys | Repeats | Total pure parse s | Conservative repeated s |
| --- | ---: | ---: | ---: | ---: | ---: |
| Current 1 | 599 | 335 | 264 | 4.879 | 1.653 |
| Current 2 | 599 | 335 | 264 | 4.372 | 1.393 |
| Historical 1 | 565 | 314 | 251 | 4.269 | 1.573 |
| Historical 2 | 565 | 314 | 251 | 4.818 | 1.819 |

The more narrowly attributable, independently observed **source-visible
import-parser** subset is decisive: all repeated keys under the native
`RepositoryImports._read_python_ast` parent match observed source
visibility and frozen raw file bytes, in every run.

| Corpus / leaf repeat | Import pure parse misses | Distinct exact keys | Repeats | Lower bound repeated exclusive s |
| --- | ---: | ---: | ---: | ---: |
| Current 1 | 501 | 257 | 244 | 1.529 |
| Current 2 | 501 | 257 | 244 | 1.258 |
| Historical 1 | 486 | 250 | 236 | 1.408 |
| Historical 2 | 486 | 250 | 236 | 1.667 |

Current repeated import keys: 107 distinct repeated keys, 244 calls
beyond first. Historical: 106 keys, 236 calls beyond first. Every
import repeat had known source visibility and matching exact authored
bytes; 17 current and 13 historical repeated groups outside the
import subset lacked a comparable broad visibility row and remain
unknown. The existing `_SourceTrees` LRU has 32 entries and an 8 MiB
retained source-byte ceiling. 469/501 and 454/486 observed import
parse misses, respectively, occur with 32 retained trees; maximum
observed retained source bytes before those misses is below 0.94 MiB
in both corpora. Actual examples of identical successful pure parse
outputs include `hashmarks/python_ast_cache.py` (current 10 misses
over five measured contexts) and
`hashmarks/codemap/repository_source.py` (historical seven over four
contexts). This is evidence of material repeated immutable syntax
work before export/binding resolution, not license to skip the
separate live file/grammar/visibility/admission authority. It does
not prove every entry-cap miss was avoidable or predict actual AST
resident memory; the byte ceiling is source bytes, not measured AST
allocation.

The existing detached verification reference syntax cache is already
doing its job: both current leaf repeats observe 791 memory hits,
851 memory misses served by 851 disk hits/0 disk misses, and only
3 actual pure reference scans; historical repeats report
642 memory hits, 745 memory misses served by 745 disk hits/0 misses,
and 4 actual scans. The cold-reference-cache cost is not proof of
repeated same-scope pure reference construction. The correct owner
for the proven repeat is the existing bounded
`hashmarks/python_ast_cache.py::_SourceTrees` and its admitted
syntax reuse, not a new verification or graph cache.

### Decision and parity gate

**Next bounded experiment [#790](https://github.com/Hugloss/Hashmarks/issues/790)**:
independently qualify existing read-session-local tree retention
(entry pressure versus retained source bytes) against
the repeated exact admitted parse misses, keeping the existing byte
ceiling and safety/resource guards. No new cache, no live
metadata/digest/visibility/parser check shortcut, no rank or evidence
limit change; do not promote a larger retention default solely
because it reduces parse counts. The experiment is independently ready;
product promotion still requires the applicable #720 target decision. Independently compare actual
repeated two-core work counts and wall, actual peak resident memory
and source-byte limits, full/decoded initial native CLI/MCP evidence
on both pinned corpora, source edit/atomic-replace/race and grammar
transition, visibility and parser admission, ambiguity, omission
and negative evidence authority. Stop at a negative result if the
target, exact parity or memory gate fails. Retain the original
candidate and rejected measurements. This closes the causal
investigation, not a correction or a numeric latency target.

Existing baseline control tests in the installed producer's pinned
3.14.8 environment passed 127/127 on cores 6 and 7: Python AST cache
stable/changed/same-size restored-mtime/atomic replace/race/invalid
source/recreated/grammar controls, ownership scope exact reuse
and bounds, reference index persistence/misbound cache/oversized
source, decision freshness convergence and scope, candidate
verification stale and visibility controls, ownership adversarial
and negative-evidence bounds, source-policy refresh, parser
provenance and native MCP interoperability. These qualify the
unchanged baseline, not a future retention policy. The #790
correction must repeat the discriminating controls against its actual
candidate. No product files changed in #782.

### Later integration control (not a timing rerun)

The final serial integration base
`7767389c7b7c74c2a203939bcb7f9fd3a7ce9324` introduces the independently
qualified opt-in MCP agent view. No historical #782 measurement,
producer pin, raw receipt or analyzed summary changes. The measured
CodeMap and Python AST owner source is unchanged; the MCP transport
now additionally wraps unchanged native results when explicitly
asked. The independent [integration smoke](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/task-evidence-owner-integration-782.py.txt)
exercised actual installed CLI and official SDK stdio on an authored
ambiguous fixture. All normal full, decoded initial, agent-envelope
native full/initial, source identity and next-reference comparisons
passed. [Receipt](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/task-evidence-owner-work-782/integration-smoke.json)
records this independent control and the 96 affected test passes.
This is integration qualification only, not a latency or agent-token
measurement and not an implementation of #790.

## Bounded existing syntax-tree retention experiment (#790)

This independent, model-free experiment follows the causal repeat proof
in #782. It measures **only** the existing
`hashmarks/python_ast_cache.py::_SourceTrees` entry capacity under its
unchanged 8 MiB retained-source-byte ceiling. The production default is
still 32. The 64 and 128 trial choices are benchmark-process overrides
of that one existing constant, not a new cache, a changed source or
retrieval bound, a freshness shortcut or a shipped default. No numeric
agent target, model comparison, agent time or token claim is made.
Product promotion remains subject to applicable #720 targets and
separate verified cost/accuracy economics.

The installed non-editable producer is Hashmarks 0.39.1 at
`0239889785812513193929f41091bcf65a8352ca` (tree
`a34fc4bb2bd09c8c2297da94c75dec2917c304c4`), Python 3.14.8, MCP 2.2.0,
tree-sitter 0.26.0, language pack 0.13.0; unchanged lock SHA-256
`7eed233364bf186fbd7632e798750a2c9c767d3290a4503f2881404fda1426c7`.
The two clean independent public checkouts retain exactly the
#775/#782 observed corpus identities: current
`cd0fc18eca26c691fba5d0fa708ac6d30b385b48` / tree
`692f8b69458d098e076e89a5b553af227e23a786`, historical
`993c2f6e407f65dd2567a1aa747f94938a8f2aaa` / tree
`aacaaa488bef0d19b046bfa80a77f531df7f0b1c`. Task and bounds are identical
to prior studies. The measured producer differs from those earlier
experiments; none of their timing or evidence is repinned.

### Existing owner and experiment method

The existing `python_ast_session` establishes a disposable tree scope.
`parse_python_ast` keys admitted text by exact grammar and text;
`_SourceTrees.get` can reuse a retained immutable tree or a matching
already parsed snapshot. Only an actual miss invokes
`_parse_uncached`. Retention obeys both entry and byte limits, and
session exit clears the trees. Source reads, filesystem checks,
grammar selection, live digests, parser/visibility admission and
qualification remain independently owned by their existing callers.
A larger in-session tree cache never supplies a live source check or
durable repository fact.

The benchmark candidates override only `_MAX_SOURCE_TREES` in the
installed producer process. The 8 MiB byte ceiling is unchanged.
The [native capacity driver](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/task-evidence-retention-native-790.py.txt),
[balanced screen runner](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/task-evidence-retention-run-790.py.txt),
[confirmation runner](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/task-evidence-retention-confirm-790.py.txt),
[owner/negative controls](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/task-evidence-retention-controls-790.py.txt)
and [analyzer](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/task-evidence-retention-analyze-790.py.txt)
are repository-only. [All raw receipts and manifest](https://github.com/Hugloss/Hashmarks/tree/main/docs/qualification/evidence/task-evidence-retention-790)
include exact producer, capacity, captured native packet/stdout, timing,
process resource, memory, parse and retention observations; no rejected
trial is removed. Synthetic smoke established exact packet parity at
all three choices before measuring.

Every process inherits exactly two CPU cores (actual [6, 7]); host load
is recorded but exclusivity and OS page-cache flushing are not assumed.
Two map seed initializations use native `map sync` with isolated
HOME/cache/state outside the clean corpus; they index 1829 and 1712 files,
zero parse errors. For each capacity, the screen copies all state/cache
files from its corpus's prebuilt seed, verifies the complete relative
file-size/SHA-256 inventory byte-for-byte, and confirms the existing
verification-reference store is absent before the first task. The
first light full call is therefore **warm map, cold reference/syntax
state, fresh process**, not a cold map. Two balanced fresh-process
warm-light repeats follow the warmed reference store, then a distinct
profile experiment. No candidate inherits another candidate's state.

Light mode changes only the bound and runs actual installed native CLI
`main`. Its wall time is parent-observed including process startup;
CPU and peak RSS are measured by actual child
`resource.getrusage(RUSAGE_SELF)` (Linux KiB). Profile mode instead
enables the existing native `observe_parse_costs` within the actual
scope and observes actual post-retention state: entry evictions, entry
and byte pressure, peak source bytes and a weak-key measured AST
structural proxy (sum of AST objects, dictionaries and list
containers retained by the existing cache; scalar payloads excluded,
shared singleton nodes may be counted twice). This is not exact total
AST memory or RSS. Light actual process RSS is the independent peak
memory control; profile wall and RSS include diagnostic work and are
not used for speed comparisons. Each scope's native diagnostic
classifies repeated grammar/bytes keys, unlike #782 which also
distinguished path and AST-result identities. The earlier baseline's
actual 599/565 misses are reproduced here.

Native official SDK stdio follows in the warmed state, calling normal
initial (omitted mode), explicit full and opt-in agent initial. The
client records actual per-call wall; server exits orderly and records
its **own** self CPU and peak RSS for the entire three-call session,
not invented per-call server memory. The structured agent envelope
wraps its unchanged native initial result, and its next reference
matches the native full evidence identity. No model or host-visible
output/token inference.

Reproduction, for each corpus (`LABEL=current|historical`, unmodified
public clones; `P` installed producer checkout):

```sh
SEED="$RECEIPTS/$LABEL/seed"
mkdir -p "$SEED/cache"
HOME="$SEED" USERPROFILE="$SEED" XDG_CACHE_HOME="$SEED/cache" \
LOCALAPPDATA="$SEED/cache" HASHMARKS_NO_UPDATE_CHECK=1 \
PYTHONDONTWRITEBYTECODE=1 taskset -c 6,7 "$P/.venv/bin/hashmarks" \
  --workspace "$CORPUS" --state-dir "$SEED/state" --timeout 300 \
  map sync >"$SEED/map-sync.stdout"
taskset -c 6,7 "$P/.venv/bin/python" -I "$SCREEN_RUNNER" \
  "$P" "$NATIVE_DRIVER" "$RECEIPTS" "$CORPUS" "$LABEL"
```

The runner uses the same short task, 20 candidates, three per role,
1536 token budget and ordinary native result modes. Cold-map
confirmation and profile repeat are in the separate confirmation
runner; see its recorded cases. Run the analyzer with the same
installed package to recompute the receipt summary. The source bytes
ceiling and original grammar, parser and data checks are unchanged.

### Identical-seed screen: CPU, time, process memory

Time is seconds; peak RSS is KiB. Only light cases are timing
comparisons. The individual same-state cold-reference observation
does not establish a robust cold-start speedup.

| Corpus / cap | Cold-reference wall / CPU / RSS | Warm 1 wall / CPU / RSS | Warm 2 wall / CPU / RSS |
| --- | ---: | ---: | ---: |
| Current 32 | 23.896 / 23.538 / 179952 | 10.617 / 10.294 / 194220 | 9.711 / 9.383 / 194300 |
| Current 64 | 22.547 / 22.034 / 199080 | 9.291 / 8.975 / 215592 | 8.170 / 7.774 / 215688 |
| Current 128 | 22.555 / 22.127 / 234812 | 8.536 / 8.209 / 248476 | 8.784 / 8.476 / 248464 |
| Historical 32 | 21.203 / 20.664 / 177296 | 10.122 / 9.835 / 187404 | 9.941 / 9.625 / 187408 |
| Historical 64 | 20.800 / 20.352 / 207276 | 8.858 / 8.415 / 203432 | 8.395 / 8.113 / 203588 |
| Historical 128 | 21.221 / 20.662 / 248332 | 7.702 / 7.401 / 237284 | 8.417 / 8.082 / 237656 |

Descriptive two-repeat warm medians: 64 lowers current/historical
wall by about 14.1%/14.0%, with median peak process RSS higher by
11.0%/8.6%. 128 lowers wall by 14.8%/19.7% while increasing RSS by
27.9%/26.7%. All four 64 warm observations improve against their
respective baseline replicate; 128 also improves all four but offers
little additional current median improvement at much higher memory.
The historical cold-reference timings are nearly neutral (including
128 slightly slower); cold-reference memory increases at both larger
choices. These are native task costs, not total coding-agent runtime.

| Corpus / cap | SDK initial | SDK full | SDK agent initial | Server CPU / own peak RSS |
| --- | ---: | ---: | ---: | ---: |
| Current 32 | 10.806 | 9.471 | 10.001 | 31.397 / 249704 |
| Current 64 | 9.969 | 9.183 | 8.466 | 29.173 / 267100 |
| Current 128 | 7.260 | 6.790 | 7.326 | 22.571 / 309948 |
| Historical 32 | 10.705 | 12.446 | 11.484 | 36.294 / 240980 |
| Historical 64 | 9.732 | 8.037 | 7.990 | 27.251 / 259756 |
| Historical 128 | 8.126 | 7.103 | 7.897 | 24.531 / 308524 |

SDK observations are a single three-call sequence per choice and
corpus, not a randomized agent study or per-call RSS measurement.
64 raises actual native server peak RSS about 7–8%; 128 raises it
about 24–28%, with stronger observed native-session throughput.
Thus 128 remains a measured speed/memory tradeoff, not a strictly
dominated candidate or automatic default. Host load, process warmup
and exact sequence are preserved rather than used to invent a
statistical certainty.

### Existing native parse diagnostics and retained memory

The distinct warm profile uses unchanged native counters plus actual
retention observation; profile timings are not the light median
above. Source/AST byte figures are bytes, not RSS.

| Corpus / cap | Native hits | Actual misses / repeated | Evicted entries | Peak retained source bytes | Peak AST structure proxy bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Current 32 | 158 | 599 / 265 | 567 | 938899 | 32368216 |
| Current 64 | 288 | 469 / 135 | 405 | 1479386 | 51417400 |
| Current 128 | 379 | 378 / 44 | 250 | 2475706 | 87074200 |
| Historical 32 | 170 | 565 / 252 | 533 | 897681 | 31074840 |
| Historical 64 | 306 | 429 / 116 | 365 | 1417252 | 49553216 |
| Historical 128 | 395 | 340 / 27 | 212 | 2491011 | 87256680 |

Total native parse lookups are unchanged (757 current, 735 historical).
The actual work decrease is 64: 21.7% / 24.1% misses eliminated;
128: 36.9% / 39.8%. No byte pressure, oversized source skip or
unexpected existing-key retention occurred on these real corpora;
entry pressure is the observed mechanism. Source bytes remain below
the existing 8 MiB ceiling at all choices, but actual AST structures
are much larger than source bytes, explaining why the memory
qualification must not use that ceiling alone. The 128 profile leaves
only 44/27 repeated native grammar-byte misses, indicating diminishing
opportunity without larger memory costs. Do not extrapolate to
arbitrary larger caps.

### Native correctness and negative controls

On each corpus, every cold-reference, warm-light and profile full
packet across all choices is object-identical. Native CLI decoded
initial equals native SDK normal initial, and the opt-in agent
envelope contains the exact native initial and retained reference
identity; native SDK full is object-identical to CLI full. Current
full identity
`sha256:43c31eaa4bf44243caeb53a8b68a6ae8781c83b9409c06a2ee4cb1d6aee60e976`,
historical
`sha256:4179e9be9461c13d84ccaaa40261f064f03e86d3c3da5bed180c4e689db51ecf`.
The owner ambiguity, known omission bounds, negative authority and
unknown freshness remain exactly equal within each corpus; no ranking
or result-mode change. Both observed corpora remain clean.

Capacity-specific authored negative controls exercise actual native
parse reuse, entry eviction, nested scope reuse, disposal, real 8 MiB
byte-pressure eviction and an over-ceiling source that parses but does
not retain. Each choice separately passes 184/184 existing focused
tests (552 total): exact source reuse, same-size/restored-mtime edit,
atomic replace and concurrent read race, invalid/recreated source,
grammar/parser/config/visibility transitions, freshness convergence,
reference-cache persistence/misbound rows, ownership reuse and
ambiguity/negative-evidence bounds, source-policy refresh, native MCP
interop and agent envelope continuity. Receipt files preserve each
actual control outcome; none are silently relaxed to fit an override.

### Independent repeat and true empty-map cold confirmation

The bounded confirmation runner starts a fresh process for one more
warm diagnostic profile at each capacity and then a *genuinely empty*
map/cache/HOME full native request. Current order 32,64,128; historical
order 128,64,32. This separates map initialization from cold reference
state and preserves all six complete cold native packets. Reproduce
after the screen (both corpora's warmed capacity states must still be
available):

```sh
taskset -c 6,7 "$P/.venv/bin/python" -I "$CONFIRM_RUNNER" \
  "$P" "$NATIVE_DRIVER" "$RECEIPTS" "$CURRENT_CORPUS" "$HISTORICAL_CORPUS"
```

All six independent profile repeats reproduce **exactly** the table's
native hits, misses, repeated keys, evictions, retained source peak,
AST structural proxy and AST node counts. All six repeat packets and
all six cold-map full packets are object-identical to their
respective corpus's prior full evidence. This verifies the actual
work change across independent fresh processes and retains the
previous native #782 baseline's pure parse misses. Profile wall
differences are not used for performance promotion.

| Corpus / cap | Empty-map full wall seconds | Child CPU seconds | Actual peak RSS KiB |
| --- | ---: | ---: | ---: |
| Current 32 | 87.918 | 86.035 | 193160 |
| Current 64 | 87.348 | 85.977 | 211056 |
| Current 128 | 91.359 | 89.982 | 249716 |
| Historical 32 | 76.709 | 75.445 | 192716 |
| Historical 64 | 76.455 | 75.242 | 222240 |
| Historical 128 | 80.163 | 78.590 | 263476 |

True empty-map 64 is effectively neutral in these individual
observations (<1% wall and CPU change); 128 was **slower** in both
corpora (about 3.9% and 4.5% wall increase) with larger peak RSS.
Cold map indexing dominates this entry point. These are individual
balanced observations under recorded host load, not a population
estimate; no true-cold speed improvement is claimed. Preserve both
128 adverse full-first-request results; a warm-path gain must not
be promoted as a general cold-start improvement.

### Bounded decision

**64 is the most conservative measured candidate for a future
target-qualified retention decision**: all four native warm-light
repeats improve wall and actual process CPU; the observed median wall
decrease is about 14% on both corpora with 8.6–11.0% higher median
peak RSS. The same counts reproduce exactly, evidence remains
unchanged, and both cold-map observations are essentially neutral.
128 further reduces pure repeated parsing and improves the measured
native SDK sequence but costs roughly 27–28% higher warm CLI peak RSS,
24–28% higher native server-session peak RSS and slower empty-map
first requests here. It remains a measured high-throughput/greater
memory alternative, not a general default recommendation. Stop at
these three bounded choices: 128 has already reduced repeated misses
to 44/27 on the two corpora, source-byte pressure has not justified
extending the range, and actual AST structure and peak-process memory
increase materially.

The experiment is complete. It proves a warm evidence-production
tradeoff, not an agent-level target or universally safe default.
No production source has changed and the 32-entry default is
retained. A later policy promotion requires applicable #720 targets,
memory/cold-start budget and the separately verified candidate
decision with required CI. No low/high-model comparison, host
presentation measurement, correctness delta from a model, or
agent token savings is asserted here. Preserve every capacity,
including the adverse cold 128 outcomes, rather than selecting a
threshold after seeing measurements.
