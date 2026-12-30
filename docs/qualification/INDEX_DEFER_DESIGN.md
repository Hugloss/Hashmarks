# Deferring secondary-index maintenance during bulk sync: design intel

Status: **not implemented**. This records what a spike proved, what it did
not prove, and the conditions a real change must meet. Do not implement
from this note alone without re-running the spikes on the pinned HEAD.

## Why it was considered

Cold sync (~40 s) is dominated by `set_file` insertion: `executemany`
~14.7 s and `execute` ~5.1 s in a cProfile of a fresh `CodeMap.sync()`.
The index database holds ~3.1M `lexical` rows, ~184k `edge` rows and
~17k `symbol` rows. Secondary indexes are created once at store init
(`CREATE INDEX IF NOT EXISTS` in the historical `repository_index_store.py`
layout; the current definitions belong to
[`hashmarks/store/_map_store.py`](../../hashmarks/store/_map_store.py)), not
per sync, so "defer index creation" is the wrong framing: the question is
whether secondary-index *maintenance during bulk insertion* can be
deferred and rebuilt once per sync.

## Spike evidence (2026-12-27, Python 3.14.7, self-index)

Bulk-inserting the real row sets (lexical 3,100,975; edge 184,077;
symbol 16,725) into a fresh schema:

| Variant | Insert | Rebuild | Total |
| --- | --- | --- | --- |
| Indexes present | 15.89 s / 14.00 s | — | 14.0–15.9 s |
| Indexes dropped, rebuilt after | 9.70 s / 8.08 s | 3.69 s / 2.71 s | 10.8–13.4 s |

Dropping and recreating all 23 secondary indexes on an existing synced
database takes 2.85 s. Expected saving: **~2–4 s of ~40 s cold sync
(5–10%)**, not the 15–25% of insertion time alone. Warm sync (~0.14 s)
is unaffected either way.

## Safety facts established

- The whole sync runs inside one `publication_transaction()`
  (`indexing_lifecycle.sync`). WAL readers keep seeing the previously
  committed generation, so dropping indexes inside the uncommitted
  transaction is not visible to readers.
- `DROP INDEX` / `CREATE INDEX` are transactional in SQLite: a rollback
  restores the prior index set. A crash leaves the committed database
  untouched.
- Sync-time reads only need primary keys: `derived_nodes(path)` and
  `file_reuse_rows` use `path` PK lookups / `EXISTS` on `derived_node`;
  `file_row` uses the `file_map` PK. Secondary indexes are not read
  during `_sync_index_discovered`.
- Two indexes (`symbol_name_lower_idx`, `symbol_qualname_lower_idx`)
  use the deterministic custom SQL function `hashmarks_lower_16_0_0`;
  any rebuild path must go through a connection that registers it
  (the store's `configure_sqlite_connection` path does).

## Conditions for a real implementation

1. Drop only secondary indexes (never primary keys / `WITHOUT ROWID`
   PKs), inside the publication transaction, before the first bulk
   `set_file`, and recreate them before the transaction commits.
2. On any failure, rely on transaction rollback to restore indexes;
   add a test that a failed sync leaves the store queryable and the
   index set intact.
3. Re-measure with interleaved cold-sync pairs in both orders against
   the pinned baseline receipt; ship only if the ~2–4 s saving repeats.
4. Keep `batch_size` and `publish_persisted` progress reporting
   unchanged — they are not the cost driver.
5. Do not change schema versioning or `_schema_is_current` semantics;
   index set after sync must be byte-identical in name and definition.

## Verdict

The isolated insertion timings exclude publication and crash recovery.
A full sync comparison is still needed. The subsequent
[lexical-only experiment](LEXICAL_DEFERRAL_EXPERIMENT.md) did not
produce a repeatable gain.
