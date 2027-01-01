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

## Find a callback behind repeated assignments

For `from core import render as draw`, start with the exported name. No
alias, consumer path or line number is required.

```bash
hashmarks structural-locality core.py::render --result-mode dependents-context
```

For a qualified Python import, the existing token stream samples up to
eight distinct lines per spelling after an opening parenthesis or comma,
optionally after a keyword such as `handler=`. A four-row preview with
one dominant alias can show the first two uses, an interior use and the
last. The sample favors different surrounding spellings and argument
forms, then spreads examples across repeated uses. Several similar uses
can still fall outside the sample. Indexed method candidates keep priority.
`dependents-context` also shows the preceding line for an argument split
immediately after a delimiter. A longer split may still hide the callee.

When `possible_references.unshown_alias_locations` is present, it gives
up to eight additional sampled lines. Pass the map to
`cm.source.scoped_anchors(locations)` or use the displayed paths and lines.

```bash
hashmarks source-observation use.py:305 use.py:306 use.py:307 use.py:308 --result-mode anchors
```

These are possible mentions. A parameter, a shadowed name and a tuple
can have the same spelling. Further uses may lie outside both samples.
Check the new source revision before combining results across edits.

For example, four rows shown, 60 omitted and 240 occurrences outside the
sample account for 304 matches in the [dense alias example](https://github.com/Hugloss/Hashmarks/blob/2c93858c1c646d843a0034f719431403ae0e64f1/docs/qualification/evidence/alias-sampling-20270101/REPORT.md.txt).
The path nomination limit was never reached in that example.

## Find a composed attribute key

For `core.py::render`, both dependents modes can show
`getattr(core, "ren" + "der")` under `possible_attribute_keys`.
The group counts observed compositions separately from literal matches
and exact callers. Adjacent strings also qualify. Use `dependents-context`
for the authored lookup and key lines from the same source revision.

The search intersects bounded Python module imports with indexed
`getattr` calls. Additional paths use only the remaining path, byte and
occurrence budgets after the original candidates. Only direct literal
arguments on a qualified module spelling are considered. A third positional
default does not change the key. Variables, arbitrary expressions and
shadowed names may leave no row. Runtime binding remains unknown.

## Find the missing evidence

| What the result says | What to check next |
| --- | --- |
| A caller group has an empty `shown` and `omitted=0` | No rows were observed in that group. Check the search bounds and freshness below. |
| A caller group has `omitted>0` | `omitted_from_other_files` counts rows outside the target file. `unshown_other_files` lists observed files entirely absent from the preview. Use the default mode with `--max-depth 0` and the same reference limit to expand caller rows. |
| `indexed_call_candidate_bound_complete=false` in either dependents view | Read `caller_bound_reasons`. For `reference-limit`, raise `--ref-limit` or MCP `ref_limit` up to 1024. |
| `caller_reference_bound_complete=false` in `member` or `member-brief` | Read `caller_reference_incomplete_reasons`. Switch to `dependents` to exceed the member cap of 32 reference candidates. |
| `unobserved_match_count=unknown` | A bound, incomplete source observation or unsupported lookup prevents counting missed matches. This is separate from known omissions and occurrences outside the sample. Absence of the field gives no repository-wide count. |
| `reexport-spelling-not-searched` in `alias_gaps` | The member view searched direct aliases. Repeat the same target with `expanded_result_mode` to include additional qualified spellings within its bounds. |
| `candidate_bound_reached=true` or `alias_gaps` in possible references | Complete source coverage applies only to selected paths. Trace renamed imports through their re-exports. A callback such as `map(draw, xs)` may use a different name from the target. |
| `additional_indexed_call_candidate_paths` is positive | More paths were observed in the inspected references. If `expanded_result_mode` is present, repeat with `dependents-context`. Deduplicate earlier locations. With `indexed_call_candidate_tail_unknown=true`, the number beyond the inspected references is unknown. |
| `source-unavailable` or `source_coverage=unknown` | Respect visibility restrictions. The number of missed matches is unknown even if `source_occurrences_not_examined=0`. A positive value counts observed occurrences outside the sample. |
| `scope=unsupported-name-nomination` or `no-indexed-source-candidates` | The name search was unsupported or selected no indexed source. Inspect known visible imports and call sites directly. |
| The lookup fails | No caller result was established. Missing and denied selectors receive the same guidance without repeating the requested path. Verify the workspace and exact symbol with `hashmarks find render`, then retry the corrected target. |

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
