# Navigation review follow-up

This continues [PR #551](https://github.com/Hugloss/Hashmarks/pull/551) from
`75bba2ce79af84e3659413a998dc9fb99e6a7dd7`, after the three navigation proposals
were combined. All eight checks on that integration commit passed, including
the four full pytest shards and the native Windows installer. There were no
review comments. This batch addresses two gaps confirmed during the continued
review; prior reports and unsuccessful controls retain their original scope.

## Workspace coordinates could still gain false authority

The earlier artifact decoder repair preserved serialized provider coordinates,
but the workspace's SQLite `INTEGER` columns supplied another conversion step.
On the integration commit, spans containing booleans, integral floats or numeric
strings could become ordinary integer spans and pass the public navigation
measurement. The same incorrect acceptance survived shared artifact reuse,
reopening the workspace and creating a fresh workspace from the shared cache.
Fractional floats were already rejected; valid integers remained valid.

Extending that fixture to several declarations exposed an earlier failure:
occurrence sorting compared a numeric string with an integer and raised
`TypeError` before persistence. The existing occurrence owner now uses a
deterministic ordering key for invalid coordinates while preserving the original
symbol values. Sorting supplies no evidence that the coordinates are valid.

The repair stays in `repository_index_store`, the existing persistence owner.
When either endpoint is not a native integer, the workspace stores the complete
span as `[0, 0]`. This is an invalid location, never a measured source line.
Keeping both endpoints invalid also prevents containment and overlap queries
from treating a partially retained interval as a real source association.

The symbol's name and qualified name remain indexed. The shared artifact retains
the provider's original values and types. Explicit invalid roots and reached
callees still fail through the existing navigation qualifier; automatic
discovery excludes ineligible roots before its count and limit. An empty result
keeps negative evidence inadmissible. Overlap omits the invalid symbol locations
and reports them in `invalid_symbol_span_count`, while independently qualified
Python bodies, defaults and valid declarations remain observable.

Artifact-key domain v4 retires the v3 workspace projections that could already
contain coerced integers. Upgrade controls construct the previous projection,
then prove that unchanged source is reparsed under the new key and that later
warm reuse preserves the repaired result. This causes a one-time rebuild of
older derived artifacts; it introduces no schema migration or second cache.

Responsibility decision: **KEEP COHESIVE**. Persistence transports invalidity;
navigation and overlap retain their qualification authority.

## MCP qualification omitted the C#/Java observations

CLI qualification already checked exact C# and Java method ranges and source
identities. The optional native MCP smoke only requested JavaScript, TypeScript
and TSX observations. A control session could therefore hold absent or
inconsistent C#/Java evidence without the smoke ever requesting it. This was a
qualification gap, not evidence that the packaged parsers were broken.

The MCP smoke now requests both sets of navigation targets in the same stdio
session, plus the existing ECMAScript Source observations. It uses the release
owner's existing fixtures and validators, including exact C#/Java source
identities, declaration ranges, target languages, admitted file counts and
unavailable call analysis. The two profiles must report the same implementation
identity. Missing or erroneous MCP responses and inconsistent identities fail.

Native qualification remains opt-in for base-wheel consumers. Both full and
`--boundary-only` modes retain the checks, so the Windows direct CodeMap path
receives the same five-grammar observation scope. Responsibility decision:
**KEEP COHESIVE** within the existing release and MCP qualification owners.

## Evidence and retained limits

The [source validation record](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-review-followup/validation.json)
binds the changed owners, test membership and commands. All local execution used
CPUs 0 and 1; the source rings used CPython 3.11.18 and frozen dependencies.

| Final check | Result |
| --- | --- |
| Coordinates, artifact/workspace reuse, source bounds and overlap | 101 passed |
| Store queries, index transactions, symbol occurrences, selection and architecture | 111 passed |
| Release, installed MCP, native syntax and selected-source binding | 156 passed |
| Canonical type checking | ty passed; Pyright zero errors or warnings |
| `make agent-preflight` | Ruff passed; zero complexity debt; no oversized production files |
| Source `compileall` | Passed |
| Fresh Linux executable: CLI receipt creation/reload, full MCP and boundary-only MCP | Passed |
| Previous combination receipt against the changed package source | Rejected as required |

The three source rings contain **368 distinct passing cases**. Extraction
replays, earlier runs and prior CI are not added to that total. The PR records
the final source tree, deterministic archive and independent extraction after
the evidence is frozen.

The [coordinate before](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-review-followup/coordinate-types-before.json)
and [after](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-review-followup/coordinate-types-after.json)
observations retain every tested input and phase:

| Provider coordinates | Accepted before | Accepted after |
| --- | ---: | ---: |
| Booleans | 6 | 0 |
| Integral floats | 6 | 0 |
| Numeric strings | 6 | 0 |
| Fractional floats, invalid control | 0 | 0 |
| Native integers, valid control | 6 | 6 |

The six observations per input cover two identical source files across cold
indexing, reopening and a fresh workspace using the shared artifact cache. The
[ordering failure](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-review-followup/coordinate-order-before.json)
and [repaired observation](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-review-followup/coordinate-order-after.json)
retain the multi-declaration case. The
[initial failed ring](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-review-followup/initial-coordinate-validation.json)
records 75 passes and 25 failures: nine ordering failures plus sixteen incorrect
new test assertions that overlooked the valid `TIMEOUT` binding. The production
defect and test expectations were corrected before the final passing ring.

The [MCP before](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-review-followup/mcp-before.json) and
[after](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-review-followup/mcp-after.json) synthetic controls
record the requested tools and rejection of inconsistent implementation
identities. The separate
[exact executable evidence](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-review-followup/native-qualification.json)
retains the real CLI/MCP commands, receipt and source mismatch control. The
executable was built once for this final candidate using CPython 3.14.10 and
PyInstaller 6.22.3 through the unchanged standalone build owner.

- Executable SHA256: `2afc0671574251bf8bc7e95addc82eebeb25bac1df7dfb6f1fedfdddf083325a`
- Package implementation: `sha256:667c7c78ade5e86c0a8b081b73f1adc86e1c8696fffc54acc2ade1b4877133cd`
- Qualification: `sha256:bfc6bd0a3df17b839a0f19a220e4f7b92a21c9c42df43a6f30149744a2667938`

The relationship audit found no remaining defect in the previously reported
CommonJS qualification, disclosure boundaries, authored module spelling,
URL-bearing imports or mixed-language reverse traversal. Its replay is existing
coverage, not a new improvement claim.

Build preflight still loads fourteen advertised grammars in the build environment.
Exact CLI and MCP fixtures each exercise five. The existing public surfaces do
not establish that every native parser survived packaging: Python can use its
native AST owner, and a language without a projected callable cannot prove its
parser through an empty navigation result. This batch preserves that limit
instead of turning optional or unknown capability into proof.

Decorated-callable identity uncertainty and unavailable JavaScript call analysis
remain explicit. This batch does not add semantic inference, execution policy,
a parser, a resolver, a graph, a package version or a release.
