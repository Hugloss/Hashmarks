# Agent quick-start

Use a direct read when you know the file and only need source. If you know
the symbol but not its path, use `hashmarks find total` or MCP `find` with
`query="total"`. For a known Python symbol plus source/test edits, prefer
`find SYMBOL --result-mode source-tests` before broad file reads; use targeted
shell when the bounded evidence is insufficient.
The examples below use illustrative public fixture paths; substitute your own
repository's paths, symbols and questions. Run from that repository or select
it with `--workspace`.

## I know a Python symbol name, but not its path, and need coding evidence

```bash
hashmarks find locality_target_parts --result-mode source-tests
```

MCP: `find({"query":"locality_target_parts","result_mode":"source-tests"})`.
Use `member-brief` instead when callers, callees or possible registration
sites matter; `source-tests` keeps the exact source and bounded test evidence
while explicitly omitting those relationships. When a complete exact test
body is available, weaker file-import path rows are counted but not repeated. If the selected test body exceeds the source bound, the response may
instead show exact bounded physical lines around its already-observed call
or option witness, including visible truncation. No second source read is
needed for that context. The source-tests view keeps the test path/revision
and line context; the full line receipt remains in member-brief. A witness
line is not necessarily an assertion or a complete test.
If the bounded exact lookup has one source-visible indexed Python declaration
and no omissions, the same request refreshes the repository, rechecks Find,
and includes a source/test focus or the existing structural member brief. Unlike plain Find, it avoids a
separate exact-member request. Ambiguous, incomplete, missing and non-Python
lookups return their original locators and no member. One observed locator
is not global uniqueness; inspect the native scope and freshness. A member
brief is not an edit decision or test selection. When all you need is a
locator, plain Find remains smaller. For portable task evidence, use
task-evidence instead.

## Where does a known Python command option appear?

```bash
hashmarks find --limit 2 -- --plain
```

MCP: `find({"query":"--plain","limit":2})`. An explicit long-option
spelling takes the bounded Python lexical/source route: actual exact
case-sensitive option boundaries, path/line/column, enclosing indexed
symbol when available, source revision, nearby source excerpt and source
or test path role. When current non-test Python source contains a direct
string argument to a recognized option-call spelling, that syntax witness
ranks before other spellings. Paired Click-style strings and conservatively
resolved, source-ordered module import aliases are supported. The syntax
context explicitly leaves runtime binding unestablished. It preserves
positive spelling witnesses, not unique runtime argument binding,
verification sufficiency or repository absence.
The `--` separator is argparse syntax, not part of the query.

For two known options, one bounded request can share the source observations:

```bash
hashmarks find --limit 4 -- "--result-mode --per-role"
```

The two anchors remain distinct; each can have source and test-path witnesses.
More candidate results are omitted explicitly. Request a larger bound if
alternatives are important; zero results never prove an option absent.

Natural-language task evidence with explicit long options also includes
these bounded witnesses independently of ownership, and does not change
the existing ownership/verification selection. Use the direct find route
when the literal itself is sufficient; plain text search is still useful
and usually cheaper for a straightforward literal lookup.

## Where is behavior implemented?

For direct readable navigation without extracting JSON. When ownership is
unresolved or ambiguous, the first answer also exposes bounded task-local
structural path candidates, test-origin path pairs and the producer's
preliminary edit candidate when available. An unresolved exact Python
structural candidate can also expose qualified cross-file direct static
call targets (for example an imported alias leading to its implementation).
These are navigation leads, not a resolved edit owner, runtime binding
or sufficient test selection. Inspect the candidate source instead of repeating a full
evidence request merely to recover those paths:

```bash
hashmarks task-evidence 'where is order total calculated?' --plain --limit 8 --per-role 3 --budget 1200
```

This explicit opt-in prints the existing bounded initial text projection and its
identity/qualification/omission disclosure; it is navigation-only, not a
portable comparison packet. `--plain` cannot be combined with `--presentation`
or full `--result-mode default`. On one installed synthetic two-core witness,
plain output was 2,223 bytes/14 physical lines versus 6,174 bytes/one line for
the unchanged JSON text envelope. This is measured CLI output, not host/model
token savings; see the [native CLI qualification receipt](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/cli-plain-794/candidate.json).
When you need bounded source, test witnesses and a portable pre-edit baseline
from one observation, use the native brief instead:

```bash
hashmarks task-evidence 'Inspect src/prices.py::total' --brief --save-full /tmp/prior.json
```

The compact JSON on stdout is `hashmarks.cli-task-evidence-brief.v1`, with
the same qualified first-look facts and bounded detail groups as MCP
`view="brief"`. If ownership remains unresolved, it also shows up to three
positive retrieval locators in the producer's order with exact omissions.
It is not a full packet. The optional `--save-full PATH` exports the exact
full v5 packet from that **same** observation to a new caller-owned file
(no overwrite). Use a new path outside the indexed workspace to avoid
introducing a repository change. Pass that file to `post-change
--previous-evidence`, not the brief itself. Use `--brief` without export for a
read-only decision. The old `--plain`, initial JSON and full defaults are
unchanged. If only a known path or symbol is needed, a direct read or
`find` is still usually cheaper.

To retain native JSON alongside the text, use:

```bash
hashmarks task-evidence 'where is order total calculated?' --result-mode initial --presentation text --limit 8 --per-role 3 --budget 1200
```

MCP `task_evidence` accepts the same question as `task`; use `view="brief"` for equivalent readable facts and a server-retained reference when available. The equivalent bounds
are `limit=8`, `per_role=3` and `token_budget=1200`. It defaults to `initial`,
while the CLI defaults to the full v5 packet. Read CLI initial output in
`presentation.text`; the native encoded packet is retained in `result`.
Normal MCP initial delivery is readable text plus its bounded encoded packet
in `structuredContent`. Initial mode omits source bodies
and bounds retrieval, not just display. Request `--result-mode default` or
`result_mode=default` for full bounded evidence. Check ownership status,
alternatives and freshness before interpreting a locator; ambiguity and
omitted results are not proof of an owner or of absence.

## I know the exact symbol; what code and tests should I inspect?

```bash
hashmarks structural-locality src/prices.py::total --result-mode member-brief
```

MCP: `structural_locality({"target":"src/prices.py::total","result_mode":"member-brief"})`.
The brief retains complete admitted source bodies, direct call outcomes,
registration/name locators and test-path witnesses, while explicitly
omitting repeated receipt metadata, candidate tails and full import
chains. It is not a portable result; use `result_mode=member` if those
details or the native member identity are required. The underlying
direct-member mode avoids broad task selection and recursive callee
traversal. It returns already admitted complete source (within 512
estimated tokens and 4,096 bytes, otherwise explicit omission), bounded
direct outgoing calls, exact incoming callers, unresolved caller
candidates, and existing ordered test-file import witnesses. Exact
test callers remain separate from file-level relationships. When no
exact callers are observed, bounded literal/name mentions can show
potential registration sites; when no exact test caller is observed,
explicit CLI option spellings in the admitted definition can nominate
positive test-path mentions. One selected witness can include its complete
bounded containing declaration in a test path, including actual assertion text, so
the agent may not need another source request. If the declaration is
oversized or unavailable the omission is explicit. Direct Python
decorator expressions outside the indexed body, including pytest
parameterization, can also be shown from the same admitted bytes.
Their runtime binding and execution remain unestablished. Neither is
runtime binding or test sufficiency. No new ownership, execution or absence authority.

This is a non-portable direct member observation, not the native full
task-evidence v5 baseline. For task ownership, portable comparison
or arbitrary unknown behavior use task-evidence. For a full structural
graph or supplied LSP evidence use the existing locality modes.

## Who calls it, and what could a move affect?

For a signature change, preview callers across files first. Check confirmed
callers and unresolved candidates separately. If a group omits rows,
`omitted_from_other_files` counts the hidden rows outside the target file.
Use the second command to expand both groups within the same search bounds.
If other files are not represented in the preview, `unshown_other_files`
names up to four of those observed paths and counts their rows;
`unshown_other_files_omitted` counts additional paths. Both counts are
bounded by the observed evidence, not the whole repository. An empty preview
cannot rule out other uses. For a signature change, check `observed_call_lines` inside grouped callers,
not just the representative `line`. Several calls may share one line.
When source text helps, use `--result-mode dependents-context` for bounded
external `line_context` from the admitted member. Possible name witnesses
can also carry their matched physical line, plus one following line when an
indexed call-candidate match visibly ends in an open parenthesis. These are not qualified receiver bindings
or complete call expressions; read targeted source when more is needed.
Check `unshown_call_candidate_locations` for compact positive name-match
locators when the detailed possible-reference preview is full.

```bash
hashmarks structural-locality prices.py::total --result-mode dependents
hashmarks structural-locality prices.py::total --max-depth 0
```

These commands focus incoming callers. Use `member-brief` for direct
outgoing calls and callers together, or a nonzero depth for wider
structural evidence. The same file-diverse preview applies to member-brief.

```bash
hashmarks structural-locality prices.py::total --max-depth 1 --ref-limit 32
```

The equivalent MCP request is
`structural_locality({"target":"prices.py::total","max_depth":1,"ref_limit":32})`.
Use `--ref-limit` on the CLI or `ref_limit` in MCP to bound the number of
indexed reference candidates per symbol (1–1024, default 256). Both examples
keep the default limit of 64 calls per symbol. Only the CLI offers
`--call-limit`. The `member` and `member-brief` modes cap the search at 32
reference candidates and 16 calls. Even a larger search cannot rule out
other callers.

In MCP, `view=calls` selects full default evidence and limits the text to
direct calls. Dynamic callers can remain unresolved. The `relationships`
result mode reports explicit semantic relationship claims and cannot
provide a complete caller inventory.

Before moving a symbol, inspect callers and dependencies on both sides
of the proposed move. Hashmarks does not choose or execute the move.

```bash
hashmarks deps checkout.py
hashmarks deps prices.py
```

## Which tests are structurally related before editing?

```bash
hashmarks tests prices.py --max-depth 2 --limit 8
```

This locates ordered test paths with qualified import/relationship witnesses,
not execution choices or complete coverage. If an MCP host explicitly
advertises the optional `tests` tool, call it with the same `query`,
`max_depth=2`, `limit=8`; do not invent a changed path just to observe test
relationships. See [explicit pre-edit test navigation](integration/MCP.md#explicit-pre-edit-test-navigation).

## What changed?

Save the full unwrapped CLI packet **before** editing, outside the indexed
checkout. Use the same task and workspace for comparison.

```bash
hashmarks task-evidence 'change total in prices.py' --result-mode default --presentation none > ../prior-packet.json
# After a caller-reported edit to prices.py, before another index refresh
hashmarks post-change 'change total in prices.py' --changed prices.py --previous-evidence ../prior-packet.json
```

CLI `post-change` requires that full v5 packet; a presentation wrapper or
initial envelope does not replace it. On the same MCP server `post_change`
uses `changed_paths` and `previous_evidence`, which can also be retained
initial evidence or a reference containing only `source_evidence_identity`.
Such a reference is not portable across servers or expiry. MCP reuses the
baseline candidate limits. `view=changes`
returns short text locators and a new reference if retained. See
[retention and expiry](integration/MCP.md#comparing-against-a-pre-edit-observation).
Without a prior packet, observe structural impact for reported changed paths:

```bash
hashmarks change-impact 'change total in prices.py' --changed prices.py --max-depth 2
```

MCP `change_impact` uses the same task, `changed_paths` and `max_depth`.

## Could these imports form a cycle?

```bash
hashmarks deps cycle_left.py
hashmarks deps cycle_right.py
```

Follow relevant static dependency edges into their other members. A single
list cannot establish acyclicity; static imports alone cannot establish
runtime failure. `map import-ownership` reports Python loader hazards, not
cycles. The current MCP catalog does not expose a dedicated cycle or move
report. For a known source path, a native read often suffices.

## What do result size and presentation mean?

`--budget` / `token_budget` bounds estimated source tokens, not the entire
response. `--limit` and `--per-role` bound candidates, not proof completeness.
CLI `--presentation text` or `compact` can add bytes alongside native JSON.
MCP focused views retain native structured evidence: `first_look` narrows text
only; `source` selects the full default packet automatically. Presentation and
text views are not retrieval limits or guarantees of reduced wire size.

Use installed `hashmarks <command> --help` and the advertised MCP catalog for
supported selectors. See [Getting Started](GETTING_STARTED.md) for setup and
[CLI/MCP differences](integration/MCP.md#cli-and-mcp-description-parity) for
transport-specific defaults, bounds and delivery.

## Where is more documentation about a topic?

```bash
hashmarks orient --toc 'source range receipts'
```

MCP: `repository_context({"result_mode":"toc","toc_query":"source range receipts"})`.
For multiple topics, use one call and share the same source observations:
`hashmarks orient --toc 'source range receipts' --toc 'state semantic owners'`
or MCP `repository_context({"result_mode":"toc","toc_query":["source range receipts","state semantic owners"]})`.
Up to three topics return separate groups of up to four entries each without
repeating the documentation scope or reading the selected documents again.
Use `--toc` without a topic (MCP `result_mode="toc", toc_query=""`) for a small heading
overview. The compact documentation mode reuses the orientation source owner
without computing or returning unrelated topology or check declarations.
It contains up to eight
authored ATX heading or list-item local-link locators from up to four indexed
README/index/TOC, instruction and named map documents. Topic matching uses
literal case-insensitive words; it is not generated semantic ownership.
When complete literal matches exist, return them instead of partial matches,
with all omitted matching rows counted. A partial topic may also include one literal
matching excerpt from a linked Markdown document, with its source revision,
heading and exact physical lines. Include the distinguishing concept in your
topic (for example `source range receipts coordinates`) when you need more
than a locator. The bounded one-hop excerpt is not a synthesized answer or
proof of absence; use Source or direct reading if it is insufficient. When a link declares a fragment, the excerpt is restricted to a unique
literal heading match among observed Markdown headings, not a rendered
anchor. Unmatched, duplicate or interrupted section evidence is withheld
rather than quoting another version of a rule through that fragment.
Each entry names its source document and physical line; source revisions,
omissions, unavailable documents and any declared (not verified) fragment are
separate. Links only nominate indexed, policy-visible repository paths and
do not establish target freshness or existence. No repository-negative claim
is admissible. Read the indicated source if more detail is needed. Ordinary
orientation remains unchanged; a known file or simple literal lookup can
still be cheaper with direct source reading or search.
