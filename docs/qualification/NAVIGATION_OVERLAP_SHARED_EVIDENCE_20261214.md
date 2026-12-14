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
