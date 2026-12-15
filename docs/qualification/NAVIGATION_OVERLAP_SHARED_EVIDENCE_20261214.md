# Navigation overlap: shared observations and public evidence projection (2026-12-14)

## Owner, comparison and scope

This change builds **on PR #571** (which is stacked on PR #570). It is
reviewable independently of an eventual merge to `main`.

Two concerns are kept separate:

1. **Derive** bounded overlap groups from authorized, revision-matched source.
2. **Project** those already-derived groups for a chosen family, cursor and
   preview without repeating syntax/body computations.

The official public producer remains `CodeMap.structure.navigation_profile`
(Python/CLI/MCP). A separately documented *offline*, public Python reader
accepts one of those packets and exposes only evidence already disclosed by
the producer. Consumers do not reach into the live cache or private body keys.

## Remaining redundant work found

PR #571 cached a tuple of source evidence plus *selection and presentation*
inputs. However both `default` (8 groups / 4 sites) and `wide` (32/8)
observations derive **identical groups** for the same selected source files.
The old key forced a full grouping pass after switching presentation or
changing the unrelated longest-target limit.

The new cache key describes the reusable **source-group evidence**:
repository generation and fingerprint, policy, producer, grammar signatures,
ordered file sample, explicit source file limit, selection *scope type* and
whether more files remain. It intentionally excludes preview mode, profile
target limit and the exact selection *when their group input sample is the same*.

The cursor digest is still bound to the exact `(prefix, targets, limit)`
selection, observation (including preview budget), sample, parser, policy,
producer and repository identity. Every changed presentation/selection builds
a new cursor prefix from the retained group facts. A cursor from a different
mode or selection still fails. Identical presentations reuse the prior prefix.

**Crucial non-optimization:** each request still executes the canonical index
sync and revalidates every sampled file's stable source bytes against the
indexed revision under the 8 MiB cumulative cap before reusing a group.
A missing, edited, denied, skipped, unparsable or unstable file takes the
original full-observation/rejection path. The live cache holds one bounded
snapshot and no raw source bytes or syntax trees, and never persists.

## Source and derived work accounting

The synthetic, deterministic 54-group / two-file sample remains the control.
The following are expectations instrumented in new regressions, **not timing**.

| Two consecutive first-page queries on same source | Before this PR | This PR |
| --- | ---: | ---: |
| `default` then `wide`: full group-observation calls | 4 | **2** |
| `default` then `wide`: canonical source-member reads | 4 | **4** |
| `default` then `wide`: complete-group cursor hashes | 2 | **2** |
| `default` then `wide`: groups available | 54 | **54** |
| Same-sample `limit=1` then `limit=2`: full group-observation calls | 4 | **2** |

The cursor hash must be recomputed for the changed selection or preview; it
would be incorrect to optimize it to zero. This change does not claim a CPU
or latency speedup or a percentage for an unmeasured real-world workload.

## Public consumer API, not hidden cache access

Import `overlap_evidence_page`, `overlap_evidence_pages`,
`NavigationOverlapEvidencePage` and `OVERLAP_EVIDENCE_FAMILIES` from the
top-level `hashmarks` namespace. The source packet is obtained through the
canonical navigation-profile producer. These pure functions:

- do **not** touch CodeMap, source members, a cache or index synchronization;
- return detached public group records for any/all five families;
- preserve repository identity, measurement configuration identity, packet
  evidence identity, original freshness, bounds and negative-evidence status;
- return fully assembled group/site continuation tokens for the actual packet;
- do not expose stored ASTs, private body fingerprints, defaults or literal
  values and do not manufacture semantic equivalence;
- cannot authenticate a caller-provided packet or establish current repository
  freshness. Reobserve through the supported producer when that is required.

The family inventory is the same constant used by the cursor projector, so
adding a family cannot silently drift between internal and public consumers.

## Wider reuse audit

Hashmarks already has several reuse owners; this PR does not introduce
parallel implementations:

| Producer or owner | Existing reuse | Publicly available route |
| --- | --- | --- |
| `DecisionScope` | Read-scoped repository rows and query primitives | Public CodeMap operations within a decision session |
| `python_ast_cache` | AST trees and function-name/qualified-name indexes | `read_python_ast` and its documented AST snapshot type |
| `RepositoryIndex` | Persisted parsed artifacts and derived graph generations | `CodeMap.index.status()` / graph observation |
| Overlap groups | One bounded, validated live snapshot | `navigation_profile` and the new typed offline adapters |

**Remaining work (not measured):** source-snapshot reuse within a single
navigation profile when one target file is also in the overlap sample;
partial-file incremental group updates for large shared samples; and paired
two-CPU wall/CPU profiling on the frozen classification-engine corpus. None
of those is justified as an optimization without a separate measurement and
source-drift/security regression ring.

## Negative controls and limitations

Tests cover both preview switch directions, changed-target-limit
continuations, old cursor rejection, unchanged first-page membership,
standalone public import, all five family pages, group/site pagination,
detached mutation, invalid/unsupported packets and no additional file reads.
Existing #571 source-edit, policy, parser, revalidation, bounded-memory and
fresh-index tests remain in force.

A CLI process started for each request does not share the live in-memory group
snapshot. The public offline adapter *can* reuse saved, previously received
packets without I/O, but a saved packet alone cannot authorize a fresh source
claim. Consumers own their decisions, including extracting generic methods.

## Follow-up — target-locality reuse and shared line observations

Further inspection found that group pagination also repeatedly calls the
one-hop target graph and verification measurements, even when the target
selection and repository evidence are unchanged. The new bounded per-structure
`_NavigationTargetSnapshot` retains *only* derived public target rows, summary,
source byte sizes and line bounds (never raw bytes or AST trees). It requires
matching generation, full workspace fingerprint, policy, producer, grammar,
selection, eligible count and target list. Before replay, each contributor
file passes canonical `ensure_current` and `member(...include_bytes=True)`
checks against the indexed revision. A failed check causes remeasurement.
The cache is bypassed when more than 64 source contributors were measured or
any contributor's source bytes/line bound could not be qualified.

The first overlap pass can reuse the line counts already derived by target
measurement for *identical indexed source revisions*, after the overlap's
independent canonical byte read. No source-file read or freshness check is
skipped. A consumer-accessible `navigation_target_evidence(packet)` adapter
projects target rows, summary, coverage, selection, freshness and identities
from a previously produced profile; it does not fetch current evidence or
access private caches.

An instrumented 2-settings/1-worker fixture containing 54 shared default
groups and three genuine target functions asserts a 7-page default navigation
sequence now performs **3** target measurements rather than **21**, while
still synchronizing the repository seven times and rereading target source
on every continuation. The first overlap pass avoids **one** duplicate
line-count derivation for the worker file (two settings remain). The public
packet output is compared exactly against uncached remeasurement. These are
**work counts**, not measured latency improvements. Source drift, mutation,
cache-bound fallback and unavailable-observation fallback retain negative
controls. A cached packet alone never certifies current source or behavioral
equivalence.


## Follow-up — one canonical source read per decision

The prior target-locality reuse removed repeated graph derivations, but it
still allowed a source file to be read twice **inside the same request**:
once for `locality_file_metrics` or retained-target validation, then again
for `navigation_overlap._observe_file` or overlap cache validation.

This follow-up introduces a single explicitly reusable source-byte primitive,
`hashmarks.codemap.source_member_reuse.source_member_once(source, path,
max_bytes=...)`. It delegates every first read to the canonical
`RepositorySource.member` and stores only successful, indexed,
source-visible, revision-matched bytes inside the **existing** `ReadScope`.
The same member can then feed both target and overlap calculations. Reuse
still calls `ensure_current(path)`, so if a contributor changes, CodeMap
abandons and reconciles the entire decision; it never silently mixes
pre-edit and post-edit source. The helper is deliberately separate from
`RepositorySource.member`, preserving independent source operation semantics.

The read scope owns a disposable **8 MiB total retention limit**. Failure
states, denied/unindexed sources, unreadable files and oversize inputs are
never cached. A smaller downstream byte budget is enforced even when bytes
were previously admitted under a larger budget. If the memo cannot admit the
member, the original canonical read path remains available, so this is not
an unconditional one-read guarantee for oversized repositories. Upon read
scope exit, the memo is cleared and deactivated **even if a caller holds the
old scope object**; no source bytes are retained across observations.

### Controlled per-request accounting

With three indexed source files (two settings sources sharing 54 group names,
and one file with three genuine target functions) and seven default overlap
pages, the instrumented source-member call ring expects:

| Canonical `RepositorySource.member(include_bytes=True)` | Previous | Once-per-read-scope candidate |
| --- | ---: | ---: |
| First profile request | 4 | **3** |
| Seven separate profile requests | 28 | **21** |
| Reads of each unchanged source file per request | Settings 1, worker 2 | **1 each** |
| `index.sync()` per page | 1 | **1** |
| Target grouping and returned group membership | Unchanged | **Unchanged** |

This is a **25% decrease in explicit canonical source-member byte reads for
the fixture**. It does **not** establish a 25% wall-time or overall I/O
improvement: indexing, digest checks, synchronization, parser work and source
changes can still require additional filesystem reads. The memo is cleared
between pages, so the file is requalified on the next request. We do not
substitute metadata-only checks or a stale snapshot for fresh evidence.

Additional tests cover: exact one-member read on the first request,
seven separate request boundaries, a smaller downstream byte budget, caller
mutation of returned metadata, an edit between the first and second use of
the same read scope, limited-memory fallback, and guaranteed cleanup on scope
exit. Existing policy and source-revision adversarial tests remain in force.

The **public data products** continue to be
`CodeMap.structure.navigation_profile`,
`navigation_target_evidence(packet)`, `overlap_evidence_page(packet, family)`
and `overlap_evidence_pages(packet)`. They expose already-derived,
provenance-bound facts to consumers without encouraging direct access to
private byte-storage internals.


## Follow-up — bounded member cardinality and inspectable reuse

The source-once read memo originally capped retained **raw bytes** at 8 MiB,
but not its number of entries. A repository with many zero-byte files could
therefore retain arbitrarily many metadata/path entries without consuming
the byte budget. The memo now separately limits retained members to **4096**.
This count limit is not a source sampling limit or an authorization decision:
when it is reached, observations continue through the canonical source
reader, with no silent missing evidence. The two independent limits
apply to the same *disposable* read scope.

Consumers with an explicit read scope can inspect
`scope.source_statistics()`, while `SourceMemberReadReuse.statistics()`
provides the same scalar accounting at the primitive owner. These report
hits, misses, admission rejections, retained member count, retained byte count
and active state, **never paths, raw bytes or authorization metadata**.
Counters remain readable after scope cleanup, while retained members and
bytes are immediately cleared and the memo is disabled.

Controls cover zero-byte admission at a reduced test limit; real empty
indexed files falling back to the canonical read; scalar-only diagnostics;
equal-size source changes; and a symlink substitution between uses of a
member. No execution-time gain is claimed for this *safety and
observability* correction. On a normal three-file corpus the read-count
economics remain the same.


## Follow-up — bounded retained overlap group payload

The overlapping-group cache also requires a byte-oriented bound. Its prior
8,192-group and 32,768-site caps prevented excessive *counts* but not an
extremely large retained name/qualname/fact string. A new conservative
**16 MiB derived-data estimate** accounts for site strings, group facts,
and per-record overhead in the existing one-pass admission check.
All three limits must hold for a group snapshot to be cached.

An oversized derived snapshot **does not truncate or alter the current
response**. It follows the original full-observation path on subsequent
requests, with the same revision and cursor qualification. Regression
controls force the bound to zero on the 54-group/7-page fixture: all
54 groups still paginate and the observer makes 14 full file-group
derivations rather than incorrectly retaining a disallowed snapshot.
A separate unit control demonstrates rejection of a long site name
with only one group and one site.

These controls address memory safety, not a measured runtime speedup.
The canonical per-request source-byte memo is independently limited to
8 MiB and 4,096 members. Both caches preserve their separate
source/derived authority responsibilities.


## Follow-up — prevent accidental raw-byte memo disclosure

The read scope is an integration surface used by other CodeMap operations.
A mutable `source_member_reads` field and the default dataclass
`repr` previously made it easy for a caller to inspect or accidentally
log retained source bytes. The memo is now a **private** read-scope
implementation detail (`_source_member_reads`), its payload objects do
not expose bytes in their representations, and mutation/lookup helpers
are internal-only. The supported observable method is still the
scalar-only `scope.source_statistics()`, which returns no path or raw
content. This is ordinary Python API encapsulation, not an attempt to
enforce a security boundary against arbitrary in-process introspection.
Public target/overlap evidence adapters remain unchanged.

The current candidate also retains the independent 4096-member and
8 MiB byte limits for successful source observations, and a 16 MiB
estimated derived-overlap payload limit. Exceeding any capacity
continues to use the canonical source or group derivation path.



## Follow-up — retain group fingerprints for cross-mode cursor rebinding

The original overlap-reuse key correctly ignored presentation, but changing
`overlap_preview` or the navigation target limit still caused
`OverlapProjection._prefix` to rehash every retained `OverlapGroup` and
its complete site list to derive a new cursor. That work is redundant:
the canonical source-group facts were already admitted and revision-qualified,
and only the binding (preview, selection and bounds) changed.

A successful first complete-sample cursor computation now retains its
**private group-digest vectors** beside the bounded overlap group snapshot.
Subsequent compatible requests still synchronize CodeMap and revalidate
every sampled indexed source revision, but may compute a new cursor by hashing
only `[new_binding, retained_group_digests]`. No cursor is reused across
different bindings. Exact token values, pagination, group order, completeness
and negative-evidence status remain unchanged. No fingerprint becomes part
of the public API.

In the 54-group/two-file control, an instrumented cross-preview switch
from normal to wide (and the reverse) performs **zero**
`navigation-overlap-group.v1` digest operations instead of rehashing at
least 54 groups. Exactly **one** `navigation-overlap.v1` binding digest
is still required. A forced uncached observation produces precisely the
same public JSON packet and cursor token. Changing the navigation target
limit also rebinds without rehashing the groups, while a cursor from the
old limit is rejected.

Name-overlap grouping also used the sorted site list both to deduplicate
groups and inside `_group()`, sorting the same sites twice. The single
sorted deduplication key now feeds a shared ordering helper directly, with
a regression proving one site sort and unchanged distinct-file-first order.

These are **instrumented operation-count improvements**, not a benchmarked
CPU or latency speedup; failure and negative-result evidence is preserved.
The group-digest vectors are private derived data and remain under the same
source, policy, parser, byte and group/site admission boundaries.


## Follow-up — one canonical group serialization for digest and retention

The initial overlap sample still made two complete passes over string payloads:
`OverlapProjection._prefix` serialized every `OverlapGroup` into canonical
JSON to hash the complete sample, then `_bounded_reuse` traversed all site
strings again to estimate retained cache memory. Both consume the same
source-qualified, derived group data.

The shared `packet_digest_with_size(domain, payload)` primitive now returns
the **unchanged canonical packet digest and the length of the exact JSON
bytes it hashed**, from one serialization. It is importable through
`hashmarks.codemap.repository_observation` alongside the existing
`packet_digest` function. It never authenticates input or reads a repository.

On first observation, the overlap projection records these encoded byte
lengths while calculating the group hashes it already needs for its cursor.
Cache admission then traverses groups only to sum their **known** encoded
lengths and a conservative constant overhead for group/site objects,
without revisiting each path/name/qualname string. Independent group/site
count ceilings and the 16 MiB retained-data ceiling still apply.
Unqualified/incomplete size vectors fail closed rather than relaxing the
budget, and the original `_estimated_group_bytes` remains available for
independent small/diagnostic calls without recorded serialization.

The 54-group two-file synthetic control asserts no call to the old
string-walking estimator on the cold path, unchanged visible group counts,
and 54+ single-pass group digest/size computations. Separate Unicode and
oversized-budget controls confirm the exact digest format, byte lengths,
and no cache admission when bounds cannot be established. Previous
cross-preview and target-limit rebindings continue to reuse saved group
fingerprints and never skip fresh per-request indexed source validation.

**Result:** one canonical group serialization yields both digest and
derived byte size. This is a work-count improvement; no measured CPU or
overall wall-time speedup is claimed. Failed attempts, budget rejections,
and other negative evidence remain in the CI history.


## Follow-up — statement-only AST observation, not expression-tree traversal

The original `_Observations.python` breadth-first source scan queued **every**
AST child, including `Name`, `Call`, `Constant`, `Load`, operator, type
annotation and other expression nodes. Yet this producer only acts on
module/class statements, function definitions and their default parameter
expressions; detailed body syntax is analyzed separately by the existing
bounded `observe_python_body` method. Walking expression-only subtrees
again to *discover declarations* did no useful work.

The scanner now enqueues only `ast.stmt` descendants plus
`ast.ExceptHandler` and `ast.match_case`, which contain statement suites
but are not subclasses of `ast.stmt`. This preserves **breadth-first
ordering, lexical parents, nested methods/functions, async declarations,
try/except, with statements and match cases**, while avoiding the full
expression-tree queue. Module/class assignment and parameter-default
observations are unchanged. The parse and bounded body-shape owners are
unchanged; no source files, parser rules, or public packet schemas change.

The regression uses the **frozen original Python BFS visitor as reference**
and demands byte-for-byte-equivalent public navigation packets (including
five overlap families, cursor and evidence identity) for mirrored modules
with nested async/if/try/except/match/with declarations and 54 shared default
groups. A separate expression-heavy synthetic fixture counts calls to
`ast.iter_child_nodes` and requires **one visit per declaration-bearing
statement/container** rather than a visit for every AST node. This is a
controlled visit-count improvement, not a claimed measured CPU or
end-to-end latency speedup.

Negative controls retain matching exact output and source policy/revision
validation; a real two-core application benchmark remains outstanding.


### Isolated two-CPU AST traversal benchmark (2026-12-14)

To put the visit-count result in perspective, a separate local Python **3.13.5**
synthetic traversal-only benchmark generated **35 functions, each containing
50 expression-heavy assignments**, parsed once before timing.
The full AST contained **29,961 nodes**, of which **1,821** are
module/statement/declaration-bearing containers. Both visitors returned the
same ordered list of **35 function names**. In each of **24 randomized paired
rounds**, the old and new BFS loops were executed **12 times each**; garbage
collection was disabled during timing, the process was pinned to **CPU 0
and CPU 1**, and the per-round median was recorded.

| Isolated AST queue expansion | Median per traversal |
| --- | ---: |
| Full AST BFS (before) | 26.455 ms |
| Statement-suite-only BFS | **2.516 ms** |
| Speedup of this isolated step | **10.52×** |

This benchmark times **only the BFS queue/owner expansion**. It excludes
`CodeMap.index.sync`, source reads, parsing, `observe_python_body`, group
construction, cursor hashing and response validation. The performance of
**the complete navigation operation remains unknown**; an exact two-CPU
real-repository comparison is still outstanding. Full packets are instead
qualified by the original-BFS parity regression in the test suite.


## Follow-up — one bounded identifier normalization per distinct name

The initial source-overlap producer previously called `identifier_terms`,
sorted its result, and rebuilt the same pairwise name keys for **each
occurrence**, even when many files expose the identical method/identifier.
The index, source authority, and file scanning were already single-pass;
the redundant operation was a purely lexical, source-derived transform.

A disposable `_Observations._name_keys` memo now stores the **complete
precomputed normalized-key tuple per exact spelling**, with at most **4096
entries per overlap observation**. Its owner is the existing one-request
`_Observations` object, not the repository index or a cross-request cache.
When the cap is reached the producer simply recomputes keys for later
spellings and retains all groups; no source, group or cursor is dropped.
Empty keys, case-sensitive spellings, private names and the original
two-term pair ordering remain unchanged. The cache is private to the
producer, never added to public packets or persisted alongside overlap
snapshots. Public `overlap_evidence_pages(packet)` and
`overlap_evidence_page(packet, family)` continue to expose all admitted
derived overlap group facts.

**Focused proof:** four source files each declaring the same 54 functions
reduce calls to `identifier_terms` from **at least 216** (plus file
names) to **no more than 58**; force-disabling this memo yields an identical
public navigation packet, including every family, cursor and evidence
identity. A separate cap=1 control proves subsequent names still produce
groups and that cached empty and case-variant keys do not alter results.

**Paired two-CPU synthetic component check:** A local Python **3.13.5**
equivalent-code benchmark, pinned to two CPU cores, used **54 unique
compound identifier names**, repeated across 1, 2, 4, 8 and 32 synthetic
source files; **25 randomized paired rounds × 50 iterations per variant**.
Median old-to-new speedups of the isolated name-key transformation and
insertion into group accumulators were:

| File repetitions | Old median | New median | Speedup |
| --- | ---: | ---: | ---: |
| 1 (no reuse) | 0.2659 ms | 0.3036 ms | **0.876× (negative)** |
| 2 | 0.5258 ms | 0.3414 ms | **1.54×** |
| 4 | 1.0697 ms | 0.3835 ms | **2.79×** |
| 8 | 2.0281 ms | 0.4616 ms | **4.39×** |
| 32 | 8.0845 ms | 1.0553 ms | **7.66×** |

These numbers came from an **equivalent-code local prototype**, not
the packaged Hashmarks module, and exclude AST discovery, parsing, group
projection, repository synchronization and filesystem I/O. To verify the
implementation itself, the repo now includes the repeatable isolated
`benchmarks/navigation_identifier_reuse.py` runner, which imports the
actual Hashmarks implementation and enforces two-CPU affinity. It is not
part of hosted CI. **No end-to-end speedup or real-repository latency
improvement is claimed.** All-unique names incur a small overhead.

### Negative findings — node-fact and group-pass fusion

Two additional exact-output-preserving experiments intentionally retain
their negative performance evidence:

* **Body-shape syntax fact fusion** combines bindings, identifiers,
  literals and unsupported-scope detection into one bounded AST-node
  iteration. A 30-round × 1000-iteration local two-CPU equivalent-code
  benchmark across 16, 64, 244 and 513 nodes showed only **1.00–1.05×**
  old/new ratios, with no material speedup. It remains a single
  derivation owner for these related facts, but should not be marketed
  as a performance improvement.
* **Default and normalized-body group pass fusion** reduces repeated
  passes over occurrence lists (old 2–6 scans, new 1–2). The same
  two-CPU prototype procedure on 54 groups of 2, 10 and 40 sites
  yielded **0.98–1.09×** for shape groups and **1.02–1.04×** for default
  groups: neutral or slightly slower in some cases. They preserve
  ordering and exact public outputs, with no asserted latency gain.

Frozen reference algorithms in
`tests/test_navigation_body_shape_reuse.py` and
`tests/test_navigation_overlap_group_fusion.py` compare complete
syntax observations and public navigation packets. The verified source
freshness, bounded memory admission, parser authority and negative
evidence semantics remain unchanged.


## Follow-up — skip AST child expansion for declaration-free statements

The first AST optimization restricted the breadth-first queue to statement
nodes plus `ExceptHandler` and `match_case`. It still invoked
`ast.iter_child_nodes` for every assignment, return, import, literal
expression and other statement leaf, even though such nodes cannot contain
nested functions or classes. The producer now skips child expansion only
for a fixed, conservative set of known declaration-free `ast.stmt` types.
Unknown/future statement types retain the existing full filtered traversal.

The frozen original full-AST visitor regression still compares the **entire**
public navigation packet including group evidence, cursor and identity;
the leaf-expansion test now asserts no `ast.iter_child_nodes` calls on any
known leaf, and preserves visits to nested `try`/`except`, `match`,
`with`, class and async function suites. No parsing, source freshness,
authorization, body-shape analysis or public schema is modified.

A local Python 3.13.5 **two-CPU paired traversal-only** equivalent-code
benchmark used a sample of 110 unmodified standard-library Python files
(1,744,411 source bytes; 26,435 visited statement/container nodes).
Median traversal time was **42.627 ms before, 28.824 ms after (1.48x)**.
Other subsets were 1.50–1.97x; on 35 expression-heavy synthetic functions
the isolated result was 2.192 ms to 0.458 ms (4.79x).
These are NOT end-to-end Hashmarks request timings, not CPU-time
measurements and not `classification-engine` measurements. The benchmark
sample is Python standard-library code. The included
`benchmarks/navigation_ast_leaf_skip.py` reproduces the comparison
on a chosen real source tree without executing source or re-reading files
inside the timed runs. A full two-CPU CodeMap navigation comparison on
`classification-engine` remains outstanding.


## Follow-up — share the statement walk with the public Python AST snapshot

The snapshot's public `function_definitions_by_name` cache was still
scanning every expression node with `ast.walk`, independently of the
optimized navigation observer. The now-public pure helper
`hashmarks.python_ast_cache.iter_python_statement_contexts(tree)`
yields one breadth-first stream of statement/suite nodes with lexical owner
names. Both the overlap observer and the existing lazy, reusable snapshot
function-name index consume this same declaration-discovery algorithm. Its
known-leaf skip set is owned in one place; unfamiliar future statement
kinds retain conservative traversal. No extra source bytes are read.

A frozen-reference regression compares the **actual public cached function
index** against `ast.walk` on nested, duplicated, async, `if`, `try` and
`match` declarations, including exact AST-node ordering and object identity.
The existing complete navigation-packet reference test remains unchanged.
The public `function_definitions_by_qualname` property preserves its
existing depth-first ordering and lazy construction; merging it into the
breadth-first stream without preserving its ordering would be a regression.
This helper is pure syntax discovery, not repository freshness, scope
qualification or semantic equivalence.

The preliminary local Python 3.13.5 two-CPU **equivalent-code index-scan**
benchmark, using the same real 110-file standard-library sample (1.74 MB),
measured **174.303 ms** for the `ast.walk` name-index scan versus
**32.275 ms** for statement-only leaf-pruned discovery, a **5.40x isolated
speedup**. The first 2/10/40-file samples produced 11.72x/7.48x/6.05x.
These are not full CodeMap timings or `classification-engine` results.
Run `python benchmarks/navigation_ast_leaf_skip.py --workspace
../classification-engine --mode function-index` for a reproducible
paired two-core comparison on a checked-out consumer. This benchmark
does not measure parsing, repository synchronization, or `ast.dump`.


## Follow-up — prune declaration-free leaves in the cached qualified-name index

The public `PythonAstSnapshot.function_definitions_by_qualname` property
retains a **depth-first** lookup order, distinct from the existing
`function_definitions_by_name` BFS order. Its recursive visitor was still
expanding `ast.iter_child_nodes` for `Assign`, `Return`, `Expr`, imports
and other declaration-free statement kinds. The visitor now stops at the
same conservative `_DECLARATION_FREE_STATEMENTS` type set used by the
shared public BFS helper, but preserves the old DFS recursion for exact
qualified-name ordering. A frozen DFS reference test checks nested,
duplicated, asynchronous, `try`/`except`, `match` and class function
declarations, with exact returned AST-node identity and lazy index reuse.

**Two-CPU Python 3.13.5 real-source component experiment:** 110 unmodified
Python standard-library source files, 1,744,411 source bytes parsed outside
the timed runs. Paired 14-round equivalent-code DFS scan median
**38.636 ms original, 26.148 ms with leaf pruning (1.48x)**. The actual
public index is covered by the frozen full-output regression; the benchmark
script reproduces the isolated comparison with
`python benchmarks/navigation_ast_leaf_skip.py --workspace
../classification-engine --mode qualname-index`.

This does not change repository source qualification, parser semantics, index
admission, source re-read counts or public packet schemas. The two
declaration indices remain separately lazy and cached; we do not claim a
single AST walk when both are first requested. No end-to-end Hashmarks
latency/CPU speedup or `classification-engine` benchmark is claimed.
