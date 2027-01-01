# Hashmarks MCP server for coding agents

Hashmarks exposes an optional **local, read-only stdio Model Context Protocol (MCP) server** for coding agents and developer tools, including Claude Code, Codex, OpenCode, and Pi through an MCP adapter. It gives MCP clients bounded codebase search, repository context, ownership and verification evidence, and change impact analysis from the same local repository-intelligence layer. MCP is only a transport adapter over existing Hashmarks repository intelligence; it does not add planning, editing, shell execution, git ownership, retries, model routing, or workflow orchestration.

Use `hashmarks --workspace . mcp` to start the server. To print the full
installed contract summary as JSON and exit, run
`hashmarks --workspace . mcp --contract`. This diagnostic rejects
`--tool` and `--query-surface` filters. Both commands use the same CLI.
They replace direct execution of the server and contract modules.

## Install

For end users on Linux x86_64 (including WSL2), install the self-contained CLI + MCP runtime:

```bash
curl -fsSL https://github.com/Hugloss/Hashmarks/releases/latest/download/install.sh | sh
hashmarks --version
```

The installer downloads the matching executable and SHA-256 asset from GitHub Releases, verifies the executable before installing it to `~/.local/bin/hashmarks`, and does not require Python, uv, pip, or PyPI access on the target machine.

Source contributors should not replace the locked development environment with the standalone binary. Use `uv sync --frozen --extra mcp --group test` when developing or qualifying Hashmarks itself.

The Python compatibility CI matrix also checks the locked test-only environment
without the MCP extra. Transport tests must collect in that environment:
annotation-only SDK imports stay under `TYPE_CHECKING`, and MCP runtime imports
remain local to SDK-dependent tests. Those tests report explicit skips when the
SDK is unavailable in both normal and constrained test runs: `host_mcp_sdk`
marks are qualified by the shared pytest capability check. Mixed transport tests
mark only their MCP parameter, keeping CLI cases runnable without the SDK.
An installed SDK still runs its marked tests and exposes transport failures.
The MCP-enabled qualification runs exercise them. A no-extra
test result does not qualify the SDK transport.

For OpenCode end users, register Hashmarks from the repository OpenCode should analyze:

```bash
cd /path/to/target/repository
hashmarks install --opencode
opencode mcp list
```

Hashmarks delegates configuration writing to OpenCode's own CLI and registers the exact installed Hashmarks executable with `--workspace . mcp`. This avoids requiring users to know OpenCode's config-file schema.

After registration, Hashmarks asks OpenCode for its **effective** configuration in the current repository. The result reports `effective_registration` as:

- `active` when OpenCode resolves the installed Hashmarks executable with the expected workspace-bound MCP command;
- `shadowed` when a higher-precedence project configuration resolves a different `mcp.hashmarks` command;
- `unverified` when OpenCode accepted registration but its effective configuration could not be inspected.

A `shadowed` result is diagnostic, not a request for Hashmarks to rewrite the project. Hashmarks never becomes an OpenCode configuration manager: the project owns its local OpenCode file, OpenCode owns precedence and effective configuration, and Hashmarks only reports that the installed registration is not the active command.

## Run

From a repository:

```bash
hashmarks --workspace . mcp
```

One server process binds one canonical workspace. Start another process for another repository. The first repository-intelligence tool call may build or reconcile the CodeMap; MCP discovery itself does not pre-index the repository.


### Machine-readable readiness

Hosts and external evaluators can ask Hashmarks to qualify its local MCP surface
without changing host configuration:

```bash
hashmarks --workspace . doctor --mcp
```

The normal doctor payload gains an `mcp` object with schema
`hashmarks.mcp-readiness.v1`. It reports the canonical workspace, stdio launch
arguments, read-only status, server version, tool catalog, and MCP/operation contract
identities. The receipt is explicitly `diagnostic-only` and sets
`consumer_verification_required=true`: a benchmark, coding harness, or host must
still prove which executable it launched, that the process is bound to the intended
workspace, and that the host-visible catalog matches the admitted contract.

This is useful for trial-scoped integrations such as EvalShot or Harbor because
they can fail before model work when the Hashmarks runtime is not ready, without
requiring a global Codex/OpenCode/Claude registration.

### ChatGPT through Secure MCP Tunnel

ChatGPT does not connect directly to a local stdio MCP process. OpenAI Secure MCP Tunnel can own the remote transport while launching Hashmarks through its existing local stdio command, so Hashmarks does **not** need a second HTTP server or public ingress.

First qualify the exact local executable/workspace handoff without creating a tunnel or storing credentials:

```bash
make init
make mcp-chatgpt-handoff \
  CHATGPT_MCP_WORKSPACE=/absolute/path/to/repository
```

The `make` commands run from the Hashmarks source checkout, while
`CHATGPT_MCP_WORKSPACE` identifies the separate repository to observe.
A checkout can contain features that have not reached a published release,
even if the executable reports the same package version. Before choosing
an optional tool, ask the **exact executable** what it supports:

```bash
hashmarks --workspace /absolute/path/to/repository doctor --mcp --mcp-tool find --mcp-tool source_observation --mcp-tool tests
```

For a source-managed installation use `.venv/bin/hashmarks` (on Windows,
`.venv/Scripts/hashmarks.exe`) from the initialized source checkout.
The published Linux v0.39.1 binary rejects the optional `tests` choice;
the source checkout after #802 supports it. A version match alone is not
capability proof. If a desired tool is not supported, use a qualified source
checkout, wait for a supporting release, or choose supported tools; do not
assume the tool was exposed or silently substitute another catalog.

For a standalone Hashmarks binary rather than this source checkout, override the executable and disable source-root binding explicitly:

```bash
make mcp-chatgpt-handoff \
  CHATGPT_MCP_HASHMARKS=/absolute/path/to/hashmarks \
  CHATGPT_MCP_WORKSPACE=/absolute/path/to/repository \
  CHATGPT_MCP_SOURCE_ROOT=
```

To choose a smaller native catalog explicitly for a particular ChatGPT app,
pass the caller-selected tools to the same handoff (this is an example, not a
new default or demonstrated model preference):

```bash
make mcp-chatgpt-handoff \
  CHATGPT_MCP_WORKSPACE=/absolute/path/to/repository \
  CHATGPT_MCP_TOOLS='find task_evidence structural_locality change_impact post_change'
```

If `repository_intelligence_query` is available in that selection, optionally
set `CHATGPT_MCP_QUERY_SURFACES='verification-explanation freshness'` to
restrict its facets. The underlying handoff accepts repeated `--tool` and
`--query-surface` arguments. Omit both Make variables for the existing full
catalog. Invalid, duplicate or unexposed query selections fail closed.

The tool names are normalized to canonical catalog order. The handoff
independently initializes the full installed stdio catalog and the explicitly
selected stdio launch. In a projected receipt, `mcp` is the actual selected
catalog, `canonical_mcp` is the full observation, `mcp_contract` still describes
the full installed contract, and `mcp_projection` is the existing versioned
projection identity bound to that contract. The exact qualified `mcp_command`
contains the selected arguments: use it unchanged for the external tunnel.
Do not confuse withheld tools with unavailable product capabilities or treat
this local receipt as proof of the ChatGPT host-visible catalog. On a synthetic
installed SDK fixture, the five selected tools and server instructions made
9,834 compact observed UTF-8 bytes versus 27,410 for the full catalog. These
are observed catalog bytes, not provider tokens or evidence of better routing.
[Qualification receipts](https://github.com/Hugloss/Hashmarks/tree/main/docs/qualification/evidence/chatgpt-projection-798).

A specifically selected optional `tests` tool uses the same handoff:

```bash
make mcp-chatgpt-handoff \
  CHATGPT_MCP_WORKSPACE=/absolute/path/to/repository \
  CHATGPT_MCP_TOOLS='find tests source_observation'
```

This explicit selection does not add `tests` to the frozen default catalog.
The handoff independently observes the optional-only installed catalog under
the same executable/version qualification before comparing its complete row
against the exact mixed selection. It validates the optional declared semantic
input/output schema and read-only annotations (not merely the matching tool
name or two identical observations). Its explicit v2 handoff contains the
additional `optional_mcp` observation and v2 projection identity. Ordinary
full/default and legacy selected handoff receipts remain v1. The extra
catalog qualification occurs once at handoff, not on normal model requests.
No external tunnel or ChatGPT app is created by this command.

For a task with a known symbol or path, this three-tool selection provides
bounded lookup, exact source observation and structurally related test paths.
For behavior whose location is unknown, explicitly include `task_evidence`
in the selection instead of asking the agent to guess a path. For example:

```bash
make mcp-chatgpt-handoff \
  CHATGPT_MCP_WORKSPACE=/absolute/path/to/repository \
  CHATGPT_MCP_TOOLS='find task_evidence source_observation tests'
```

These are illustrative caller choices, not a new default or measured host
preference. When an exact file is already known and its body matters, a
native read remains appropriate. Test witnesses are evidence, not an
execution list or test-sufficiency claim. For a qualified before/after
comparison, also select `post_change` and retain the prior evidence on the
same server as described below.

The default receipt is `dist/chatgpt-secure-mcp-tunnel-handoff.json`. It binds:

- the canonical workspace;
- the exact Hashmarks executable path, SHA-256, and version;
- for source-managed handoffs, the actual imported Hashmarks source root and canonical repository content identity;
- the exact stdio `mcp_command_argv` and shell-safe `mcp_command`;
- the negotiated MCP protocol/server identity/version and server instructions, with CLI and MCP versions required to agree;
- the complete read-only tool catalog and annotations;
- explicit authority that Secure MCP Tunnel, ChatGPT configuration, and credentials remain external.

To hand that already-qualified stdio command to OpenAI's tunnel client, create/select a tunnel in the OpenAI Platform first, then keep the runtime API key outside Hashmarks and run the OpenAI-owned client. For example:

```bash
mcp_command="$(
  uv run --frozen --no-sync python -c \
    'import json; print(json.load(open("dist/chatgpt-secure-mcp-tunnel-handoff.json"))["mcp_command"])'
)"

export CONTROL_PLANE_API_KEY='...'

tunnel-client init \
  --sample sample_mcp_stdio_local \
  --profile hashmarks-chatgpt \
  --tunnel-id '<tunnel_id>' \
  --mcp-command "$mcp_command"

tunnel-client doctor --profile hashmarks-chatgpt --explain
tunnel-client run --profile hashmarks-chatgpt
```

Use the latest OpenAI `tunnel-client` release and the current Secure MCP Tunnel documentation rather than pinning tunnel-client behavior in Hashmarks. Hashmarks never receives or stores the control-plane API key or tunnel ID.

Follow the current [OpenAI custom MCP server instructions](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt)
and [Secure MCP Tunnel guide](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels).
Custom MCP creation is subject to workspace plan and permissions (Business or
Enterprise/Edu web at the time of this qualification). In the current Plugins
experience, an authorized creator adds a custom MCP server, chooses **Tunnel**,
selects the associated tunnel, configures authentication, reviews the risk
warning, and reviews the discovered tools. A legacy workspace interface may
differ; follow its current documentation rather than assuming Developer Mode
is required. Tunnel permissions and workspace app permissions are separate.

Install/select the verified connection in the target chat. Record the actual
available tool snapshot and select the app for the message being tested;
a prior message's selection or an installed-but-unseen app is not evidence of
current model visibility. When changing the local selection, refresh the
host's tool catalog if supported and qualify the new projection. The tunnel
does not make the MCP server publicly reachable and is for private
integration, not public plugin submission. No new HTTP server is implied.
A live host test remains distinct from the local handoff; neither
registration nor a successful local call establishes voluntary adoption,
model preference or improved coding decisions.

For routing benchmarking, do not count a missing Hashmarks app as a tool-selection loss. First capture the host-visible catalog and qualify it with the EvalShot host-neutral gate:

```bash
../EvalShot/benchmark tool-routing-catalog \
  --catalog host-tools.json \
  --subject hashmarks
```

Only a `READY` catalog can support a routing decision. For unknown-path semantic localization, healthy routing chooses `task_evidence` before exploratory native search/read; for an exact known-path inspection, healthy routing chooses native read directly. `ENVIRONMENT_BLOCKED: required-subject-tool-missing` means the host integration is unavailable, not that Hashmarks lost the routing decision.

For an **explicit restricted MCP tool projection**, Hashmarks also repeats the
first intent sentence of each selected tool's existing canonical catalog
description in server-level discovery instructions. All selected tools use
the same registry in canonical order; there is no separate privileged
shortlist of tools that receive discoverability hints. It does not synthesize new
routing rules, recommend withheld tools, or change the full server
instructions. This enables independent EvalShot discovery comparisons while
holding the selected tool inventory and repository-evidence semantics explicit.
The changed instructions affect the projection identity for newly generated
projections; do not reinterpret historical projection receipts as equivalent.
The presence of hints proves neither model visibility nor voluntary adoption.

The contract, server, readiness report and launch arguments use the same
canonical tool and query-surface selection. Omitting a selector keeps the
default catalog. The Python launch helpers reject an explicitly empty list,
duplicates, unknown names and surface restrictions without the query tool.
Explicit flags follow catalog order. The server and readiness report retain
the selection they validated even if a caller later changes the input list.

### Explicit pre-edit test navigation

The default 15-tool catalog and its contract identity are unchanged. To expose
native test-path witnesses in a specifically selected MCP catalog, use:

```bash
hashmarks --workspace REPO mcp --tool find --tool tests --tool source_observation
```

This selects exactly those three tools, not the default catalog plus three.
The optional `tests` tool observes structurally related test paths for a known
member or symbol *before* any reported edit. For example:

```json
{"query":"src/prices.py","max_depth":2,"limit":8}
```

The default `result_mode="navigation"` uses the same existing bounded, ordered
`hashmarks.codemap-test-navigation.v1` producer as CLI `hashmarks tests`.
The default depth is 12 (maximum 12) and default displayed limit is 12
(maximum 50). Query strings have advertised length 1–8,192 characters;
meaningful spaces in a literal filename are preserved, while blank input
fails. The response contains observed root-test paths separately and
relationship/import witnesses, observed and omitted counts, and freshness.
Unknown, ambiguous, incomplete, unobserved, omitted and dynamic evidence does
not imply test coverage or absence. This observation does not select or run
any test. For explicit full v1 observed path lists use `result_mode="default"`
without `limit`; this mode is not the full ordered-witness presentation.
`presentation` behaves as on other tools, and can add bytes.

`hashmarks doctor --mcp --mcp-tool find --mcp-tool tests` reports the explicit
selection and its distinct `hashmarks.mcp-projection.v2` identity, which binds
the additional tool's exact semantic input/output schema, selectors, bounds,
and annotations. The local qualifier rejects unknown schema restrictions or
relaxations, incorrect selector types, and description/annotation drift.
Ordinary projections retain the v1 identity contract. Neither this local readiness nor a native SDK call
proves model-visible delivery or that an agent uses the tool. A registered
host must qualify its actual projected catalog separately. See the
[repository-only qualification](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/optional-tests-799/REPORT.md.txt)
for the actual native gap, parity, timing and negative controls.

## Tool surface

Hashmarks intentionally exposes a small read-only repository-intelligence tool catalog:

| Tool | Purpose |
| --- | --- |
| `repository_context` | broad orientation: generation/freshness, areas, imports, instruction/map locators, check-named root declarations; not behavior ownership or execution authority |
| `find` | exact path/symbol lookup when the path or symbol name is already known |
| `task_evidence` | first choice when behavior is described but its implementation path is unknown: locate owning file/function or ambiguity, source/next-read, relevant tests, and freshness; MCP defaults to the bounded lossless `initial` packet, while `result_mode="default"` requests complete v5 |
| `change_impact` | bounded structural impact for caller-reported changed paths |
| `correlate_evidence` | correlate bounded external/derived observations to canonical repository evidence without inferring causation |
| `dependency_codemap` | qualify dependency observations, explain their authority, compare explicit endpoints, or run bounded factual queries |
| `repository_declarations` | bind declaration claims to exact evidence, or discover syntax from selected backend source with tracked input revisions |
| `post_change` | refresh changed paths against a previous `task_evidence` packet and return evidence deltas |
| `repository_intelligence_query` | expose existing bounded profiles, snapshots, deltas, freshness, verification explanations, and cross-repository evidence |
| `source_observation` | exact revision-bound literals, original byte-range receipts, or native JavaScript/TypeScript syntax in explicit source members |
| `evidence_comparison` | caller-supplied structural-locality, binding, or external diagnostic endpoint comparison, preserving native uncertainty and completeness |
| `structural_locality` | static structural locality, exact callers and unresolved candidates for one symbol |
| `navigation_profile` | compare one-hop navigation around explicit symbols or the longest indexed functions in a scope |
| `repository_evidence` | exact evidence bindings, explicit changed-path coverage, or supplied verification membership with native source qualification |
| `repository_findings` | existing bounded import, cache, and concurrency repository findings |

Pass exact `path::qualname` selectors to `structural_locality` and
`navigation_profile`. Surrounding whitespace in a selector component fails
the request. In contrast, reported paths in `changed_paths` are literal
filenames. MCP preserves their spaces and rejects blank or non-string entries.
The same applies to a `member_path` supplied for `verification-explanation`.
For example, `" test_owner.py"` and `"test_owner.py"` identify different
repository paths.

### CLI and MCP description parity

The installed CLI command help and MCP catalog derive common operation questions
and option meanings from the shared operation metadata owner. Descriptions
explain what a bounded observation can answer, not which edit to choose. The
following differences are intentional; consult the installed help/catalog for
all selectors and limits:

| Observation | CLI | MCP |
| --- | --- | --- |
| Broad orientation / exact lookup | `orient`, `find`; no presentation selector or `max_areas` on `orient` | `repository_context` may set `max_areas`; both tools accept presentation |
| Documentation locators | `orient --toc [TOPIC]`; repeat up to three topics | `repository_context(result_mode="toc", toc_query=...)` accepts one topic or an array of up to three |
| Task evidence | `--result-mode default` is the full v5 default; `--budget`, `--limit`, `--per-role` | `result_mode=initial` default; `token_budget`, `limit`, `per_role`; `view=source` forces default, `first_look` only narrows text; `agent` wraps native evidence; `brief` returns bounded readable evidence/reference |
| Structural locality | `--max-depth`, `--call-limit`, `--ref-limit`; default, relationships, dependents or dependents-context | `max_depth` (0–6); producer-default call limit; `ref_limit` (1–1024, default 256) shares the native incoming-reference bound; `view=calls` forces default; `result_mode=dependents` returns the same bounded incoming evidence in both channels; `dependents-context` adds bounded caller and possible-reference source lines |
| Change impact / post-change | `--changed`, additional impact and candidate limits; `post-change` requires saved unwrapped full v5 JSON | `changed_paths`; impact exposes depth and optional changed-line spans; `post_change` reuses baseline candidate limits and accepts same-server retained evidence/reference as well as a full packet |
| Explicit source facts | `source-observation` supports one-member, scoped literal and multi-literal modes, plus up to eight known PATH:LINE anchors across files | `source_observation` supports the same source modes, including up to eight known physical lines via an explicit anchor map; range, ecmascript and bindings select one path |
| Navigation | `--table` is a short human view instead of JSON; overlap bounds are independent | Native structured result plus text, optional overlap has the same meanings and limits |
| Declarations / comparison / membership | Discovery-only `repository-declarations`; structural `structural-locality-delta`; `verification-membership` accepts a supplied JSON report | `repository_declarations` also offers observation/explain; `evidence_comparison` also offers binding/diagnostic/relationship comparisons; `repository_evidence` includes membership, binding and coverage modes |
| JSON requests | `correlate-evidence`, `dependency-codemap`, `repository-intelligence-query` read `--input-json` | Named request properties in the catalog; query presentation defaults to `compact` on MCP, `none` on CLI |

CLI `--presentation` adds a projection alongside native evidence. MCP delivery
may mirror the native object as compact text or render an initial summary;
`structuredContent` retains the qualified native object directly or inside a
presentation envelope. Focused views ignore
the presentation option. A view or projection does not reduce collection
bounds, and a shorter display does not automatically mean fewer wire bytes.

**Identity compatibility:** shared tool descriptions, server discovery
instructions and MCP field `description` metadata intentionally change the
`hashmarks.mcp-contract.v1` catalog identity (and restricted projection
identities). No operation names, modes, validation bounds, defaults, required
fields, annotations or native response schemas change. The operation-contract
manifest identity remains unchanged: the question/option prose is not part of
its schema mapping. Re-observe the installed catalog when comparing qualified
host-routing receipts; do not treat an older catalog identity as equivalent.
These descriptions do not establish improved model adoption or benchmark
scores.

### Backend changed-line correspondence (B01–B05)

`change_impact` now optionally accepts `changed_line_spans` alongside the
already-required caller-reported `changed_paths`. These are 1-based,
inclusive physical source ranges in *already named* changed members. This is
the H04 exact-range gap closure, built on the existing owner/verifier and
relationship authorities. For example:

```json
{
  "task": "Investigate the backend response handler",
  "changed_paths": ["src/backend.py"],
  "changed_line_spans": [
    {"path": "src/backend.py", "start_line": 20, "end_line": 24}
  ],
  "presentation": "compact"
}
```

A caller may provide at most 16 distinct spans, each of at most 128 lines.
Hashmarks checks bounds and path membership before repository refresh. It
binds the current admitted bytes to the indexed revision before intersecting
each requested span with indexed declarations.

The request and each symbol's `overlap` use **physical LF lines**. CRLF counts
as one terminator. A standalone CR stays inside that physical line. Native
Python syntax also recognizes standalone CR as a line break. When the two
numbering systems differ, the observation includes
`line_basis="physical-lf"`, `symbol_line_basis="python-universal"` and
`python_symbol_lines`, the inclusive indexed range for the request. Each
symbol retains its indexed declaration `start_line` and `end_line` plus an
`indexed_overlap` in the same coordinates. A single physical line can
intersect several functions. The result retains those intersections within
the usual bound without claiming a unique owner. Function-boundary and
decorator syntax stay unresolved for Python members containing standalone CR.

The query reads up to 32 direct symbols and one overflow row. The additional
row signals `symbol_coverage="bounded"`. A malformed declaration or one
beyond the indexed member length cannot supply an intersection or a
function-boundary observation. In the absence of overflow, such a row makes
symbol coverage unknown. Other qualified declarations remain visible.
Use the exact `path::qualname` detail arguments to inspect a returned symbol
through `structural_locality(result_mode="relationships")`.

`changed_line_evidence` describes source and index correspondence. It
cannot prove an edit took place, runtime behavior changed or a test covers
the change. The original `surfaces` continue to own owner and verifier
relevance. Missing, denied, stale, non-UTF-8 or out-of-range source yields
`state="unresolved"` and `symbol_coverage="unknown"`. Full and compact
transport carry the same native evidence. Bounded presentation has separate
omission accounting. Omitting spans preserves the existing response shape.

CLI equivalent: `hashmarks change-impact "task" --changed src/backend.py
--changed-line-span src/backend.py:20:24`. This reads evidence only; edit
and test execution remain the agent's responsibility.

### Backend handler input evidence (B15–B19)

When the caller reports a changed Python decorator line through the existing
`change_impact(changed_line_spans=...)` call, an exact current indexed
handler association can now include `handler_input_context`. It transports
bounded positional/keyword parameter declarations, direct annotations,
non-secret literal default *types*, simple `Depends` / `Query` / `Header`
call syntax and `Annotated` metadata. This is the same AST observation
available from the explicitly selected `StaticPythonInterfaceDeclarations`
provider with `include_input_contract_syntax=True`. It never executes
dependency injection, chooses a schema owner, asserts framework behavior, or
claims a producer/consumer match; unavailable/oversized evidence is unresolved.
No new MCP tool, argument or route index is added.

### Replacing exploratory native search with repository evidence

A typical coding-agent trace runs `rg` across implementation and test folders,
then `sed` over the resulting files and the Makefile. Hashmarks can reduce
**discovery** calls without taking over exact source reads or command execution:

| Unknown to the agent | Existing Hashmarks MCP evidence | Still consumer-owned |
| --- | --- | --- |
| ZIP writer / implementation owner | `task_evidence` behavior localization, candidate vs qualified owner, source range / exact next-read | Inspect and edit the selected body |
| Where `ZipInfo` occurs in known paths | `source_observation` scoped literal occurrences | Broader regex search if literal evidence is insufficient |
| Which tests verify the localized behavior | `task_evidence` selected verification evidence and provenance | Inspect tests, decide and run the test command |
| The already-known `Makefile` recipe | Direct read is appropriate; Hashmarks makes no Make execution claim | Read the relevant lines and execute validation |

Example MCP requests (the returned paths are illustrative, **not** claimed
owner/verification results for this checkout):

```json
{"task":"Locate source ZIP creation and related verification tests","presentation":"compact"}
```

Pass that object to `task_evidence`. After it returns explicit paths, a scoped
literal request to `source_observation` can be:

```json
{
  "paths": ["hashmarks/archive.py", "tests/test_archive.py"],
  "literal": "ZipInfo",
  "result_mode": "scope",
  "presentation": "compact"
}
```

The paths above are examples only. The `scope` mode accepts at most 32 explicit
paths and exactly one literal string per call; it never expands those paths to
another repository scan. It is **case-sensitive literal**, not regex.
`source_observation` also supports `result_mode="literals"` with 1–8
distinct case-sensitive literal strings across up to 32 explicit paths. The MCP `literal` input accepts an array of exact strings only in
`literals` mode, and retains its existing single-string shape in other modes. One canonical stable read per member yields exact
per-literal observed and (when qualified) total counts with independently
qualified scoped absence. It is not regex or a repository-wide search.

Each literal contains 1–256 characters with no CR or LF. The length applies
to the input as written, including leading and trailing spaces. A nonempty
whitespace-only literal is a valid search. Member, scope and multi-literal
queries preserve the same spelling.

`source_observation` returns the native revision-bound source packet alongside
its optional presentation. Compact projection shows occurrence hits before
the member inventory; omitted rows are counted and do not prove absence.
A member-only or stale result cannot silently imply repository-wide completeness.

An explicit source read can be the first operation on an empty index. It
stays scoped to the requested files. A later standalone task or change-impact
query establishes a repository discovery baseline before looking for relevant
tests. This also applies when reopening a member-only index or a map created
before discovery coverage was recorded. After full discovery, ordinary
same-scope updates remain incremental. A read already pinned to a partial
generation retains its scope. Verification relevance reports
`repository-discovery-incomplete` and withholds negative evidence. A missing
baseline alone does not mean a result limit was reached.

For one path, `result_mode="range"` accepts
`byte_range={"start_byte": 0, "end_byte": 12}` and returns original bytes in the
native [range receipt](../reference/SOURCE_RANGE_RECEIPTS.md).
`result_mode="ecmascript"` observes bounded native JavaScript/TypeScript alias,
binding, property, and call syntax through the existing Source parser. Both modes
accept a whole-member `max_bytes` budget and reject literal/line selectors. Syntax
mode retains the MCP result cap of 50 and never resolves runtime targets; see
[ECMAScript source observations](../reference/ECMASCRIPT_SOURCE_OBSERVATIONS.md).

`repository_evidence` also accepts `result_mode="membership"` with one supplied
verification report in `request`. It binds the nominated input revisions to
current Source observations while preserving membership and collection
completeness as caller claims. The [membership handoff](../reference/VERIFICATION_MEMBERSHIP_HANDOFF.md)
documents the report schema and public retained-packet validator.

The `task_evidence` presentation also shows independently referenced owner,
source, verifier, verification-plan and ambiguity-discrimination rows. Owner
candidates and suggested discrimination reads remain producer claims, and the
verification plan is evidence, not a command performed by Hashmarks.
The native packet is preserved, and its freshness, proof-scope completeness and
negative-evidence limits remain authoritative.

An unadmitted structural candidate can have file-level reference evidence
without establishing the task's edit owner. Those observations cannot
replace the canonical verifier. If their reference names do not address
the task, they also cannot narrow the canonical file to a particular test
node. The focused agent view retains the producer's unestablished-edit
qualification and bounded reference names, including explicit false
selection/negative-evidence authority. A matching name is not coverage,
and the remaining file-level command is still advisory only.

Typed finding presentations and conservative assertion semantics are specified in
[Agent-native evidence](../reference/AGENT_NATIVE_EVIDENCE.md). These projections
are not action recommendations and do not promote partial or producer-claimed
observations into repository-wide truth.

Every tool accepts optional `presentation`: `none`, `structured`, `compact`, or
`text`. The default remains `compact` for `repository_intelligence_query` and
`none` for the other tools. `none` preserves the native response. Except for
`repository_intelligence_query` and `task_evidence` in `initial` mode, other
formats use `hashmarks.evidence-presentation-envelope.v1` with the intact native
`result` and a `hashmarks.evidence-presentation.v1` projection. The query tool
keeps its existing query envelope with a sibling presentation. Native response modes and
schemas remain separately advertised; display bounds never establish absence,
completeness, or unique ownership. See the presentation contract above for exact
row caps, source references, qualification metadata, and omission accounting.

For MCP `task_evidence` in `initial` mode, the text content is readable even when
`presentation` is omitted or `none`: it uses the existing grouped-text initial
projection, including the producer's ambiguity reason, discrimination question,
retained alternatives, freshness, proof scope and source qualifications. The
readable projection leads with the existing producer-qualified owner observation
(or explicitly unresolved owner) before retrieval candidates; stale or incomplete
ownership cannot be silently promoted by that presentation order. When
the canonical ownership packet includes `next_read`, both readable and structured
initial presentations display that exact producer-supplied observation
with a native JSON pointer. It is a source-inspection candidate, **not** an
instruction to execute commands or a new independent owner selection.
Initial owner and source locators, owner alternatives, next-read records,
verification locators, declaration tables and semantic relationship records preserve
physical evidence-line boundaries: source-controlled
control characters and Unicode line separators are escaped in readable text.
Ordinary printable Unicode remains readable. The native paths, qualifiers and
packet identities are unchanged; escaping creates no new ownership authority.

Ambiguity reasons and discrimination questions are also source-derived
presentation data. Their ordinary printable single-line wording is preserved;
control characters are escaped so that a newline in a producer string cannot
forge a second apparent evidence line. Each displayed value is bounded to
2 KiB; oversized wording is replaced with a display-only native-detail marker
and retains its exact `/ownership/ambiguity/reason` or
`/ownership/ambiguity/discrimination_question` reference. The native packet is
not modified, and no additional ambiguity or owner resolution takes place.

Readable next-read details are intentionally bounded: only the existing
producer-supplied locator, reason, selection and authority fields are shown
inline, with a 2 KiB encoded display limit. Extra fields and oversized
records are reported as omitted from **text presentation only**, with the
exact `/ownership/next_read` reference. All native evidence, including
unrecognized future fields, remains losslessly available in the structured
initial packet. Omission never proves absence or source unavailability.

The structured next-read finding carries its **own native record qualifiers**
and `producer_claim` assertion, not the qualified-owner display label: an
owner observation can be proven while a suggested next read is still only a
suggestion. The display
consumes the producer's resolved ownership authority and proof scope: it must
not independently reject a structurally resolved owner merely because the
producer retained an initial ambiguity observation. The canonical resolver can
resolve competing candidates with qualifying structural evidence. Displayed
omissions never establish absence. The unchanged lossless encoded initial packet
remains in `structuredContent` for every presentation format. A host must decode
that packet before treating it as native
JSON evidence; forwarding compressed data to a model does not establish usable
evidence delivery. Explicit `structured`, `compact`, and `text` presentations keep
their existing text-content formats. Explicit `result_mode="default"` keeps the
complete v5 response and its JSON text mirror.

### Structured-only host compatibility (not qualified for Claude Code yet)

The preceding channel contract describes what the server emits, not what a
particular model host delivers. A client that forwards only `structuredContent`
must decode an initial v2 envelope before interpreting it. If that client has
no decoder, request `{"result_mode":"default","view":"normal"}` explicitly
for `task_evidence`: the full v5 object has readable JSON and carries its
native `evidence_packet_identity`. Alternatively, when CLI access is
available, use `hashmarks task-evidence "..." --result-mode initial --presentation text`
for readable bounded evidence; retain an unwrapped full v5 observation for a
later CLI `post-change`. A focused MCP `view` or `presentation` cannot
force a host to deliver the text channel.

In a model-free installed SDK stdio probe at producer
`cd0fc18eca26c691fba5d0fa708ac6d30b385b48`, all 15 registered default
tools and the differing focused channels were exercised on a disposable
synthetic repository. Fourteen default responses mirrored their native JSON.
The default initial task response did not: its compressed envelope carried
the reference but not the literal owner locator, which was present in the
text and decoded native observation. The same was true of explicit initial
presentations and first look. Sample UTF-8 bytes (not framed traffic or
model tokens):

| Native request | Text channel | Structured compact JSON |
| --- | ---: | ---: |
| `task_evidence` omitted mode | 1,689 | 3,044 |
| Initial first look | 941 | 3,044 |
| Explicit full v5 | 34,799 | 34,799 |
| Source view (full v5) | 4,813 | 34,799 |
| Structural locality calls view | 1,252 | 72,680 |
| Post-change changes view | 1,030 | 6,210 |

The source and calls views keep readable native facts but do not narrow
`structuredContent`. The new retained reference from
`post_change(view="changes")` was present only in focused text, not in
the native v2 delta (neither as a key nor as the same literal identity).
For the original modes, a structured-only client can make a fresh explicit full v5 task observation
**before the next edit** to obtain a new usable baseline. The probe
verified that this observation's identity equaled the focused-text reference
and that a second edit using the full packet chained the generations. This
requires another real observation; it is not replay of a lost reference
and does not waive retention, repository, task or generation checks.

[Reproducer](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/claude-structured-only-778.py.txt)
and [raw per-case channel receipt](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/claude-structured-only-778.json)
are repository-only. The installed package's 318 tracked Python files
matched the pinned production source tree. This tests the server/client
channel difference, **not** Claude Code delivery. The actual Claude Code
host was unavailable to this investigation. The canonical
[upstream report](https://github.com/anthropics/claude-code/issues/79944)
supersedes the original duplicate report. Historical local-stdio reports
on Claude Code 2.1.222 (Linux) and 2.1.280 (macOS) distinguish mixed text
and structured markers, with and without an output schema, from a text-only
control. They are leads, not a Hashmarks-specific or current-host result.

### Native structured agent view (opt-in)

When a client consumes `structuredContent` only, request the explicit native
`view="agent"` for `task_evidence` and `post_change`. It preserves the native
result, exposes the existing bounded qualified view directly as JSON, and
supplies the exact reference to pass unchanged to the next comparison.

1. `task_evidence({"task":"Inspect normalize_value behavior","view":"agent"})`
2. Inspect `structuredContent.view`, including `ownership`, `freshness`,
   ambiguity and omitted evidence. Read the indicated source if needed; edit
   using the consumer's own tools.
3. Before any other request that advances the CodeMap generation, call
   `post_change({"task":"Inspect normalize_value behavior","changed_paths":["src/formatting.py"],"previous_evidence":<next_reference from step 1>,"view":"agent"})`.
4. After the next edit, pass the previous comparison's `next_reference`
   unchanged on the same server. No decoder, text parsing or extra task observation is needed.

The `hashmarks.mcp-agent-view.v1` structured envelope contains `operation`,
`result_mode`, exact unchanged native `result` (initial v2 or full v5 for a
task observation; delta v2 for a comparison), and `view` (the existing
`task_first_look` or `post_change_view` projection). `source_evidence_identity`
is the canonical native task packet identity (the after-packet for a comparison).
`next_reference` is `{"source_evidence_identity":"sha256:..."}` only when the
same server retained that exact packet, otherwise `null`. A canonical identity
alone does not assert availability; retention can also expire/evict. The delta
itself does not carry the after-packet identity, so validating envelope shape
and projection is not independent authentication of that identity. The server
emits the exact after-packet identity and reference from the same observation
and actual retention decision. References remain subject to native task,
workspace and generation checks. For example, a successful `change_impact` after
an edit can reconcile the changed generation and invalidate an earlier
retained reference. A stale/foreign-evidence error is not a successful
comparison: reacquire current task evidence rather than retrying the stale
reference or assuming the earlier relationship is still current. Never pass the
new envelope itself as `previous_evidence`; use `next_reference` or the original
complete full v5 packet within the existing input bound. `view` is descriptive,
not proof of absent repository facts or execution authority.

Existing omitted/explicit result modes and legacy focused views are unchanged.
For a portable caller-owned full baseline, request `result_mode="default"`
with ordinary `view="normal"`; `view="agent"` with explicit full mode wraps the
same full packet under `result`. Agent view ignores the independent
`presentation` selector, like the other focused views; its text mirrors the
bounded metadata/view, without the native result or envelope schema label. This is native SDK
capability, not verified Claude Code model-visible delivery or token savings.

### Direct exact-member evidence (opt-in)

When a coding agent already knows the exact path and qualname, request
`structural_locality({"target":"src/prices.py::total","result_mode":"member"})`.
Both MCP channels mirror `hashmarks.structural-member.v1`: admitted
complete source or an explicit source omission, direct static call
outcomes and bounds, exact/unresolved caller locators, and native
ordered test-file import witnesses without recursively visiting callees.
The bounded mode does not infer a runtime caller, edit owner, test
sufficiency or negative fact. Source and root identity are bound in one
observation. Where no exact caller is observed, a separate bounded name
mention group can show literal registration/reference sites; where no
exact test caller is observed, an admitted definition's explicit option
spellings can show positive test-path occurrences. These remain advisory
spelling witnesses. The first selected exact caller or definition-option
witness may include its bounded admitted containing declaration in a test path
(including actual assertion text, not executed coverage); token, member
and byte bounds or missing-source omissions are explicit. Direct Python
decorator expressions for the definition or selected test can be shown
separately from the indexed declaration span, with bounded source
bytes, exact syntax coordinates and no runtime binding. Source size,
call/ref and display bounds are in
the packet; `max_depth` does not expand this direct mode. Supplied LSP
relationships remain in the existing default/relationships modes.

For a smaller model-facing response use `result_mode="member-brief"`
(`hashmarks.structural-member-brief.v1`, both native MCP channels mirror
the same compact object), or CLI
`structural-locality PATH::SYMBOL --result-mode member-brief`.
It reuses the same member observation, retaining source/test bodies,
direct call outcomes, exact incoming locators and positive registration
and test-path references. Candidate tails and redundant search details,
option-occurrence receipt identities and full import chains are omitted
explicitly; use `member` when full member receipt details are required.
The brief is not portable or evidence of absence.
If only source is needed, direct read is cheaper. For unknown ownership
or a portable native task comparison baseline, use task_evidence; this
member packet is not the full locality graph or full task evidence.

### Brief evidence for agent first questions (opt-in)

For a coding task where the agent needs actionable evidence rather than a
portable copy of the complete packet, request
`task_evidence({"task":"Inspect src/feature.py::normalize_value","view":"brief"})`.
Both MCP channels carry the identical readable `hashmarks.mcp-agent-brief.v1`
envelope, without the opaque native `result`. The existing qualified `view`,
canonical `source_evidence_identity` and same-session `next_reference` remain.
Use `post_change` with `view="brief"` and the reference exactly as in the
agent-view flow above.

The additional `details` contain only facts already produced by the native
observation, not a second retrieval:

- A complete admitted owner source range when available and within the
  2,048-byte group bound; otherwise bounded metadata and explicit omissions.
  Unknown freshness remains unknown; source display is not edit authorization.
- The existing advisory verification plan (768-byte group bound) with its
  authority and selection qualification. It is not permission to execute a
  command or proof that the suggested test is sufficient.
- Bounded positive alternate verification witnesses for a resolved owner
  (768-byte group bound), with explicit omissions and no negative authority.
- When no owner resolves, up to three positive retrieval locators, in original
  producer order, with roles, basis, visibility and omitted count (768-byte
  group bound). Retrieval has neither ownership nor negative authority.
- Already-computed task-local structural path candidates and verification
  origin path pairs are bounded separately (three rows and 768 bytes each,
  explicit omitted counts). An unresolved preliminary edit candidate
  keeps its producer basis and path/symbol locator (768-byte bound).
  These remain navigation only, not a resolved edit or test selection.
  The readable initial text mirrors these path leads in unresolved
  or ambiguous cases.
- If the preliminary structural candidate is an exact Python function
  or method and ownership is unresolved, up to four indexed direct
  calls are examined and two qualified cross-file static call targets
  displayed. Each root/target member revision must be current at the
  observed indexed source check; candidate search is bounded (16).
  This is a positive navigation witness, not runtime binding, edit
  ownership, test selection or absence. The brief group is bounded
  to 1,536 bytes; oversized details are omitted explicitly.
- For explicit Python CLI long-option spellings, independently observed
  exact source/quote/line witnesses and test-path occurrences, even if an
  owner resolves. Up to two anchors; the brief uses a 2,048-byte group for
  one anchor and 3,584 bytes for two, omitting whole context excerpts or
  witnesses as needed. A direct Python AST string argument (including a
  paired option string) can qualify non-test source witnesses with exact
  coordinates, recognized callee spelling and source-ordered import alias
  syntax when available. Runtime binding remains explicitly unestablished;
  this is not a runtime argument declaration or test relevance decision. The direct `find` query `"--plain"` returns
  `query_intent="option-literal"` with the same bounded source observer
  evidence; no negative or uniqueness claim is admissible.

Oversized detail groups are explicitly omitted, never silently clipped into
different source or command facts. If the task requires evidence not shown,
read the relevant source or request ordinary full v5 (`result_mode="default"`,
`view="normal"`). The native CLI also offers `task-evidence --brief` and an explicit `--save-full PATH` export from the same observation; it does not pretend to retain an MCP reference. The brief is not a portable baseline and cannot authenticate
the omitted packet. It does not change any existing result mode or default.
For structured-only consumers it avoids transporting the unused native
payload; text-only consumers receive more context than the older agent view.
The [warm native qualification](https://github.com/Hugloss/Hashmarks/tree/main/docs/qualification/evidence/warm-agent-brief-20270101)
distinguishes response-size estimates, conditional avoided follow-ups, warm
repetition, and actual host/model availability.

**Installed native qualification (#788).** On a synthetic repository with two
edits, Python 3.11.18/MCP SDK 2.2.0, two CPUs, the exact final SDK exchanges
retained the same after-generation chain and delta observations in every arm.
The normal omitted initial remains compressed; legacy focused text retains the
same capability for consumers that receive text. The new view is deliberately
slightly larger than legacy text plus structured output, but does not require
the extra full observations for structured-only clients.

| Workflow (two edits) | Tool calls | Native file reads | Request wire bytes | Response wire bytes | Structured bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Opt-in agent structured only | 3 | 1 | 807 | 23,606 | 19,261 |
| Legacy focused text + structured | 3 | 1 | 816 | 19,120 | 15,467 |
| Omitted initial + explicit full fallback | 5 | 1 | 70,309 | 166,454 | 84,845 |
| Explicit full fallback | 4 | 1 | 70,161 | 161,524 | 81,796 |

Byte counts come from the SDK and the existing benchmark's transparent
line-delimited JSON-RPC frame capture, excluding initialization/catalog calls
and separate negative/inspection controls. A consumer's one fixture file read
is not an MCP call. These are exact observed bytes, not host-delivered tokens or
model efficacy. The fixture's freshness remained unknown (filesystem continuity
unproven); the view preserved that qualification rather than upgrading an
available owner locator. In a separate six-owner fixture, three structural
owners and three of six changed paths were omitted as reported; ambiguity was
not selected away. Same-server reference generation stale, wrong task, modified
initial, evicted, and foreign-server controls failed through the native SDK.
A separate test-only forced 512-byte existing retention ceiling after the first
retained observation verified that both post-change and fresh task responses
still report the exact current canonical identity but `next_reference: null`.
Guessing a reference from that identity was rejected. The ordinary full v5
workflow and the native v2/v5 results remained unchanged.

[Reproducer](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/mcp-agent-view-788/probe.py.txt),
[fresh original-mode receipt](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/mcp-agent-view-788/baseline.json),
and [final 35-call SDK/wire receipt](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/mcp-agent-view-788/candidate.json)
are repository-only. The installed catalog advertises the same 15 tools and
explicit agent-view schema; defaults remain unchanged. Actual authorized Claude
Code qualification stays [#778](https://github.com/Hugloss/Hashmarks/issues/778),
and mode/default decisions remain #693/#720.

To qualify an existing authorized Claude Code installation for
[#778](https://github.com/Hugloss/Hashmarks/issues/778):

1. Record the host version, installed Hashmarks producer and actual exposed
   tool list. Start a fresh headless stream JSON session with an exclusive
   synthetic MCP configuration (`--strict-mcp-config --mcp-config` and
   `--output-format stream-json --verbose`); see the
   [Claude Code CLI reference](https://code.claude.com/docs/en/cli-reference).
2. Exercise distinguishable text and structured markers in mixed responses
   with and without an output schema, then a text-only control. Capture
   source-side stdio responses and completed host `tool_result` records
   separately from display/UI rendering and demonstrable model use. An
   asynchronous transcript hook or paraphrased model answer alone does not
   establish which channels reached the model.
3. With the controls recorded, run actual Hashmarks omitted initial,
   focused and full-v5 requests and the same-server two-edit continuity
   case above. Preserve the observed channels and bounded negative results,
   including unusable references or absent controls.

The host gate remains open until versioned evidence establishes the
model-visible channels and continuity behavior.

If that host qualification confirms text loss, evaluate a versioned
correction at the existing MCP presentation/retention boundary: expose
the already-produced bounded readable projection and exact retained identity
in the structured transport contract (including a null next reference for
unretained baselines). Preserve the canonical native packet, its identity,
authority, omissions and validation; do not make a new producer or
retention store. Requalify all affected transport and independent consumer
paths, including expired and foreign reference rejection, and measure native
wire/host costs separately. Merely switching to full v5 or duplicating the
text can increase bytes and does not prove a cost improvement. No exposed
schema, default or host-token claim changes here.

### Focused Python inspection

The optional `view` selector changes the text content emitted by the server.
The server also emits the complete selected response in `structuredContent`.
A host that retains both can keep the native response available for inspection
and avoid sending the same facts twice.
The default `view="normal"` preserves the usual delivery. Legacy focused views accept
valid `presentation` choices and supply their own display without wrapping the
structured response. Explicit `view="agent"` instead uses the versioned native
structured envelope described above. The `source` and `calls` views select `result_mode="default"`
even if a shorter mode was requested. Each request observes current evidence, so compare
identities before combining facts from different requests.

| Tool | Additional input | Text-content observation, if delivered |
|---|---|---|
| `task_evidence` | `{"view":"first_look"}` | Owner locator and proof scope, ambiguity, freshness, verifier relevance and retrieval bounds |
| `task_evidence` | `{"result_mode":"default","view":"source","token_budget":512}` | The admitted source or its smaller representation, source budget, and any pending range |
| `structural_locality` | `{"target":"src/worker.py::Worker.run","max_depth":1,"view":"calls"}` | Direct indexed calls, exact and unresolved caller observations, and limits |
| `navigation_profile` | `{"path":"src","limit":5,"overlap":true}` or `{"targets":["src/worker.py::Worker.run","src/jobs.py::publish"]}` | [Selected spans, distinct context lines and bounded call evidence](../reference/STRUCTURAL_LOCALITY.md#navigation-profiles) |
| `post_change` | `{"view":"changes"}` | Invalidations, reused roles, bounded path changes, replacement locators and a same-server comparison reference when available |

Supply the task string to each task request. The Python equivalents in
`hashmarks.evidence_inspection` are `task_first_look(packet)`,
`task_source_view(full_packet)` and `call_view(locality_packet)`. Each reads
only the supplied packet. For an exact symbol in Python,
`cm.source.read("src/worker.py::Worker.run", token_budget=128)` can also
return a size report without a body. Existing `source_observation` requests
expose explicit line context or byte ranges in MCP.

When a tool mirrors its structured response as JSON text, the server now
sends one compact record. This includes `find`, `change_impact`, queries
and `source_observation` in bindings mode. Decoding the mirror gives the
same object as `structuredContent`. Printable Unicode stays readable.
Line separators and other nonprinting characters stay escaped. Initial
task text and focused views remain separate projections.

For a task such as `Inspect Settings.timeout in consumer.py`,
`view="first_look"` shows matching declared fields when the producer can
locate them. `requested_path` identifies the retrieval row. Use each shown
field's `path`, class line and field line to locate the declaration, which
may be in a different file. This reports source syntax only. The task owner
and field location are independent. If the import is unresolved, an
unavailable disclosure supplies no field absence evidence.

The field view uses the initial packet's selection and omission counts.
Group omissions and field omissions within retained groups are separate.
Overlay each `shown` row on the optional `shared` qualifiers. An annotation
or default record exceeding 512 encoded UTF-8 bytes retains its syntax
state and `details_omitted=true`. Inspect the native packet for that detail.

Repeated locator collections display up to three rows with omitted counts.
The selected relevance locator is separate from candidate observations.
When ownership is unresolved, `candidate_reference_witnesses` can expose up to
three already-observed verification candidates with positive source-candidate
reference witnesses, in producer order. Each candidate shows up to three
reference-bearing bases (including their exact declaration scope and authority);
`source_candidate_basis.omitted` counts every other native basis, including
unresolved or non-reference bases. `candidate_rows_omitted` counts native
candidate rows not shown. These are locators, not complete revision records;
inspect the native packet for full basis evidence. A reference to a class is
not a proven reference to a particular method. The witness does not change
the selected verifier or resolve the edit owner. A later `post_change` can
report `verification-candidate-reference-locators` as invalidated, even when
the selected `verification-surface` and `verification-plan` are reusable.
`verification_candidate_references` compares returned positive candidate
locators separately from those selected roles: up to three changed candidate
paths, each with before/after samples of up to three reference-bearing source
bases and exact omitted counts. A null endpoint means no positive locator in
that bounded observation, not that the reference is absent from the repository.
Source/test revisions, test behavior, and unobserved evidence are not compared
by this locator summary; an unchanged or omitted comparison does not certify
reuse. The focused text and structured agent view retain this native delta.
`display_qualified` requires
current freshness and the producer's completed ownership proof. An unresolved
call keeps a null target. These displays confer neither repository absence nor
test sufficiency. The readable initial text (including CLI `task-evidence --plain`)
and the structured/compact initial presentations use the same bounded source
witnesses inside their existing verification candidate rows. Rows without a
sample are not negative evidence; all remaining native details can be inspected
through the packet. No new tool or repository read is involved. For unresolved
ownership, the readable initial text also labels the existing selected verifier
separately before candidate rows, with its supplied authority and bounded
reference locators. A null selected `test_symbol` does not select a test node,
even if a candidate in that same file names a test. Neither line proves test
sufficiency or executes the test.

An unresolved first look can show the producer's provisional candidate and
other declarations with the same name in that file. These locators are lexical
evidence only. The `reason_scope` field identifies the action-role ambiguity
reason when role selection and ownership proof differ. Read `ownership.status`
and `ownership.owner` for ownership. A resolved action role can still have a
null owner. For `same_name_declarations`, `producer_omitted` counts alternatives
outside the native list and `omitted` counts additional rows hidden by this view.

For `view="calls"`, the three displayed outgoing calls include the first
observed example of each available outcome (resolved, unresolved, external or
unindexed). Remaining slots use the earliest other calls. Rows retain source
order, including repeated calls on one line. For a null target, `resolution`
identifies the producer's `unresolved` or `external-or-unindexed` category.
The number of possible names alone cannot determine that category. Call limits
and omitted display rows are counted separately.

In `calls` and `unresolved_caller_candidates`, a group's optional `shared`
object holds identical qualifiers for its `shown` rows only. Overlay each row
on that object to read its path, confidence, search bounds and count of omitted
candidate IDs. Exact symbol IDs and individual call sites stay on the rows.

### Comparing against a pre-edit observation

The MCP surface retains up to four distinct pre-edit task observations in
memory. It retains a v5 packet only when the encoded packet fits the
262,144-byte input limit. Each retained initial envelope also has that limit.
Closing the surface clears the observations. No packet is persisted for replay.

`post_change` accepts the original v5 packet, the exact retained initial
envelope, or a single-field object containing the full packet identity from
the initial envelope or first look. For example, given the original task and
the identity returned before an edit, the arguments have this shape.

```json
{
  "task": "Inspect Worker.run",
  "changed_paths": ["src/worker.py"],
  "previous_evidence": {"source_evidence_identity": "sha256:<original full packet digest>"}
}
```

Only the retained v5 packet reaches the delta producer. Repository, task,
generation, context and full-packet identity validation still run before
refresh. The original retrieval limit and per-role bound are preserved.
Evicted, altered and foreign references fail closed. For an independent
session, retain the original v5 packet before editing. A new read after
editing cannot replace the original observation.

For multiple edits, pass `view="changes"` to `post_change`. The text reports
all role invalidations and reuse labels. It shows up to three paths, retaining
one example of each observed addition, removal and modification before filling
remaining slots with other edits, then other paths. Displayed paths stay in
producer order. `path_changes_omitted` counts undisplayed rows and
`omitted_path_states` breaks that count down by observed state.
Replacement locators include owner proof scope and verification qualifiers.
When `verification-qualification` changes, direct and indirect symbols and
intermediate paths have separate bounded lists and omission counts.
`field-declarations` signals a change to the observed field disclosure,
even when the consumer's own file revision is unchanged.
The host retains the complete native v2 delta in `structuredContent`, including
source bodies, full plan details and every path change.

The focused relationship summary retains both count scopes and each
producer's freshness, collection state and truncation when supplied.
`details_ref` points into the native delta. An unchanged pair of identical
endpoint summaries can use `before.value_ref` to point at the displayed
`after` summary. A null endpoint remains unavailable. Comparing these
summaries does not compare the underlying claim sets.

The focused text also returns `source_evidence_identity` for the exact v5
packet generated during that comparison. For the next reported edit, pass
only that field in `previous_evidence` with the same task. This avoids
another task request between edits. A null value means the packet did not fit
the retention limit. Each retained packet remains subject to eviction and
the same continuity checks. The normal view does not retain an extra baseline.

**OBSERVER** — The existing task and locality producers own these repository
facts. MCP projects their qualified observations and holds bounded immutable
comparison inputs. CodeMap still establishes freshness and continuity.
The consumer owns source changes, prompt selection and verification execution.

The tools are read-only from the repository consumer's perspective. Hashmarks may update its own disposable derived cache while answering them.

### Canonical operation schema authority

Hashmarks resolves semantic response identity before any transport is involved:

```text
(operation, mode)
        ↓
one canonical operation contract
        ↓
exact schema + version
        ↓
core emits it
        ↓
MCP / CLI / API / adapters project it
        ↓
each exposed boundary validates the exact mapping
```

`hashmarks.operation-contract.v1` is the single owner of the exposed operation-to-schema mapping. Core producers consume that mapping; transports do not repeat schema/version strings. A transport may rename a tool for host integration, but it may not mint a different semantic response schema. The `find` CLI and MCP tool therefore both project the same core-owned `hashmarks.find.v2` packet, and dependency observation uses transport-neutral `hashmarks.dependency-codemap.v1`.

Changing an exposed schema/version means changing the operation contract first. The operation-contract identity then changes, the MCP contract incorporates that identity, core output follows the mapping, and boundary validation rejects any producer or adapter that still emits the old schema. CLI handlers for repository context, find, task evidence, change impact, and post-change all validate through the same operation contract before printing; MCP validates independently at its own transport boundary. The warm CodeMap service owns one complete route registry: every route is explicitly classified as either `canonical-semantic` or `internal-service`, so absence from a semantic side table never implicitly means "internal." The semantic routes `task_evidence`, `task_change_impact`, and `task_post_change_delta` are transport aliases for the registered `task_evidence`, `change_impact`, and `post_change` operations: registration is checked before semantic work and the returned packet is checked against the canonical schema before the service publishes it. Internal service routes are forbidden from carrying semantic operation metadata.

Public semantic exposure is admitted through the same owner. MCP tool contracts fail construction when their operation is not registered, every semantic CodeMap CLI projection validates through `_print_operation(...)`, and every semantic warm-service route carries an explicit canonical operation plus response key. Service routes that remain `internal-service` are limited to control/raw transport behavior and may not silently stand in for an unregistered semantic packet. Public transport modules must not mint versioned `hashmarks.*.vN` semantic schemas locally. A future CLI, service, API, or adapter must therefore register the operation contract first and project that registered response rather than introducing a transport-local schema identity.

Registered fixed-mode core operations also self-prove their final packet before any transport receives it. The original repository context, find, task evidence, change impact, evidence correlation, and post-change producers keep their direct proof calls; the broader CodeMap query, ownership, verification, decision, repository-intelligence, refresh, structural-locality, and context producers use the explicit `@operation_response(...)` boundary decorator. The decorator is proof, not a second schema selector: producers obtain schema identity from `operation_schema(...)`, while service, CLI, and MCP retain independent convergence checks over the same canonical mapping. The regression suite also classifies every CodeMap CLI handler as either canonical semantic projection or an explicit non-semantic control/raw path, so using plain printing is no longer an implicit escape from operation admission.

### Canonical MCP contract identity

Hashmarks owns one transport-neutral `hashmarks.mcp-contract.v1` manifest. The manifest binds the Hashmarks server name and installed version, the server description and routing instructions, canonical tool order and descriptions, the native MCP input/output schemas, read-only annotations, and each tool's Hashmarks response-schema set. A canonical JSON SHA-256 becomes the `contract_identity`.

The server registration consumes the same canonical tool objects that qualification uses. Each native tool resolves one `McpToolContract`; that object supplies the published tool name and description and owns response validation through its registered operation. The server therefore does not independently re-declare a tool name for registration and then re-type it again for response proof. Host gates likewise do not maintain independent copies of tool descriptions or response-schema strings. OpenCode, Codex, Claude Code, Pi, and the ChatGPT Secure MCP Tunnel handoff qualify the exact installed wheel and record a compact summary containing the same contract schema, identity, server version, and canonical tool names. Host-specific spellings such as `hashmarks_find` or `mcp__hashmarks__find` are transport aliases only and never become separate semantic authorities.

Input or output schema drift, tool-order drift, description drift, annotation drift, routing-instruction drift, or installed-version drift therefore changes or rejects the canonical contract before host behavior is accepted. Successful tool calls are also checked at runtime against the canonical semantic response schema before the MCP boundary publishes them. Fixed-response tools have one default schema; alternate-mode tools derive both the native MCP `result_mode` enum and its default value from the canonical operation contract, then bind each admitted mode to its exact response schema. MCP qualification also checks the observed native input schema against that same mode set and default, including that the defaulted selector remains omittable; schema drift is rejected instead of merely producing a new contract hash. Core dispatch, the MCP surface, native MCP registration, and qualification therefore cannot independently re-type `observation` as the default. An impossible mode is not represented by the wire schema and an `explain` packet cannot satisfy a `compare` call merely because both schemas are known to the same tool. Response-schema drift is an implementation contract violation, not a caller error.

The canonical `post_change` response is `hashmarks.task-post-change-delta.v2`, matching the core post-change projection. This closes the earlier declaration/runtime split where the MCP contract still named the retired v1 response.

This remains an observation/qualification contract: it does not add another MCP tool, workflow state, host router, or execution authority.

### Machine-classifiable MCP failures

Caller-visible Hashmarks tool failures use one compact `hashmarks.mcp-error.v1` JSON object inside the normal MCP tool-error message. The stable `reason` values are `invalid-request`, `stale-or-foreign-evidence`, `continuity-mismatch`, `unsupported-semantic`, and `transient-race-exhausted`. The payload also keeps the human-readable `message` and states `recovery_authority: consumer-owned`.

The classification is intentionally descriptive rather than prescriptive. Hashmarks labels what failed at its repository-intelligence boundary; it does not decide whether a host should retry, discard evidence, request new evidence, choose another semantic, or abort. In particular, bounded internal retry of known repository races remains an implementation detail. Only when that bounded window is exhausted does the caller receive `transient-race-exhausted`; the caller still owns the next action.

Repository or generation binding mismatches are classified as `stale-or-foreign-evidence`. A previous packet whose continuity identity no longer matches the requested continuation is `continuity-mismatch`. Unsupported evidence semantics are `unsupported-semantic`. Shape, bounds, type, result-mode, and other request-validation failures remain `invalid-request`. These reason codes are part of the canonical MCP contract identity so hosts cannot qualify against an independently drifting error taxonomy.

The orientation capsule's `frequent_dependency_targets` counts indexed import
occurrences, not lexical calls or resolved dependencies. The bounded
`instruction_files` and `repository_map_candidates` are admitted indexed path
locators (map candidates use conventional map basenames); read the instruction
contents before acting. `declared_check_candidates` observes check-like names
in the source-visible root Makefile and package.json through the existing
bounded syntax owners. Names and source revisions are evidence of authored
syntax only, not executable targets, effective configuration, test selection
or coverage. The per-list omission counts refer to the admitted, name-matched
observations before projection; a missing row is not evidence of absence.
Other manifests and nested build controls are not enumerated by this view.

For documentation navigation only, `repository_context` with
`result_mode="toc"` returns the compact `hashmarks.repository-toc.v1` packet;
it does not compute the default topology/check capsule. Use a single
`toc_query` string, or up to three topics in an array. The native CLI
equivalent is `orient --toc 'topic' --toc 'other topic'`. An empty topic
lists a bounded heading overview. It observes authored Markdown headings and
literal local links in list items or prose outside code/HTML from up to four indexed README/index/TOC,
instruction and map documents, using canonical member reads. Positive
locators include their source document, line, authored label/description,
indexed target path and any declared (unverified) fragment. Full literal
matches take priority over partial matches, with explicit omissions.
Repeated matching links to the same target path and declared fragment
show the first ranked authored locator and count omitted duplicates;
distinct fragments remain distinct.
Recognized question scaffolding (for example, 'Where do I find ...?')
is removed only from natural-language questions; `topic_terms` discloses
the remaining literal words, and `all-topic-terms` refers only to these
words. Concise topics retain all their terms. The same terms drive
one-hop matching; no semantic intent or ownership is inferred. No
target freshness is inferred from a link alone, and no rendered anchor,
semantic ownership or negative authority is inferred. Grouped topics share the source observations in one response. For
partial literal queries only, at most two returned Markdown targets per topic
and three new member reads across the request may contribute one exact
excerpt per topic (up to three physical lines, 512 UTF-8 bytes). Excerpts
identify the source revision, nearest observed ATX heading, physical lines
and originating local link. Only literal matching is scored; no completeness,
semantic authority, recursive links or negative evidence is inferred. For
a link with a declared fragment, follow-through requires one observed ATX
heading whose label exactly matches the literal fragment case-insensitively;
no generated slug or rendered-anchor inference. Section context stops at
the next heading of equal/higher rank or excluded source-line gap. Ambiguous
or unmatched fragment links withhold excerpts and are counted explicitly.
Different fragments of one target preserve link provenance and share the
same member byte capture. A link without a fragment uses file-wide literal
context, not section or governing-rule authority. When a partial topic
has no displayed authored link, up to two admitted Markdown basename
locators with at least two and half the literal topic words may appear
under `path_candidates`. They are indexed path evidence, not authored
links or content. Complete basename matches need no source read; partial
ones may contribute one bounded literal excerpt under
`path_candidate_context` using the same shared member-read budget, after
all authored link follow-through. No completeness or negative evidence.

Tool selection is intentionally phase-specific rather than interchangeable: use `repository_context` for broad orientation, `find` when an exact path/symbol/name is already known, `task_evidence` when a behavior/task needs semantic localization or ownership evidence, and `change_impact` after explicit changed paths exist. `task_evidence` is deliberately stronger than raw text search for that semantic case: one bounded packet separates supporting retrieval from ownership authority, preserves ambiguity, carries source evidence or an exact next-read, selects verification evidence/plan, and reports freshness. These descriptions are exposed through the native MCP catalog so hosts can choose the existing semantic owner without a Hashmarks-owned planner or workflow layer.

`find` uses the core-owned `hashmarks.find.v2` packet for every transport. CLI and MCP consume the same packet rather than minting transport-specific schemas. It does not let an empty or single bounded result silently become absence or uniqueness authority; the core packet carries bound reasons together with CodeMap generation/freshness and observed exact-match cardinality. Exact path claims are scoped to the admitted visible repository path index; exact identifier claims are scoped to the indexed visible symbol surface. Only a current, unbounded exact-query cut over a qualified full discovery baseline can make `negative_evidence` or `uniqueness_evidence` admissible. A member-only index or a sync that skipped a discovered input reports `find-discovery-scope-incomplete` without dropping positive locators or silently forcing a full index. A successful full sync can re-establish discovery coverage. Earlier unversioned discovery proofs remain unqualified until then. Natural-language/conceptual retrieval remains bounded retrieval only and cannot prove absence.

When an exact Python identifier is known but its path is not, opt into
`find(result_mode="member-brief")` (CLI `find NAME --result-mode member-brief`).
It retains the existing exact lookup's qualification, then includes one
native structural member brief only for a complete one-locator lookup over
a source-visible indexed Python declaration. It rechecks Find after the
same explicit full sync used by structural locality; a newly indexed
alternative prevents member selection. Ambiguous, incomplete, missing and
unsupported lookups retain all bounded locators, with no member selected.
The original Find packet and default are unchanged. Where the member carries
its signature, the duplicate locator signature and ranking score are
omitted explicitly. The exact member's sync proof is not global uniqueness
or live filesystem continuity, and no ownership or execution authority is
added. The brief remains non-portable and test relationships advisory. When
only source and test evidence is needed, `result_mode="source-tests"`
is a focused projection of the same native member evidence (available for
both `find` and exact-target `structural_locality`). It retains exact body
and test declaration, decorators, member revisions, native evidence identity,
direct test callers and explicit source/test omissions, but drops caller
and callee graphs and possible-reference locators. When the complete selected
test is an exact static caller, weaker displayed file-import paths are counted
as omitted; otherwise they remain visible. Use `member-brief` when you need
those relationships, especially before moving or deleting code. When a selected
test declaration exceeds the source token/byte bound, the exact member
brief can include one witnessed physical line plus up to one adjacent line
per side within the declaration, using the same admitted bytes and existing
Source anchor and context projection. Bare-CR incompatible coordinates,
unavailable or invalid source, and truncated display are explicit.
The source-tests focus omits the duplicate exact line receipt while retaining
the parent path/revision/witness line, line length and multiplicity, and
the bounded context; absent display columns start at one and absent
truncation flags are false. This does not imply the anchor line is an
assertion, complete test coverage, or runtime binding.

Find retains native declarations with the same display name on separate
lines, for example overloaded methods supplied by an admitted SCIP producer.
The result count describes indexed locators, not an independently proven
runtime overload count or semantic equivalence between producer and syntax
records. If distinct native declarations share the same line-based locator,
the existing response reports an omission and cannot claim uniqueness.
A bounded native lookup is measured before stale producer rows are filtered;
if stale rows fill that window, an empty visible result cannot establish
absence of a fresh definition beyond the window.

Exact identifier queries accept Unicode names and dotted class/member names in
their indexed spelling. This does not establish Unicode normalization equivalence
or complete retrieval of Unicode literals that are absent from the lexical index.

For Python, a natural qualified name can refer to several source declarations.
`find` counts the returned occurrences separately. Each has its own line span
and indexed qualname. A function whose sole statement is an ellipsis shows
`: ...` in its signature, including overload stubs. The CLI and Python
`source.read` result for an explicit `path::qualname` keeps the addressed
occurrence and lists up to 20 matching spans and symbol IDs when the natural
name repeats. `matches_truncated` describes that list. A line-qualified ID
such as `codec.py::Codec.encode@L12` reads that occurrence directly.

Python declaration signatures include class keyword unpacking such as
`**options` and type parameter lists when the native grammar supports them.
The symbol locator keeps the declaration name, so a generic class `Bucket[T]`
is still addressable as `api.py::Bucket`.

In Python `deps` and `refs`, a named base such as `Envelope[Payload]` supplies
one `inherits` edge to `Envelope`. The type argument remains visible in the
class signature. Computed bases and annotation factories cannot establish a
named result from their operands. A named annotation factory still appears
as an authored annotation reference. Parameter, return and attribute type edges
locate the first written reference to each type in that annotation. For a
multiline dotted name in a type or base, the line points to the final name
component. A decoded forward reference uses the opening line of its containing
string.

For Python import edges, `deps` keeps the authored target and its resolved
module paths. A uniquely qualified from-import has
`symbol_resolution: "qualified-import"` and the declared symbol locator,
including a supported re-export. A plain `import` has
`symbol_resolution: "module-import"`. An unresolved member can retain
visible top-level candidates from its own module. Its
`symbol_resolution: "unresolved"` preserves uncertainty, including when
the candidate list is empty.

Python `find`, `symbol`, `deps` candidate records, structural-locality nodes
and symbol source responses show at most 512 UTF-8 bytes per signature preview.
Source also applies the caller's smaller source budget.
When a qualified Python source read lists repeated occurrences, the selected
signature and every displayed match signature share an aggregate allowance of
four UTF-8 bytes per requested token. Complete signatures and previews both
count. The caller’s source-body budget is applied separately, and symbol
locators and response metadata have their existing bounds.
For oversized signatures the result carries `signature: null`,
`signature_truncated: true` and a UTF-8 prefix in `signature_preview`. The
symbol's source range remains available for reading the complete declaration.

For direct Python module assignments, `signature_tokens` estimates the
complete first-line header of the selected statement. A large header retains
bounded index text with a visible truncation marker. Public signature previews
contain only original header text and uphold the same UTF-8 byte limit. An
explicit source read with sufficient budget returns the full statement.

The Python CLI `outline` and `CodeMap.source.outline()` use the same preview
limit. When signatures exceed it, the textual outline points to the previews
in the numbered `symbols` array. `outline_signature_previews` counts those
entries. The symbol path, indexed qualname and source span locate each
declaration. `outline_tokens` estimates the displayed outline string, while
`full_tokens`, `signature_tokens` and `body_tokens` retain their indexed costs.
When several Python module names share an untruncated, single-line assignment,
the outline text displays the statement once, including on semicolon-separated
lines where the binding records share the same byte-column range. Each bound
name keeps its own indexed qualname, span and signature in `symbols`. If
identical text on one line comes from different byte ranges, the outline
retains the occurrences separately.

The `context` CLI and `CodeMap.context.build()` also bound Python signatures
used for orientation or dependency evidence. Oversized symbol items use the
`signature-preview` representation and carry the indexed path and qualname.
File outline items embed the prefix beside its qualname and line range.
The context budget prices the displayed item contents at four UTF-8 bytes
per estimated token, rounded up per item. It excludes the JSON envelope,
paths, reasons and freshness metadata. To measure model input, count the
actual text the host forwards using the consuming model's tokenizer.

For example, `hashmarks context Worker.run --level source --compact`
returns the same context packet on one line. Default CLI formatting stays
indented. Compact output preserves printable Unicode on UTF-8 terminals.

When a displayed Python class already contains the full source of a method,
the method keeps its ranked signature and its reason points to the enclosing
entry by zero-based item index. If the class does not fit, the method can
still show its own source. A shared assignment is counted once in a file
outline when the binding ranges establish a single statement.

Python call dependency signatures use the structural call resolver. An
unresolved call contributes no exact dependency. A type spelling alone
may supply a name candidate. Neither a missing row nor a bounded context
establishes absence. For call outcomes and unresolved candidates use
`structural_locality` with `view="calls"`.

On UTF-8 standard output, the CLI writes printable Unicode directly in a
Python `outline` or `source` response, including ambiguous source lookups
when every displayed match belongs to a Python member. Nonprintable characters
stay JSON-escaped, and other output encodings keep the ASCII-escaped
representation. Both representations decode to the same source text and
symbol records.

The CLI `symbol` command and `CodeMap.source.symbol()` look up all indexed
occurrences of a Python lexical name, including overload declarations. They
return up to 50 visible records and expose the cut in `matches_truncated`.
Symbol-based `deps` uses the same visible occurrence limit. Each static
edge can list up to eight visible symbol candidates and carries
`resolved_symbols_truncated: true` when more exist. In `refs`,
`references_truncated` describes the 100-row static reference list.

For Python module assignments and type aliases that share a physical line
with other code, symbol source reads use the AST statement's exact span.
`start_byte_column` and `end_byte_column` are zero-based UTF-8 offsets on
the first and last Python source lines. The end offset is exclusive. For
example, reading `LIMIT` from `BANNER = "..."; LIMIT = 3` returns
`LIMIT = 3` and charges its own source size against the requested budget.
Whole-line source observations continue to describe the containing lines.

An explicit `qualname` in `CodeMap.source.slice()` selects that indexed
occurrence. It follows the occurrence when it moves and raises `KeyError` when
the member is indexed but the occurrence is missing. Omit `qualname` to read
physical lines directly. Symbol lookup and byte disclosure share one index
observation. Task evidence reports an unavailable source range if a selected
qualified name disappears. It never redirects that selection to a sibling.

When CPython parses a member successfully, its native AST supplies the
declaration ranges, including for mixed Python newline forms.

The statement columns change the generated workspace index shape. CodeMap
rebuilds older workspace indexes on open under its existing schema rules.
Consumers using previously imported native evidence need to reimport it.

The MCP initialization also exposes concise server instructions for hosts that support them. For repository-localization work where the exact owner/path/symbol is not yet known, those instructions tell the coding agent to prefer one bounded `task_evidence` call before broad grep/glob or exploratory reads, then use native reads against the returned evidence. The opposite case is equally important: when a unique exact path is already known and the task is simply to inspect that file, native read is the better tool and Hashmarks should stay out of the way. This is routing guidance rather than workflow ownership: Hashmarks should win semantic reduction, not every repository access, and it does not replace editing, shell, test, or git tools.

`task_evidence` uses `hashmarks.task-evidence.v5`. Retrieval remains relevance evidence only and carries no ownership authority. v3 introduced compact retrieval locators; v4 introduced a non-authoritative `ownership.next_read` for a unique, completely observed task-local structural discriminator. v5 leaves that field empty when no such discriminator exists. A named class scopes a method request but does not itself resolve the method owner; matching indexed members remain retrieval candidates until exact method identity proves ownership. `retrieval.bounds` now reports `canonical_completeness`, `canonical_truncation`, and `bound_reasons` for the executed bounded canonical query. These fields do not prove repository-wide absence. `canonical_omitted_results` still counts presentation displacement separately, and natural-language supplements remain non-authoritative.

For natural-language localization, the bounded retrieval list can include up to two current, visible symbol supplements after canonical hits. Supplements use the same compact locator shape and carry `supplement: bounded-natural-language`; internal supplement scores remain private ranking evidence. The result limit remains strict, and `canonical_omitted_results` counts canonical hits displaced by supplements. These rows do not change ownership or verification selection.

`correlate_evidence` accepts structured evidence bundles, not raw log streams. Producer-specific parsing/ingestion remains outside the MCP adapter. The tool preserves external claims, ambiguity, completeness, source equivalence, and repository deltas; interpretation and action remain consumer-owned. See [Evidence correlation](../reference/EVIDENCE_CORRELATION.md).

### Explain and compare modes

The catalog stays small: explainability and endpoint comparison are modes on existing tools, not extra MCP tools.

`dependency_codemap` accepts `result_mode="observation" | "explain" | "compare"`:

- `observation` is the default and preserves the existing `hashmarks.dependency-codemap.v1` response; bounded dependency queries are available only in this mode;
- `explain` returns the existing typed `hashmarks.dependency-resolution-explain.v1` projection;
- `compare` requires a bounded caller-supplied qualified `previous_observation` and returns `hashmarks.dependency-resolution-delta.v3`.

`repository_declarations` accepts `result_mode="observation" | "explain" | "discovery"`.
Observation remains the default; explain returns `hashmarks.repository-declaration-explain.v1`.
Discovery takes `groups=[]` and an optional `source_selection` object.
`source_selection={"python_backend_paths":["service.py"],"include_class_fields":true}`
selects backend declarations and ordinary class annotations.
`source_selection={"python_interface":{"paths":["routes.py"],"route_objects":["api"]}}`
selects interface syntax through the same declaration owner. Source selection
is valid only in discovery mode; unknown selection fields fail closed. It returns
`hashmarks.repository-declaration-discovery.v1`, retaining tracked source inputs
and nested declarations. `previous_observation` compares a prior packet of the
same observation/discovery kind. Source selection cannot be mixed with raw
caller-supplied declaration claims. See [Repository declarations](../reference/REPOSITORY_DECLARATIONS.md).

The MCP server never stores a "previous" dependency or declaration observation on behalf of the caller. Compare/explain modes are request-scoped projections over explicit authority supplied or produced in that request. They do not scan Git history, add a session-history cache, or create a new freshness owner.

`repository_declarations` accepts producer-normalized declaration groups. Semantic extraction, grouping, normalized values, correspondence, and coverage remain provider claims; Hashmarks binds them to current exact repository evidence and reports canonical equality/difference, ambiguity, coverage-qualified absence, identity, freshness, and factual deltas without selecting a winning declaration. See [Repository declarations](../reference/REPOSITORY_DECLARATIONS.md).

Python integrations may use the public declaration-provider SPI and `CodeMap.declarations.discover(...)` before transport. MCP intentionally does not dynamically import or execute those Python providers; external adapters pass their normalized groups into `repository_declarations`. A provider detection miss or provider execution failure therefore cannot be hidden inside MCP as declaration absence.

## Freshness and concurrency

The adapter serializes refresh and tool execution inside one MCP server process. Multiple hosts may still spawn independent Hashmarks processes against the same workspace and derived state, so the MCP boundary also boundedly retries only the known transient races that are safe to recompute from scratch: an incomplete `BUILDING` generation, a generation changing during a decision session, or a file changing while it is hashed. Validation failures and unrelated runtime errors are never retried.

Each retry reruns the complete CodeMap operation against current durable state. There is no stale-result fallback, previous-generation serving layer, or second freshness system. CodeMap and repository identity remain authoritative; exhaustion fails closed.

The normal OSS suite includes a bounded version of this multi-process/live-mutation regression, so contributors exercise the concurrency contract with no external agent host installed:

```bash
make test
```

Release qualification then scales the same invariant with:

```bash
make mcp-concurrency-stress
```

The heavier stress runs independent reader processes while source bytes change and requires zero final errors, zero leaked `BUILDING` payloads, and monotonic observed generations. OpenCode/Claude/Codex/Pi executions stay separate because they require external host installations, credentials, and models.

## Project-local host registration

Hashmarks keeps host integration inside the repository. The checked-in development registrations do not require editing a user's global host config. Run `uv sync --frozen --extra mcp --group test` first so the local `uv run --frozen --no-sync hashmarks ...` command is available without rewriting dependency authority.

`hashmarks.mcp_launch` is the single semantic owner of the stdio launch tuple used by these registrations and by installed-host qualification. The checked-in `opencode.json`, `.mcp.json`, and `.codex/config.toml` files only project that command into each host's native configuration syntax; host-status tests validate those projections against the canonical source command. Real-host gates and the ChatGPT Secure MCP Tunnel handoff use the same installed-command builder with their resolved executable and workspace paths.

### OpenCode MCP server configuration

`opencode.json` contains the project-local `mcp.hashmarks` registration for **Hashmarks source development**. It intentionally launches the locked checkout through `uv run --frozen --no-sync`; it is not the end-user standalone-binary registration.

Because OpenCode resolves project configuration together with user/global configuration, this development entry can shadow a globally registered standalone Hashmarks executable when OpenCode is started from the Hashmarks checkout. `hashmarks install --opencode` detects and reports that effective shadowing but does not mutate `opencode.json`.

### Claude Code MCP server configuration

Claude Code reads the checked-in `.mcp.json` project registration. The same file is also deliberately usable by Pi's MCP adapter, avoiding a second repository-wide MCP registry. Claude Code may require the normal project-MCP approval the first time it sees the shared server.

### Codex MCP server configuration

Codex loads `.codex/config.toml` only after the repository is trusted. `make mcp-host-status` distinguishes this normal bootstrap state as `PROJECT TRUST REQUIRED` instead of reporting a broken registration. Open Codex once in the repository and approve project trust, then rerun the status check.


Codex reads the checked-in `.codex/config.toml` project registration. Hashmarks does not use `codex mcp add` for this repository because that command currently writes user-global configuration; the repository-local TOML keeps the integration scoped to this checkout.

### Pi MCP server configuration

Pi core intentionally ships without a native MCP client. To use Hashmarks MCP with Pi, install the project/user-selected adapter:

```bash
pi install npm:pi-mcp-adapter
```

`pi-mcp-adapter` reads the repository's `.mcp.json`, so no additional Hashmarks-specific Pi config is required. Hashmarks does not vendor or own that third-party adapter.

### Integration status

Inspect all four hosts without modifying their global configuration:

```bash
make mcp-host-status
```

The report separates `PASS`, `PROJECT TRUST REQUIRED`, `NOT INSTALLED`, `NOT REGISTERED`, `FOREIGN CONFIG`, `MISCONFIGURED`, `ADAPTER REQUIRED`, `READY`, `STALE`, `NOT CHECKED`, and `NOT RECORDED`. A registration PASS only proves the project file; host discovery and a real MCP-call receipt are separate facts. Real-call receipts bind to the current source identity, exact checked-in registration SHA-256, and host version, so old evidence cannot silently survive a source/config/host upgrade.

## OpenCode release host qualification

The repository includes a real-host qualification command for maintainers:

The host-gate scripts own their normal host executable, Python selector, receipt path, and safe-mode defaults. The Make targets are thin aliases: they use those script defaults unless you explicitly provide a Make override such as `OPENCODE_MODEL`, `CLAUDE_MODEL`, `CODEX_MODEL`, a host executable override, a Python selector override, or a receipt override. Pi deliberately keeps model selection in Pi's native configuration, so `mcp-pi-check` has no Hashmarks model override.


```bash
opencode --version
opencode models
OPENCODE_MODEL=<provider/model> make mcp-opencode-check
```

The selected model must support tool calling and already have the provider credentials it needs. The gate does not trust the model's final prose: it runs OpenCode with JSON output and validates emitted `tool_use` events and their structured results. It builds and installs the candidate wheel with the `mcp` extra, creates a disposable repository, writes `opencode.json` inside that repository, verifies the OpenCode server connection, exercises `repository_context`, `find`, `task_evidence`, and `change_impact`, mutates the fixture outside Hashmarks, then resumes the same OpenCode session for `post_change` plus a final `repository_context` generation check.

The qualification registration uses absolute paths for the installed Hashmarks executable and disposable workspace. It does not depend on global OpenCode configuration.

On success the command prints `HASHMARKS OPENCODE MCP HOST GATE: PASS` and persists the canonical receipt plus diagnostic OpenCode JSONL event streams under `dist/`. A missing host or missing native MCP environment is `ENVIRONMENT_BLOCKED`; neither counts as release PASS evidence.

### Voluntary OpenCode selection dogfood

The same host qualification script also offers a non-gating diagnostic with six Python and two TypeScript tasks. Its disposable commerce repository includes several similarly named implementations and an import-backed checkout owner. It leaves OpenCode's native tools available, asks for no named tool, and records the ordered `tool_use` stream, Hashmarks response schemas, host-reported token data when present, and duration. Each trial uses a fresh disposable repository and session. By default it runs paired arms interleaved within each scenario and repeat: a Hashmarks-configured arm and a native-tools-only control arm (project config with no MCP servers), so both arms share host, model and workload. `--hashmarks-only` restores the single-arm form:

```bash
uv sync --frozen --extra mcp --group test
python scripts/host_qualification/opencode_mcp_host_gate.py --selection-diagnostic --model provider/model --repeats 3 --hashmarks-executable /absolute/candidate/bin/hashmarks --receipt dist/opencode-selection-paired.json
```

The receipt binds the prompts, language-specific fixtures, runner, executable,
installed MCP source and catalog with SHA-256. The runner checks the project
command and rejects active MCP servers in the control configuration.
`--catalog-only` uses a local endpoint. It reads direct tool definitions or
asks Code Mode to search the host catalog for Hashmarks. The latter requires
a complete tool reply tied to the probe request and records the discovered
paths and signatures. A missing or partial reply reports
`CATALOG_UNAVAILABLE`. Discovery alone gives no invocation evidence.
Normal trials can still run.

The summary counts validated native Hashmarks tool events. For Code Mode
`execute` events it separately records direct `tools.hashmarks.*` call sites
in submitted JavaScript using the native parser. A site may be unreachable.
If only sites are visible or parsing is unavailable, invocation stays unknown
and the adoption rate is withheld. Inspect the JSONL events and final answers
before judging correctness. Expected path mentions alone cannot establish it.

Only observed trials contribute to the summary. Median durations are in
seconds. Token totals sum the final reported row for fields present in every
observed trial. These figures depend on the host's reporting convention.
Provider failures are `ENVIRONMENT_BLOCKED`, timeouts are `INCOMPLETE` and
host or tool failures are `FAIL`. This diagnostic has no release authority.

### Follow-up for low voluntary adoption

[Issue #289](https://github.com/Hugloss/Hashmarks/issues/289) records 3/36
Hashmarks invocations and only two valid invoked pairs in campaign `000006`.
Neither the absent calls nor the unassisted prefix-path mistake authorize
changing repository semantic owners. Bounded delivery and intent descriptions
are product repairs; they do not prove increased adoption or incremental value.

Exploratory paired runs showed Code Mode call sites in both languages and
higher reported input counts for the configured arm. The earlier runner
counted submitted code as execution. Those runs cannot establish an adoption
rate or incremental value. The harder tasks also produced incomplete results.

EvalShot owns the next paired campaign, task difficulty, scoring and
invocation-separated economics. Keep native tools available, use neutral prompts
that name no tool, and bind both arms to the same repository revision, host,
model, tool exposure and workload. Include Python and TypeScript cases with
import/alias-backed ownership among similarly named implementations, relevant
tests, incomplete/ambiguous evidence, and caller-reported changes. Retain broad
orientation and exact-known-file controls, where additional MCP calls may add no
value. Freeze source-backed expected evidence independently of candidate output;
do not add package-specific behavior or tune runtime routing to the tasks.

Report configured-but-unused trials separately from actually invoked trials.
Within valid pairs, compare semantic correctness, unsupported certainty,
search/read calls, latency and host-reported token counts. Preserve the invoked
sample size and unknown metrics; missing or incomplete outcomes are not zero
cost. Capture the actual model request after the tool result to establish which
readable evidence and qualifications were included. A successful MCP return or
catalog capture alone cannot establish model-visible delivery or comprehension.
Only revisit discovery wording if those harder voluntary trials still show low
adoption. No product-side change closes the benchmark findings without that
external evidence.

## Claude Code real-call qualification

```bash
CLAUDE_MODEL=<optional-model> make mcp-claude-check
```

The gate builds and installs the exact candidate wheel into an isolated environment, creates a disposable repository with `.mcp.json`, and runs Claude Code in streaming JSON mode. It requires `hashmarks` to be connected in the init event, requires `mcp__hashmarks__repository_context` and `mcp__hashmarks__find` to be present in the model-visible tool catalog, rejects any non-Hashmarks tool use, and validates successful results for both schemas. A host that connects the MCP server but omits the tools from the model-visible catalog is `ENVIRONMENT_BLOCKED`, not a Hashmarks PASS.

## Codex real-call qualification

```bash
CODEX_MODEL=<optional-model> make mcp-codex-check
```

The gate uses a disposable trusted repository and its project-local `.codex/config.toml`, validates Codex `item.completed` events of type `mcp_tool_call`, requires exactly `repository_context` and `find`, and rejects built-in command/file/web execution. The default path keeps Codex in a read-only sandbox. Some Codex versions cancel MCP calls in non-interactive `exec` despite a valid registration; that is recorded as `ENVIRONMENT_BLOCKED` rather than weakening the gate. Maintainers may explicitly opt into `CODEX_HOST_DANGEROUS=1` for the disposable fixture only; the gate never enables that mode implicitly.

## Pi real-call qualification

```bash
pi install npm:pi-mcp-adapter
make mcp-pi-check
```

The gate creates a disposable `.mcp.json`, launches Pi in JSON mode with built-in tools disabled and only the adapter's `mcp` proxy enabled, then requires real calls to `hashmarks_repository_context` and `hashmarks_find`. It validates the corresponding Hashmarks schemas and rejects any unexpected Pi tool execution. Adapter metadata/cache readiness alone cannot produce PASS.

## Product boundary

MCP must not add tools for:

- file writing or editing;
- shell/process execution;
- git/worktree lifecycle;
- test execution;
- planning/retries/recovery loops;
- model calls or sampling;
- agent prompts/workflows;
- remote repository tenancy.

Those responsibilities remain with the external consumer. Local stdio is the only supported Hashmarks MCP transport in the initial contract; remote HTTP is a separate future product decision.

### Caller-supplied reference and call-hierarchy evidence

The existing `structural_locality` relationship result mode accepts
`textDocument/references` and the three LSP call-hierarchy methods through
the same request-local `supplied_observations` contract. This extension
requires no LSP process, additional MCP tool, new persisted index, or default
catalog change. Consult
[qualified relationship observations](../reference/STRUCTURAL_LOCALITY.md)
for the captured protocol shapes and claim/completeness restrictions.

Pure native-to-presentation conformance and portable evidence binding
reacquisition are public Python helpers over existing native packets, not
new MCP operations. Host-model delivery receipts remain outside the server.

### Paired source evidence in diagnostic comparison

The existing `evidence_comparison` tool in `result_mode="diagnostics"` accepts
optional `before_source` and `after_source` packets together. These are the same
source observations accepted by Python `diagnostic_observation_delta`, with the
same core validation and 524,288-byte per-packet ceiling. Supplying only one, or
supplying source packets in another comparison mode, fails early. No additional
tool, source scanner or execution service is introduced. Source correspondence
and diagnostic metadata differences remain repository evidence and producer
claims respectively; presentation does not strengthen their authority.
