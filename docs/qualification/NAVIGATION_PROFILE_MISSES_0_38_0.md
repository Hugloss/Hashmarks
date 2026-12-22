# Navigation-profile misses found by self-dogfood (0.38.0 working tree)

This is a misses report, not a requirement. Each item below is a place where
`navigation-profile` already computes repository evidence, or already knows a
bound it applied, but the profile packet does not let a consumer see it. The
asks are projection/qualification improvements inside the existing owners;
none of them needs new semantics, a new graph, or a consumer decision.

Method: run the profile on Hashmarks itself, then re-run the same queries with
raised bounds (`structural-locality --call-limit 1024 --ref-limit 1024`,
`navigation-profile --overlap-file-limit 4096`) and diff the packets. All
numbers are from the uncommitted 0.38.0 working tree (including the
parse-phase diagnostics), warm state, `--path hashmarks --limit 5`.

```sh
hashmarks --workspace . --state-dir /tmp/hm-misses navigation-profile \
  --path hashmarks --limit 5 --overlap --diagnostics
hashmarks --workspace . --state-dir /tmp/hm-misses navigation-profile \
  --path hashmarks --limit 5 --overlap --overlap-file-limit 4096 --diagnostics
hashmarks --workspace . --state-dir /tmp/hm-misses structural-locality \
  TARGET --max-depth 1 --call-limit 1024 --ref-limit 1024
```

## 1. Unresolved caller candidates are reduced to a count

`structural-locality` returns `nodes[].unresolved_caller_candidates` as
identified dicts (`path`, `line`, `source`, `target`,
`candidate_symbol_ids`, `candidate_search` qualifications).
`navigation_profile._measure` (`hashmarks/codemap/navigation_profile.py`)
projects only `len(...)` into `coverage.unresolved_caller_candidates`.

Evidence — `hashmarks/mcp_server.py::build_server`:

- Profile: `unresolved_caller_candidates: 5`,
  `target_exact_caller_count: 29`, `exact_test_caller_files: 15`.
- Raised-limit locality: all five candidates are uniquely identified test
  call sites, e.g. `tests/test_evidence_presentation_contract.py:615`
  (`test_actual_sdk_advertises_all_format_selectors`),
  `tests/test_evidence_presentation_contract.py:702`,
  `tests/test_mcp_readiness.py:36`, `tests/test_mcp_surface.py:841`,
  `tests/test_navigation_diagnostics.py:186` — each with a complete
  `candidate_search`. A profile consumer cannot tell which call sites were
  not promoted to exact callers without re-running locality separately.

Ask: project a bounded list of the candidate identities (with their
`candidate_search` qualifications preserved) instead of, or alongside, the
count. Bounded like the other projections; the count stays for consumers
that only need magnitude.

## 2. The overlap file-limit tail is not quantified

Default overlap scans the first 256 sorted scoped files; the packet reports
only `more_files: true`. It does not report how many eligible files were
left unscanned, or where the unscanned range starts. `len(paths)` is already
available in `navigation_overlap()`.

Evidence — `--path hashmarks`:

| Run | Files observed | `python_bodies` | `python_body_shapes` | `python_defaults` | `symbol_names` | `file_names` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Default (256) | 256 of 281 | 11 | 12 | 200 | 1,234 | 46 |
| `--overlap-file-limit 4096` | 281 | 15 | 15 | 212 | 1,335 | 52 |

The default packet therefore misses 4 exact-body groups, 3 shape groups,
12 default groups, 101 symbol-name groups and 6 file-name groups that exist
in the unscanned tail (`producer_identity.py` → `watcher.py`). An
independent exact-body scan of all 281 files confirms the default packet
misses nothing *within* the scanned sample; the loss is purely the tail.

Ask: report the eligible/unscanned file count (and first unscanned path)
in the overlap packet and the table line, next to `more_files`. This is a
qualification fact the owner already knows, not a change to the bound.

## 3. Call-limit truncation magnitude is a boolean

`coverage.call_limit_reached` is `any(...)` over the unresolved list; the
packet does not say how many call rows were cut or how much context that
hid. The same unresolved list already carries the `call-limit-reached`
reason, so a count is a projection, not new work.

Evidence — `hashmarks/adapters/maven_dependency.py::maven_dependency_observation`
(default limits 64/256 vs raised 1024/1024, identical depth):

| Bound | `symbol_count` | `context_lines` | `external_or_unindexed_call_count` |
| --- | ---: | ---: | ---: |
| Profile default | 5 | 373 | 57 |
| Raised locality | 6 | 381 | 83 |

The profile flags the limit but hides a sixth symbol and 26 external calls.
For comparison, `build_server` and `navigation_overlap` are dimension-identical
at raised limits, so this is target-specific truncation, not a general
under-count.

Ask: report a truncated-row count (or equivalent bound fact) alongside
`call_limit_reached`, so a consumer can tell a one-row cut from a large one.

## Not misses (checked, bounded by design)

- **Trivial bodies** (243 in the default run) and **node-limit bodies**
  (27, >512 nodes) are deliberately excluded from exact/shape comparison;
  counts are reported. No exact duplicate among non-trivial in-sample
  bodies was missed.
- **Unsupported-scope shapes** (287) retain exact-body evidence and lose
  only the renamed shape key; the exclusion is counted by state. A
  per-construct breakdown would be nice-to-have, but no concrete duplicate
  was found that only a shape key would have caught.
- **Verification previews** show 3 paths and report
  `verification_paths_omitted`; the omitted set is a preview bound, not a
  silent drop.

## Boundary

These are repository-evidence projections. They do not ask Hashmarks to
decide sufficiency, recommend refactors, or change any bound, limit, or
ranking. The evidence identities of existing packets change only if a new
field is added, which the team should version deliberately.

## Resolution

All three items are implemented in the working tree:

1. Target `coverage` adds `unresolved_caller_candidate_sites` (preview of
   eight, with `candidate_search` qualifications preserved) and
   `unresolved_caller_candidates_omitted`; the historical count is kept.
   `build_server` now shows all five candidate sites.
2. Overlap samples report `files_eligible`, `files_unscanned` and
   `first_unscanned_path` (via a `navigation_file_count` store query over
   the sample's own admission set), and the table shows the unscanned
   count and first unscanned path.
3. The call-limit marker records `truncated` outgoing rows per symbol;
   target `coverage` adds `call_limit_truncated_rows` (summed across the
   one-hop symbols) alongside `call_limit_reached`. The table's
   `[limited: calls]` label shows the truncated count when positive.

## Second pass (limit 16, full and default overlap)

Re-audited with the fixes in place. Every remaining flag on the 16 longest
targets is a qualified bound, not a dropped fact:

- `unresolved_caller_candidates_omitted` is non-zero only for
  `WorkspaceMapStore.__init__` (12 candidates, 8 shown) — the same
  preview-plus-omitted-count pattern as `verification_paths`.
- `alias-unresolved` (`navigation_overlap`, `project_initial_task`) is an
  aggregate resolver reason with no site-level data behind it; the
  underlying candidate sites are still projected, and the reason is
  documented in `STRUCTURAL_LOCALITY.md`.
- `unresolved_call_count`, `external_or_unindexed_call_count` and
  `forwarding_unknown_symbol_count` are dimension counts; the
  `structural-locality` detail view carries the identities, as the table
  footer directs.
- Relaxing the unsupported-scope shape gate turns 348 bodies into shaped
  observations but produces no new cross-file shape group that exact or
  shape evidence does not already report, and no node-limit body shares
  an exact body with another file. The gate hides no evidence here.
- Evidence identity is stable across repeated runs, cursor continuations
  retain the new tail fields, and explicit-target overlap truncation
  reports `files_eligible`/`files_unscanned`/`first_unscanned_path`
  correctly.

No further projection fixes are outstanding from this dogfood.

## Third pass (oh-goon consumer, Python 3.13 runtime)

Running the fixed producer against oh-goon's `backend/src` (992 Python
files) under Python 3.11 initially reported 23 parse failures; every one
was 3.11-incompatible syntax (`type` aliases, generic functions) in a
`>=3.12` codebase, and all 23 parsed under Python 3.13 (eligible count
7916 → 8185). That was a correctly reported runtime mismatch, not a
producer defect. The remaining genuine gap was that byte-bound overlap
skips under the default 8 MiB sample reported only a count and reason
tally. Overlap samples now also report `first_skipped_path`, disclosed
only when every skip is a measurement reason (byte budget, syntax
unavailable, parse failure) so availability failures keep their
aggregate-only identity; it is carried by the public evidence adapter
and shown in the table as `First skipped:`.

The 23 parse failures were likewise correctly reported, but unexplained:
`parser_provenance` carried the interpreter version without connecting it to
the exclusions. `coverage` now adds `python_interpreter_ceiling` when Python
parse failures occur under an interpreter below the nearest ancestor
project's declared `requires-python` minimum (read once through the existing
source-member authority), naming the interpreter, declared floor, manifest,
and parse-failure count. The field states the ceiling relationship only; it
does not attribute individual files to grammar, and remediation (a newer
runtime) stays with the consumer.
