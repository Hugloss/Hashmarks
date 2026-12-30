# Which evidence can be compared now?

An identity selects previous evidence. It cannot certify current files.
Use the same workspace, task and compatible generation when comparing a
task packet. A reported-path comparison cannot cover the unreported remainder.

## Producer and receiver map

“Current” refers to the producer's observed cut, not persistence of that
state after the call. A portable packet is a historical input with explicit
validation, not a portable currentness guarantee. This inventory covers the
receipt-producing and comparing routes named in #714.

| Input / producer | Supported receiver | Repository, generation and expiry | Scope, completeness, truncation and limitation |
| --- | --- | --- | --- |
| Full task evidence v5; `RepositoryTasks.evidence`, `TaskReceiptsMixin` | `RepositoryChanges.task_delta`, CLI `post-change --previous-evidence`, service `task_post_change_delta`, MCP `post_change` | Receipt repository/task identities, exact **pre-sync** CodeMap generation, provenance/context and packet digest are validated; can cross sessions/processes only on that same valid cut. No wall-clock TTL. | Producer's retrieval bounds and roles; explicit reported-path revisions before/after reconciliation. The original task packet does not inventory all changed paths; `scope=changed-paths-only`. Reacquires task evidence; does not prove unaffected remainder. |
| Encoded initial envelope or one-field reference; `HashmarksMcpSurface._retain_baseline` | MCP `post_change(previous_evidence=...)` only; `_comparison_packet` resolves immutable full packet before native validation | Same surface only, up to 4 distinct baselines. v5 and optional envelope bytes each ≤262,144 encoded bytes; closing or eviction ends retention. Envelope bytes must match exactly. Generation check still applies. | Identical task-delta authority as full v5; neither smaller transport nor receipt lookup widens scope. `view=changes` may retain current v5 for a new reference; normal comparison need not retain it. |
| Decision evidence receipt; `task_receipts.py:_decision_evidence_receipt` | `validate_evidence_context` with provenance; consumer conformance; part of full task packet, not standalone `post_change` input | Hash binds repository, task, CodeMap/identity generation and stale state, selected role anchors, ownership/ambiguity and verification plan. The compact emitted receipt carries only subset of that evidence. No TTL or current requery route by receipt alone. | Bounded producer decision evidence, independently of display budget; selected candidates are not a complete repository/member enumeration. A context digest validates claims, not live files. |
| Source member; `RepositorySource.observe/member` | Library and CLI/MCP `source_observation` member mode (one explicit path), optional literal and line anchors | Exact admitted relative path and member revision; generation/identity-generation and freshness; source packets do not themselves carry a repository identity. Preserve the trusted workspace/endpoint binding externally. No session retention; point-in-time. | Actual observed member bytes/shape/content evidence or unavailable; bounded literal occurrences and line evidence; completeness/truncation separate from freshness. No negative beyond exact qualified scope. |
| Source range; `RepositorySource.range_receipt` | Library, CLI/MCP `source_observation` range, service `source_range_receipt` | Same workspace binding caveat; range identity includes full-member revision, coordinates, full size and selected digest. CLI/MCP reconcile path; service uses explicit sync. No receipt-accepting current comparator. | Half-open exact byte span; whole-member capture is bounded by `max_bytes` (default 1 MiB, max 8 MiB), even for a short range. Observed complete vs unavailable. No repository-negative claim. |
| Source literal scope/multi-literal; ECMAScript and static bindings | Library Source scoped observations; MCP `source_observation` scope/literals (≤32 paths, 1–8 literal strings as appropriate), member/range/ecmascript/bindings require one path. CLI also supports member/range/ecmascript/bindings; service has exact ECMAScript/binding routes. | Same admission/revision and read-cut requirements, no retention. | Scoped exact occurrences/negative coverage or language-specific static facts. Source coverage, return limits, parser coverage, unknown/unsupported and truncation remain separate. A truncated list is not absence. |
| Freshness map; `FreshnessMapMixin` | Library `changes.freshness_map(previous_map=...)` or `views.query` / service query options; CLI/MCP `repository-intelligence-query` / `repository_intelligence_query` freshness facet requests current map (no previous_map selector exposed) | Previous map validates schema, repository, task and map identity over entries. Prior entries compared with reacquired current map; historical generations allowed, not a lease. | Bounded task ownership, impact, verification membership/negative members and cross-repository evidence as requested. Equal evidence identity inherits current entry state, including unknown; missing or changed prior entry may be stale. No independent freshness state or global negative. |
| Snapshot and delta; `RepositoryDeltaMixin` | Library `changes.snapshot/delta`, service query, CLI/MCP intelligence query snapshot/delta (`previous_snapshot` is the native snapshot result, not outer query envelope) | Validates snapshot schema, repository, task and digest; endpoints can span generations. No retention or wall-clock expiry. Delta obtains current bounded snapshot and reports endpoint generation, observer and completeness. | Explicit path set and bounded changed facts; `semantic` is not exhaustive leaf difference; `changes` also carries member revision changes. Dynamic runtime relationships unknown even on complete bounded snapshot. |
| Native binding packet; `RepositoryBindings.observe/delta` | MCP `repository_evidence` observation and `evidence_comparison` bindings; library `bindings.observe/delta/coverage`; MCP coverage request accepts bindings packet and caller change set | Native endpoint packets validated by binding owner, same repository identity, observer identity, definition/observation digests and carried repository source/generation/freshness. Historical comparison valid across generations; no currentness TTL. | Explicit member/line scopes, declared dependencies, requested relationships (separate coverage/limit). “Complete” is explicit-declared-evidence envelope, not proof all members or relationships were observed. Binding delta compares supplied endpoints, does not reobserve either; coverage cannot make caller's change set complete. |
| Binding reacquisition descriptor; `describe_evidence_binding_reacquisition` | Library `validate_reacquisition_descriptor`, `compare_reacquisition_observation(descriptor, reobserved)` only; requery explicit selectors through native binding producer, not an MCP receipt input | Descriptor integrity checks schema, canonical selectors, repository generation, claimed identities and non-strengthening authority. No TTL. The comparison checks the *supplied claims*, not native producer validation, currentness or authenticity. | Selected binding member/lines, dependency paths and relationship options retained. Equal repository/definition/observation claims still return `current_freshness_proven=false`, `negative_evidence_admissible=false`. Native binding delta is separate and validates actual packets. |
| External-observation freshness; `RepositoryDeltaMixin.external_observation_freshness` | Library comparison of supplied external observation and repository generation/scope claims | Repository/generation correspondence, explicit change paths, dependency paths and caller complete-change-set claim. | Only repository correspondence, producer freshness remains unknown. Even equal generations or disjoint caller-declared complete changes do not authenticate external producer evidence. Partial disjoint set remains unknown. |

Use [the retained-reference example](../integration/MCP.md#comparing-against-a-pre-edit-observation).
The default MCP `task_evidence` request supplies an initial envelope. Take
its `source_evidence_identity`, not the initial packet's own identity.
A later `post_change` call supplies the same task and changed paths.
An unrecognized or evicted reference fails as `stale-or-foreign-evidence`.
Malformed requests can fail as `invalid-request`. A mismatched generation
is a continuity failure. The CLI needs the full saved v5 packet.

## Same-session controls

In an isolated two-file Python fixture the owner returned 1 and a second
module returned 2. The task was “change owner behavior”. The equal-size
rewrite changed 1 to 9, and the rename reported both paths. Each comparison
ran through the Python MCP surface in a fresh session with no watcher.
Three trials per case measured medians. Time includes the surface call.
Counts are Python audit events for opening the two original source paths,
not total I/O. The full request came immediately after each comparison on
the warmed surface. This ordering is not a paired latency experiment.

| Reported case | Path result | Delta / full opens | Delta / full ms | Delta / full compact JSON bytes |
| --- | --- | ---: | ---: | ---: |
| Same content | unchanged | 9 / 11 | 11.27 / 7.88 | 376 / 4,217 |
| Equal-size rewrite | changed | 10 / 11 | 12.94 / 7.54 | 544 / 4,217 |
| Delete | removed | 0 / 0 | 8.98 / 4.36 | 2,449 / 3,243 |
| Rename | removed and added | 0 / 0 | 13.26 / 8.09 | 1,627 / 4,221 |
| Edit outside reported scope | reported member unchanged | 9 / 11 | 11.26 / 7.68 | 376 / 4,217 |

Every delta reported `freshness=unknown`. The new name falls outside the
two original paths counted by the audit hook. Zero opens here cannot
prove zero work. The exact changed-path result and the unobserved remainder
must stay distinct. The controls in `tests/test_receipt_current_evidence.py`
also exercise stale references, eviction and outside-scope edits.

## Registered SDK qualification on pinned main

The older five rows above remain historical surface-only measurements; do not
pool them with the new registered SDK samples. The new synthetic public
fixture, all individual rows and exact producer and catalog identities are
in [native-sdk-trials.json](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/receipt-scope-inventory/native-sdk-trials.json).
These evidence and benchmark files are repository-only, not part of the
source distribution. The reproducible driver is
[`benchmarks/receipt_scope_inventory.py`](https://github.com/Hugloss/Hashmarks/blob/main/benchmarks/receipt_scope_inventory.py):

```bash
uv sync --frozen --group test --extra mcp --python 3.11
HASHMARKS_NO_UPDATE_CHECK=1 taskset -c 4,5 .venv/bin/python -m benchmarks.receipt_scope_inventory
```

Choose any two available, disjoint CPUs. The captured Linux run used Python
3.11.18, producer `3b4425543a6d2bb4e38631f0451280713e797d7e`, locked SDK 2.2.0
and affinity 4,5. Host load averages (1/5/15 min) start 1.65, 0.83, 0.33
and end 1.71, 0.87, 0.35. This was a shared host with separate CPU affinity,
not an exclusive machine reservation. Three trials per case (165 measured
calls), distinct disposable fixture/state
directories, three-arm rotation per task case, and explicit source-byte
ground truth. Only synthetic disposable repositories were indexed. A real foreground
`hashmarks map watch` ran only in the watched controls and was stopped afterward.
The measured timing excludes setup, file edits, watch readiness and warmup,
and is in-process registered SDK call wall time, not stdio or model latency.

The audit hook counts Python attempted opens for reading/read-writing the
two fixture members on the current fixture (including the identical foreign
fixture when testing foreign rejection); not total physical reads, stat,
SQLite, native syscalls or subprocess/watcher I/O. Zero opens is not zero
work. The response is actual SDK result serialized with aliases and nulls
excluded, including both text and structured channels; exception bytes are
exception text, not actual error frames. Request bytes are compact JSON
of tool name + arguments, not JSON-RPC framing. Token proxy is
`ceil((request_bytes + sdk_result_or_exception_bytes) / 4)`; it measures
neither model input/output tokenization nor host delivery/deduplication.
Host tokens are explicitly null. The range, binding, snapshot and watched
rows are sequential scope diagnostics, not paired latency comparisons.
The focused native/receipt/freshness/binding/watcher regression selection
passed 206 tests. Two service-socket tests could not create AF_UNIX sockets
(EPERM); both failed identically on the unchanged pinned producer checkout.
This local sandbox limitation does not qualify the IPC routes; standard
repository CI must run those tests on an unrestricted runner.

The task call uses `task="change owner behavior", limit=8, per_role=3,
token_budget=256`. All arms obtain an initial packet in the same kind of
fresh independently warmed surface. Reference uses
`post_change` with `previous_evidence={"source_evidence_identity": ...}`
and `changed_paths=["owner.py"]` with the same token budget. Raw full
reacquisition uses `task_evidence(result_mode="default")` at the matched bounds.
The explicit-refresh arm first runs
`source_observation(paths=["owner.py"])` to reconcile the reported path
and independently verifies its canonical file-domain SHA-256 revision
against written bytes, then full task evidence. Neither full task arm
automatically proves global currentness in the absence of a watcher.
The control edit either rewrites the selected member at equal size (1→9),
edits only other.py, or leaves both alone. The returned task status is
unresolved; selection is not promoted to an owner.

### Task cost and outcome (median of three independent trials)

| Case | Outcome | Source open attempts | Wall ms | Request / result bytes | Token proxy |
| --- | --- | ---: | ---: | ---: | ---: |
| unchanged/reference | reported owner.py unchanged; unknown | 7 | 10.08 | 238 / 900 | 285 |
| unchanged/full | bounded task; unknown | 9 | 10.36 | 135 / 8918 | 2264 |
| unchanged/full-sync (two calls) | scope reobserved; freshness unknown | 10 | 10.77 | 199 / 12360 | 3141 |
| rewrite/reference | reported owner.py changed; unknown | 8 | 13.83 | 238 / 1250 | 372 |
| rewrite/full | bounded task; unknown | 9 | 12.75 | 135 / 8918 | 2264 |
| rewrite/full-sync (two calls) | scope reobserved; freshness unknown | 11 | 14.17 | 199 / 12360 | 3141 |
| outside/reference | reported owner.py unchanged; unknown | 7 | 13.14 | 238 / 900 | 285 |
| outside/full | bounded task; unknown | 9 | 8.45 | 135 / 8918 | 2264 |
| outside/full-sync (two calls) | scope reobserved; freshness unknown | 10 | 9.32 | 199 / 12360 | 3141 |

The reported-path result is correct for all three cases. When the other
file changes, the response does not observe or classify that remainder. Reference requests reduce
the visible request+result bytes and counted source open attempts, but wall
time is not consistently improved (especially outside-scope edit). The
explicit refresh baseline costs two calls; neither comparator has equivalent
qualified currentness for all task evidence. Do not equate the smaller
transport result or the counters with a qualified current-evidence saving.

### Retention, malformed and misbound inputs

| Case | Outcome | Source open attempts | Wall ms | Request / result bytes | Token proxy |
| --- | --- | ---: | ---: | ---: | ---: |
| initial/envelope-retained | accepted, unchanged reported member; unknown | 7 | 10.96 | 2860 / 900 | 940 |
| initial/envelope-tampered | stale-or-foreign-evidence | 0 | 0.37 | 2861 / 283 | 786 |
| unknown-ref | stale-or-foreign-evidence | 0 | 0.37 | 238 / 283 | 131 |
| evicted | stale-or-foreign-evidence | 0 | 0.34 | 238 / 283 | 131 |
| cross-session-reference | stale-or-foreign-evidence | 0 | 0.42 | 238 / 283 | 131 |
| cross-session-full | accepted same repository/state and generation; unknown | 6 | 16.92 | 4351 / 900 | 1313 |
| stale-generation | stale-or-foreign-evidence after source reconciliation | 0 | 2.80 | 238 / 223 | 116 |
| foreign-full | stale-or-foreign-evidence even with identical file text | 0 | 3.57 | 4351 / 215 | 1142 |
| wrong-task | continuity-mismatch | 0 | 2.57 | 244 / 203 | 112 |
| malformed | invalid-request | 0 | 0.42 | 156 / 208 | 91 |
| receipt-only | invalid-request | 0 | 0.27 | 492 / 208 | 175 |
| snapshot/misbound | invalid-request | 0 | 2.14 | 2170 / 196 | 592 |

The evicted case writes four distinct newer task baselines. The cross-session
case closes/reopens a server against the same state and repo; the full v5
packet is saved separately. The foreign case uses identical source content
in a different temporary repository, not a guessed identity. Stale
generation is tested by changing a byte and explicitly reconciling source
before submitting the old reference. A valid but unprovable result is not
a request error: unknown freshness, incomplete literal output and equal
descriptor claims all remain valid evidence with limited authority.

### Scope controls

| Case | Outcome | Source open attempts | Wall ms | Request / result bytes | Token proxy |
| --- | --- | ---: | ---: | ---: | ---: |
| range/unchanged | complete 12 bytes; identity equal, freshness unknown | 1 | 1.88 | 130 / 2062 | 548 |
| range/full-member | complete 44 bytes; freshness unknown | 1 | 1.33 | 130 / 2150 | 570 |
| range/oversize | unavailable, completeness unknown | 0 | 1.37 | 145 / 1378 | 381 |
| literal/truncated | complete scanned source; returned evidence incomplete/truncated | 1 | 2.26 | 117 / 2852 | 743 |
| range/outside-selected-bytes | same selected digest, changed full-member-bound identity; unknown | 3 | 2.78 | 130 / 2062 | 548 |
| binding/before | matching supplied claim, currentness false | 2 | 7.00 | 172 / 3394 | 892 |
| binding/preserved | native packet comparison preserved; carried unknown freshness | 0 | 5.31 | 3234 / 2656 | 1473 |
| binding/requery | observation claim differs after actual edit, currentness false | 0 | 5.60 | 172 / 3394 | 892 |
| binding/delta | native changed binding; carried unknown freshness | 0 | 4.92 | 3234 / 5608 | 2211 |
| freshness | impact, ownership, verification unknown | 6 | 16.02 | 163 / 3156 | 830 |
| snapshot/unchanged | no semantic change, bounded completeness | 9 | 33.84 | 2227 / 3256 | 1371 |
| snapshot/changed | member revision leaf changed; semantic freshness changed | 10 | 41.24 | 2227 / 4274 | 1626 |
| snapshot/changed-reconciled | same newer generation; explicit reconciled revision | 9 | 29.20 | 2227 / 4274 | 1626 |
| watched/range-unchanged | current, complete, same full-member-bound identity | 1 | 1.69 | 130 / 2062 | 548 |
| watched/range-changed | current, complete, changed selected digest/identity | 1 | 1.96 | 130 / 2062 | 548 |
| watched/full-member | current, complete whole member | 1 | 1.39 | 130 / 2150 | 570 |

Source range calls use
`{"paths":["owner.py"],"result_mode":"range","byte_range":{"start_byte":0,"end_byte":12}}`;
the full-member control ends at byte 44. Use `max_bytes=12` to exercise the
whole-member byte-limit rejection. A marker appears twice; one-result
scope mode is deliberately truncated. In the equal-size body edit the
selected header is unchanged but the full member revision changes, so
the range identity changes. The native binding request is
`{"request":{"bindings":[{"binding_id":"owner","evidence":[{"scope":"member","path":"owner.py"}]}],"include_relationships":false}}`.
The descriptor comparison uses the *supplied* packet before/after the actual
native requery, never infers currentness. The two-endpoint
`evidence_comparison(result_mode="bindings", before=..., after=...)`
validates the native packets but even preserving the same packet does not
read fresh source. The snapshot/delta query uses the same task and changed
path and `presentation="none"`; the prior native snapshot is the outer
query's `result`, supplied as `previous_snapshot`. The changed revision appears
in the exact leaf change list and matches the written-file oracle even when
the coarse `semantic` summary only reports freshness change. Reconciliation
does not by itself qualify global freshness.

## Smallest eligible current scope and remaining boundary

An explicitly admitted byte range in **one known repository member** is
eligible for an end-to-end point-in-time comparison via one supported
requery. With a native watcher providing valid generation continuity,
re-request the saved exact coordinates through the existing Source route,
then check the trusted repository binding, path, exact coordinates,
`availability=observed`, `freshness=current`, `completeness=complete`,
`truncation=complete` and corresponding generation evidence. Compare prior
and new full-member-bound observation identities; both were current,
complete and independently observed within the tested same-server bound
workspace. In three real watched trials an unchanged requery matched and
a source edit changed the digest/identity; range and whole-member requery
each recorded one Python source open. Whole-member revision and range
digest answer distinct questions: equal selected bytes with a different
member revision are not an unchanged receipt. A watcher lease loss/old
heartbeat or generation race removes current qualification (the existing
DecisionScope and WatchContinuityRecord own this authority). No timestamp
on a portable receipt can grant it. The exact source result is bounded to
this member/range, not a task, repository, unreported changed path or
external relationship set.

**No new one-call receipt comparison contract is qualified by this
inventory.** The above is a supported one-call *reacquisition* and
consumer comparison; a range receipt lacks standalone repository identity,
and no existing Source receiver accepts a saved receipt to compare in the
producer. It reads the **whole member** for the selected range's revision
and therefore has no demonstrated source-read saving. For a portable
native current-evidence comparator, the precise missing observation is
a validated prior repository-bound exact member/range plus a freshly
fenced same-scope observation and explicit unavailable/unknown remainder
on mismatch or incomplete continuity. The existing `RepositorySource`
owns the byte/revision observation; `DecisionScope`/index generation
continuity owns freshness; a native binding delta owns comparison of
qualified binding endpoints if that alternative is pursued. Neither
retained MCP history nor the descriptor comparison may become a new
authority. Do not extend task evidence or repository-wide coverage based
on this smallest scope.

### Cost criteria for a future #696 extension (before sizing)

1. Fix the exact same named eligible scope, producer identity, repository
   binding, coordinate and budget controls in both reference and full
   reacquisition arms; preregister changed/unchanged, rewrite, missing,
   outside-scope, misbound/evicted, watcher-loss and mixed-generation
   controls. No false certainty; one supported external request must
   produce equal or better scope-qualified correctness, with complete
   current evidence for every claimed unchanged element and explicit
   unknown for incomplete remainder.
2. On two CPUs against independently warmed full reacquisition of the
   same scope, require strictly fewer total observed source read attempts,
   no increase in median wall time over repeated paired trials (and
   investigate any tail regression), and strictly smaller total
   request+response bytes including any fallback calls. Count actual
   reads/bytes at the producer as well as Python open attempts; account
   for background watcher maintenance and explicit refresh separately.
   If a one-member comparator must read the same member to establish
   revision, a smaller response alone is not enough.
3. Separately require strictly fewer actual delivered model tokens
   including follow-ups at equal correctness under the frozen host
   study. The coarse byte proxy above is only a diagnostic; no threshold
   of real tokens is inferred from it. Keep failed, stale and incomplete
   controls in denominators. A missing measurement blocks acceptance,
   not authorization to relax the criteria.

This bounded inventory is complete independently of implementing such a
comparator. Keep #696 unestimated until the eligible scope, paired cost
protocol and missing native observation are independently reviewed; the
present data do not establish the proposed cost gate.

The follow-up [receipt cost feasibility qualification](RECEIPT_COST_FEASIBILITY.md)
measures the current native member and range routes, preserves the negative
cost result, and keeps #696 open.
