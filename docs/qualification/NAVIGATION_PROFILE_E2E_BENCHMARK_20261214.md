# Navigation profile — two-core end-to-end benchmark qualification

**Status: runnable harness and regression controls; NO verified classification-engine
end-to-end timing or new speedup claim.**

## Repository and revision

Consumer: private Hugloss/classification-engine. Its main HEAD was
6ec4c64f90225cdcb7cd3ce75c974db921cf4173 when inspected on 2026-12-14.
Git-tree metadata showed 238 non-test Python files totaling approximately
2.16 MiB across classification_engine, experiments, tools and examples.
This inventory was **not a benchmark execution**.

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
- This session's execution environment cannot clone the private consumer
  worktree and cannot access GitHub over its local Git transport. Therefore
  no real classification-engine end-to-end timing has been run here.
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
