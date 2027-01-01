# Reading caller coverage before a signature change

Start with an exact symbol. Substitute your own repository path and qualified name.

```bash
hashmarks structural-locality core.py::Engine.render --result-mode dependents
```

In MCP, use `structural_locality({"target":"core.py::Engine.render","result_mode":"dependents"})`.
All four compact caller views report `negative_evidence_admissible=false`.
Even an empty preview leaves other uses possible.

## Count callers, lines and mentions separately

- **`exact_callers`** groups static calls by file and enclosing caller. Two
  calls on each of ten lines in one function give one row and ten observed
  lines. Check `observed_call_line_count`, `observed_call_lines` and
  `omitted_call_lines` when present. The list retains up to eight lines,
  including the representative `line`. Read the function for individual calls.
- **`unresolved_caller_candidates`** contains calls whose target remains
  uncertain. Inspect imports and local bindings before attributing them.
- **`possible_references`** contains name matches. Check the surrounding
  source for callbacks, renamed imports and unrelated receivers. Merge
  `unshown_call_candidate_locations` with displayed candidate locations by
  path and line. A second spelling on that line adds no new location.
  If a member view omits the group, request `dependents`.

## Find the missing evidence

| What the result says | What to check next |
| --- | --- |
| A caller group has an empty `shown` and `omitted=0` | No rows were observed in that group. Check the search bounds and freshness below. |
| A caller group has `omitted>0` | `omitted_from_other_files` counts rows outside the target file. `unshown_other_files` lists observed files entirely absent from the preview. Use the default mode with `--max-depth 0` and the same reference limit to expand caller rows. |
| `indexed_call_candidate_bound_complete=false` in either dependents view | Read `caller_bound_reasons`. For `reference-limit`, raise `--ref-limit` or MCP `ref_limit` up to 1024. |
| `caller_reference_bound_complete=false` in `member` or `member-brief` | Read `caller_reference_incomplete_reasons`. Switch to `dependents` to exceed the member cap of 32 reference candidates. |
| `candidate_bound_reached=true` or `alias_gaps` in possible references | Complete source coverage applies only to selected paths. Trace renamed imports through their re-exports. A callback such as `map(draw, xs)` may use a different name from the target. |
| `additional_indexed_call_candidate_paths` is positive | More paths were observed in the inspected references. If `expanded_result_mode` is present, repeat with `dependents-context`. Deduplicate earlier locations. With `indexed_call_candidate_tail_unknown=true`, the number beyond the inspected references is unknown. |
| `source-unavailable` or `source_coverage=unknown` | Respect visibility restrictions. The number of missed matches is unknown even if `source_occurrences_not_examined=0`. A positive value counts observed occurrences outside the sample. |
| `scope=unsupported-name-nomination` or `no-indexed-source-candidates` | The name search was unsupported or selected no indexed source. Inspect known visible imports and call sites directly. |
| The lookup fails | No caller result was established. Verify the workspace and exact symbol with `hashmarks find render`, then retry the corrected target. |

For incomplete scans, `source_coverage_reasons` summarizes the source
observer's reasons without naming files. A `source-size-bound` means a
read exceeded the member or remaining byte limit. With
`scope-byte-budget-exhausted`, no budget remained for a later member.
Inspect smaller visible sections of the relevant sources. For unreadable
text, an unavailable member or `coverage-unknown`, leave the number of
missed matches unknown. A filtered path may never enter the selected set.

Check `freshness.state` for the index and `possible_references.source_freshness`
for the source scan. A current index can accompany unknown or stale source.
After edits, repeat the query with refresh enabled. If uncertainty persists,
retain it when reporting the observed callers.

See [structural locality](STRUCTURAL_LOCALITY.md#check-for-callers-outside-the-edited-file)
for the detailed bounds.
