# Decoded artifact reuse — warm synchronization follow-up (2026-12-14)

**Owner:** the existing content-addressed `ArtifactStore`; no new durable
cache, source observer, producer, index generation or public evidence authority.

## Measured reason for the change

Third qualified `classification-engine` paired benchmark:
[run #49369761176](https://github.com/Hugloss/classification-engine/actions/runs/49369761176)
(three randomized pairs, two CPUs, #571 `e869b7c` vs #572 `6a7afe6`)
returned **2.5409x** uninstrumented warm navigation improvement, but still
**1039.72 ms** per repeated request. Initial indexing remained a negative
control at **0.9697x**.

A separate **instrumented** three-request profile located nearly all
request CPU in the index sync: `index_sync` 3807.04 ms inclusive vs
`navigation_profile` 3901.65 ms (97.6%) under `cProfile`. The top
self-time was `ArtifactStore.get` and decoding millions of immutable
`LexicalRecord`, `EdgeRecord` and `SymbolRecord` rows, not overlap
observation. These instrumented absolute timings contain profiler overhead
and are **not comparable** to the uninstrumented 1039.72 ms.

[Complete paired receipt](https://github.com/Hugloss/classification-engine/pull/1461#issuecomment-7711027563)
and [complete profiler receipt](https://github.com/Hugloss/classification-engine/pull/1461#issuecomment-7711028300)
are private to the consumer PR.

## Implemented candidate (requires new paired proof)

- Retain already-decoded, immutable `ParsedArtifact` objects in the
  *existing ArtifactStore instance*, keyed by content-addressed artifact key.
- Each `get` checks SQLite's `PRAGMA data_version` (other connections)
  and the connection's `total_changes` (same-connection changes). A changed
  token invalidates the entire disposable decoded view. `put`, `delete`,
  `clear` and `close` also discard it.
- Recheck token **after** decoding before admitting the result to prevent
  a concurrent writer from promoting a stale decoded object.
- Retain at most **2048 artifacts / 64 Mi serialized payload characters**
  per owner. Do not evict retained entries during sequential full-repository
  scans; over-budget objects follow the canonical JSON decode path.
- Keep full current-source digest checks, parser/grammar identity,
  workspace generation, policy and current row requalification unchanged;
  neither an artifact key nor this cache alone authorizes source freshness.
- Keep the persisted SQLite schema unchanged. This stores derived evidence
  in memory only, not AST trees or raw source bytes.

## Qualification contract

All existing public packet evidence must remain identical, including source
revision/cursor rejection and negative-evidence status. Test same-owner hits,
same-connection mutations, cross-connection mutations, explicit deletion and
bounded overflow, and exact artifact equality. Measure #572 pre-optimization
against this candidate in random paired two-CPU rounds; preserve cold indexing
negative controls and any unfavorable result. The 64 MiB payload budget is
**not** a precise resident-memory measurement; Python object overhead may be
larger, and a production memory budget should be measured independently.

**Evidence status:** this candidate has no measured production speedup yet.

## First real-consumer verification of the candidate

The direct two-core, three-pair private consumer benchmark completed:
[run #49372199865](https://github.com/Hugloss/classification-engine/actions/runs/49372199865).
**qualified: true, zero failures**. Baseline #572 commit `46ae1bc`, candidate
`666341a`, identical pinned consumer `9dc61e1`.

| Complete operation | Baseline wall median | Candidate wall median | Speedup |
| --- | ---: | ---: | ---: |
| Repeated navigation | 1162.5153 ms | **195.8793 ms** | **5.9349x** |
| Wide preview | 1148.0560 ms | **202.1588 ms** | **5.6790x** |
| Group continuation | 1180.4761 ms | **197.0888 ms** | **5.9896x** |
| Site continuation | 1162.3369 ms | **199.6458 ms** | **5.8220x** |
| First navigation | 3834.9552 ms | 4092.4258 ms | **0.9371x (regression)** |
| Initial indexing | 16228.0867 ms | 15576.4874 ms | 1.0418x |

The extra warm gain on top of the earlier #571→#572 ~2.6x is substantial,
but **do not multiply ratios across independent runs as a qualified direct
#571→new-#572 comparison**. The first-request regression is retained.

The separately instrumented candidate profile reported index sync 1838.80 ms
inclusive vs full navigation 2033.35 ms, and code-owner exclusive self CPU
of index-store/lifecycle 85.17 ms versus 1871.95 ms in the previous profile.
These CPU-profile absolute times contain overhead; treat them as diagnostic.

[Complete before/after JSON](https://github.com/Hugloss/classification-engine/pull/1461#issuecomment-7711283509)
and [instrumented CPU JSON](https://github.com/Hugloss/classification-engine/pull/1461#issuecomment-7711284450)
are retained on the private consumer PR. Hashmarks
[CI run #49372150324](https://github.com/Hugloss/Hashmarks/actions/runs/49372150324)
passed 7/7 checks, including **9845 pytest tests** and 19 skips, plus
8 isolated tests. The candidate's **resident-memory increase was not measured in that
initial run**. A follow-up benchmark records Linux peak process RSS for each
subprocess; this is a high-water process measurement, not an attribution of
memory to the decoded view alone.

## Direct combined #571→optimized #572 replication and memory evidence

A third independently qualified three-round, two-core consumer run compared
#571 `e869b7c` **directly** against decoded-artifact #572 `a7a3811`:
[run #49373581478](https://github.com/Hugloss/classification-engine/actions/runs/49373581478).
The consumer was fixed at `d76e2ffe`, public evidence was identical, and
**qualified: true, zero failures**.

| Complete operation | #571 baseline median | Optimized #572 median | Speedup |
| --- | ---: | ---: | ---: |
| Repeated navigation | 2730.1098 ms | **177.1424 ms** | **15.4119x** |
| Wide preview | 3111.7625 ms | **177.6907 ms** | **17.5122x** |
| Group continuation | 2742.8912 ms | **176.6613 ms** | **15.5263x** |
| Site continuation | 2751.8445 ms | **177.2324 ms** | **15.5268x** |
| First navigation | 3520.2691 ms | 3653.2074 ms | **0.9636x (negative)** |
| Initial indexing | 12343.5914 ms | 11841.3244 ms | 1.0424x |

**Important memory trade-off:** Linux peak process RSS (whole subprocess,
including Python, indexing, the code map and decoded artifacts) was
123788 / 122040 / 122060 KiB in baseline paired rounds, compared with
328904 / 352820 / 352916 KiB in optimized rounds. Median RSS was
**approximately 119 MiB vs 345 MiB**, an **~225 MiB increase**. The
64 Mi-character serialized payload limit does not directly bound Python RSS.
The speed advantage is independently verified, but a smaller retention budget
could provide a more memory-efficient operating point; this has **not** been
benchmarked and must not be presented as an improvement.

[Complete direct comparison and memory receipt](https://github.com/Hugloss/classification-engine/pull/1461#issuecomment-7711500043)
and [instrumented CPU receipt](https://github.com/Hugloss/classification-engine/pull/1461#issuecomment-7711500940)
are retained in the consumer PR conversation.

## Post-benchmark robustness follow-up

Commit `c236af6` adds a targeted key-identity gate: a corrupt persisted
artifact payload with a different embedded key cannot populate an in-memory
entry for a different SQLite lookup key. The regression test retains the
canonical database read behavior while proving no cross-key cache poisoning.
This guard does **not** change the valid, content-addressed artifact workload
measured at `a7a3811`. Its complete CI status is tracked separately.

## Configurable resident-memory follow-up (unqualified candidate)

The existing per-`ArtifactStore` immutable decoded view can now be configured
for a controlled experiment through `HASHMARKS_DECODE_REUSE_PAYLOAD_MIB`.
The default remains **64 Mi-characters** and the only valid explicitly
configured integer values are **0 through 64**; **0** disables retention.
The variable is read once per store construction. Invalid values raise
`ValueError` instead of silently changing performance policy.

The public `ArtifactStore.decoded_reuse_economics()` method returns only
`entries`, `payload_chars` and `limit_chars`, after revalidating the
SQLite change token. It is an occupancy measurement, **not an RSS limit,
freshness certificate or prediction of latency**. The unchanged artifact
key, SQLite invalidation, parser identity, repository generation and
canonical source qualification continue to govern correctness.

The next private consumer sweep will compare a fixed #571 baseline against
budgets 0/16/32/64 with independent process launches, two-CPU affinity,
randomized paired trials, public-shape parity, cold-start measurements and
per-process Linux RSS. Do not select a new production default or claim a
memory improvement until that direct benchmark succeeds; preserve negative
and adverse results.
