# Hashmarks 0.38.0 navigation review

The most useful finding came from opening the profile's own follow-up view.
Four production targets hit the 64-call bound. In all four, one-hop structural
locality counted an extra unresolved call. Two other targets had incomplete
caller searches with no warning in the profile. The repairs preserve the
observations and make those limits visible consistently.

## What the release observed

I ran the [published wheel](https://github.com/Hugloss/Hashmarks/releases/tag/v0.38.0)
on the working checkout and on a clean export of
[the same commit](https://github.com/Hugloss/Hashmarks/tree/813e6b5182cbbddf27c17c39fba9a4e151f2680d).
The table uses the clean export. Context counts each source line once across
the selected declarations and resolved direct callees.

| Scope | Selected / eligible | Context lines / files | Files compared | Exact body groups | Shape groups | Default groups |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Root | 5 / 13,371 | 2,919 / 16 | 256, partial | 12 | 14 | 171 |
| `hashmarks` | 16 / 4,712 | 5,140 / 22 | 280 | 15 | 17 | 207 |
| `hashmarks/codemap` | 16 / 3,501 | 4,363 / 27 | 190 | 6 | 9 | 134 |
| Three navigation entry points | 3 / 3 | 284 / 4 | 3 | 0 | 0 | 10 |

The wider runs reached the end of their file samples with zero skipped files.
The 512-node limit still excluded 26 production bodies and 20 CodeMap bodies.
The three entry points all reached the reference bound. Their zero direct test
counts cannot establish missing tests. The public Python entry point followed
its local import into the implementation, retaining the
[earlier repair](NAVIGATION_PROFILE_SELF_DOGFOOD_FIXES.md).

## What changed

### Reading a limited target

At depth one with identical bounds, the released detail view included a
`call-limit-reached` marker in its count. The profile already excluded it.
Both views now use the same counting rule. The diagnostic remains in detail.

| Target | Released profile | Released detail | Repaired detail |
| --- | ---: | ---: | ---: |
| `maven_dependency_observation` | 2 | 3 | 2 |
| `uv_lock_dependency_observation` | 0 | 1 | 0 |
| `_dependency_resolution_delta_v3` | 2 | 3 | 2 |
| `_task_evidence_candidate_verifiers` | 3 | 4 | 3 |

Increasing the limit to 1,024 uncovered a real unresolved call to
`add_python_distribution_metadata` in the uv adapter. At 64 the observer had
yet to reach it. This is why the cutoff must stay visible even when the count
is zero.

The reverse lookup for `build_server` returned three unresolved caller
candidates. One search was incomplete. All eleven unresolved caller searches
for `WorkspaceMapStore.__init__` were incomplete. Both reference queries were
complete within their own bound. The profile now marks `[limited: candidates]`
independently of `refs` for incoming and outgoing searches.

### Keeping the sample tied to repository source

On the development checkout the first sampled path was
`.ruff-venv/bin/activate_this.py`. The clean export started at
`benchmarks/__init__.py`. The checkout had 13,377 eligible callables and its
256-file preview stopped at `hashmarks/identity.py` instead of
`hashmarks/ipc_boundary.py`. Local tooling could displace repository evidence.

Discovery now recognizes nested Python environments by their config file and
scripts directory. The scope change also invalidates older admission metadata.
Small fixtures cover both directory layouts, direct reads, reopening the map
and adding or removing either marker. Removing the marker must restore
packaging-derived import names. A sibling such as `tools-copy.py` in the same
update must not hide the `tools/` descendants from incremental reconciliation.

### Reading overlap outside the CLI

The released Python reader dropped the family and offset from the second
wide page of both defaults and symbol names. Each now retains group offset
32. The reader also preserves the file sample and exclusions, including on
sibling families that report totals only. The target reader retains the
original measurement bounds. These copies perform no new source observation.

Two small controls exposed further gaps. The table now distinguishes invalid
symbol locations from skipped files using the change from
[PR #586](https://github.com/Hugloss/Hashmarks/pull/586). Chained assignments
such as `LIMIT = OTHER = 2` now contribute both direct names. Previously a
second `LIMIT` assignment could disappear and leave a misleading
`matching-literals` group. Unpacked names still receive no inferred value.

## Initial review decisions

| Candidate | Responsibility decision and evidence |
| --- | --- |
| MCP registration | **KEEP COHESIVE**. The 203-line `build_server` reaches 1,471 lines across four files. The `HashmarksMcpSurface` class alone contributes 827 lines. Inspect the constructor and registration functions separately before proposing a split. |
| Navigation overlap | **KEEP COHESIVE**. The 156-line entry point reaches 488 lines. Both `OverlapProjection` constructor sites remain unresolved and the reference query stays incomplete even at 1,024. The first useful follow-up is a smaller binding fixture that distinguishes unproven construction from a missed import. |
| Matching bodies | **KEEP COHESIVE**. The two task verification wrappers already delegate to the same selection owner. The two offline readers share a short identity-field check but have different input requirements. Neither match demonstrated conflicting authority. |

The first repair replayed all four scopes against the same frozen input.
Selection, context summaries and overlap groups stayed identical. Only the two
production rows above changed their candidate warning. Eight one-hop detail
checks matched the corresponding profile dimensions. The broader-bound checks
retained the original edges and diagnostics. Implementation, packet and cursor
identities can change with observer bytes.

## Follow-up on call identity and reference coverage

The second review isolated two different reasons for the incomplete view of
`navigation_overlap`. A three-file reduction still lost both constructor calls
even with a complete reverse search. Conversely, fixing the constructor calls
left an unresolved import in the full repository.

### A local dictionary could invalidate unrelated calls

In `navigation_overlap_projection.py::_prefix`, one branch uses a supplied
mapping and the other creates a dictionary and writes `identities[key]` in a
loop. The binding observer treated that write as a possible mutation of any
imported member. This withdrew evidence for the dataclass decorator and a
separate function in the same file.

The Python scope owner now qualifies a direct dictionary display for uses
inside its own branch. Rebinding in the statement, including a loop body,
prevents that proof. Tests also cover deferred reads, writes after a join,
edits and reopening the same durable state. The proof leaves the scope's
general binding and the existing import and mutation limits intact.

| Frozen target | Released context lines | Follow-up context lines | Change in evidence |
| --- | ---: | ---: | --- |
| `navigation_overlap` | 488 | 547 | Both constructor sites reach the same 59-line `OverlapProjection` declaration. Its reverse view identifies one distinct caller. |
| `navigation_profile` in `codemap/navigation_profile.py` | 154 | 165 | The call to `parse_overlap_cursor` reaches its 11-line declaration. |
| `build_server` | 1,471 | 1,471 | One incoming search was reported as bounded. The subsequent replay below corrects that interpretation. |
| `WorkspaceMapStore.__init__` | 242 | 242 | Eleven incoming searches still hit the candidate bound. |

On the identical release export, the root sample still covered 2,919 lines.
Production and CodeMap each gained the same 59 lines, reaching 5,199 and
4,422 respectively. The three navigation entry points reached 295 lines.
Selection, related test files and overlap membership stayed stable. The
constructor evidence establishes the class declaration only.

### More rows cannot resolve every alias

The reverse lookup saw 16 rows for the spelling `navigation_overlap`.
Fourteen files included an unresolved import, for example
`from hashmarks.codemap import navigation_overlap`. A package member and a
function defined inside a same-named submodule do not automatically share an
identity. The search therefore retained `alias-unresolved` at both 256 and
1,024 rows. The three public entry points shared 271 initial rows for
`navigation_profile`. At 256 they reported both `reference-limit` and
`alias-unresolved`. At 1,024 only `alias-unresolved` remained.

The reverse search now probes one additional row without disclosing it.
Controls at 255/256/257 and 1,023/1,024/1,025 distinguish an exact fit from
overflow. Separate controls exercise 16/17 import occurrences, eight/nine
hops, competing imports and unavailable bindings. Non-Python targets now
apply the same visibility check before exposing caller locations. The
[navigation contract](../reference/STRUCTURAL_LOCALITY.md#navigation-profiles)
describes the six reason codes.

### Upgrade and responsibility checks

For both synthetic `bin` and `Scripts` layouts on Linux, the published
wheel indexed 11 files including four environment members. The candidate
reopened that state and synchronized only an unrelated file. Before any
navigation request, its seven paths, module names, import roots and
fingerprint matched a fresh candidate map. The next partial sync discovered
one file. Template and symlink controls remained visible.

Separate one-hop reads measured five lines for
`HashmarksMcpSurface.__init__` and 57 for `_register_navigation_profile_tool`.
The constructor had one unresolved call. These results support keeping the
registration owner cohesive. The observer changes make additional repository
evidence available without changing the responsibility of the reviewed code.

## Correction after PR #587

The [merged input](https://github.com/Hugloss/Hashmarks/commit/b060a1afcd3f0598eb0c9c5f9da77e27ed947eb6)
exposed a distinction the first report missed. In
`tests/test_mcp_surface.py`, the call to `mcp_server.build_server` had a
single same-named candidate. The imported receiver remained unqualified.
The earlier observer used one flag for both incomplete qualification and
truncation, so it reported a cutoff. The replay removes that warning while
retaining all three unresolved caller observations for `build_server`.
The eleven clipped caller searches for `WorkspaceMapStore.__init__` still
report truncation. Controls at 1, 64 and 65 candidates exercise both directions.

Small package fixtures also reproduced false exact callers when a loaded
submodule and a package function had the same name. The fixes qualify
explicit loads and parent publications in the existing Python import owner.
The unresolved aliases in the Hashmarks package still do not supply exact
callers. Separate sibling-file controls cover a locality selector that
previously lost a leading space and a pair of MCP changed paths that could
collapse to a single file.

## Overlap review after PR #588

The [frozen source](https://github.com/Hugloss/Hashmarks/commit/f38c03f23288ce75679c304e6c48f89fe621d544)
contained 280 production Python files. The wide production profile returned
15 exact body groups and 17 normalized shapes. Following every default group
and site cursor took 58 pages including the first. The 207 groups contained
1,121 sites. Of those groups, 85 had matching literals, 38 had different
literals and 84 included an unevaluated expression.

| Lead | Decision and evidence |
| --- | --- |
| Matching identity checks in offline readers | **KEEP COHESIVE**. The private checks accept the same field shape. Their surrounding readers validate different packet requirements. |
| Different defaults | **KEEP COHESIVE**. The 4, 6 and 12 row limits for `impact_limit_per_surface` bound different observations. The two `MAX_PACKET_BYTES` constants bound dependency verification and repository declarations separately. Matching names alone cannot determine a shared limit. |
| Tool and query selection in the MCP contract and server | **REFACTOR INTERNALLY**. Both consumers express the same projection. Reading a mutable selection twice allowed instructions to disagree with the exposed catalog. The existing contract now supplies one validated selection. The Python launch helper also rejects an empty selection that previously dropped every restriction. |

Two small controls exposed gaps in overlap itself. A conditional assignment
could disappear from a group and leave a misleading `matching-literals`
result. Swapping the indexed occurrence labels of two functions could send
a reader to the wrong body. The observer now includes both branch sites and
withholds a conflicting selector while retaining the source location.

The transport review also found that trimming a literal or verification path
could change the evidence returned. In a separate three-file fixture a
member-only read followed by a reopened task query missed an existing test
and claimed complete coverage. A standalone task now discovers the remaining
files first. A read pinned to the partial generation keeps its uncertainty.

## Pagination after PR #589

The largest cost of paging through repeated defaults was rechecking the
Git-backed index. On a clean checkout of
[`8b25572`](https://github.com/Hugloss/Hashmarks/commit/91a80624a80e499f820474ed3b6f937007ff8751),
the 57 continuations took **114.09 seconds before and 20.94 seconds after**
the change. An export of the same files took 21.77 and 18.08 seconds.
The export bypasses Git base snapshots, so it cannot reproduce the largest
cost on its own.

### Measurements

Each cell gives elapsed seconds followed by process CPU seconds. The first
profile follows a separate empty-index sync. Warm and continuation rows
show medians. The total sums only the 57 timed continuation calls.

| Operation | Git before | Git after | Export before | Export after |
| --- | ---: | ---: | ---: | ---: |
| Initial index | 40.389 / 40.201 | 41.078 / 41.061 | 40.666 / 40.637 | 41.264 / 41.235 |
| First profile | 14.968 / 14.791 | 14.192 / 14.178 | 10.252 / 10.247 | 11.028 / 10.993 |
| Warm profile, five calls | 1.901 / 1.892 | 0.341 / 0.331 | 0.381 / 0.378 | 0.314 / 0.307 |
| Group continuation, six calls | 1.994 / 1.982 | 0.336 / 0.326 | 0.381 / 0.378 | 0.302 / 0.300 |
| Site continuation, 51 calls | 2.001 / 1.991 | 0.339 / 0.328 | 0.378 / 0.376 | 0.307 / 0.302 |
| All continuations | 114.086 / 113.460 | 20.937 / 20.097 | 21.773 / 21.654 | 18.077 / 17.757 |
| First profile after reopening | 13.731 / 13.716 | 18.199 / 18.167 | 8.893 / 8.889 | 10.683 / 10.527 |

These are local observations from one complete pass per observer and corpus
on CPython 3.14.8 with two-CPU affinity. Each pass had separate state and
artifact databases. Other tests shared the host during the last candidate
pages and reopen. Initial indexing and reopen both took longer in this pass.
The warm measurements describe a long-lived CodeMap. A separate CLI process
cannot reuse its in-memory observations.

### Evidence and implementation

The diagnostic profile of one Git continuation attributed 3.845 of 4.087
instrumented CPU seconds to synchronization. It reconstructed over a million
lexical records even though the workspace already had the relevant rows.
After the repair synchronization took 0.660 of 0.855 instrumented CPU seconds.
These diagnostics include profiler overhead and are excluded from the table.

- **REFACTOR INTERNALLY.** Git and ordinary discovery now use the same
  batched digest and workspace checks. Clean snapshot publication reads the
  required columns together. The existing bounded artifact store can retain
  just the identity fields for a workspace hit. A new row still needs a full
  decode. Re-deriving the key before accepting a cached artifact also prevents
  a mismatched payload from supplying declarations in a second workspace map.
- Discovery computes the relative directory prefix once and continues to
  check each member for changes to ancestor markers. Coverage restricts
  symbol and edge counts to the selected paths using existing SQLite indexes.
- Every call still synchronizes, revalidates source bytes and checks cursor
  bindings. The 2,048-entry limit, default 64 Mi-character payload budget and
  SQLite invalidation rules are unchanged. A zero budget disables retention.

To repeat the full sweep, use the Python API on a single CodeMap with
`path="hashmarks"`, `limit=16`, `overlap=True`, `overlap_file_limit=1024`
and `overlap_preview="wide"`. Follow every `python_defaults` group cursor
and then each group's site cursors using the same options. Generate fresh
cursors with each observer. The [paired benchmark](NAVIGATION_PROFILE_E2E_BENCHMARK_20261214.md)
also measures the default preview and a bounded sample of other continuations.

Across both inputs all 132 timed profile packets matched after removing
only the producer implementation identity, packet identity and cursor
prefix. Each packet identity was checked separately. Both observers returned
the same 207 groups and 1,121 sites, including the same sampled range,
coverage warnings, target details and continuation offsets.

## First request and reopen after PR #590

The [next frozen checkout](https://github.com/Hugloss/Hashmarks/commit/4bab3d9999f81bc717b0417e8d3b0f47276b08ea)
separates three costs. The initial sync builds the map. The first request
can use those rows but has no navigation observations yet. Reopening in a
fresh Python process keeps the map and loses process-local observations.
Both profile requests include their own sync and source checks.

The table gives elapsed seconds followed by process CPU seconds for one
complete pass per version and input on CPython 3.14.8. The request used
the same wide production scope and bounds as the pagination review above.
All runs used two-CPU affinity, separate external state and artifact
databases, and a shared host with variable load.

| Operation | Git before | Git after | Export before | Export after |
| --- | ---: | ---: | ---: | ---: |
| Initial sync | 41.596 / 41.366 | 51.573 / 51.319 | 41.159 / 41.095 | 46.429 / 46.194 |
| First profile | 14.106 / 13.921 | 11.784 / 11.610 | 10.185 / 10.169 | 9.596 / 9.575 |
| Fresh process, same index | 14.164 / 13.976 | 11.722 / 11.544 | 10.166 / 10.148 | 9.659 / 9.654 |
| Warm profile, median of three | 0.509 / 0.338 | 0.501 / 0.332 | 0.299 / 0.297 | 0.295 / 0.293 |

Two further Git comparisons swapped CPU sets between observers. The first
profile fell from 14.72 to 11.58 seconds and from 15.15 to 13.01 seconds.
Reopening fell from 14.57 to 11.74 seconds and from 14.59 to 12.49 seconds.
The initial sync took 43.27 versus 41.85 seconds in one pair and 42.31
versus 43.71 seconds in the other. The results support an improvement for
requests on an indexed repository. Initial indexing remains variable.

The total command cost also includes startup and JSON output. Sixteen
fresh CLI processes reopened maps built by the merged version. Two pairs
of CPU sets alternated observer order. The median of four launches per
command and version went from 16.80 to 15.16 seconds for the production
profile and from 10.66 to 9.73 seconds for the default command.

### What changed

**REFACTOR INTERNALLY.** The observer keeps the existing source, parser,
artifact and scope owners. Separate CPU profiles identified three repeated
costs. Instrumented timings are excluded from the table.

- A current workspace row needs the shared artifact's identity fields.
  The decoder still checks the payload and converts every required field.
  For this read it skips constructing individual lexical and edge records.
  Publication still requires a full artifact. Malformed input tests compare
  the errors and verify that no result enters the cache.
- Within one stable Python tree, callers can reuse the complete set of names
  written in a function. A positive match can stop early, so it cannot
  populate that set. Parameter, enclosing-scope and duplicate declaration
  checks still apply. A local probe no longer needs to walk unrelated module
  expressions just to share the export index.
- Body comparison stops when it observes the first node beyond the existing
  limit. A list with 4,096 elements now visits 510 of them when the module,
  return and list already occupy three slots. The 513th node establishes
  overflow. All 4,738 production bodies returned identical observations,
  including the private exact and normalized keys.

### Comparison controls

Each pass compared a first request, three replays, six default-group pages
and three site pages, then repeated those steps in a fresh interpreter.
The first wide preview had no site cursor. Following the group pages exposed
23 groups with site continuations. Every one of the 52 matched request pairs
agreed on all fields except the implementation identity, packet identity and
cursor prefix. The observer checked each packet identity separately. Within
each version the first and reopened packets matched exactly.

## Cold indexing after PR #591

On the [frozen Hashmarks checkout](https://github.com/Hugloss/Hashmarks/commit/9036f277228ad6a64d6136f7d80a934008b84f1a),
median time to build a new CodeMap fell from **39.38 to 31.57 seconds**
across four paired trials. All eight maps contained the same 3,034,117
lexical occurrences. The unchanged refresh remained near 2.16 seconds.

Each trial started a new CPython 3.14.8 process with SQLite 3.53.1 and
empty, separate state, artifact and Git base directories. Each pair ran
concurrently on two disjoint CPU sets, swapping sets on each round.
Timers surrounded the first full `CodeMap.index.sync()` and a second
unchanged sync in that process. The filesystem cache was left alone.
These are local measurements on one shared host.

| Median over four trials | Merged | Candidate |
| --- | ---: | ---: |
| Cold elapsed | 39.382 s | 31.574 s |
| Cold process CPU | 39.209 s | 31.401 s |
| Unchanged refresh elapsed | 2.161 s | 2.151 s |
| Unchanged refresh process CPU | 1.993 s | 1.982 s |
| Workspace database and WAL bytes reported during cold sync | 621,930,488 | 611,090,768 |

### Where the time went

Separate diagnostic runs timed operations inside one sync. Parsing includes
lexical extraction. Workspace publication includes deriving the nodes and
writing the lexical rows. Those nested timings overlap.

| Instrumented operation | Merged | Candidate |
| --- | ---: | ---: |
| Parse 1,578 distinct artifacts | 12.60 s | 8.97 s |
| Extract lexical records within parsing | 7.11 s | 3.57 s |
| Store shared artifacts | 2.91 s | 2.84 s |
| Publish 1,646 file projections | 24.89 s | 19.33 s |
| Derive node identities within publication | 2.63 s | 2.56 s |
| Insert lexical rows within publication | 18.74 s | 12.55 s |

**REFACTOR INTERNALLY.** Two existing owners account for the improvement.
The lexical producer splits repeated spellings once per file. Case matters
for word boundaries, so the lookup uses the original spelling. It keeps
at most 2,048 spellings of up to 256 characters each. All other identifiers
still receive the ordinary normalization. Each line retains its own set
of terms in sorted order.

The workspace store sorts only the temporary SQL parameter list by token,
the leading column of the existing primary key. This groups nearby writes
while retaining the original order of equal tokens. Artifact and derived
identity construction still use source order. The SQLite schema, page cache,
transaction boundaries and duplicate-key behavior are unchanged.

### Evidence checks

The eight trial maps matched on the schema, file rows, 15,764 symbols,
174,076 edges, all lexical rows, 8,230 derived nodes, 1,578 serialized
artifact payloads and the Git base snapshot. Each refresh reused all 1,646
files and wrote zero file projections. A separate comparison of ordered
per-file lexical records produced the same digest on every pass.

On independent maps the two observers returned identical results for ten
searches and three task action maps. Thirteen wide navigation requests
matched after excluding the producer implementation identity, packet
identity and cursor prefix. Packet hashes were checked separately.
An incremental fixture covered a same-size edit, rename, deletion and
restoration. Fresh and incremental maps agreed on stored facts. Comparing
search scores also required supplying the same recently changed paths to
both maps, since those paths contribute to existing retrieval ranking.

## Ownership follow-up after PR #592

The [frozen checkout](https://github.com/Hugloss/Hashmarks/commit/d238c5b247c1ce2c90e3d2fcd04ade40b91f02ef)
reproduced the same misleading reason for two different tasks. In each case
`find` returned the requested declaration first. The task action map nominated
the same declaration with or without the explicit file path. Both maps
reported `unresolved-qualified-import-identity`, although no unresolved test
imports contributed to either result.

| Selected declaration | Uncertainty in the bounded observation | Corrected reason |
| --- | --- | --- |
| `WorkspaceMapStore.set_file` | Eleven distinct direct call sites across four test files use receivers such as `store` and `index.store`. The receiver type is unproven. | `unresolved-direct-reference-identity` |
| `lexical_records` | The direct test in `tests/test_lexical_record_reuse.py` is qualified. The indirect scan through `verification_assets.py` encountered 37 distinct unresolved test-domain sites for `_AssetConsumers.add` and `_AssetConsumers.scope` across 20 paths. | `unresolved-indirect-reference-identity` |

These are observed sites after deduplicating repeated reads of the same
endpoint, path, source, target, kind and line. The indirect observation is
file-scoped. A call such as `seen.add(...)` does not prove a call to
`_AssetConsumers.add` or to `lexical_records`. The lexical and indirect
search limits remain visible. Both tasks retain their nominated edit and
require discrimination. Neither supplies an admitted edit or a unique
verifier merely because the caller named an exact path.

### Smaller controls

- Adding a second file with a resolved import could erase uncertainty about
  an unresolved import in the first test. In one case this manufactured
  a unique verifier. Resolution now stays with its referring path and
  imported target. Calls on the same line can have different lexical
  bindings. A qualified use and a shadowed use retain their separate facts.
- A class re-export could conceal a valid method reference. The existing
  bounded class-origin walk now supplies the alias witnesses. The declared
  member and indexed occurrence must also agree. Conditional, replaced,
  inherited-only or shadowed members remain uncertain. A warm change to
  the re-export and its restoration agreed with freshly built maps.

**Observer ownership (OBSERVER).** The new
[`verifier_identity_ambiguity_sources` qualifier](../reference/API_STABILITY.md)
reports the kinds of unresolved repository evidence seen before disclosure.
The existing verification observation owns the fact. The task projection
explains its existing discrimination result. Consumers still decide how
to investigate it and whether to run any test.

## Verification reference retention after PR #593

The two ownership probes exposed a memory cost on repeated task-evidence
requests. The verifier cache keyed each result on the tree object and the
full source, among other inputs. After parser eviction, reading unchanged
bytes produced a different tree and a cache miss. A weak-reference probe
showed that both trees and their declarations survived until the reference
cache was cleared.

The comparison used a [frozen checkout of #593](https://github.com/Hugloss/Hashmarks/commit/1492d167af80e288b88a39622adf452bfc4d2199)
and CPython 3.14.8 on Linux. Build the map once on that revision, close it
and give each process an independent copy of the same generation. In one
CodeMap session call `cm.tasks.evidence` twice per declaration, in table
order, using `Change <declaration> in <path> to preserve lexical entries`.
The paths are `hashmarks/codemap/repository_index_store.py` and
`hashmarks/codemap/python_ast.py`, respectively.

| Request | #593 seconds | Updated seconds | #593 peak MiB | Updated peak MiB |
| --- | ---: | ---: | ---: | ---: |
| `WorkspaceMapStore.set_file` | 16.62 | 11.17 | 587.7 | 136.6 |
| Repeat | 18.42 | 5.79 | 1,095.7 | 136.6 |
| `lexical_records` | 20.20 | 6.50 | 1,661.3 | 141.4 |
| Repeat | 18.27 | 5.48 | 2,223.7 | 144.3 |

Values are medians of two fresh processes per version. Times are per
request and exclude index construction. Memory is the process high-water
mark through each request. Total request time fell from 73.51 to 28.94
seconds. These are local observations on this pair of tasks.

The verifier cache now shares the existing Python binding key for exact
source bytes, grammar and node limit. It also distinguishes typing modes.
Only immutable reference facts survive parser eviction. The cache keeps
up to 1,024 entries. Members over 128 KiB and snapshots without an exact
key bypass this cache and still receive full analysis. The size threshold
applies to input bytes, so it places no fixed ceiling on RSS.

Each four-request run went from 6 hits and 2,882 misses to 2,242 hits and
638 misses. A separate instrumented run accounted for the other eight
lookups per four requests. They all bypassed retention for a 132,058-byte
member. After twelve requests that run still held 638 entries and peaked
at 147.7 MiB. A separate scan of 2,048 distinct tiny modules filled the
cache, reproduced the first result after eviction and released every
tracked tree when the parser cache was cleared.

Both producers' evidence contexts and packet digests validated. Rebinding
the original context to the updated producer and recomputing the enclosing
packet digest yielded identical full packets. CLI and MCP agreed, including
the ambiguity reasons in the initial MCP projection. The two probes still
report distinct direct and indirect uncertainty. Nine controls also agreed
across import changes, shadowing, re-exports and restoration.

The verifier still obtains a current syntax snapshot before looking up
the reference facts. In a separate timed diagnostic, the two repeats
made 726 and 714 calls to `parse_python_ast` inside verifier reads.
Those calls used 3.50 of 6.29 and 3.86 of 6.00 CPU seconds respectively.
Both repeats had zero reference cache misses. Any further reuse still
needs to prove current source, grammar and repository qualification.

## Repeated Python parsing after PR #594

On the [merged checkout](https://github.com/Hugloss/Hashmarks/commit/d83a25361afbe07cd4a1b53f899a9a89dc6544a8)
the verifier often built a fresh Python tree just to discover that it
already had the immutable reference facts. The stable file read now
supplies the exact byte digest and grammar before tree construction. A
miss parses that same input. Eager callers still receive a parsed snapshot
or a syntax or encoding error.

The four requests above ran on independent copies of one closed index
of the 1,652-file checkout. Times are medians of two fresh Linux processes
per version on CPython 3.14.8. A separate diagnostic counted native
`ast.parse` calls inside the verifier's reference lookup on the same inputs.

| Request | #594 seconds | Updated seconds | #594 parses | Updated parses |
| --- | ---: | ---: | ---: | ---: |
| `WorkspaceMapStore.set_file` | 11.53 | 9.98 | 725 | 521 |
| Repeat | 6.10 | 2.60 | 725 | 1 |
| `lexical_records` | 7.00 | 3.57 | 714 | 122 |
| Repeat | 5.82 | 2.06 | 714 | 0 |

Total request time fell from 30.45 to 18.22 seconds. Median peak RSS
fell from 144.2 to 132.1 MiB. Both versions performed 2,884 verifier
file reads and 5,776 metadata checks. Each recorded 2,244 reference hits
and 640 misses. The existing 128 KiB retention threshold still excluded
eight lookups. The single native parse on the first repeat came from a
file above that threshold. These measurements describe this workload.

The full packets matched after validating each producer's context and
packet digest, then recomputing those two identities for the changed
implementation. CLI and MCP agreed on both tasks. All nine qualification
controls matched. Tests also cover a grammar change during a read with
warm facts, a change during parsing, invalid replacements and local typing
shadowing. No cached reference can turn a failed observation into a
qualified absence.

## Pytest configuration parsing after PR #595

The [merged checkout](https://github.com/Hugloss/Hashmarks/commit/65550d4260d0d9b9f827d39b80e481172c281e49)
parsed the same 4,316-byte `pyproject.toml` on every verification lookup.
The verifier now shares the parsed table across both interpretations.
Nomination checks for `[tool.pytest.ini_options]`. Selection can also
observe `[tool.pytest]`. A native table alone still cannot raise nomination
confidence.

The four requests above ran against independent copies of one closed index
of the 1,653-file checkout. Times are medians of three fresh Linux processes
per version on CPython 3.14.8. A separate diagnostic counted `tomllib.loads`
calls inside the verifier's pytest manifest lookup.

| Request | #595 seconds | Updated seconds | #595 parses | Updated parses |
| --- | ---: | ---: | ---: | ---: |
| `WorkspaceMapStore.set_file` | 10.50 | 9.93 | 832 | 1 |
| Repeat | 2.69 | 2.19 | 832 | 0 |
| `lexical_records` | 3.73 | 3.23 | 726 | 0 |
| Repeat | 2.15 | 1.67 | 726 | 0 |

Median total request time fell from 19.08 to 17.03 seconds. The two
repeats together fell from 4.84 to 3.85 seconds. Totals use the sum within
each process before taking the median. Median peak RSS was 130.8 MiB for
both versions. The diagnostic recorded the same 3,116 mode-specific
lookups and the same 20,242 supporting member checks by path. These
measurements apply to this task pair.

The process cache holds at most 16 exact byte keys of at most 64 KiB each
and their extracted pytest tables. Larger admitted members bypass retention.
Each caller gets independent option values. For valid dotted keys too deep
to copy, a fresh parse supplies those values. Invalid input still leaves
configuration unqualified.

After validating both producers' evidence contexts and packet digests,
recomputing the two producer-dependent identities reproduced every field
of both task packets. CLI and MCP agreed. Fifteen configuration cases
matched across producers, repeated reads and fresh indexes. They covered
same-size replacement with restored timestamps, malformed and mixed
tables, nearer configuration, restoration, removal and a larger manifest.
The nine import and verifier controls also matched.

## Missing configuration paths after PR #596

On the [merged checkout](https://github.com/Hugloss/Hashmarks/commit/f7321eff51781efa9a3414cd424c720f9325a333)
the two repeat requests checked 4,064 and 3,429 missing supporting members,
respectively, across 15 distinct paths each. Reusing an earlier absence
could hide a nearer configuration file or a dangling symlink. The change
instead reuses normalized spellings and the lexical paths of parent
directories. A fresh leaf check avoids looking for `.git` and `pyvenv.cfg`
under a missing entry or regular file. Source still checks each ancestor
and leaf for symlinks and qualifies the member before reporting absence.

The four requests above used independent copies of one closed index of
the 1,654-file checkout. Times are medians of three fresh Linux processes
per version on CPython 3.14.8. Each total uses the sum within a process
before taking the median.

| Workload | #596 | Updated |
| --- | ---: | ---: |
| All four requests | 16.95 s | 15.28 s |
| Two repeat requests | 3.81 s | 3.11 s |
| Peak RSS | 130.9 MiB | 131.5 MiB |

A separate diagnostic counted Python calls inside supporting member
lookups that returned `known-absent`. Across all four requests, calls to
`os.stat` and `os.lstat` combined fell from 97,964 to 78,694, including
the new leaf checks. The number of marker probes fell from 65,320 to
26,780. Both versions performed the same 14,986 lookups, 19,270 admission
checks and 2,142 reconciliation checks. Every path count and observation
state matched. These measurements apply to the observed tasks.

The process retains up to 512 normalized input spellings of at most
1,024 characters. It also retains up to 256 parent chains of at most 16
components, keyed by exact workspace and parent spellings totaling at
most 1,024 characters. Longer or deeper paths still receive full checks.
Neither cache stores policy decisions, file status or absence.

Both producers' evidence contexts and packet digests validated. Rebinding
the original context and enclosing digest to the updated producer reproduced
every field. CLI and MCP agreed. The configuration and verifier controls
also matched, including new files, symlinks, inaccessible parents, policy
changes, nested checkouts and Python environments. An identical task
requested twice inside one explicit read session still shares the original
action map. A new task or a new session observed a newly introduced
dangling configuration link and withdrew the prior import context.

## Task verification freshness after PR #597

The [merged checkout](https://github.com/Hugloss/Hashmarks/commit/f15f97d059077167f66272b2a922c4b76c951b7e)
kept a direct test reference after a dangling `tests/pytest.ini` appeared
inside an explicit read session. A second call with the same task returned
the earlier action map. A different task or a new session withdrew the
pytest import context. The same stale result appeared in verification
relevance, the action map and task evidence.

Verification now records the inputs used for pytest import contexts, test
roles, compiler configuration and nominations before filtering or clipping
candidates. A cache hit requires every distinct recorded path to retain its
qualified absence or match its recorded revision through a bounded Source
read. Unqualified, conflicting or missing supporting evidence prevents
reuse. More than 1,024 distinct inputs also disables reuse for that action
without clipping the observation. The task then recomputes verification
and ownership against the same indexed selection.

| Change during one held read | Observed result after the fix |
| --- | --- |
| Dangling configuration link, competing declaration, removal or same-size rewrite with restored mtime | The earlier direct reference and its negative-evidence permission are withdrawn. Restoring the input restores the original result. |
| First usable `pythonpath` declaration appears | The test import can qualify. Runner availability remains unqualified while the new input is unindexed. |
| One of 12 candidates gains a dangling configuration link outside the eight displayed rows | Ownership changes from resolved to uncertain, just as on an uncached request. |
| Direct or inherited TypeScript path mapping changes while Vitest remains declared | Both identical and different tasks lose the earlier compiler-qualified reference. Restoring the mapping restores the match. Vitest nomination stays independent. |

The TypeScript control used the repository's compiler API specimen through
Node. The compiler observation rechecks its own configuration inputs even
when the runner nomination depends only on the package manifest. Failed
or incomplete compiler observations can require another collection.

### Cost of checking an unchanged request

On the frozen checkout, three processes per version each ran the two
tasks above in separate read sessions, with two identical action-map
repeats per task. The 12 repeat calls still reused the earlier composition.
They now checked 80 and 101 distinct inputs per task respectively, once
per path per hit. Median hit time rose from 0.36 to 7.11 ms. The median
initial composition took 2.30 seconds on the candidate. A separate replay
of the four ordinary task-evidence requests took 15.68 seconds on #597
and 16.06 seconds on the candidate, measured as the median total over
three fresh processes per version on CPython 3.14.8 and Linux.

All unchanged action maps matched. Both producers' evidence contexts and
packet digests validated. Rebinding the two producer-dependent identities
reproduced the full task packets. CLI and MCP agreed on both tasks.

## Unchanged verification inputs after PR #598

On the [merged checkout](https://github.com/Hugloss/Hashmarks/commit/c8c800ca3da42832ac85dff0baf6e49c3442a44d),
rechecking a cached action rebuilt the same leaf path for admission, Source
and the stable file read. These operations now share a lexical path. The
process retains up to 512 leaf paths with combined workspace and relative
spellings of at most 1,024 characters. Each lookup still probes admission,
symlinks and filesystem state. Longer names take the uncached path.

Each of three fresh processes per version opened a copy of the same
prebuilt map on CPython 3.14.8 and Linux. For each task, open one read
session, call `cm.tasks.action_map(task)` once and time 21 identical repeats.
The times below are the medians of the three per-process medians. A
separate instrumented hit measured the reads and hashes.

| Task | #598 | Updated | Files read and hashed | Bytes hashed | Missing paths checked |
| --- | ---: | ---: | ---: | ---: | ---: |
| `WorkspaceMapStore.set_file` | 6.66 ms | 5.03 ms | 65 | 1,358,447 | 15 |
| `lexical_records` | 7.95 ms | 5.84 ms | 86 | 1,326,386 | 15 |

All repeated actions matched the original results. Both versions performed
the same bounded reads and computed the same digests. A regression held
all file metadata constant during a same-size configuration rewrite. The
updated verifier still withdrew the prior match and recovered it when the
original bytes returned.

For bounded transfers, the file store requests the observed size plus
one byte first. If more bytes appear, the remaining read shares the same
limit and single overflow byte. The original stability check and retry
still apply. A separate 25-read probe of the 4,316-byte `pyproject.toml`
under a 1 MiB cap reduced the median peak Python allocation measured by
`tracemalloc` from 1,180,925 to 136,222 bytes. This measures a single
read on this host. Process memory and end-to-end task times are separate
measurements.

## Navigation rerun after PR #599

The [merged checkout](https://github.com/Hugloss/Hashmarks/commit/ef1dbfb77155b3f2ee2af03afc94527a5772b8c3)
and a clean Git copy produced identical CLI packets for all five queries
below. The root sample ended at the default 256-file limit. The two
production scopes reached the end of their samples with no skipped files.

| Scope | Selected / eligible | Context lines / files | Files compared | Exact body groups | Shape groups | Default groups |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Root | 5 / 13,600 | 2,914 / 16 | 256, partial | 12 | 14 | 173 |
| `hashmarks` | 16 / 4,777 | 5,223 / 23 | 280 | 15 | 16 | 209 |
| `hashmarks/codemap` | 16 / 3,557 | 4,433 / 28 | 190 | 6 | 9 | 136 |
| Three navigation entry points | 3 / 3 | 293 / 5 | 3 | 0 | 0 | 10 |
| Seven explicit follow-up targets | 7 / 7 | 2,557 / 9 | 6 | 0 | 0 | 38 |

### Caller evidence can change without a new generation

The 16 production targets measured declaration spans in 23 files. Python
call resolution consulted 222 files. The retained target rows previously
rechecked only the measured files. To reproduce the difference, observe
`hashmarks/mcp_server.py::build_server`, then temporarily refuse reads
of `tests/test_diagnostic_correspondence_workflows.py` without changing
the index. Compare the next profile with a forced remeasurement and restore
access. All observations stayed at generation 1.

| Observation | #599 exact callers / direct test files | Updated exact callers / direct test files |
| --- | ---: | ---: |
| Initial and unchanged repeat | 29 / 15 | 29 / 15 |
| Access withdrawn, warm | 29 / 15 | 28 / 14 |
| Access withdrawn, forced remeasurement | 28 / 14 | 28 / 14 |
| Access restored | 28 / 14 | 29 / 15 |

With the file withheld, the updated profile reports incomplete reference
coverage with `source-unavailable`. Restoring access reproduces the initial
packet. Separate controls exercised direct imports, aliases, a re-export,
an already warm parser and a caller-held read scope.

The production run repeated the wide overlap profile five times in one
CodeMap on CPython 3.14.8 and Linux. Median warm time rose from 441 to
468 ms. Neither repeated requests nor the tested group and site pages
rebuilt the 16 target graphs. Forced remeasurement took 4.03 seconds on
the candidate. These are local observations. Unchanged target rows,
summaries, coverage and overlap groups matched across the five queries.
The production CLI, Python and MCP packets agreed.

### Partial overlap continuations

In a four-file control, two files supplied the displayed groups. Moving
a read failure between the other two files preserved the skip count, path
range and groups. Swapping two different failure reasons also preserved
the totals. The original implementation accepted both group and site
cursors after those changes. The updated cursor binds the skipped positions
and reasons privately. It rejects both continuations until the original
qualification is restored.

## Unicode task ownership after PR #600

The navigation overlap review highlighted two copies of an ASCII word
pattern in task ownership. On `166a0d5`, a repository containing both
`écharge_fee` and `charge_fee` produced an exact edit owner for the latter
when asked to change the former. The same issue affected a trailing
letter in `fee_rateβ`. SQLite's built-in lowercase comparison could also
miss an uppercase Unicode declaration outside the displayed results.

Task retrieval and ownership now read whole identifier spellings, including
combining marks and dotted members. Python's parser uses NFKC, so a request
can also match that spelling on an indexed Python path. JavaScript retains
its own spelling. The existing lowercase comparison applies to both symbol
names and qualified names before the exact lookup limit. The store uses the
existing SQLite indexes for ordinary ASCII queries and a scan for Unicode
keys or too many alternate spellings. No index migration is required.

The comparison used 21 small Python and JavaScript fixtures at result limits
1 and 20, with one result per role. Each observation compared the admitted
edit in the action map with the owner in task evidence.

| Outcome | PR #600 | Updated |
| --- | ---: | ---: |
| Correct owner | 2 | 32 |
| Wrong owner | 32 | 0 |
| Unresolved | 5 | 6 |
| Ambiguous | 3 | 4 |

All six unresolved observations lacked the requested declaration. The four
ambiguous observations had competing definitions. A separate regression
puts an uppercase match at position 1,025 and verifies that the 1,024-row
window cannot establish uniqueness. Python, CLI and MCP task evidence
agreed on five controls. Repeating two existing Hashmarks tasks against
the same index preserved the packets after rebinding producer identities.

Run `python -m pytest -q tests/test_unicode_*.py` to exercise the ownership,
language and lookup bounds regressions.

## Indexed Unicode lookup after PR #601

The preceding fix compared Unicode spellings correctly but evaluated
Python's `str.lower` on stored rows at query time. The two existing SQLite
expression indexes now store that same comparison key for names and
qualified names. The lookup combines matching row IDs before ordering
and limiting the results. A declaration matching both keys appears once.
Python-specific identifier normalization remains with the ownership query.

The following local measurements compare `e07b2d7` with the indexed lookup
on CPython 3.14.8. Each cell reports the median of 35 warm calls to
`exact_symbol_candidates` with a 1,025-row limit. The two Hashmarks runs
used copies of the same closed index with 15,939 symbols. Small generated
repositories supplied real hits for the Unicode queries.

| Corpus | Lookup | Previous (ms) | Indexed (ms) |
| --- | --- | ---: | ---: |
| Hashmarks | `écharge_fee` miss | 12.994 | 0.041 |
| Hashmarks | `fee_rateβ` miss | 13.065 | 0.042 |
| Hashmarks | `fee_rateβ` and `lexical_records` | 13.731 | 0.058 |
| Hashmarks | `lexical_records` hit | 0.047 | 0.048 |
| 1,028 symbols | `café.évaluer` hit | 0.465 | 0.048 |
| 16,388 symbols | `café.évaluer` hit | 7.377 | 0.074 |

All 18 measured query plans searched both expression indexes. Returned
rows matched the baseline in order. A separate linear comparison matched
640 result prefixes, and the 42 ownership observations remained unchanged.

The first open of the older Hashmarks copy took 29.4 ms including index
replacement. The next open took 0.76 ms. The SQL function name includes
the Unicode data version. Reopening with a different version replaces
outdated indexes in one transaction. Switching between Python 3.14 and
3.11 preserved the indexed generation and both lookup results. Use the
CodeMap store for writes and maintenance such as `VACUUM`, which require
the registered function. These timings describe local observations.

## Task freshness across result limits after PR #602

The rerun on `d10d937` used the five CLI queries from the previous navigation
review. The root sample was partial at 256 files. Both wider production
samples reached the end of their scopes with no skipped files.

| Scope | Selected / eligible | Context lines / files | Files compared | Exact body groups | Shape groups | Default groups |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Root | 5 / 13,644 | 2,914 / 16 | 256, partial | 12 | 14 | 172 |
| `hashmarks` | 16 / 4,793 | 5,232 / 24 | 280 | 15 | 16 | 208 |
| `hashmarks/codemap` | 16 / 3,572 | 4,442 / 29 | 190 | 6 | 9 | 135 |
| Three navigation entry points | 3 / 3 | 296 / 5 | 3 | 0 | 0 | 10 |
| Seven follow-up targets | 7 / 7 | 2,552 / 9 | 6 | 0 | 0 | 38 |

The body-shape comparison paired the restoration helpers in
`task_freshness.py` and `task_retrieval.py`. Both looked up recent paths by
task and limit. With two files defining `Écharge_fee`, request
`Change Écharge_fee` at limit 20, delete one file and repeat. Restore the
file and request the same task at limit 1. The previous action map still
admitted the surviving file as unique. An explicit sync revealed both
definitions.

Search and Tasks now retain independent, bounded path histories by exact
task text. Results remain tied to their own generation and limits. A path
can trigger a freshness check even when its hit was omitted from display.
Source rechecks admission and synchronizes a returned regular file before
its contents can affect the result. A missing file or symlink cannot
restore an owner. Unseen files and evicted history still require normal
repository discovery.

For each surface, the comparison varied the deleted file and all eight
combinations of limits 1 and 20 across the initial, missing and restored
reads. Each restored result was compared with the same request after
explicit sync.

| Disagreements after restoration | PR #602 | Updated |
| --- | ---: | ---: |
| Admitted edit or ambiguity | 4 / 16 | 0 / 16 |
| Task evidence owner or status | 4 / 16 | 0 / 16 |
| Prepared search result paths | 4 / 16 | 0 / 16 |

Run `python -m pytest -q tests/test_task_limit_freshness.py tests/test_task_action_stale_workspace.py`
for the regression cases, including path-scoped restoration, symlinks,
task isolation and cache pressure.

## Previously unseen files after PR #603

The preceding task comparison covered paths observed before deletion.
Adding a second definition under a new name exposed a different defect.
An ordinary task read could still admit the first file as the sole owner.
A newly added verifier could remain invisible until a full sync.

**Observer ownership (OBSERVER).** RepositoryFiles observes directory
changes and admits candidates. RepositoryIndex uses current repository
bytes and the existing publication transaction for the selected paths.
Directory metadata only narrows discovery. It never proves completeness,
absence or freshness. No background watcher, execution policy or consumer
decision is introduced.

The comparison used a new root file, a sibling, a file in a previously
empty directory, a new nested tree and a new test. Each case ran at limits
1 and 20 on both a warm and a reopened map. On `a256277`, none of the
20 next reads matched the owner, ambiguity and verifier projection after
full sync. The updated reads agreed in all 20 cases, including generation
and fingerprint, without invoking full discovery.

On a copy of Hashmarks with 1,662 indexed files, the initial refresh
recorded 172 directories in 18,782 bytes of metadata. Adding one Python
file under `hashmarks/codemap` produced the following local observations.

| Operation | Directory metadata probes | Directories listed for additions | Files processed by indexing | Time |
| --- | ---: | ---: | ---: | ---: |
| Unchanged check | 172 | 0 | 0 | 3.74 ms |
| Discover addition | 172 | 1 | 1 | 15.44 ms |
| Unchanged repeat | 172 | 0 | 0 | 3.37 ms |
| Explicit full sync | 172 | Full walk | 1,663 | 2,825 ms |

The full sync preserved the incremental generation and fingerprint.
These measurements include instrumentation. They describe the discovery
and indexing operations on one machine, excluding task ranking and
verification projection.

Run `python -m pytest -q tests/test_new_member_discovery.py tests/test_index_discovery_baseline.py`
for the membership, admission, publication and read-scope checks.

## Scoped navigation queries after PR #604

The rerun on `5e3e19c` covered 280 production files and 190 CodeMap files
with no skips in either sample. The root sample was partial at 256 files.
The three explicit entry points needed coverage for only three files.
SQLite still scanned the 1,663-row file inventory three times to compute
their counts. A narrow overlap sample also scanned the file path index.

The store now selects the SQL for the requested scope. Explicit file sets
use indexed membership. Directory scopes use two disjoint probes for the
exact path and its descendants. This preserves literal path segments,
including underscores and percent signs. Coverage still includes parse
failures, while overlap checks eligibility before limiting its ordered
sample. The repository root still requests the whole visible inventory.

| Store operation | Previous median (ms) | Indexed median (ms) |
| --- | ---: | ---: |
| Coverage of `hashmarks/codemap/navigation_profile.py` | 3.589 | 0.093 |
| Overlap file selection for the same path | 0.323 | 0.040 |
| Coverage of the three entry point files | 5.385 | 0.532 |
| Coverage of `hashmarks/adapters` | 3.602 | 0.212 |
| Overlap file selection for `hashmarks/adapters` | 0.329 | 0.043 |

These are local medians of 15 warm calls per store operation on copies
of one closed index. They exclude synchronization, caller analysis and
syntax comparison. The profile still synchronizes the workspace before
measurement. All 13 measured queries, including root controls, returned
identical rows in the same order. SQLite used path lookups for all 11
non-root queries. The regression in `tests/test_navigation_index_coverage.py`
also compares SQLite instruction counts before and after adding unrelated
files on both sides of the selected path.

## Warm synchronization after PR #605

The scoped query improvement left the broad warm profile near 480 ms.
On `d76d01c`, measuring the synchronization phases showed that Git base
snapshot lookup alone took 173 ms, mostly in `git status`.

The navigation reader uses `index.sync(include_base_snapshot=False)`
because its evidence binds to the published workspace generation and
fingerprint. Every request still discovers files, qualifies digests,
checks parser and policy inputs, and publishes changed rows and removals.
The same applies to group and site continuations. Discovery reuses the
admission decision for visibility when the member and lookup spelling
are identical. Ancestor markers are checked for each member.

An ordinary `index.sync()` still observes the Git base and overlay, qualifies
shared artifact bindings and publishes eligible clean snapshots. Navigation
does not prime these optional Git caches. A subsequent explicit sync may
therefore pay the first binding lookup cost. Changes to source files still
require normal artifact admission, including on a dirty worktree.

| Median over nine warm requests | PR #605 | Updated |
| --- | ---: | ---: |
| Full navigation request | 476.2 ms | 293.6 ms |
| Synchronization within the request | 373.9 ms | 181.6 ms |
| Git base snapshot lookup | 172.9 ms | <0.1 ms |
| Indexing discovered files | 73.3 ms | 54.3 ms |

Both runs used independent copies of one closed index on a clean Git
checkout, CPython 3.14.8, two-CPU affinity and `GIT_OPTIONAL_LOCKS=0`.
The request selected 16 targets under `hashmarks` with wide overlap and
a 1,024-file sample limit. Each repeat discovered and reused all 1,663
indexed files with no parses, skips or generation changes.

A separate control alternated the option in ten pairs on a single warm
CodeMap. All 20 packets matched exactly. Median navigation time was
531.7 ms with Git accounting and 299.4 ms without it. These are local
observations and the benefit depends on Git status cost. The tests in
`tests/test_codemap_worktree_overlay.py` also exercise a same-size edit
with restored modification time, a deletion and an untracked addition.

## File discovery after PR #606

The five profiles on `20da898` covered 280 production files and 190
CodeMap files in the scoped overlap samples, with no skipped files.
The default root sample was partial at 256 files. A CPU profile of the
wide production request identified discovery as the largest remaining
synchronization phase.

The previous walk checked a candidate's symlink status and file type
before evaluating policy. Indexing then requested the file size separately.
In a controlled fixture, replacing the file with a symlink during policy
evaluation allowed the target to enter the index. RepositoryFiles now
checks the leaf after policy and ancestor checks. A single non-following
stat establishes regular-file type and size for this discovery pass.
Indexing uses that size for eligibility and preflight. Digest validation
and stable source reads retain their own fresh checks.

Ordinary relative spellings with no empty, dot or parent components and
no colon can pass through the existing normalization owner directly after
separator and NUL handling. A comparison of 49,392 path inputs and root
options found identical normalized spellings and rejection messages.

| Median over 16 paired warm reads | PR #606 | Updated |
| --- | ---: | ---: |
| Discovery | 107.2 ms | 74.1 ms |
| Synchronization including discovery | 197.5 ms | 167.6 ms |
| Complete navigation profile | 324.7 ms | 277.4 ms |

Two CPython 3.14.8 processes used independent copies of one closed index,
the same clean Git checkout and the same two CPUs. The first process in
each pair alternated. Each request selected 16 production targets with
wide overlap and a 1,024-file limit. All 32 reads reused all 1,663 indexed
members and preserved the generation. The updated profile was faster in
14 of 16 pairs. These are local timings.

Separate instrumentation counted 14,440 calls to `os.stat` and `os.lstat`
on the original discovery pass and 11,030 on the updated pass. Both returned
the same ordered file inventory, languages, visibility, sizes and warnings.
The regression tests in `tests/test_indexing_lifecycle_discovery_metadata.py`
cover the leaf replacement and the fresh size check across repeated walks.

## Repeated path work after PR #607

The five profiles on `4ee29db` compared 280 production files and 190
CodeMap files in the scoped overlap samples without skips. The default
root sample stopped at 256 files. A warm production request made 10,738
marker checks and 3,921 grammar selections, including two selections for
each artifact key with a provider.

The path owner now retains bounded pairs of filename and suffix for exact
path spellings. Grammar selection and index classification consume these
parts independently. Each artifact key uses one grammar for both the key
and provider signature. Parsing still checks the provider again after
enrichment. Discovery also reuses the joined paths of checkout and
environment markers, checking their current presence for each member.

| Median over 16 paired warm reads | PR #607 | Updated |
| --- | ---: | ---: |
| File discovery | 69.1 ms | 66.7 ms |
| Indexing discovered files | 51.4 ms | 42.4 ms |
| Synchronization | 147.7 ms | 129.0 ms |
| Complete navigation profile | 247.5 ms | 225.9 ms |

Two warmed CPython 3.14.8 processes used independent copies of one closed
index and the same two CPUs on Linux. The first implementation in each
pair alternated. Each request selected 16 production targets with wide
overlap and a 1,024-file limit. All 32 reads reused all 1,663 indexed
members and preserved the generation. The updated profile was faster in
all 16 pairs. These local measurements depend on the working set fitting
the bounded caches.

On a separate warmed discovery pass, marker path joins fell from 8,766 to
zero while calls to `os.stat` and `os.lstat` stayed at 8,768 and 2,262.
Recomputing all indexed artifact keys took 1,663 grammar selections
instead of 3,326 and still sampled the provider 1,663 times. All recorded
keys and surface classifications matched. A further 2,128 path cases
covered casing, extensions, Unicode, separators and long spellings.

## Parent directory changes after PR #608

The five profiles on `2d11df8` compared 280 production files and 190
CodeMap files without skips in the scoped samples. The root sample was
partial at 256 files. The warm production request used the shared source
reader for target and overlap measurements. Rechecking that reuse exposed
a difference between the direct reader and the index.

In the regression fixture, the directory containing a target is moved
and replaced with a symlink to the same directory between target
measurement and overlap. The original implementation returned the old
target and counted one file. A fresh profile returned no target and zero
files. Both the first and warmed requests now agree with fresh observation.

| Parent substitution controls | PR #608 | Updated |
| --- | ---: | ---: |
| Previously read bytes reused through a link | 4 / 8 | 0 / 8 |
| Scoped sync kept a member excluded by full sync | 6 / 8 | 0 / 8 |
| Navigation disagreed with fresh observation | 2 / 2 | 0 / 2 |

The eight controls used one or two parent components and a link to the
same directory, an identical copy, a changed copy or a missing target.
Search now nominates a lost directory for scoped reconciliation, so
unrelated directories need no walk. A separate reopen control used an
old map that had already consumed the directory change. One scope refresh
retired the linked member and a subsequent search found it again when
the real directory returned.

These are checks at observation boundaries. The filesystem can still
change after a check. On 16 alternating pairs of warm production profiles,
median request time rose from 262.6 to 277.6 ms. Both implementations used
the same two CPUs and independent copies of one closed index. The added
parent checks cost about 15 ms per request on this checkout.

Run `python -m pytest -q tests/test_navigation_parent_admission.py` for
the navigation, read-scope, synchronization and reopening regressions.

## Warm path preparation after PR #609

On `a2ac124` the warm production profile checked 1,664 indexed members.
Sibling files shared the same ancestors, but each check still converted
each parent to a host path and looked up both marker names separately.
Discovery also rebuilt the paths of files it had just seen on the previous
walk.

RepositoryFiles now prepares the directory, `.git` and `pyvenv.cfg`
spellings together. Discovery shares exact member spellings with later
reads. A literal POSIX backslash stays distinct from a directory separator.
The normalized spelling and member path caches each retain at most 4,096
entries, up from 512. The 1,024-character path bounds and the limits of
256 parent chains and 16 components per chain still apply. Larger working
sets can evict paths and reduce the speedup.

The two warm profiles issued the same ordered sequence of 22,112 workspace
`stat` and `lstat` probes, including 10,742 marker probes. The comparison
included each path and whether the probe followed links. All five CLI
profiles agreed after accounting for implementation and derived identities.
The index generation stayed unchanged. The parent substitution controls
continued to reject all eight links, and both interrupted profiles matched
fresh observations.

Run `python -m pytest -q tests/test_repository_member_paths.py
tests/test_navigation_parent_admission.py tests/test_repository_files_component.py`
to check path reuse, mid-walk changes and read-scope freshness.

## Python caller analysis after PR #610

The wide production profile on `a487cd6` selected 16 of 4,807 eligible
callables. On the first request against an existing index, the observer
resolved 1,576 call targets. Caller analysis repeatedly inspected Python
statements to find names that could shadow a declaration or import.

The binding observer used to build a set of every statement in a nested
definition, then iterate over those statements again to exclude them from
the header. It now skips the body field directly. Decorators, defaults,
base classes and other header fields keep their original order. Class
construction still has a separate check for writes declared global.
The write walk also skips recursion into literal and load-only leaves,
while still checking assignments inside receivers, arguments and keywords.

A separate traversal of all 280 production modules compared the names
written by each statement, including order and duplicates. Across 5,688
module, class and function scopes and 34,379 statements, both versions
reported the same 26,566 writes. Calls to the write generator fell from
492,177 to 225,583. This measures traversal work, not whole-request time.
All five CLI profiles and both continuation samples matched after accounting
for implementation and derived identities.

Run `python -m pytest -q tests/test_python_binding_lazy_children.py
tests/test_python_export_authority.py tests/test_python_expression_call_scope.py`
for traversal order, scope boundaries and shadowing regressions.

## Python body-shape traversal after PR #611

The wide production profile on `7185738` examined 4,808 Python bodies.
The observer counted nodes in breadth-first order, then scanned the retained
node list again to collect identifiers, local bindings, literal occurrences
and scope exclusions. It now collects those facts while counting. If the
walk encounters a 513th node it discards all partial facts and reports the
same bound. Reassigned parameters retain their argument positions. A
comprehension still disables identifier renaming for the entire body.

The Python syntax owner supplies the parser-ordered children of names,
constants, calls and attributes directly for known layouts. This preserves
context nodes and lets a wide argument list stop at the bound. The binding
observer shares the call and attribute cases while keeping its own scope
rules. Exact body serialization and normalized shape comparison remain
separate so a shape exclusion can retain exact evidence.

| Production body observation | Before | Updated |
| --- | ---: | ---: |
| Calls to `ast.iter_child_nodes` | 327,249 | 97,815 |
| Calls to `ast.iter_fields` | 468,068 | 238,634 |
| Exact body keys | 4,530 | 4,530 |
| Normalized shape keys | 4,186 | 4,186 |

These are counts from a separate pass over admitted trees on CPython 3.14.8.
The iterator counts measure generic dispatch, not a reduction in syntax
coverage. Across 13,606 bodies in production, tests, scripts and benchmarks,
both versions agreed on every node count, exclusion, normalization mode
and private exact, shape, identifier and literal key.

Run `python -m pytest -q tests/test_navigation_body_shape_reuse.py
tests/test_navigation_body_shape.py tests/test_python_binding_lazy_children.py`
for the independent multi-pass comparison, bounds and parser-order controls.

## Literal serialization after PR #612

The production sample on `8580ee5` contained 4,810 Python bodies. Of
43,820 calls to `ast.dump`, only 4,532 serialized a complete body for its
exact key. The other 39,288 serialized individual constants again for
the private literal comparison used by body-shape groups.

The observer still calls `ast.dump` once for every eligible exact body.
When the overlap module loads, eight small examples check which built-in
scalar types Python prints in the expected constant format. For those
types, an ordinary untagged constant can use the value's representation
directly. Tagged strings, unfamiliar layouts, subclasses and unrecognized
types still use the native dumper. No repository values are cached.

| Calls during production body observation | Before | Updated |
| --- | ---: | ---: |
| Complete body | 4,532 | 4,532 |
| Individual constant | 39,288 | 0 |

These counts exclude the eight one-time format checks. They measure
calls, not elapsed time. Across 13,614 bodies in production, tests,
scripts and benchmarks, all four private keys, node counts, normalization
modes and exclusions matched. The independent multi-pass observer also
agreed on 14,378 comparisons at the full budget and around the node limit
for each production body.

Run `python -m pytest -q tests/test_navigation_body_shape_reuse.py
tests/test_navigation_body_shape.py` for the native dump comparison,
fallback cases and exact-key regressions.

## Automatic target selection after PR #613

The wide production profile on `a72adae` selected 16 of 4,812 eligible
callables in 264 files. SQLite repeated path checks for every callable.
Starting with the entire file inventory avoided that repetition but made
selection expensive on a fixture with 5,000 files and only one callable.

The store now reads distinct paths from the existing symbol index. It
probes the exact path and the binary descendant range separately, then
checks each candidate file before examining its declarations. Both path
and qualified-name checks use Python's `str.strip`, the same rule used by
explicit lookup. The query still filters ineligible spans before counting
and limiting, and keeps the original ordering for ties.

The production query made 277 path whitespace checks, down from 4,812.
The 277 include files with symbols but no eligible callable. A separate
comparison ranked the full indexed inventory in Python. Counts and
ordered results agreed for 1,835 scopes at limits 1, 5 and 16. The same
check covered sparse and dense synthetic inventories.

| Median elapsed time | Before | Updated | Faster pairs |
| --- | ---: | ---: | ---: |
| Target selection within a warm profile | 14.28 ms | 9.11 ms | 32 of 32 |
| Full warm profile | 202.42 ms | 197.07 ms | 30 of 32 |

Two warmed CPython 3.14.8 processes on Linux used the same two CPUs and
independent copies of one closed index. The first implementation in each
pair alternated. Each request reused all 1,664 indexed members and kept
the same generation. The five CLI profiles and both continuation samples
agreed after accounting for implementation and derived identities.

Run `python -m pytest -q tests/test_navigation_profile_selection.py`
for the ranking, literal path, Unicode and query work regressions.

## Navigation coverage aggregation after PR #614

On `061f46c`, the production profile covered 280 source-visible files,
6,181 indexed symbols, 36,340 call edges and 4,293 import edges. The
coverage query grouped all symbols and edges by path, including unrelated
edge kinds, then joined both sets of counts to the file inventory.

The store now starts with the same source-visible files and counts
symbols, callables, calls and imports independently within a single SQL
statement. The symbol primary key covers all symbols. Three partial
indexes hold paths for function and method declarations, call edges and
import edges. Repeated edges still count separately. Files with no
symbols or with parse failures still contribute to coverage. The absence
of a non-Python declaration is checked only for files without parse
errors. These counts do not establish repository-wide completeness.

Opening a copy of the previous map added 6,656,000 bytes (1.08%) to
the 615,223,296-byte workspace database. Reopening it preserved the same
size and generation. SQLite maintains these indexes when rows change.
In a separate production query, SQLite progress callbacks every ten
instructions fell from 149,342 to 19,336. This measures database work
on this checkout and SQLite version, not elapsed time.

An independent Python reduction of the underlying rows matched all 3,603
scoped and explicit-file comparisons. Adding sparse, dense and mixed
language fixtures expanded the comparison to 14,086 cases. The five CLI
profiles and both continuation samples matched after accounting for
implementation and derived identities.

Run `python -m pytest -q tests/test_navigation_index_coverage.py` for
scope, visibility, reopening, replacement and query work regressions.

## Artifact key encoding after PR #615

The warm production profile on `dc824cb` reused all 1,664 indexed
members. Recomputing their artifact addresses still serialized 1,664
complete JSON objects and 1,111 provider version pairs per pass. The
members shared just four combinations of language, grammar, parser and
schema, and one pair of native provider versions.

The parser now derives the bytes surrounding the digest from the existing
canonical JSON encoder. It retains up to 64 combinations of plain string
metadata, each field at most 512 characters. The Tree-sitter provider
retains up to 16 encoded version pairs totaling at most 256 characters
per pair. Longer inputs use the original encoders directly. Neither
cache holds source, digest values or complete artifact addresses.

Every request still selects the grammar and samples the provider. Each
address still uses a freshly JSON-encoded digest and the current domain
prefix. All 1,664 addresses matched the stored keys. A separate comparison
with 8,320 distinct digests checked that reuse does not require the file
inventory to fit in memory as cached keys.

| Median elapsed time | Before | Updated |
| --- | ---: | ---: |
| Compute all 1,664 addresses | 13.20 ms | 6.31 ms |
| Compute 8,320 distinct addresses | 65.43 ms | 31.39 ms |
| Synchronize within a warm profile | 114.39 ms | 107.18 ms |
| Full warm profile | 180.01 ms | 171.74 ms |

Two warmed CPython 3.14.8 processes on Linux used the same two CPUs
and independent copies of one closed index. Order alternated across 24
pairs per address workload and 32 warm profile pairs. The full profile
was faster in every pair. The unchanged checkout retained its generation
and the same ordered sequence of 22,119 workspace metadata probes.

Run `python -m pytest -q tests/test_artifact_key_encoding.py
tests/test_tree_sitter_range_provider.py tests/test_python_source_syntax.py`
for compatibility, escaping and provider change controls.

## Digest path reuse after PR #616

The warm production profile on `c476246` reused all 1,665 indexed files.
Discovery already supplied native paths, but the digest store constructed
another `Path` for every metadata check in the four batches. The updated
store reused all 1,665 input objects and still checked each file once.

Single and batched digest lookups, stable byte reads and file hashing now
share the same path conversion rule. Strings and custom path subclasses
still pass through the native constructor. Reconciliation uses the existing
repository member spelling after normalization. Reusing the spelling does
not resolve a link, cache a stat result or qualify a file for admission.

| Median elapsed time | Before | Updated | Faster pairs |
| --- | ---: | ---: | ---: |
| Four digest batches combined | 16.05 ms | 7.64 ms | 32 of 32 |
| Synchronization | 110.87 ms | 101.71 ms | 30 of 32 |
| Full warm profile | 177.38 ms | 166.83 ms | 31 of 32 |

Two warmed CPython 3.14.8 processes on Linux used the same two CPUs
and independent copies of one closed index. Request order alternated.
Both produced the same ordered sequence of 22,124 workspace metadata
probes. The times describe nested stages of the same requests.

An independent 1,108-file fixture replaced 110 files while preserving
size and modification time and changed executable bits on 110 others.
Both versions rehashed all 220 changed files, reused the other 888
digests and returned identical results after a forced read and reopen.

Run `python -m pytest -q tests/test_digest_path_reuse.py
tests/test_file_store_bounded_reads.py tests/test_navigation_parent_admission.py`
for path reuse, stable-read and link-replacement regressions.

## Repository discovery after PR #617

Two warmed CPython 3.14.8 processes on Linux alternated request order on
the same two CPUs. Each used its own copy of one closed index of `03c6a7a`.
The production profile covered `hashmarks` with 16 targets, a 1,024-file
overlap limit and wide previews. The stages below are nested.

| Median elapsed time | Before | Updated | Faster pairs |
| --- | ---: | ---: | ---: |
| Repository discovery | 56.37 ms | 50.06 ms | 32 of 32 |
| Synchronization | 99.99 ms | 92.72 ms | 32 of 32 |
| Full warm profile | 163.39 ms | 155.92 ms | 32 of 32 |

Discovery projected exact workspace prefixes from path components and
reused each child path for link checks, marker checks and the directory
stamp taken before descent. On this tree, directory joins fell from 513
to 171 and `Path.relative_to` calls from 172 to zero. Both versions
returned the same 1,666 members and 172 directory stamps. The warm profile
made the same 22,129 metadata probes in the same order.

The walk holds child paths only while processing their parent. Sharing the
4,096-entry file cache with directories slowed a separate 4,000-file fixture
by evicting file paths. With parent-local reuse, its median walk took
86.66 ms of CPU time against 91.94 ms before (eight pairs).

On POSIX, a lookup key can map a literal backslash to a separator.
`tests/test_repository_files_component.py` checks that the walk also
rechecks the actual parent if a link, checkout or environment appears
between siblings. All three cases now agree with a fresh walk.

## Member admission after PR #618

On the frozen `684cc1a` checkout, discovery normalized 1,922 paths instead
of 3,672. The walk validated the root, 171 child directories and 1,750
files once each. Reusing the resulting lookup keys preserved all 1,666
indexable members, 172 directory stamps and the ordered sequence of
22,129 workspace metadata probes in the warm profile.

Across 96 direct requests, the results and all 801 policy and filesystem
checks agreed in order. For an existing file with mixed separators,
`is_admitted`, `visible_file`, `iter_files` and `has_visible_file` each
normalized the input once, down from 3, 3, 6 and 7 times respectively.
Over all 1,750 tracked paths, median CPU time fell from 99.28 to 94.03 ms
for `is_admitted` and from 140.75 to 98.74 ms for `visible_file` (32 pairs).

Two warmed CPython 3.14.8 processes on Linux alternated the same production
profile as above, each with a separate copy of the closed index. Host load
varied. The first run allowed either of two CPUs. The repeat pinned both
processes to one CPU. Paired savings are the median of the differences
within each pair.

| Warm profile | Median before | Median after | Paired savings | Faster pairs |
| --- | ---: | ---: | ---: | ---: |
| Two CPUs available | 278.80 ms | 295.34 ms | −6.36 ms | 13 of 32 |
| One CPU available | 231.25 ms | 229.15 ms | 2.81 ms | 50 of 64 |

These runs show a consistent reduction in normalization work. The
end-to-end timing benefit varied with the run.

## Batched navigation file reads after PR #619

On the frozen `d455904` checkout, a warm production profile issued 528
single-row queries against `file_map`. The updated profile fetched 224
target contributors in one query. Overlap shared 88 of those rows and
loaded the remaining 192 in a second query. The 112 independent revision
checks still queried the current index individually. That reduced these
SQL statements from 528 to 114.

Two warmed CPython 3.14.8 processes on Linux alternated request order on
one CPU. Each used its own copy of the same closed index. The one-minute
host load average was 5.28 before the comparison and 4.71 after it. The
profile selected 16 targets under `hashmarks` with wide previews and a
1,024-file overlap limit. The full time includes both revalidation stages.

| Median elapsed time | Before | Updated | Faster pairs |
| --- | ---: | ---: | ---: |
| Target revalidation | 25.05 ms | 22.50 ms | 63 of 64 |
| Overlap revalidation | 22.83 ms | 21.16 ms | 61 of 64 |
| Both stages combined | 47.98 ms | 43.60 ms | 63 of 64 |
| Full warm profile | 154.53 ms | 150.05 ms | 63 of 64 |

Both versions read the same 416 source members and made the same 22,129
workspace metadata probes in order. A 521-file fixture also exercised the
store's 500-row query boundary, a smaller sample, edits, renames, deletion
and policy changes. In `tests/test_navigation_target_reuse.py`, an edit
after the batch read still invalidates the affected overlap groups.

## Parent components after PR #620

On the frozen `0e34774` checkout, discovery prepared ancestor paths 154
times instead of 1,750. Each directory containing files could share its
bounded tuple of parent paths across siblings. The walk still evaluated
policy 1,750 times and made 4,215 component checks, 8,772 marker probes
and 1,750 regular-file probes. Both versions returned the same 1,666
indexable members in order and the same 172 directory stamps. The full
warm profile preserved all 22,129 workspace metadata probes in order.

The walk reuses only spellings. Long or deep paths get a new iterator for
each file. If normalization changes the member name, admission checks
the full lookup key and retains the physical spelling. A 36-case fixture
compared the second sibling with a fresh walk across ordinary, deep, long
and literal-backslash directories. Both versions produced the same results
and probe traces, including permission errors and mid-walk changes to
links, markers, policy and file size.

Run `python -m pytest -q tests/test_repository_member_paths.py
tests/test_repository_files_component.py tests/test_navigation_parent_admission.py`
for parent reuse, pruning and live admission regressions.

## Warm index reconciliation after PR #621

On the frozen `88fb637` checkout, the production profile selected 16
targets under `hashmarks` with wide previews and a 1,024-file overlap
limit. Two warmed CPython 3.14.8 processes on Linux alternated request
order on one CPU using separate copies of the same closed index.
The times below cover nested stages of the same requests.

| Median elapsed time | Before | Updated | Faster pairs |
| --- | ---: | ---: | ---: |
| Reconcile discovered files | 26.91 ms | 24.52 ms | 64 of 64 |
| Synchronization | 95.44 ms | 93.27 ms | 62 of 64 |
| Full warm profile | 157.79 ms | 155.28 ms | 61 of 64 |

The index compared the store's compact rows directly. The full profile
avoided 1,778 temporary reuse records and 1,666 calls to the individual
digest helper. Both versions performed all 1,778 artifact-key and reuse
checks and the same 22,129 workspace metadata probes in order.

A separate 1,005-file fixture forced the second of three digest batches
to fail. Only those 500 files needed individual digest reads. Both
versions retained the same workspace identity and rows. They also agreed
after a same-size edit with preserved modification time, a rename, deletion,
addition, partial sync and reopen. In `tests/test_large_repo_warm_reconciliation.py`,
changing any one of the stored digest, artifact key, visibility, module
name or derived-node presence prevents reuse until the index repairs it.

## Compact SQLite reads after PR #622

PR #622 removed the second per-file reuse record from reconciliation.
The store still wrapped each SQLite result in a named row and collected
each batch in a list. The compact reader now iterates positional results
directly. A parameterized `VALUES` clause supplies at most 500 distinct
paths per query. SQLite looked up each path using the file map's primary
key and checked derived evidence using the derived-node path index.

On frozen `6dfb58c`, both versions returned the same 1,666 compact rows
in four queries. The updated cursor created zero named-row wrappers,
down from 1,666. Ten request sizes from zero through 1,666 produced
identical row digests and query counts. The warm profile retained all
1,778 reuse checks and 22,129 workspace metadata probes in order.

Two warmed CPython 3.14.8 processes on Linux alternated request order
on one CPU using separate copies of the same closed index. The production
profile selected 16 targets under `hashmarks` with wide previews and a
1,024-file overlap limit. The stages below are nested.

| Median elapsed time | Before | Updated | Faster pairs |
| --- | ---: | ---: | ---: |
| Load compact rows | 6.54 ms | 5.42 ms | 64 of 64 |
| Reconcile discovered files | 24.54 ms | 23.38 ms | 62 of 64 |
| Full warm profile | 150.84 ms | 149.36 ms | 53 of 64 |

Run `python -m pytest -q tests/test_large_repo_warm_reconciliation.py`
for the five reuse conditions, digest fallback and query bounds.

## Digest metadata and phase costs after PR #623

On frozen `3aea70a`, two warmed CPython 3.14.8 processes on Linux
alternated request order on one CPU. Each used a separate copy of the
same closed index. The production profile selected 16 targets under
`hashmarks` with wide previews and a 1,024-file overlap limit. The stages
below are nested.

| Median elapsed time | Before | Updated | Faster pairs |
| --- | ---: | ---: | ---: |
| Four digest calls combined | 7.325 ms | 6.509 ms | 63 of 64 |
| Reconcile discovered files | 22.435 ms | 21.607 ms | 62 of 64 |
| Full warm profile | 143.185 ms | 142.264 ms | 54 of 64 |

Both versions made 2,718 digest-store metadata checks across the full
profile. The ordered sequence of 22,129 workspace metadata probes matched.
The store still samples each file and compares device, inode, size,
nanosecond modification and change times, and executable mode.

The new `phase_seconds` measurements in index economics covered discovery
(47.43 ms), digest batches including setup and result collection (6.75 ms),
compact row reads (5.26 ms) and per-file reconciliation (9.21 ms). These
are medians from the updated runs. All 64 reported four digest batches
and zero individual fallbacks. Forcing the middle batch to fail in a
1,005-file fixture reported three attempts, one failure and 500 individual
fallbacks with unchanged index rows and workspace identity.

To inspect the breakdown after a profile, use `hashmarks --workspace . map
status` with the same state directory and read `last_index_economics`.
This reports the latest completed sync and excludes navigation work after
synchronization.

## Native navigation diagnostics after PR #624

The public diagnostic mode measured one request and ten repeats on a
frozen Git checkout of `5a8eac3`. One live CodeMap on CPython 3.14.8
used a populated index and initially empty navigation snapshots. Each
request selected 16 targets under `hashmarks` with wide previews and a
1,024-file overlap limit. No private timing hooks ran in this series.

| Work | First request | Median repeat |
| --- | ---: | ---: |
| Target selection | 8.03 ms | 7.94 ms |
| Measure targets | 4,858.44 ms | skipped |
| Validate retained targets | skipped | 22.89 ms |
| Analyze overlap | 3,705.91 ms | skipped |
| Validate retained overlap | skipped | 21.13 ms |
| Project overlap page | 15.00 ms | 0.38 ms |

The repeated request reported 416 source misses and 88 reuse hits.
Source-member work took 32.84 ms at the median and overlaps the phase
times. The cold and warm distinction matters even with a warm index.
The first request made 5,030 individual file-row store calls, versus
112 on repeats. Store counters describe operations, not distinct paths.

In a separate comparison with diagnostics off, the median warm profile
took 143.06 ms before and 143.26 ms after over 64 alternating pairs on
one CPU. The ordered sequence of 22,129 workspace probes matched.
The default and diagnostic modes returned identical profile evidence
for the initial request and both group and site continuations.

See [navigation diagnostics](../reference/STRUCTURAL_LOCALITY.md#navigation-diagnostics)
for the CLI, Python and MCP contracts.

## First-request file rows after PR #625

The native diagnostics on frozen `5b1280c` reported 5,035 direct file-row
reads. A separate trace attributed 4,644 to revision checks across 195
paths. The updated reader reused compact indexed inputs for 4,596 of
those checks and looked up the other 48 individually. The same 4,644
revision checks and 68,128 workspace metadata probes ran in the same order.

| File-row queries in the accepted read | Before | Updated |
| --- | ---: | ---: |
| Direct full-row lookups | 5,035 | 40 |
| Full-row batches | 15 | 42 |
| Compact batches | 0 | 52 |
| Total for these three categories | 5,050 | 134 |
| Single-path queries included in that total | 5,050 | 99 |

The single-path count includes batches of one. A SQL trace confirmed
the totals independently of the native counters. These counts exclude
the preceding sync, separate derived-node queries and other store work.

Six alternating pairs each started a fresh CPython 3.14.8 process on
one Linux CPU with a populated index and no retained navigation results.
The profile selected 16 targets under `hashmarks` with wide previews and
a 1,024-file overlap limit. Median target measurement fell from 4.926
to 4.823 seconds and improved in all six pairs. Total first-request
time fell from 8.835 to 8.765 seconds, faster in four pairs. In a separate
64-pair warm comparison the median rose from 148.05 to 148.85 ms.

See [navigation diagnostics](../reference/STRUCTURAL_LOCALITY.md#navigation-diagnostics)
for counter definitions and `tests/test_navigation_first_reads.py` for
the retention bound, source drift and concurrent publication checks.

## Visible symbol searches after PR #626

On frozen `f46cb00`, native diagnostics counted 1,586 visible-symbol
lookups on the first request. An independent SQL trace found 221 distinct
searches. All requested 65 rows. Of the distinct searches, 49 returned
nothing and one reached the limit. The store now reuses exact probes
only within the read-only snapshot for target measurement.

| First accepted read | Before | Updated |
| --- | ---: | ---: |
| Visible-symbol SQL queries | 1,586 | 221 |
| Searches served from the snapshot | 0 | 1,365 |
| Candidate rows delivered to callers | 5,933 | 5,933 |
| Revision checks | 4,644 | 4,644 |
| Workspace metadata probes | 68,135 | 68,135 |

A separate trace matched the ordered searches, returned rows, revision
checks and metadata probes. All 11 requests reaching the limit kept
the extra row used to detect truncation.

Six alternating pairs ran on one Linux CPU with CPython 3.14.8. Each
first request used a fresh process and a populated index of 1,669 files.
The profile selected 16 targets under `hashmarks` with wide previews and
a 1,024-file overlap limit. Median target measurement fell from 4.640
to 4.368 seconds. Total time fell from 8.416 to 8.147 seconds. Both
improved in all six pairs. Across 64 separate warm pairs, median time
rose from 241.35 to 245.77 ms while median CPU time moved from 224.53
to 224.41 ms. Host load increased during this series. Warm requests
reused target measurements and issued no visible-symbol queries.

See [navigation diagnostics](../reference/STRUCTURAL_LOCALITY.md#navigation-diagnostics)
for the counter definitions. `tests/test_navigation_candidate_reuse.py`
covers caller-specific binding, bounded ambiguity, visibility changes,
empty results and budget overflow.

## Target analysis after PR #627

On frozen `8de15da`, the first native profile measured 4.43 seconds in
`target_measurement`. It selected 16 targets under `hashmarks` from
a populated index of 1,670 files, with wide overlap previews and a
1,024-file limit. The new `accepted_read.target_work` breakdown recorded
93 caller analyses, 1,586 call resolutions, 1,144 Python import resolutions
and 4,042 export observations. Those counts stayed the same after the change.

The repeated work was inside the binding lookup. The syntax owner now
considers the ordered statements that can write the requested name and
shares class projections in the same parsed tree. Scopes with wildcard
writes still require the complete walk. Separate CPython 3.14.8 profiles
with overlap disabled counted the following function calls.

| Operation | Before | Updated |
| --- | ---: | ---: |
| `_statement_export_binding` | 146,867 | 4,040 |
| `_import_from_binding` | 42,035 | 1,372 |
| `_binding_writes`, including recursive calls | 453,292 | 329,721 |
| `_read_python_ast`, including parser hits | 7,796 | 7,796 |

With overlap enabled, independent traces matched all 5,933 candidate
rows in order, 4,644 revision checks and 68,140 workspace metadata probes.
Six comparison rounds rotated the original build, the build with only
diagnostics added and the optimized build through every order. Host load
varied substantially during this series, so the operation counts are the
more reliable measure of avoided work.

See [navigation diagnostics](../reference/STRUCTURAL_LOCALITY.md#navigation-diagnostics)
for the nested timing definitions and `tests/test_python_export_authority.py`
for equivalence with the complete ordered binding walk.

## Python lexical scope construction after PR #628

A first request on frozen `36a970b` built 6,176 Python scopes across
193 syntax trees. The visitor charged 517,619 nodes to the same bounds
before and after the change. It now collects ordered writes during the
visit and can reuse them for 28,470 of 30,984 direct body entries.
The remaining 2,514 entries still use the full lexical walk.

Six rounds rotated the original build, the build with just the new
diagnostics and the optimized build through every order. Each request
started a fresh CPython 3.14.8 process on one Linux CPU with a populated
index of 1,670 files. The target-only profile selected 16 callables
under `hashmarks`.

| Median elapsed time | Before | Updated |
| --- | ---: | ---: |
| Lexical scope construction | 905 ms | 657 ms |
| Caller analysis | 3.179 s | 2.993 s |
| Target measurement | 4.109 s | 3.882 s |

The scope comparison uses the diagnostics-only build for its baseline.
The other rows use the original build. These intervals overlap. Target
measurement improved in all six comparisons.

Six separate alternating pairs included wide overlap previews with a
1,024-file limit. Median target time fell from 4.107 to 3.856 seconds
and the full first request from 7.755 to 7.482 seconds. Both were
faster in all six pairs on this host. Warm requests that revalidated
their targets built no lexical scopes.

A separate check compared write order and multiplicity with the original
walk for all 116,901 body entries across 1,099 tracked Python files.
With overlap enabled, independent traces matched all 5,933 candidate
rows, 4,644 revision checks and 68,140 workspace metadata probes in order.

See [navigation diagnostics](../reference/STRUCTURAL_LOCALITY.md#navigation-diagnostics)
for the scope counters. `tests/test_python_scope_writes.py` covers
shadowing, repeated writes, annotation and comprehension rules, scope
boundaries and the syntax limit.

## Python scope visitor after PR #629

On frozen `8224cac`, native navigation diagnostics recorded 518,594
visits across 193 Python syntax builds and 6,188 scopes. A baseline
with only the new diagnostic counters reproduced the independent
counts of visitor dispatch and field enumeration. The optimized visitor
preserved every visit and scope while reducing the following work.

| First profile | Original | Updated |
| --- | ---: | ---: |
| Method lookups by name | 282,020 | 6,444 |
| Generic parent field walks | 124,025 | 52,816 |
| Direct body entries using collected writes | 28,523 | 28,523 |
| Direct body entries requiring the original walk | 2,517 | 2,517 |

Six rounds rotated the original, diagnostics-only and optimized builds
through every order on one Linux CPU with CPython 3.14.8. Each fresh
process measured 16 targets under `hashmarks` with a populated index
of 1,671 files and overlap disabled. Median scope construction fell
from 683 to 589 ms against the original build, faster in all six rounds.
Median target measurement fell from 4.097 to 4.012 seconds, faster in
five rounds. The scope time is included in target measurement.

Six separate alternating pairs enabled wide overlap previews with a
1,024-file limit. Median target measurement fell from 4.197 to 4.002
seconds and the full first request from 8.110 to 7.859 seconds. Both
improved in every pair on this host. Warm revalidation skipped scope
construction entirely.

Independent traces matched 5,923 candidate rows, 4,643 revision checks
and 68,131 filesystem probes in order. See [navigation diagnostics](../reference/STRUCTURAL_LOCALITY.md#navigation-diagnostics)
for the counter definitions and `tests/test_python_scope_visitor.py` for
native traversal equivalence, partial layouts and node limit checks.

## Common Python child layouts after PR #630

On frozen `12feeec`, the first profile recorded 52,946 generic child
walks across 194 Python scope builds. The five most frequent parent
types accounted for 24,284 of these walks.

| Python AST type | Generic walks before | Generic walks after |
| --- | ---: | ---: |
| `keyword` | 6,179 | 0 |
| `Expr` | 5,552 | 0 |
| `Assert` | 4,711 | 0 |
| `If` | 3,989 | 0 |
| `arguments` | 3,853 | 0 |
| Eight other newly supported types | 19,437 | 0 |
| Remaining types | 9,225 | 9,225 |

The updated observer enumerated children directly for 43,721 more
parents. All 520,108 visits, 6,215 scopes and 6,474 visitor method
lookups remained. Independent traces matched all 5,998 candidate rows,
4,645 revision checks and 68,164 workspace metadata probes in order.

Six rounds rotated the original build, the build with just the new
diagnostics and the optimized build through every order on one Linux
CPU with CPython 3.14.8. Each fresh process selected 16 targets under
`hashmarks` from a populated index of 1,672 files. With overlap disabled,
median scope construction fell from 586 to 575 ms against the original
build, faster in every round. Median target measurement rose from 3.969
to 3.985 seconds.

Six alternating pairs enabled wide overlap previews with a 1,024-file
limit. Median scope construction fell from 591 to 572 ms. Full first
requests were faster in three pairs, with median time rising from 7.822
to 7.854 seconds. Host load increased during this series. The measurements
support a reduction in scope work. They show no consistent improvement
in total request time.

See [navigation diagnostics](../reference/STRUCTURAL_LOCALITY.md#navigation-diagnostics)
for the type breakdown. `tests/test_python_scope_visitor.py` compares
native child order, scope ownership and every possible node limit on a
fixture that includes the new layouts.

## Caller projection and overlap parsing after PR #631

On frozen `323ce9d` the first native profile spent 3.910 seconds on
target measurement and 3.585 seconds on overlap analysis. Caller analysis
accounted for 3.024 seconds within target measurement. The production
profile selected 16 callables under `hashmarks` with wide previews and a
1,024-file overlap limit. The populated index contained 1,672 files.

The Python caller projection scanned the full list of 521,186 syntax
visits three times. It now takes function and class declarations from
the existing scopes and calls from the ordered mutation candidates.
The overlap scan can still use a tree from target measurement, even when
many single-use files precede it. Repeated content in the sample remains
eligible for retention. Both the 32-tree and 8 MiB limits are unchanged.

| First accepted read | Before | Updated |
| --- | ---: | ---: |
| Python call fact requests | 6,204 | 6,204 |
| Call fact builds | 194 | 194 |
| Projection candidate visits | 1,563,558 | 44,804 |
| Exact-source tree hits | 305 | 329 |
| Exact-source misses | 573 | 549 |
| Successful misses deliberately left unretained | 0 | 257 |

For the counts above the baseline added the new counters to the
original implementation. The timings below compare the original build
to the updated one, using six alternating pairs on one Linux CPU with
CPython 3.14.8. Each first request ran in a fresh process. The one-minute
host load average was between 1.0 and 1.4 before each pair.

| Median | Before | Updated |
| --- | ---: | ---: |
| Target measurement | 3.755 s | 3.644 s |
| Overlap analysis | 3.456 s | 3.155 s |
| Full first request | 7.382 s | 6.971 s |
| Peak process memory | 121.1 MiB | 114.5 MiB |

All six first requests improved. Across 64 separate warm pairs median
wall time was 139.20 ms before and 139.76 ms after. Warm revalidation
did no call fact construction or whole-member parsing. Independent traces
matched all 5,998 candidate rows, 4,645 revision checks and 68,164 workspace
metadata probes in order.

See [navigation diagnostics](../reference/STRUCTURAL_LOCALITY.md#navigation-diagnostics)
for the measurement units. `tests/test_navigation_python_work.py` covers
syntax boundaries, duplicate content, retention and qualified call sites.

## Python parsing phase attribution and caller-input snapshot memo

Phase attribution on frozen `fc5f040` split the 549 misses into
293 in target measurement (305 tree hits) and 256 in overlap
analysis (all streamed first-parses). Caller analysis now memoizes
the stable source snapshot per path, byte-bounded at 8 MiB and
revalidated by file identity and `syntax_key` on every read, so repeat reads return
the memoized parse instead of re-parsing after the 32-tree session
cache evicts. Four alternating fresh-state pairs on CPython 3.11
(16 targets under `hashmarks`, overlap limit 1024, wide preview)
recorded parse misses falling from 549 to 483 and tree hits from
329 to 48 (memo hits do not reach the parser), with target
measurement faster in all four pairs (medians about 5.9 s before
and 4.1 s after). Overlap misses were unchanged. The 32-tree and
8 MiB session limits, freshness revalidation, and call-fact counts
(6,215 requests, 194 builds) are unchanged.

## Remaining child layouts enumerated

The self-profile still recorded 9,262 generic child walks across
26 parent types, led by `FormattedValue`, `withitem`, `With`,
`Raise` and `For`. Direct child layouts now cover those types,
plus match patterns, suites, slices and the remaining expression
forms. A differential check over every node in `hashmarks/` and
`tests/` matched `ast.iter_child_nodes` exactly on Python 3.11
and 3.14 (about 1.03 million covered nodes, zero mismatches).
The same self-profile then recorded zero generic child walks,
with parse misses, call-fact builds and phase times unchanged.
Unknown layouts still use the native traversal. These counts alone
cannot establish a wall-time improvement.

## Reusing caller parses across navigation phases

With the diagnostics from `f33c4d1` on frozen corpus `5d088c6`, the
earlier caller memo had already reduced the 549 historical parse
misses. This baseline had 485 misses for
420 distinct inputs. One input repeated during target measurement and
64 during overlap. The session cache had evicted trees that were still
available in the 226 caller snapshots (3,998,417 source bytes).

With the same 16 targets under `hashmarks`, wide preview and a 1,024-file
overlap limit, the parser borrowed 64 exact trees from those snapshots.
Target misses fell from 227 to 226 and overlap misses from 258 to 195.
The remaining repeat was empty source at a different path. Repeated
input volume fell from 1,411,393 bytes to zero. The first request kept
all 4,655 revision checks, 68,322 metadata probes and 1,593 candidate
requests. Both versions built 194 call projections for 6,217 requests.

Six alternating pairs on CPython 3.14.8 used fresh processes and copies
of one populated 1,677-file index. Median seconds for the first request
fell from 7.080 to 6.591, with all six pairs faster. Time on parse misses
fell from 1.910 to 1.484 seconds. These timings overlap. Median process
peak RSS moved from 228.83 to 228.85 MiB. The existing source-byte and
entry limits stayed fixed. Warm repeats already reused both projections
and took 162.11 vs 163.21 ms at the median over 64 pairs.

## Python export observations after PR #636

On frozen `7337f20`, the 16 production targets and wide overlap sample
produced 4,034 export observations for 416 distinct combinations of
path, name and line cutoff. Reusing the module's completed bindings
served 3,136 requests. Another 583 names had no indexed statement in
their wildcard-free scope. Ordered walks fell from 4,034 to 315.
The ordered export results matched, including 15 ambiguous results.
Both implementations made all 4,034 freshness and syntax checks, 219
package conflict checks and 1,588 visible-symbol requests.

Eight alternating pairs on CPython 3.14.8 used fresh processes and
copies of the same populated index. Median target measurement fell
from 3.862 to 3.731 seconds and improved in every pair. Median total
time fell from 7.063 to 6.918 seconds with seven faster pairs. Median
peak RSS was 229.84 vs 229.82 MiB. Across 64 warm pairs, median total
time was 165.90 vs 165.66 ms.

The inclusive call-resolution timer rose from 2.449 to 2.658 seconds
and export observation from 0.984 to 1.219 seconds. The new export
breakdown measured medians of 379 ms checking freshness, 686 ms
obtaining source and syntax, and 87 ms looking up bindings. A separate
trace observed a major Python garbage collection during parsing shift
from reverse references into export observation. Its time counts in
every enclosing stage. Hashmarks leaves interpreter collection policy
unchanged. Use the complete request and ordered work counts when
assessing these nested timings.

## Export freshness after PR #638

These measurements compare frozen `d090152` with the initial optimization
before the subsequent policy-change and file-size checks.

The wide 16-target production profile on frozen `d090152` made 4,024
export observations on 198 paths. Both versions performed the same
26,157 lstat and 24,412 stat probes in order during those observations,
including workspace resolution. They produced identical ordered export
results with 19 ambiguous outcomes. The full request retained all 4,677
reconciliation checks and 1,862 visible-symbol requests.

The updated observer evaluated policy 4,024 times instead of 8,048.
It still checked the member digest and sampled the parser signature
4,024 times. Replaying the same ordered export paths through
`ensure_current` with preloaded index rows and an initially empty
artifact-key cache required 198 encodings and 3,826 reuses.

Across 20 alternating pairs on CPython 3.14.8, median elapsed time for
that isolated freshness replay fell from 294.49 to 240.78 ms with
19 faster pairs. Both sides checked live metadata 4,024 times per
replay. This isolates repeated validation on an unchanged checkout.
It excludes parsing, selection and other profile work.

## Python export source costs after PR #639

On frozen `74f238f`, the wide 16-target production profile made 4,024
source lookups during export observation. The source reader reused
4,024 native paths. The 16,170 grammar checks needed no new signature
formatting during this step because the same runtime had already
supplied its signature.

The order of 4,290 metadata checks, 266 file reads and 66 native parses
matched the baseline. Reads returned 4,561,781 bytes. The stable-source
cache served 3,758 lookups. Independently, 3,950 caller snapshots and
eight session trees supplied syntax. The remaining 66 requests parsed
the source. All 19 ambiguous export results were unchanged.

Eight alternating pairs on CPython 3.14.8 used fresh processes and
copies of the same populated index. Median export source time fell from
375.9 to 346.4 ms, with all eight pairs faster. The updated medians
were 261.5 ms parsing, 16.4 ms checking metadata, 9.0 ms reading bytes
and 60.1 ms in other source work. These are separate medians. The
median longest parse took 18.9 ms. Median total time for the diagnostic
profile fell from 7.371 to 7.289 seconds with seven faster pairs.
Median peak RSS was 268.16 vs 268.22 MiB.

## Parse input sizes and repeats after PR #640

The wide 16-target production profile on frozen `25f4cdf` showed that
all 66 export misses were first occurrences in the accepted read. They
covered 1,093,857 UTF-8 bytes. The largest input was 68,257 bytes.
The following medians cover five runs with diagnostics on CPython 3.14.8.

| Export input bytes | Misses | Total bytes | Median parse time |
| --- | ---: | ---: | ---: |
| Empty | 1 | 0 | <0.1 ms |
| 1–4,096 | 7 | 16,789 | 3.0 ms |
| 4,097–16,384 | 37 | 366,753 | 107.7 ms |
| 16,385–65,536 | 20 | 642,058 | 136.0 ms |
| Over 65,536 | 1 | 68,257 | 11.4 ms |

Across all phases, 496 misses covered 495 distinct inputs. The sole
repeat was empty source at a different path in overlap analysis.
Sharing the already parsed caller tree removed that miss. All 495
remaining inputs were classified as first occurrences. The 7,207,977
input bytes, 69,713 filesystem probes, 4,679 revision checks and 19
ambiguous export outcomes stayed the same. Avoiding one empty parse
does not establish an end-to-end speedup.

A separate synthetic comparison used 48 packages whose initializers
had nonempty copies in the overlap sample. With the default tree cache,
overlap misses fell from 33 to 1. The remaining repeat was a 61-byte
target. The two profiles agreed after accounting for implementation
identity, and store read counts matched.

## Artifact reads during indexing and navigation

For #646, a clean Hashmarks checkout at
`250b7f34d8768f719403f712954f72ec6db34766` ran on CPython 3.14.8 with
two CPUs, the default 64 MiB payload budget and separate empty state and
artifact databases. For reproduction, use one CodeMap for all three steps.

```python
with cm.artifacts.observe_reads() as initial:
    cm.index.sync()
print(initial.record())
for request in ("first", "warm"):
    report = cm.structure.navigation_profile(
        path="hashmarks",
        limit=16,
        overlap=True,
        overlap_file_limit=1024,
        overlap_preview="wide",
        result_mode="diagnostics",
    )
    for phase in ("sync", "accepted_read"):
        print(request, phase, report["diagnostics"][phase]["artifact_reads"])
```

| Operation | Payload queries | Payload rows | Full decodes | Lexical records |
| --- | ---: | ---: | ---: | ---: |
| Initial index publication | 1,703 | 70 | 70 | 3,122 |
| First request, sync and read | 0 | 0 | 0 | 0 |
| Warm replay, sync and read | 0 | 0 | 0 | 0 |

All queries came from full lookups for index publication. There were
1,633 absent keys followed by parses and writes. The other 70 lookups
recovered stored payloads. There were no binding reads, upgrades, cache
hits or admission rejections. An independent SQL trace and counts of
decodes and lexical constructors agreed with the diagnostic totals.
The hit and miss deltas matched the cache counters before each local
write reset them. No key and projection repeated within a stable interval.

The first request revalidated existing map rows with Git base accounting
disabled. Those checks still computed artifact keys. Neither that request
nor the replay fetched shared payloads. Both observed 293 files with the
same public shape as the unmodified implementation. This sample supports
no further decode reuse change. It does not cover changed files, a new
workspace sharing populated artifacts, or a smaller retention budget.

## Export tree consumers after PR #642

The earlier wide profile selected 16 production targets and allowed
1,024 overlap files. Replaying the PR #641 implementation on the archived
PR #640 source reproduced the 66 export misses, including the 20 inputs
of 16,385–65,536 bytes totaling 642,058 bytes. Tracking the actual module
objects showed that all 20 subsequently fed body analysis.

| Production profile | Export misses in band | Call binding builds | Expression scope | Overlap | Any body analysis |
| --- | ---: | ---: | ---: | ---: | ---: |
| Earlier replay | 20 | 19 | 19 | 11 | 20 |
| Frozen `c3e2f4f`, wide overlap | 3 | 3 | 1 | 3 | 3 |
| Frozen `c3e2f4f`, overlap off | 3 | 3 | 1 | 0 | 3 |

The columns overlap. The later revision includes the change that limits
caller searches to roots. Its 25 export misses totaled 313,185 bytes
across all sizes. The three in this band totaled 94,992 bytes. Even
without overlap, all three supplied call binding builds. A header-only
export lookup would still leave those consumers needing the bodies.
The comparison did not identify a safe full parse to remove in the band.

With overlap off, two inputs in the 4,097–16,384 byte band supplied
re-export scans but had no observed body consumer. Both supplied overlap
analysis when enabled. No parsing shortcut was inferred from that gap.

## Repeated lexical entries after PR #644

For #645, the frozen public workspace was `250b7f34d8768f719403f712954f72ec6db34766`.
Use CPython 3.14.8 on two CPUs. From the implementation checkout, run
the following with `WORKSPACE` set to that clean checkout. This invokes
the Python equivalent of `navigation-profile --diagnostics` twice on one
CodeMap, keeping initial indexing separate from the first request.

```python
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from hashmarks.codemap import CodeMap

with TemporaryDirectory() as directory:
    root = Path(directory)
    with CodeMap(
        Path(os.environ["WORKSPACE"]),
        state_dir=root / "state",
        artifact_db=root / "artifact.sqlite3",
    ) as cm:
        cm.index.sync()
        for request in ("first", "warm"):
            report = cm.structure.navigation_profile(
                path="hashmarks",
                limit=16,
                overlap=True,
                overlap_file_limit=1024,
                overlap_preview="wide",
                result_mode="diagnostics",
            )
            print(
                request, report["diagnostics"]["accepted_read"]["python_binding_writes"]
            )
```

The first request observed 293 files. It built 104 call projections for
3,845 requests and recorded 435 parse misses. The scope visitor supplied
17,440 direct entries and rescanned 1,734. Of 24,345 entry starts, 268
local probes stopped early. No completed entry was unclassified.

| First producer | Later producer | Repeated complete entries |
| --- | --- | ---: |
| Export or function | Visitor | 2,205 |
| Visitor or fallback | Export | 530 |
| Visitor or fallback | Function | 1,090 |
| Export or function | Fallback | 151 |
| Function | Function | 81 |

An independent diagnostic replay compared the first and later ordered
outputs for all 4,057 repeats against a full walk with the same flags.
All matched. The 2,205 visitor entries still require syntax traversal.
The other 1,852 were separate walks, including 554 empty results and
seven entries with duplicate names. Together they yielded 1,638 writes.
A caller trace separately counted 44,547 recursive generator calls.
These are descendants, not additional entry lookups.

Across module and class resolution, 124 of 371 ordered queries repeated
the same scope, name and line cutoff. The import resolver alone recorded
1,381 result reuses and 177 ordered walks in 2,062 requests. Neither
measure counts repeated lexical work. The warm replay started no entries
or ordered queries. The public shape matched the original implementation
on both requests, including the independent checks.

A future experiment could supply the 530 later export walks from immutable
ordered writes already completed for the same scope, entry and binding
rules. Keep the existing observation and syntax bounds, skip partial
observations and preserve cutoff and ambiguity checks. This needs no extra
walk to populate the summary. Whether retention pays for itself remains
unmeasured. This investigation changes no reuse behavior.

## Reproduce the comparison

Use the wheel with the syntax extra, outside the source tree. The run used
CPython 3.14.8 and tree-sitter-language-pack 0.13.0. The wheel SHA-256 matched
GitHub's asset digest
`6c5ffa78a3a78bca77b3a317cfffc4e61dc81b5c3d2827840d1e634999c4c3b1`.
All four frozen profiles reported repository identity
`sha256:f1b594b9347117d127e5038c50efd7e21bbd13852ff62ddbfc6c1ec587ea574a`.

From the Hashmarks checkout, set `HASHMARKS_BIN` to the absolute path of the
installed CLI. Repeat with the edited source CLI on the same export.

```bash
run=$(mktemp -d)
mkdir "$run/source"
git archive v0.38.0 | tar -xf - -C "$run/source"
cd "$run"
observe() {
  "$HASHMARKS_BIN" --workspace "$run/source" --state-dir "$run/state" "$@"
}
observe navigation-profile --overlap
for scope in hashmarks hashmarks/codemap; do
  observe navigation-profile --path "$scope" --limit 16 --overlap \
    --overlap-file-limit 1024 --overlap-preview wide
done
observe navigation-profile --overlap \
  hashmarks/codemap/structural_locality.py::RepositoryStructure.navigation_profile \
  hashmarks/codemap/navigation_profile.py::navigation_profile \
  hashmarks/mcp_surface.py::HashmarksMcpSurface.navigation_profile
observe navigation-profile --overlap \
  hashmarks/codemap/navigation_overlap.py::navigation_overlap \
  hashmarks/codemap/navigation_overlap_projection.py::OverlapProjection \
  hashmarks/mcp_server.py::build_server \
  hashmarks/codemap/repository_index_store.py::WorkspaceMapStore.__init__ \
  hashmarks/mcp_surface.py::HashmarksMcpSurface.__init__ \
  hashmarks/mcp_server.py::_register_navigation_profile_tool \
  hashmarks/adapters/uv_dependency.py::uv_lock_dependency_observation
observe structural-locality hashmarks/adapters/uv_dependency.py::uv_lock_dependency_observation \
  --max-depth 1 --call-limit 64 --ref-limit 256
```

See the [navigation contract](../reference/STRUCTURAL_LOCALITY.md#navigation-profiles)
for continuation rules and the limits of these observations.
