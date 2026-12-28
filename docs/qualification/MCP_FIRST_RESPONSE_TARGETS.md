# MCP first-response sizes and targets (#713)

Measured with `benchmarks/mcp_default_response_sizes.py` on this
checkout (1749 files), warm state, one representative valid request
per tool at defaults. Sizes are JSON-serialized structured payloads;
text presentation and host-delivered tokens are not measured here.

| Tool | Structured bytes | Warm seconds | Target |
| --- | --- | --- | --- |
| repository_context | 1,430 | 0.09 | ≤ 4 KB, ≤ 1 s |
| find | 5,602 | 0.03 | ≤ 8 KB, ≤ 1 s |
| task_evidence (initial) | 32,618 | 7.2 | ≤ 32 KB, ≤ 8 s |
| change_impact | 2,744 | 3.9 | ≤ 8 KB, ≤ 5 s |
| source_observation | 1,653 | 0.01 | ≤ 4 KB, ≤ 1 s |
| repository_findings (scoped, 1 path) | 6,996 | 1.8 | ≤ 8 KB, ≤ 2 s |
| structural_locality | 34,543 | 0.46 | ≤ 36 KB, ≤ 2 s |
| navigation_profile | 10,891 | 1.4 | ≤ 16 KB, ≤ 2 s |
| repository_intelligence_query | 10,804 | 7.9 | ≤ 16 KB, ≤ 8 s |

Not measured (input-shape fixtures required): `dependency_codemap`,
`repository_declarations`, `correlate_evidence`, `evidence_comparison`,
`repository_evidence`.

## Findings

- **Unscoped `repository_findings` is not first-response viable**:
  it exceeded 120 s on this corpus. It must be called with explicit
  paths; the scoped form is fast. No target is set for the unscoped
  form.
- `task_evidence` and `repository_intelligence_query` dominate both
  size and time. Their MCP defaults are already the short forms
  (`initial` / `compact`); further reduction belongs to #695, not to
  silent truncation here.
- First-call sync (~27 s cold) is excluded from per-tool timings and
  attributed separately in `COLD_SYNC_COSTS.md`.

Targets are first-response budgets for warm, single-surface calls on
this corpus scale; they do not change defaults, rankings, or schemas.
