# Guided ChatGPT agent member-evidence comparison

2027-01-01. Real independent agents in the ChatGPT execution environment;
not a registered ChatGPT MCP transcript or external Claude Code run.

Frozen public Hashmarks source: commit
`d7501b22631c301da5ceac225cf24d37c7b497ac`, tree
`b8532ea3778d146c2ab04987be80cc78a1f71a7a`.
Native producer: corrected PR #821 source tree
`4231d26b22d732c8121e893f757accc5cfba9a73`, merged as
`c6517bec0c227bb1841b70dde5299857cc0ab00f`. Same preindexed corpus,
warm state, no model prompt asking for a tool-use count. The native arms
were explicitly told the relevant member mode exists and how to invoke it;
shell arms had ordinary read-only commands. Each agent had independent
context, the same source question and frozen RUBRIC.txt, and two CPU cores
(low shell 0,1; low native 2,3; high shell 4,5; high native 6,7).
They ran concurrently, so tool wall times are descriptive rather than
isolated speed estimates. No source edits or test executions.

| Reasoning | Available | Chosen | Correct facts | Calls | Command wall s | Output bytes | Estimated output tokens |
|---|---|---|---:|---:|---:|---:|---:|
| low | shell | shell | 4/4 | 4 | 0.073 | 21,445 | 5,365 |
| low | shell + member | member + shell | 4/4 | 2 | 1.223 | 13,147 | 3,292 |
| high | shell | shell | 4/4 | 3 | 0.068 | 24,623 | 6,245 |
| high | shell + member | member | 4/4 | 1 | 1.251 | 9,246 | 2,379 |

Output-token counts are local tiktoken 0.14 o200k_base estimates over
captured stdout+stderr per command; not provider-billed tokens, hidden
reasoning, full agent context or user-response latency. Low shell included
one exit-1 no-match search, retained in receipts; all other commands exit 0.
Output bytes are stdout only.

Both native-available agents chose the member mode. High reasoning got
all four source-grounded facts and uncertainty qualification from one call.
Low reasoning used an additional focused shell inspection for the actual
test assertions and registration detail. Both shell agents answered all
four correctly; no accuracy improvement demonstrated. The native arms
consumed fewer tool outputs/calls but **more command wall time** than
ordinary rg/sed. This single guided case does not prove broad voluntary
preference, uncoached adoption, test sufficiency, or end-to-end latency.
It identifies a useful next target: bounded actual test assertion context
for cases in which the source/member receipt already names the test.

## Final-answer scoring record

All four named the handler at repository_cli.py:650–674 and correctly
distinguished omitted mode (initial with plain, otherwise default) from
the explicit incompatible default/plain combination. All named the direct
renderer call at 669 and its definition in repository_cli_output.py, the
callback registration at 1352 in _add_task_evidence_cli, and the dedicated
test test_plain_reuses_exact_native_text_and_identity. All qualified
static observations as not runtime execution/coverage. Low native
additionally read test assertions. High native did not need to ask again.
These are independently returned answer facts, not model reasoning logs.

The four compressed JSONL command receipts can be reconstructed by joining
the ordered base64 parts in receipt-manifest.json then zlib-decompressing.
The recorded SHA256 verifies each reconstructed receipt. Environment-only
absolute paths are normalized when present; both original and normalized
hashes are retained. The wrapper measured each actual command without
changing its contents and mapped predeclared two-core affinity; it did not
require or force a native invocation.
