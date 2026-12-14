# Navigation warm-request CPU attribution — profile-only follow-up

**Scope:** Hashmarks PR #572 on top of #571, with an opt-in profiling tool.
This follow-up does **not** change source qualification, production navigation,
retention bounds, public evidence, or its source-sync frequency.

## Why this follows the qualified end-to-end experiments

On the frozen private classification-engine consumer, two independent
three-pair, two-core runs measured repeated complete navigation at **2.619x**
and **2.690x** relative to PR #571. Wide previews measured 3.015x and 3.026x.
Cold indexing remained negative/neutral at 0.995x and 0.998x. These are
historical **uninstrumented** comparisons, preserved in
[NAVIGATION_PROFILE_E2E_BENCHMARK_20261214.md](NAVIGATION_PROFILE_E2E_BENCHMARK_20261214.md).
Neither repeatable speedup nor high process-CPU fraction establishes which
remaining code path is expensive.

## New instrumented CPU observation

Run against one pinned candidate checkout, one clean consumer checkout and
one stable source scope, on Linux with exactly two permitted CPUs:

```bash
PYTHONPATH=/checkouts/hashmarks-pr572 \
HASHMARKS_BENCH_EXPECTED_PACKAGE=/checkouts/hashmarks-pr572/hashmarks \
python /checkouts/hashmarks-pr572/benchmarks/navigation_profile_cpu.py \
  --workspace /checkouts/classification-engine \
  --scope classification_engine --limit 5 --overlap-file-limit 128 \
  --requests 3 --top 20 --output /tmp/navigation-profile-cpu.json
```

The benchmark uses the public CodeMap request throughout. It preindexes in a
disposable external state directory, warms the unchanged request, then profiles
**the complete repeated request**, including its mandatory `index.sync()`,
source revision validation, target evidence, overlap grouping/reuse, and response
projection. The profiler measures **process time**, not only elapsed time.
Each profiled replay must match a version-neutral digest of the complete public
first-page evidence; stale or strengthened negative evidence is rejected.

The receipt contains: exact checkout revisions, Python/affinity, observed
public-shape digest, per-request profiled CPU and wall medians, exclusive CPU
by Hashmarks code-owner module group, selected inclusive root call costs, and
the top Hashmarks-owned functions. **External/consumer callsite paths and
function names are aggregated**, not serialized. Source files are read only
through CodeMap; no second benchmark scanner is introduced. There is no
persistent profiler cache, telemetry, artifact upload, source export or
production API change.

## Important interpretation limits

- cProfile overhead changes runtime costs. Profiled CPU times are **not**
  comparable with the uninstrumented two-core latency medians and must not be
  used to claim a speedup.
- Exclusive time is grouped by the module executing the instructions;
  indexing and database work can call other modules or C functions.
- Inclusive roots (`index_sync`, `target_measurements`,
  `overlap_observation_and_projection`, `full_navigation_profile`) may
  overlap and **must not be summed**.
- A cumulative function hot spot identifies a candidate, not a proven causal
  performance improvement. Runtime/environment noise remains.
- A source replay parity result does not prove arbitrary source-drift
  correctness; dedicated revision/cursor regressions remain authoritative.
- Previously qualified consumer benchmarks measured the
  `classification_engine` scope only, not the entire repository.

## Evidence status and next decision

The profiling tool is new in this PR. **No measured CPU breakdown is claimed
until its consumer workflow completes and the receipt is checked.**

If repeated observations place material self CPU in source revision checks,
first inspect canonical source/member and index-sync call counts without
skipping checks. If cost is in derived evidence or the final packet, first
measure reusable computations at the current owner. Preserve any neutral or
negative findings, especially the unchanged cold-indexing cost. Only then
consider a bounded production optimization with public-shape parity and
freshness/revision tests.
