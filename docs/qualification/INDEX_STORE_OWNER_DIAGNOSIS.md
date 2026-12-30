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
