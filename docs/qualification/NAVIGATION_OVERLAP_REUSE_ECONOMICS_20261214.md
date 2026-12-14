# Navigation overlap: revision-validated group reuse (2026-12-14)

## Status and layering

This follow-up is **stacked on PR #570**, not merged into its reviewed
implementation. It preserves the same public Python, CLI and MCP parameters,
group/site preview limits, cursor grammar, five overlap families, bounded
sample and negative-evidence status. No persistent second index is created.

## Why this is useful

A normal overlap request already computes the **complete ordered family groups**,
then projects only a page. Previously every continuation repeated Python body
normalization, grouping and the complete-sample cursor digest.

One live `RepositoryStructure` instance now retains **at most one bounded
derived overlap snapshot** when a continuation exists. It holds group/site
facts and the previously computed cursor digest, not raw source bytes or ASTs.
The bounds are 8,192 group records and 32,768 site occurrences; an oversized
result uses the original uncached observer. Skipped/denied/unstable files
likewise remain uncached.

## Freshness and authority

Every call still invokes the canonical `index.sync()` and establishes a
fresh decision scope. A cached result is eligible only when its index generation,
repository fingerprint, policy fingerprint, producer implementation, parser
signatures, selection, sampled paths, file bound and preview mode all match.
**Every sampled file is read again** through `RepositorySource.member`, using
the same stable-reading, indexed-revision and byte-budget checks, before
the cached derived groups or prefix may be used. Failed qualification discards
the snapshot and runs the normal fresh observer. An old cursor still fails
when its source or other bound authority changes. No caller-supplied result
is accepted as authority.

This explicitly optimizes **CPU work after the source read**, not the
source read itself, index synchronization or repository-wide source hashing.

## Controlled work-count comparison

The existing deterministic two-file / 54-group fixture exercises every group
page using CodeMap's supported public observer. The following are the
**instrumented assertions of the new focused tests**, not measured latency:

| Work / requests | PR #570 default | Reuse default | PR #570 wide | Reuse wide |
| --- | ---: | ---: | ---: | ---: |
| Pages needed | 7 | 7 | 2 | 2 |
| Full file/group observation calls | 14 | **2** | 4 | **2** |
| Cursor-digest computations | 7 | **1** | 2 | **1** |
| `index.sync()` calls | 7 | **7** | 2 | **2** |
| Full sample source-byte checks | 14 | **14** | 4 | **4** |
| Groups returned | 54 | **54** | 54 | **54** |

The 14→2 and 4→2 reductions concern **derived observation calls**, not
filesystem I/O. The previous PR's 71.4% fewer *file observations* was a
measurement of fewer pagination requests with no cache. The new implementation
still reads the selected files for every page, so the two metrics must not
be added together or called wall-time speedups.

Tests additionally cover same-path source edits, source changing *after*
index synchronization but before reuse validation, parser identity changes,
the size-bound fallback, no reuse when validation fails and unchanged cursor
and response contracts. Exact numerical performance beyond the fixture
remains unqualified until paired CPU/wall-time results are run.

## Limitations

This is per-process/per-CodeMap-instance reuse. A restarted CLI or a new MCP
session recomputes from current source. Stable source bytes are still read;
neither immutable snapshots nor OS metadata alone count as source authority.
The cache may be bypassed for oversized samples, denied or skipped members,
so performance is workload-dependent. There is no claim of semantic
equivalence between overlap groups or of full repository coverage.
