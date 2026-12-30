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
fixture uses the public Git observation path and symbol. The repository test
`tests/test_mcp_native_interop.py` gives a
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

## Independently bounded native inventory (#713, measured current defaults)

This completes the model-free inventory portion, not the target or host-cost
qualification. Producer source was pinned to
`a289b32bcec266b513c337e922beda0b2fccf7d4` (tree
`b9bbbe43c1abaeea55527af4b63ea912b695ddb3`), installed non-editably before
benchmark-only changes: Hashmarks 0.39.1, official MCP SDK 2.2.0, CPython
3.14.8, locked Tree-sitter language provider, Linux logical CPU affinity 6,7.
No product code, tool defaults, prompts, model or ranking changed. The
first receipt's `implementation` field named a benchmark-only checkout;
its installed wheel was the pinned producer above. Later receipts separate
benchmark checkout and installed producer. The lock and harness identities,
affinity/load, exact synthetic file hashes, request-argument hashes, SDK
catalog and frame measurements are in the
[repository-only evidence directory](https://github.com/Hugloss/Hashmarks/tree/main/docs/qualification/evidence/mcp-response-713).

The existing benchmark now taps real newline-delimited byte traffic from
an installed stdio server transparently, retaining per-frame direction,
JSON-RPC ID/method, byte length **including delimiter**, and SHA-256, not
payload content. An actual SDK client separately measures text-content
UTF-8 lengths, compact `structuredContent` JSON and serialized SDK result
including wrappers/escaping. The response frame includes both channels
and JSON-RPC overhead; the request frame is separately measured, so an
exchange's total is the two **wire** sizes. Never add SDK text/structured
columns to each other or the frame: they are different views of the same
traffic. Actual CLI stdout bytes, stderr bytes, JSON compact length where
parseable, schemas and payload hashes are separate measurements. The SDK
client is not an observed model host. **Host-delivered channel selection,
filtering, deduplication and actual session/model tokens are unknown.**

The reproducible
[outside-workspace driver](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/mcp-response-inventory-713.py.txt)
uses the benchmark owner, not another response producer. Run it with the
pinned non-editable installed venv Python and `taskset -c 6,7`, setting
`HASHMARKS_INVENTORY_IMPLEMENTATION` to that pinned producer commit. Its
arguments are `SOURCE_CHECKOUT RECEIPT_ROOT FIXTURE TRIAL MODE`. Modes
`defaults`, `variants`, `supplied`, `cli`, `cli-variants`, and `cli-supplied`
select the explicitly bounded measurements. State/cache/receipts are outside
observed synthetic sources. The small fixture has three files (433 bytes);
the large has 63 files (40,638 bytes), including 48 repeated exact symbol
names, 160 extra functions in one member, and test files. The empty fixture
has no source. These are bounded synthetic shapes, not a prediction for every
large real repository or for Git-qualified freshness: filesystem continuity
may explicitly be unknown. Caller-supplied dependency, declaration and
correlation controls remain caller-claimed, never repository authority.

### Catalog reconciliation and repeated defaults

Ten actual native sessions, 500 measured calls including warmups and
endpoint setup (498 successful, two original invalid caller-shape controls),
155/155 actual CLI calls. All ten installed catalogs are byte-identical
(SHA-256 of recorded catalog JSON
`78b930ed8803e11b2083fc839a0c68648dbeb8fa8780782bbb4721bcf627edad`).
The strict replay checks all 1,050 frames, including initialize/list and
notifications: 1,130,879 request-direction bytes and 12,846,888
response-direction bytes across the complete sample, not per-task cost.
Duplicate, missing/unpaired, invalid or reverse-direction request IDs are
rejected, not silently paired. All recorded call pairs and both frame hashes
and lengths matched the strict replay; a fresh actual strict-pairing sweep
also succeeded. Windows launcher selection handles `.exe`, but Windows
transport was not exercised; only the Linux run is qualified.

Three successful full one-factor sweeps (small once, large twice) cover all
15 catalog tools, every advertised `result_mode`, `view`, `presentation`,
all eight intelligence `surface_name` values, and all three profile modes
with valid inputs. Every default is measured at its omitted-input registered
mode. The initial incomplete coverage/membership fixture used an invalid
request shape: two tool errors were retained, then corrected using actual
native endpoint packets and a source-bound membership report. These are
caller-fixture negatives, not asserted product bugs. Repeat small and large
sessions include three independent clean default measurements per fixture;
other variant samples have explicit per-case counts (not an exhaustive
Cartesian combination of selectors). Empty-repository calls succeeded for
orientation, retrieval, task evidence, navigation, findings, declarations,
correlation and dependency; exact-member or endpoint-dependent tools require
valid supplied sources or packets rather than imaginary members.

Median UTF-8 bytes over the original three small and three large clean
sessions; each cell is **text / structured / SDK result / response wire**.
The final column is the first actual default CLI JSON stdout measurement on
small / large, not an SDK or session-token estimate. Other repeated/supplied
passes are separate receipt families. Every default response-wire range was
exactly the median except small `task_evidence` (5,154–5,164 bytes).

| Tool | Small median bytes | Large median bytes | CLI stdout S / L |
| --- | ---: | ---: | ---: |
| `repository_context` | 935 / 935 / 2,078 / 2,089 | 1,164 / 1,164 / 2,560 / 2,571 | 1,298 / 1,631 |
| `find` | 1,452 / 1,452 / 3,180 / 3,191 | 4,823 / 4,823 / 10,358 / 10,369 | 1,970 / 6,879 |
| `task_evidence` | 1,523 / 3,469 / 5,153 / 5,164 | 4,083 / 4,555 / 8,961 / 8,972 | 11,536 / 45,972 |
| `post_change` | 465 / 465 / 1,084 / 1,095 | 403 / 403 / 954 / 965 | 573 / 496 |
| `change_impact` | 686 / 686 / 1,570 / 1,581 | 542 / 542 / 1,258 / 1,269 | 1,017 / 776 |
| `source_observation` | 1,645 / 1,645 / 3,558 / 3,569 | 1,653 / 1,653 / 3,574 / 3,585 | 1,964 / 1,972 |
| `structural_locality` | 7,101 / 7,101 / 14,874 / 14,886 | 24,081 / 24,081 / 51,074 / 51,086 | 7,102 / 24,082 |
| `evidence_comparison` | 1,571 / 1,571 / 3,332 / 3,344 | 1,571 / 1,571 / 3,332 / 3,344 | 1,764 / 1,764 |
| `navigation_profile` | 6,780 / 6,780 / 14,214 / 14,226 | 7,977 / 7,977 / 16,698 / 16,710 | 6,781 / 7,978 |
| `repository_intelligence_query` | 20,543 / 20,543 / 43,216 / 43,228 | 48,685 / 48,685 / 102,162 / 102,174 | 7,507 / 28,282 |
| `repository_evidence` | 3,924 / 3,924 / 8,350 / 8,362 | 33,620 / 33,620 / 71,090 / 71,102 | no equivalent default |
| `repository_declarations` | 2,086 / 2,086 / 4,456 / 4,468 | 2,086 / 2,086 / 4,456 / 4,468 | discovery only: 4,485 / 4,485 |
| `correlate_evidence` | 1,810 / 1,810 / 3,880 / 3,892 | 1,810 / 1,810 / 3,880 / 3,892 | 2,177 / 2,177 |
| `dependency_codemap` | 1,116 / 1,116 / 2,432 / 2,444 | 1,116 / 1,116 / 2,432 / 2,444 | 1,346 / 1,346 |
| `repository_findings` | 2,162 / 2,162 / 4,616 / 4,628 | 9,929 / 9,929 / 20,678 / 20,690 | 2,791 / 12,106 |

CLI task evidence defaults to full v5; MCP defaults to initial v2. Explicit
CLI `--result-mode initial` emitted 3,501 / 4,592 bytes. Query defaults
also differ: CLI presentation `none`, MCP `compact`; explicit compact CLI
small emitted 20,544 bytes (compact JSON 20,543), versus 43,228 actual MCP
response-wire bytes at the identical schema, not a model cost estimate.
The CLI membership observation, unlike default evidence-binding observation,
exists as `verification-membership`; the valid small CLI receipt was 8,384
bytes. CLI declaration supports discovery only. Scoped/literals source and
MCP-focused text views lack directly corresponding CLI selectors; structural
and relationship comparisons have CLI equivalents but diagnostic and binding
comparison do not. Unsupported equivalents are not filled with another tool's
output. The actual CLI `--table` is measured as non-JSON stdout separately.

### Measured disclosure candidates, not failing targets

The default empty declaration/correlation/dependency inputs understate
populated cost. Separate valid caller-claimed 1/24-item cases yielded
observation response-wire sizes 10,354 / 145,200 (declarations), 13,848 /
422,490 (correlation), and 4,758 / 15,450 (dependencies). The largest
populated CLI correlation emitted 335,196 stdout bytes; large `source-observation`
bindings emitted 330,623. All were valid requests. The large captured
correlation exchange had 3,675 inbound + 422,490 outbound bytes = 426,165
framed bytes. No deduplication credit is taken even for identical text and
structured lengths.

Prioritized **observed** large-fixture projections for later target study:

| Projection or route | Exact response wire bytes | Observed alternative/detail route |
| --- | ---: | --- |
| Populated correlation | 422,490 | Same bounded caller claims; independent relationship/detail scope must be qualified |
| Intelligence query, structured presentation | 390,656 | Default compact snapshot 102,174; text presentation 173,265 |
| Evidence bindings, text presentation | 233,877 | Default observation 71,102; structured presentation 148,258 |
| Structural locality, text presentation | 192,249 | Default 51,086; calls view 25,386 |
| Populated declaration observation | 145,200 | Explicit explain 129,586; discovery selects source, not a substitute for provider claims |
| Profile audit | 138,920 | Explicit profile tiers remain separate measurements |
| Full task evidence v5 | 62,448 | Initial v2 8,972; first-look 6,025; source view 30,375 (full structured evidence remains) |

These are observed candidate magnitudes, not policy ceilings, recommended
modes or failed performance gates. In the large source-view case text fell
to 501 bytes but structured full v5 remained 29,718 bytes. Structural calls
text dropped to 1,083 while 24,081 structured bytes remained. Post-change
`changes` view actually increased large wire from 965 to 1,103. Host channel
delivery must be measured before asserting a token saving from any view.

Bounded cases retain uncertainty: repeated symbols made large exact find
incomplete/truncated (even at registered defaults); large full task evidence
reported ambiguous ownership (`structural-start-observation-incomplete`) and
incomplete source budget. Scoped source had 162 observed matches but was
truncated at limit 2; overlap reported `more_files=true`; the deliberately
insufficient source byte range returned unknown (`source-size-bound`), not
absent. The registered task `token_budget=1536` and explicit 100 budget are
source-selection limits/estimates, not observed session tokens. Every size
measurement retains its case, request selectors, schema, qualifications and
frame or stdout identity; where no qualifier appears in an initial projection
it is not invented.

### Remaining acceptance (keep #713 open)

This bounded installed/Linux study reconciles the native catalog, registered
selectors, applicable fixtures and direct CLI equivalents without changing
product behavior. It does **not** establish model-host visibility or session
tokens. #691/#720 and the #693 default decision must supply measured demand,
correctness/end-to-end costs, actual host-visible channels and observed session
tokens. Refresh affected rows only after #693. No numeric per-tool/family
targets, failing target projection list, or #695 cost estimate are accepted
before those dependencies. Track these unknowns explicitly; no invented
channel deduplication or token conversion.

### Integrated checkpoint after #693 capture qualification

The model-free inventory branch incorporated verified main
`e475443aecd44e4064fa3e85ba04652a6deda138` (tree
`703b56c94d2d4ab6894edbf70b526d76a848515d`) carrying #771. That change is
limited to the model-free task-mode capture fix, its benchmark, transport
checks and documentary evidence; it does not change installed product
source or default response modes. Combined producer checkout
`43506c54ade0a6b0476ca959425e77c9359cbf09` (tree
`8154d2c361039137d7177ca77734b8ec283016f9`) was tested with a fresh locked
non-editable installation. Native interop, explicit retrieval, documentation
catalog and sdist: 47 tests passed; full Ruff, format (1,310 files), debt
zero, full ty and affected Pyright passed. All retained historical receipts
replayed under strict frame pairing (10 sessions, 500 MCP calls, 155 CLI
calls, 1,050 frames; identical byte totals). All original measurement
identities remain pinned to `a289b32`; no numeric result is relabelled as a
new #693 or integrated host measurement. This does not resolve the actual
host/model-token or later target gates above.
