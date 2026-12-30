# Ordered test-navigation evidence (#777)

The `tests` CLI no longer starts with the entire path list. Its default displays
12 observed test paths, ordered by shortest observed file relationship (direct
first, qualified import chains before unqualified chains at equal depth, then
path). Each displayed path includes one shortest observed witness, its root and
relationship distance. Import distance is numeric only when every hop is a
qualified indexed import (Python unique static resolution or uniquely resolved
relative ECMAScript candidate); ambiguous relative candidates and retained
native file associations do not justify an import distance. A direct native
association ranks before a longer qualified import chain. Null import distance
qualifies the chosen shortest witness; it does not disprove another import
path. None of these relationships is a runtime-call, coverage, or
sufficient-test claim.

The reported population is scoped to the existing observed graph and depth
(default 12); a symbol query has at most 50 visible symbol candidate roots. A
root that is itself a test is separately identified, not counted as its own
dependent. Unknown/dynamic relationships, unobserved tests and bounds mean
negative evidence is inadmissible. Test roles preserve existing path-role
classification (including test support files); there is no execution list.

## Migration and replay

Use `hashmarks tests --help` for result modes. The previous full path-list
schema `hashmarks.codemap-tests.v1` remains available explicitly through
`--result-mode default` and `CodeMap.relationships.tests()`. The new default
CLI mode `navigation` is separately versioned as
`hashmarks.codemap-test-navigation.v1`; `--limit` is navigation-only, and
`--limit OBSERVED_TEST_COUNT` shows all observed rows in navigation order. The
library producer is `CodeMap.relationships.test_navigation()`. An audit of
tracked consumers found no unqualified CLI machine-reader; existing library
callers keep the full contract. The operation registry gains one result mode;
native MCP tool schemas are unchanged, but the operation-contract and MCP
manifest identities change. MCP has no standalone `tests` tool.

Use a clean detached target checkout at
`cd0fc18eca26c691fba5d0fa708ac6d30b385b48`, separate baseline and candidate
installed source environments (Python 3.11.18, frozen dependencies, MCP extra),
externally stored CodeMap state and two CPU cores. Run both against the same
pinned repository snapshot, not against the candidate's new test files:

```sh
hashmarks --workspace "$TARGET" --state-dir "$STATE" tests hashmarks/store/_map_store.py
# Candidate only:
hashmarks --workspace "$TARGET" --state-dir "$STATE" tests hashmarks/store/_map_store.py --result-mode default
hashmarks --workspace "$TARGET" --state-dir "$STATE" tests hashmarks/store/_map_store.py --limit 564
hashmarks --workspace "$TARGET" --state-dir "$STATE" change-impact 'change map-store implementation' --changed hashmarks/store/_map_store.py --presentation text
```

## Pinned actual outcome

| Observation | Before | Candidate |
| --- | ---: | ---: |
| Test path rows in default | 564 | 12 |
| Test paths observed, full | 564 | 564 |
| Affected paths observed | 803 | 803 |
| Default CLI bytes | 67,329 | 7,308 |
| Explicit full v1 bytes | 67,329 | 67,329 (byte-identical) |
| Observed but omitted test paths | 0 | 552 |
| Change-impact verification paths displayed | 0 of 6 | 5 of 6 |
| Change-impact text envelope bytes | 11,343 | 16,476 |

The two direct observed tests are
`tests/test_source_symbol_column_qualification.py` and
`tests/test_workspace_symbol_coordinate_preservation.py`. The exact full
ordered population has distances 1:2, 2:17, 3:79, 4:286, 5:160, 6:14, 7:5, 8:1.
A separate breadth-first traversal of the existing full reverse-file graph
checks shortest relationship distances and every contiguous witness edge,
with all 14 distinct displayed hops also checked against public `deps()`
resolutions.
The full v1 library result and default bounded library result equal the
respective CLI results. The expanded ordered receipt is retained losslessly
in compact JSON, with original CLI byte count and hash recorded. Native
change-impact structured data is identical before and after; classification
of `surfaces.verification` now places those rows in the readable verification
family instead of losing them within the broader presentation bound. The
existing display bound still shows only five of six. The native MCP SDK
call matches the candidate CLI structured envelope including the text.

These are output bytes, not token costs, model performance, test effectiveness,
or an agent-study result. The text envelope grows when paths become visible.
Synthetic controls cover direct/indirect order, multiple symbol roots, a root
that is a test, missing and dynamically imported files, a bounded view and
explicit full mode, ambiguous relative imports and retained native associations.
Local focused tests passed except an existing AF_UNIX permission restriction in
one service test; the identical failure was reproduced on unchanged base.
The hosted required checks must still qualify that service test.

[Raw baseline and candidate evidence, including verification receipt](https://github.com/Hugloss/Hashmarks/tree/main/docs/qualification/evidence/test-navigation-777).
