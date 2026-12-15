# Navigation profile — two-core end-to-end benchmark qualification

**Status: qualified real private-consumer benchmark (2026-12-14), including
both successful and negative latency findings. The complete JSON receipt is
preserved in the private classification-engine PR conversation because Actions
artifact storage was at quota.**

## Repository and revision

Consumer: private Hugloss/classification-engine. Its main HEAD was
6ec4c64f90225cdcb7cd3ce75c974db921cf4173 when inspected on 2026-12-14.
Git-tree metadata showed 238 non-test Python files totaling approximately
2.16 MiB across classification_engine, experiments, tools and examples.
This inventory was **not itself a benchmark execution**. The first paired
run below instead pinned the private PR merge checkout at
`a3f04abfc758aa042d078012f0a8feb16b76fa57`.

Baseline: Hashmarks PR #571 at e869b7cb30456b962ebeaa6784f201561dd628cf.
Candidate: the latest verified head of this PR #572.
PR #570 is an ancestor of *both*, so its work must not be credited to #572.

## How to run

Prepare three separate **clean** Git worktrees on Linux with the same Python
runtime and dependencies: a #571 checkout, a #572 checkout and a
classification-engine checkout. Run this from outside both Hashmarks checkouts:

    python /checkouts/hashmarks-pr572/benchmarks/navigation_profile_e2e_pair.py \
      --baseline /checkouts/hashmarks-pr571 \
      --candidate /checkouts/hashmarks-pr572 \
      --workspace /checkouts/classification-engine \
      --scope classification_engine \
      --limit 5 \
      --overlap-file-limit 128 \
      --replays 4 \
      --page-cap 16 \
      --rounds 5 \
      --output /tmp/navigation-profile-e2e.json

To time one implementation without a paired comparison:

    python benchmarks/navigation_profile_e2e.py \
      --workspace ../classification-engine \
      --scope classification_engine

Optionally run a second, explicitly broader experiment with --scope .
against the same pinned checkout and source caps. A result scoped to
classification_engine is **not** a complete repository-wide observation.
Neither script is a CI workflow or requires a GPU.

## What is measured

The paired runner randomly interleaves separate processes for #571 and #572
within each seeded round, selecting exactly **two permitted logical CPUs**.
Each process creates a disposable CodeMap index and artifact database outside
the consumer tree. It measures the initial index synchronization separately
(preindex), then four types of *complete* public navigation_profile requests:

1. First profile: index sync, selected targets, bounded source observations,
   derived overlap groups, cursor qualification and response.
2. Fresh replay: repeated first-page requests with per-request sync and
   source-revision checks, with medians of both process CPU and elapsed time.
3. Wide preview: changes the presentation binding without relaxing freshness.
4. Group continuation: each actual cursor request (up to 16 pages) from the
   family with the largest eligible group continuation.
5. Site continuation: bounded follow-up pages within one selected overlap
   group, using the same single cursor-loop implementation.

GC remains enabled. All source acquisition and syntax parsing are performed by
CodeMap, not by a second scanner in the benchmark. Source files are not changed.

## Evidence integrity

The pair runner checks clean tracked worktrees, pinned commit identities,
same workspace revision and options, same two-CPU affinity, and the same
version-neutral disclosed navigation facts across ALL rounds and versions:
target selectors, summary, overlap sample boundaries, skip reasons, every
observed group record and group continuation page.

After the [Hashmarks pagination review](NAVIGATION_PROFILE_SELF_DOGFOOD_0_38_0.md#pagination-after-pr-589),
the comparison includes both endpoints of `scanned_path_range` in the local
digest. Reports retain hashes without exporting the sampled paths. A missing
repository identity or a change between the first request and wide preview
also invalidates a run. Use the same benchmark script on both observers.
Older shape hashes omit the range and cannot be compared directly.

The benchmark does NOT compare evidence_identity, producer implementation
hashes, or cursor prefixes between versions: those are correctly bound to the
version and must be different when their owner changes. No cursor crosses a
process or version boundary. **Any disclosed-data mismatch rejects the
performance comparison**, and the failure report is retained rather than
reporting a misleading speedup. Negative-evidence state must remain false.

If no eligible group cursor exists, pagination time is null—not a zero-time
success. The benchmark cannot certify behavioral equivalence, source
freshness for old packets, or unobserved search coverage.

## Remaining limits / no unsupported speedup claim

- A two-CPU affinity standardizes the process CPU set, but OS file caches,
  Python GC, background load and CPU frequency may still vary between rounds.
- Initial indexing is reported separately from actual profile latency.
- The harness measures group and site cursor pagination separately, each
  bounded to the requested maximum page count.
- An edit mid-query is not induced by the benchmark; adversarial source-edit
  and cursor-invalidation tests remain responsible for that safety property.
- No source code or raw source bytes are included in output receipts.
- This session's working container cannot clone the private consumer checkout.
  The actual benchmark instead ran inside the private classification-engine
  GitHub Actions runner, with its source retained in that checkout.
- Previously measured AST traversal and name-index component improvements
  cannot be multiplied together or presented as complete CodeMap speedups.

## Decision rule

Record qualified first, replay, wide-switch and continuation **wall AND CPU**
medians separately, including null/unavailable and regression cases.
Preserve the complete JSON receipt. Only modify another production code path
when a repeatable, materially beneficial consumer bottleneck is isolated and
the implementation retains output, source freshness and memory bounds.


## Follow-up — full disclosed target parity, freshness and import provenance

The first paired harness compared overlap group records and selected target
names, but omitted each returned target's dimensions, call-analysis coverage,
file byte/line facts and verifier paths. Those are user-visible results, so
a regression could have been mislabeled as a successful optimization.
The benchmark's version-neutral packet fingerprint now includes the **full
target records**, top-level coverage, parser provenance, bounds, disclosed
freshness status, execution/negative-evidence state and pagination suffixes.
Only known version-bound producer/evidence identity digests and raw cursor
prefixes are intentionally excluded from *cross-version* comparisons.
The fingerprint remains local to the runner: it never publishes paths or
source facts into the JSON receipts.

The benchmark also rejects stale packets, compares the Python runtime
version, refuses dirty/untracked checked-out source files, and uses an
explicit imported-package path check to ensure a baseline subprocess
actually imports the baseline Hashmarks package rather than a previously
installed candidate. The original source-identity, policy and memory
invariants are untouched. Regression tests deliberately alter each formerly
omitted public fact and require the comparison to reject it.

These are safety and measurement-quality repairs. **No new latency speedup
has been measured** on the private classification-engine checkout.

The freshness scalar `stale` is nullable when external continuity is
unavailable. The benchmark requires public `freshness.state="current"`
and rejects `stale=True`, while retaining `stale=None` as **unknown**
in the comparison digest. This is not a new guarantee of independent
source freshness: CodeMap's own per-request indexed member and revision
qualifications remain the authority. A regression with `stale=None`
prevents treating unknown as an explicit negative fact.


## Follow-up — bounded site cursor coverage and private error receipts

The first end-to-end harness measured group cursors but not continuation of
a group's own site list. A large group can span several site pages even
when it is the only overlap group. We now measure **both** pagination modes
using a single shared bounded cursor loop and compare their output digests
across the paired versions. When no eligible site continuation exists, its
latency is null rather than a zero-time success. A fixture verifies two
site continuation pages and the exact joined cursors without replaying a
cursor across implementations.

On an unsuccessful subprocess, the pair runner previously embedded the
last 1,800 characters of stderr in the failure receipt. Such text might
contain private Python source fragments. It now preserves only exit code
and the SHA-256 of stderr; malformed stdout likewise yields only a digest.
These diagnostics remain auditable without printing potentially authored
source content. Neither change alters production CodeMap source reads,
parser behavior, cursor authority or the existing memory budget. No new
end-to-end consumer speedup is claimed.


## First qualified real-repository receipt (2026-12-14)

[Private consumer PR #1461](https://github.com/Hugloss/classification-engine/pull/1461)
ran [Actions #49332473300](https://github.com/Hugloss/classification-engine/actions/runs/49332473300).
The **measurement step succeeded** with `qualified: true`, **zero**
evidence/authority comparison failures and **three randomized paired rounds**
on two logical CPUs (`[0,1]`, Python `3.14.4`).
The workflow overall was **red only because artifact upload failed at the
existing repository storage quota**. A complete private, machine-readable
[JSON receipt comment](https://github.com/Hugloss/classification-engine/pull/1461#issuecomment-7706000877)
retains all six trial records, timings, group fingerprints and revisions
without raw source text.

Pinned baseline: `e869b7cb30456b962ebeaa6784f201561dd628cf`
(Hashmarks #571). Pinned candidate:
`97bf74143217ca68b8b73c6b12dcb9ea17c764c8` (Hashmarks #572).
Private consumer checkout:
`a3f04abfc758aa042d078012f0a8feb16b76fa57`.
The measurement covers **only the `classification_engine` scope**, not all
experiment, test or tool directories.

| Complete phase | #571 wall ms | #572 wall ms | Wall old/new | #571 CPU ms | #572 CPU ms | CPU old/new |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Preindex (separate) | 16,399.34 | 16,479.92 | **0.995×** | 12,322.10 | 12,396.66 | **0.994×** |
| First profile after indexing | 4,092.67 | 3,959.71 | **1.034×** | 4,083.62 | 3,947.89 | **1.034×** |
| Source-validated replay | 3,173.01 | 1,211.64 | **2.619×** | 3,154.60 | 1,202.67 | **2.623×** |
| Wide-preview switch | 3,620.79 | 1,200.84 | **3.015×** | 3,611.70 | 1,191.81 | **3.030×** |
| Group continuation | 3,182.87 | 1,250.11 | **2.546×** | 3,173.65 | 1,238.61 | **2.562×** |
| Site continuation | 3,230.36 | 1,232.96 | **2.620×** | 3,220.71 | 1,212.91 | **2.655×** |

Each run observed **60 source files, zero skipped**, with identical
file-name (8), symbol-name (100), Python-body (2), default-value (53) and
body-shape (5) group counts. The symbol-name pagination was complete:
**12 group continuation pages and two site continuation pages, neither
truncated**. All disclosed target records, repository coverage, sample
bounds and public group/site pages matched the baseline in all runs; source
and producer-owned identity rules remained enforced independently.

**Finding:** repeated complete navigation requests were **2.5–3× faster**
with #572 while the first request improved only ~3.3%, and the separate
cold indexing stage regressed slightly (~0.5%). The indexing regression
is retained, not omitted. No aggregate factor combining preindex and
profile medians is claimed, and component/AST speedups must not be multiplied
by these end-to-end results.

**Limits:** three randomized paired rounds do not establish narrow
confidence intervals or performance under concurrent load. CPU affinity
standardized the process CPU set but not frequency, OS caching or background
work. No mid-query source edits were induced by the benchmark; existing
regression controls provide the associated freshness and cursor evidence.
This run only measured source-visible indexed files in the selected scope
and must not be described as exhaustive repository-wide navigation.
