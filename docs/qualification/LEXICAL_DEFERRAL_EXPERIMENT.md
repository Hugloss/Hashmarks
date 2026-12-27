# Lexical insertion experiment

**Rejected.** In five interleaved pairs the mean file reconciliation
time was 24.7 versus 24.8 seconds. The rows matched, but the measured
phase showed no repeatable gain. The implementation was reverted.
The following describes the original hypothesis and proposed design.

## Why this, and why now

Cold sync (~40 s) is the only remaining large cost; warm sync is 0.14 s
and repeated profile requests reuse snapshots. Within cold sync,
`executemany` is ~14.7 s, and the `lexical` table alone holds ~3.1M of
~3.3M inserted rows. The full index-deferral spike saved only 2–4 s at
publication risk, but the lexical-only subset is both the dominant row
volume and the safest slice:

- `lexical` is `PRIMARY KEY(token,path,line) WITHOUT ROWID`. Today
  `set_file` inserts each file's rows sorted by token only, so PK
  insertion jumps around the B-tree across files.
- Nothing during `_sync_index_discovered` reads `lexical` (sync-time
  reads use only `file_map`/`derived_node` primary keys), and the whole
  sync runs in one publication transaction, so deferred rows are
  invisible to readers until commit.
- `set_file` has exactly two callers: the bulk path
  (`_sync_index_file`, line 903) and single-member reconciliation
  (`_reconcile_member`, line 1474). Deferral can be scoped to the bulk
  path only; the single-member path stays byte-for-byte unchanged.

## Expected gain (stated before editing)

Globally sorted `(token, path, line)` insertion should make PK
insertion sequential. Target: **2–5 s off cold sync** (5–12%), proven
by interleaved cold-sync pairs in both orders against the pinned
baseline receipt. If the gain does not repeat, revert — do not
compensate with broader index deferral.

## Design

1. Add a store-owned deferral context (e.g. `defer_lexical_writes()`)
   that collects `(path, token, line)` rows instead of inserting them
   in `set_file`. The `DELETE FROM lexical WHERE path=?` still runs
   immediately, so stale rows for a rewritten file cannot survive.
2. Enter the context only inside `_sync_index_discovered`'s
   `bulk_file_writes` block. On exit, insert all collected rows in one
   `executemany` sorted by `(token, path, line)`, still inside the
   publication transaction.
3. On any exception, the publication transaction rolls back; the
   deferral buffer is discarded with it. No partial lexical state can
   publish.
4. Keep `lexical_path_idx` maintenance as-is (one secondary index);
   this change is PK-order only.
