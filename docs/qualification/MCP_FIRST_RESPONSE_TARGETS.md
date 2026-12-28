# Default MCP responses and the remaining budget study

The original draft called the Python surface directly. That selected a
full task packet where the registered MCP tool defaults to `initial`.
It also missed `post_change` and substituted scoped findings for the
default. Those measurements cannot set agent response targets.

## Model-free check

Run `python -m benchmarks.mcp_default_response_sizes WORKSPACE` from the
installed project with its MCP extra. The benchmark opens a fresh stdio
session, checks the installed catalog, warms the index with repository
context and calls each tool at its registered defaults. The request
fixture uses the public Git observation path and symbol. The
[transport regression](../../tests/test_mcp_native_interop.py) gives a
one-file synthetic example.

The table reports median UTF-8 bytes over three independent sessions on
that example with SDK 2.2.0. Text counts the content strings. Structured
counts compact JSON. The SDK result includes both channels and metadata,
with wrappers and JSON escaping. It excludes transport framing. These
columns must not be added together.

| Tool | Text | Structured | SDK result |
| --- | ---: | ---: | ---: |
| `repository_context` | 585 | 585 | 1,334 |
| `find` | 1,031 | 1,031 | 2,288 |
| `task_evidence` | 779 | 2,764 | 3,661 |
| `post_change` | 404 | 404 | 956 |
| `change_impact` | 452 | 452 | 1,066 |
| `source_observation` | 1,643 | 1,643 | 3,554 |
| `structural_locality` | 6,036 | 6,036 | 12,638 |
| `evidence_comparison` | 1,571 | 1,571 | 3,332 |
| `navigation_profile` | 4,029 | 4,029 | 8,492 |
| `repository_intelligence_query` | 12,079 | 12,079 | 25,402 |
| `repository_evidence` | 1,973 | 1,973 | 4,232 |
| `repository_declarations` | 2,086 | 2,086 | 4,456 |
| `correlate_evidence` | 1,810 | 1,810 | 3,880 |
| `dependency_codemap` | 1,116 | 1,116 | 2,432 |
| `repository_findings` | 1,798 | 1,798 | 3,854 |

All 15 responses succeeded in every session. The largest was the snapshot
query, followed by structural locality. The comparison used the same
locality packet for both endpoints. The post-change request reported an
unchanged member. Declaration groups, correlation bundles and the dependency
inventory were empty. The small fixture does not predict repository-scale
cost or qualify a target.

The SDK contract identity changed with the shared help and initialization
text. CLI still defaults to full v5, and MCP to initial v2. Both preserve
native schemas. The text projection of a full packet explains the smaller
request without adding fields to the presentation envelope.

## Outstanding for #713

Repeat on large, ambiguous and truncated cases and record comparable CLI
requests. Measure actual framed traffic and the channels delivered to the
host. Keep session tokens, source budgets and serialized byte counts
separate. Numeric targets and a prioritized list of failing fields still
require the independent paired baseline. No performance threshold or
default change follows from this sample.
