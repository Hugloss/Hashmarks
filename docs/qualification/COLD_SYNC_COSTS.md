# Cold sync cost and parse-error classification (#697)

Measured on this checkout (Hashmarks `muse/milestone3`), fresh state
directory and fresh `XDG_CACHE_HOME` (isolating map, artifact, and
shared base-snapshot caches):

| Metric | Value |
| --- | --- |
| Discovered / indexed | 1749 files |
| Parsed / reused artifacts | 1679 / 70 |
| Total sync seconds | 28.1 |
| `cache_state` | `cold` |
| Parse errors | 0 |
| Files per second | 62.2 |

Phase attribution from sync economics (`phase_seconds`):

- `file_reconciliation` 28.0s — parsing and deriving dominates.
- `discovery` 0.07s, `digest_batches` 0.05s, `reuse_rows` 0.001s.

`navigation-profile --diagnostics` separates sync from navigation
phases on the same generation; the two must not be summed, as they
measure different work. A warm sync (shared artifact cache reused)
reported `reused_artifacts: 1748, parsed_artifacts: 0`.

## Parse-error classification

Sync economics now report `parse_error_causes` alongside the count,
classified by `classify_parse_error` in `indexing_lifecycle.py`:

- `syntax` — `SyntaxError:` / `ValueError:` parse failures.
- `encoding` — unqualified source encoding.
- `provider-unavailable` — native syntax provider absent.
- `provider-changed` — grammar signature changed mid-ingestion.
- `other` — anything else.

This corpus produced no parse errors; the classification is exercised
by synthetic fixtures in `tests/test_parse_error_causes.py`. The
earlier self-check report of ~24 parse errors came from a corpus
including invalid fixtures; invalid-fixture errors are expected and
classified as `syntax`/`encoding`, not defects.

## Remaining

CPU attribution per phase (wall-clock here) and a second-corpus
comparison remain open; the phase split above is the current native
diagnostic and needs no new telemetry.
