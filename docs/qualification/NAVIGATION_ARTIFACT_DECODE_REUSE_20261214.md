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
