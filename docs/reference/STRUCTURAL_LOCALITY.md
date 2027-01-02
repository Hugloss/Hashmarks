# Structural locality evidence

Hashmarks can project fresh, bounded structural-locality facts for one exact repository symbol:

```bash
hashmarks --workspace . structural-locality path/to/file.py::qualified_symbol
```

The projection is repository evidence, not refactor policy. It is intended for external coding agents, review systems, and tools that need to compare the cost of understanding a structural edit without allowing Hashmarks to decide whether the edit is desirable.

## Incoming dependencies before an edit

For a known exact symbol, one compact native observation can show confirmed
static callers, unresolved caller candidates, possible textual name mentions
and related tests without expanding the outgoing call graph:

```bash
hashmarks structural-locality src/orders.py::total --result-mode dependents
```

MCP accepts `structural_locality(target="src/orders.py::total",
result_mode="dependents")`. Both its text and structured content carry the
same `hashmarks.structural-dependents.v1` object. The legacy default result and
`view=calls` remain unchanged; `view=calls` forces the legacy default.

See [Reading caller coverage](CALLER_COVERAGE.md) for what to check when
the preview is empty, the source scan is incomplete or a bound is reached.

The incoming mode is deliberately bounded: the existing caller reference
limit, at most 256 indexed lexical candidate lines and 12 source-visible
candidate paths, seven direct Python import spellings, 64 observed literal
occurrences, 128 KiB per member and 512 KiB total source bytes for the literal
scan. It previews four rows per group, counts omitted observed rows, and
discloses nomination/scan bounds and unknown coverage separately. Its incoming
observation does not traverse the outgoing graph (`max_depth` and
`call_limit_per_symbol` do not enlarge this scope). Supplied LSP observations
belong to the existing relationship modes.

`indexed_call_candidate_bound_complete` qualifies the existing bounded
static caller-candidate search only. It is not a claim that all uses or runtime
callers have been found. The possible name mentions are source-revalidated
literal occurrences, including identifier, string and other lexical witnesses;
even a qualified import spelling does not prove binding at each use. A
callback or dynamic attribute spelling is not promoted to a call. A same-name
decoy or an overlapping call line can still be a textual mention. For a
Python method with a clipped lexical search and no observed exact caller
in another file, the default preview nominates up to four external paths
with same-spelling indexed calls. If more were seen, the
`additional_indexed_call_candidate_paths` count covers only distinct paths
beyond that nomination within the inspected reference prefix.
`indexed_call_candidate_tail_unknown` flags a clipped prefix.

When `expanded_result_mode` is present, repeat the same target and limits
with `dependents-context`. It keeps the first four nominations and can
check four more within the same 12-path source budget. This can leave
fewer slots for unrelated lexical matches. Compare path and line to avoid
counting the original candidates twice. Only observed source matches
provide locations. A name match alone cannot establish receiver identity.

Indexed candidate lines prioritize positive
name matches within the existing occurrence budget; the source observer
still counts all matches in admitted members. Up to three observed candidate paths take
preview priority before independent lexical kinds. If another observed candidate
path has no represented candidate line, `unshown_call_candidate_locations`
retains its first observed name-match line as a compact locator. It is not
a new call or a count of all possible paths. For a selected Python
indexed call-candidate line, `source_spelling=dotted-call-spelling`
identifies an observed identifier preceded by a dot and followed by an
open parenthesis on that physical line. It prioritizes that name's
one-based source column over other same-line name mentions; the compact
locator includes the column when available. It is not complete call syntax
or qualified receiver binding. Related
tests retain their exact-caller/file-impact basis and are not sufficient test
selection. Negative evidence is never admissible in this combined view.

### Check for callers outside the edited file

The four-row previews for `exact_callers` and `unresolved_caller_candidates`
each select one row per file for up to four files. Spare slots go to
additional rows from those files.
Selected rows keep their original order. When `omitted` is positive,
`omitted_from_other_files` counts how many of those hidden **rows** came
from files other than the target. For example, five local callers and one
imported caller yield three local rows and the imported caller, with two
rows omitted and zero omitted from other files. Zero describes only the
observed rows. When a distinct observed other-file path is entirely unshown,
`unshown_other_files` names up to four such paths with their observed
row counts; `unshown_other_file_count` counts all such observed paths, and
`unshown_other_files_omitted` counts additional unlisted paths. An omitted
row in a shown file is not an unshown file. This shared projection applies
to direct member/brief and exact test callers too. A reference limit or
dynamic dispatch can still hide uses. When a Python top-level symbol's
global reverse-reference prefix is truncated, the existing caller owner
can nominate a small bounded tail from the module-qualified import/call
spelling (and literal relative-import suffix), using the existing reference
index and import resolver. It preserves the same total admitted candidate
budget, reserves a few slots for qualified alias calls, and returns unused
reserve to the original prefix. Rows remain subject to forward binding
qualification. A targeted probe is not a full scan, and the original
`reference-limit` stays visible; `targeted-caller-seed-limit` also reports
a clipped targeted nomination. MCP `ref_limit` can expand the same bound
up to 1,024 explicitly (member/brief keep their existing tighter cap). When a grouped exact caller has several
distinct observed call-reference lines, `observed_call_lines` retains up
to eight (including the legacy representative line), with
`observed_call_line_count` and `omitted_call_lines`. These count distinct
observed line locators, not invocations; several calls may occur on one
physical line, and the reference bound may omit other uses. Use `result_mode="dependents-context"` (CLI
`--result-mode dependents-context`) when actual source text at external
caller lines is useful. This explicit mode adds small physical-line
displays to selected caller rows (`line_context`): up to two distinct
files and four observed lines, reserving room for both files and
prioritizing repeated lines. It retains the member revision and explicit
display truncation; full line receipts are available via Source. This
is context, not a complete call expression or proof of argument binding.
The same explicit mode adds revision-bound `line_context` to up to four
shown independent possible references, using the existing scoped literal
source capture (no additional member read). Each includes the matched
physical line, and an indexed call-candidate match visibly ending in an open
parenthesis may include the next physical line. These are literal-context witnesses, not resolved call
syntax, complete arguments, or receiver binding. The ordinary dependents
preview adds only repeated line locators, not source text or additional
member reads.

To inspect all observed caller rows, use the same target and `--ref-limit`
in default mode at depth zero. Inspect `nodes[0].exact_callers` and
`nodes[0].unresolved_caller_candidates` separately.

```bash
hashmarks structural-locality src/orders.py::total --max-depth 0
```

In MCP use `structural_locality({"target":"src/orders.py::total","max_depth":0})`
for the same depth-zero expansion at native default bounds.

Use `source_observation` over explicit member paths for detailed text occurrences.
No output decides an edit, test execution or safe deletion.

## Direct exact-member evidence before an edit

```bash
hashmarks structural-locality src/orders.py::total --result-mode member
```

The mode is owned by `structural_member.structural_member` and reuses the
existing direct-call resolver and source/test observation owners. It returns
the admitted bounded definition, direct outgoing calls, exact and unresolved
incoming callers, and ordered test-file import witnesses without recursively
visiting callees. When exact callers are not observed it can show separate
lexical name references. For a Python method with only same-file exact callers, a
clipped lexical search can retain external candidate locations without
extra source excerpts. This also applies when the indexed reference
lookup fits within its own limit.
The member, dependents and source-tests views still reconcile the full
workspace by default. These compact requests skip optional Git base
snapshot and overlay accounting. Use an explicit index sync to collect
that accounting or refresh the reusable base snapshot.

The `source-tests` view skips possible-reference scans both when there
are no exact callers and when only local exact callers appear. It still
collects test definitions, import paths and option witnesses. Its source
evidence identity can differ from `member-brief` when their observations
differ, even with the same target revision and visible source and tests.
Definition option spellings may expose positive test-path mentions when
exact test callers are not observed. One already
displayed exact caller or option-spelling witness can include its admitted
containing declaration in a test path (384 estimated source tokens, 3 KiB returned
content, 256 KiB member bound). A complete body shows actual assertions,
not executed coverage; oversized or unavailable declarations retain their
locator and an explicit omission. Option source bytes are reused only
inside the current decision and requalified before reuse. Direct Python
decorator expressions outside an indexed body are separately qualified
by exact declaration coordinates and the same admitted source bytes.
This can expose pytest parameter lists and decorated function/class
syntax; it never infers runtime binding. At most four expressions,
768 UTF-8 bytes per expression and 1,536 source bytes per group, from
members up to 256 KiB. Oversized expressions and omitted decorator rows
are explicit. An absent optional group does not prove decorator absence.
The body itself remains the indexed declaration span. These do not
establish runtime binding or test sufficiency. It does not replace full
locality or a portable task-evidence v5 packet. Source and display bounds are
explicit in `hashmarks.structural-member.v1`.

For smaller first-response coding evidence choose `--result-mode member-brief`
(or the identical native MCP result mode). This is a projection of exactly
one member observation: source and test bodies, exact callers, direct
call outcomes, bounded positive registration/name and test-path locators
are retained. The candidate preview distinguishes whether the target
was in the native candidate list (including conservative nominations),
shows up to two other returned IDs, counts omitted returned IDs, and
preserves the original candidate-search qualification. Full test import
chains, per-option occurrence receipt identities and redundant resolved
call candidate-search detail are omitted explicitly. It is not a
portable baseline and makes no execution, ownership, test sufficiency,
uniqueness or negative claim. Use full `member` for omitted receipt detail.

## Navigation profiles

Use one read to compare the code around several entry points. The CLI
synchronizes CodeMap once. The result belongs to one generation, even when
the same callee appears under several targets. Start at the repository root,
narrow to the production subtree, then inspect one subsystem. Use the same
explicit targets when comparing revisions.

```bash
hashmarks navigation-profile --table
hashmarks navigation-profile --path src --limit 3 --table
hashmarks navigation-profile --path src/billing --overlap --table
hashmarks navigation-profile src/orders.py::total src/tax.py::estimate --callers
hashmarks structural-locality src/orders.py::total --max-depth 1 --call-limit 128 --ref-limit 512
```

```python
from hashmarks import CodeMap

with CodeMap(".") as repository:
    sample = repository.structure.navigation_profile(path="src", limit=3)
    selected = repository.structure.navigation_profile(
        ["src/orders.py::total", "src/tax.py::estimate"]
    )
```

The read-only MCP tool `navigation_profile` takes the same arguments as the
Python method. A request can use either of two selection methods.

- **Automatic.** Omit targets for the five longest indexed functions and
  methods. Set `limit` from 1 to 16. A literal repository-relative `path`
  scopes the selection to a file or directory. Calls can cross that boundary.
  The selection includes tests when they fall within the scope. It considers
  source-visible members without a recorded parse error and addressable
  declarations with valid line spans. Equal spans sort by path, start line
  and qualified name. The result counts eligible and omitted declarations.
- **Explicit.** Provide 1 to 16 distinct `path::qualname` symbols in the
  desired order. Omit `path` and `limit`. Invalid or unavailable targets
  fail the request. Use the same explicit targets across revisions to avoid
  comparing different samples.

Exact selectors share one parser across profiles, structural locality and
relationship lookup, including native definitions. Surrounding whitespace in
either component is invalid, even if it becomes visible only after removing
`./`. Internal spaces such as `some file.py::run` remain valid. Trimming
` entry.py::run` could otherwise silently select a different file.

The native `hashmarks.navigation-profile.v1` JSON packet includes provenance,
freshness, measurement bounds, scope, selection, target rows and a summary.
The CLI emits the full native profile and locality JSON without indentation.
The terminal table displays a subset.

For incoming calls to known symbols, request a smaller JSON response.

```sh
hashmarks navigation-profile src/shop.py::Cart.total --result-mode caller-brief
```

In Python or MCP, pass `result_mode="caller-brief"` and explicit targets.
This implies `callers=True`. The `hashmarks.navigation-callers.v1` response
keeps the same caller groups, enclosing names, line previews, unresolved
candidates, omission counts and reference limits as `--callers`. It includes
target identities, coverage, freshness and the full observation's digest
in `profile_evidence_identity`. Its own `evidence_identity` binds the smaller
response. It omits outbound sites, dimensions, language statistics and
verification paths. Use the full profile for those details. Table output,
automatic selection and overlap are unavailable in this mode.

A caller location helps you find the argument. Read that code before
deciding whether a proposed signature or input check is compatible.
`candidate_search_bounded` retains the full graph's warning and may also
reflect an outbound lookup. Coverage counts refer to selected target
files. Empty groups cannot prove absence.

For the full profile with caller locations, replace `--result-mode caller-brief`
with `--callers` or use the default mode with `callers=True` in Python
(MCP `"callers": true`). The ordinary profile keeps
its compact counts. With this option, `targets[i].exact_callers` shows up to
eight observed groups for each target, using the existing one-hop read.
Compare a caller's `path` with the target file to distinguish calls in that
file from external ones. Shared callers remain under each target. See
`observed_call_lines` for repeated locations and `omitted_call_lines` for
a clipped list. Group and file omissions are separate. Check
`coverage.unresolved_caller_candidate_sites` before drawing conclusions.

This option does not scan for literal mentions. Use `structural-locality`
with `--result-mode dependents` for possible callbacks or dynamic uses of a
particular target. An empty preview cannot rule out additional callers.
The CLI rejects `--callers` with `--table` because the summary table would
hide the locations.

In the full profile, each target also previews up to eight outgoing unresolved
call sites in
`coverage.unresolved_call_sites`, counting undisplayed sites separately in
`unresolved_call_sites_omitted`. Their candidate symbol IDs are navigation
locators, not resolved call targets. The table shows up to three candidate IDs
per site. For a uniquely observed local decorated class whose direct-call
identity cannot be qualified, `binding_limitation` records
`decorated-class-identity-not-qualified`: for example, `@dataclass(slots=True)`
can return a replacement class, or the decorator may be shadowed. Ordinary
qualified dataclass calls stay resolved. No candidate-only edge contributes to
resolved context size or exact callers; a complete name search does not prove
callable identity.

Each target row reports up to eight unresolved caller sites in
`coverage.unresolved_caller_candidate_sites`. Each site retains its path,
line, source, target, `candidate_symbol_ids` and `candidate_search`
qualifications. The total and omitted counts appear in
`unresolved_caller_candidates` and `unresolved_caller_candidates_omitted`.
In the full profile, when `call_limit_reached` is true,
`call_limit_truncated_rows` counts the
outgoing call rows beyond the target's one-hop call limit.

An overlap sample reports `files_eligible` (every file the sample could
have taken), `files_unscanned` (eligible files beyond the file limit) and
`first_unscanned_path`, alongside `more_files`. `files_eligible` counts
the distinct target files for explicit selection and the admitted files
in coverage for automatic selection. `first_skipped_path` names the
first sampled file skipped when every
skip is a measurement reason (byte budget, syntax unavailable, or parse
failure). It is `null` when every sampled file was observed or when any
skip was an availability failure, whose identities stay aggregate-only.

### Parser provenance

Navigation and locality packets carry `parser_provenance` alongside the package
implementation identity. `python_grammar` identifies the canonical Python AST
owner, including the interpreter implementation and version.
`parser_configuration_identity` binds the artifact-key domain and parser
signatures for the configured source grammars, including the separate TSX
grammar and optional native range provider. Read `coverage` for the observed
scope. A matching configuration alone cannot establish source availability.

The measurement configuration identity includes this provenance as well as the
requested bounds. Package bytes alone do not describe the parser environment:
Python annotation evaluation, for example, can change which calls belong to an
enclosing function across interpreter versions. The package implementation
identity continues to identify source bytes only.

When Python files fail to parse and the nearest ancestor project's declared
`requires-python` minimum exceeds the running interpreter, `coverage` adds
`python_interpreter_ceiling` with the interpreter, the declared expression and
minimum, the manifest path, and the native parse-failure count. This
comparison describes the requested scope. It cannot explain a particular
file's failure. The observer follows ancestors only after establishing
absence of a nearer manifest. It requires an indexed, source-visible
manifest within 256 KiB and a numeric release expression of at most 256
ASCII characters with a lower bound that satisfies all constraints.

Parser qualification is conservative across the configured grammar set because
reverse references and verification relationships can cross target languages.
A change to a configured parser can therefore invalidate comparison even when
the selected target's language is unchanged. The durable index binds the same
configuration. When that binding changes or an existing map lacks it, a partial
sync reconciles the full scope before publishing the new identity. Subsequent
syncs with the same configuration can remain path-bounded.

### Parser and relationship coverage

Read `coverage` before interpreting a zero. The inventory counts source-visible CodeMap records
under the requested path or in the explicit target files before target and
overlap limits. It admits source-visible, parsed Python files (including
settings-only files) and other parsed files with indexed declarations.
`excluded_files` groups the rest by reason. An unavailable grammar, a failed
parse and a syntax node bound have separate, fixed reason codes. Raw parser
messages can contain source text and are withheld. Denied and outline-only
members contribute no counts. A policy-denied request path can be identified
without disclosing whether a member exists. Pruned or unreadable files outside
the index are unknown. Discovery also skips a file or directory whose name
cannot form a valid repository-relative lookup key. No empty result proves
repository absence.

CodeMap skips nested Python virtual environments before target selection and
overlap sampling. Alongside the customary `.venv` and `venv` directories, it
recognizes a directory containing a regular `pyvenv.cfg` and a `bin` or
`Scripts` directory. Both markers must be ordinary entries, without symlinks.
A configuration template on its own does not exclude its directory. This check
applies below the selected workspace root, including explicit path lookups.

Whole-workspace profiles and full index preflight report
`nested_checkout_count` from the directory markers encountered during
discovery. Only source-visible checkout boundaries count. Discovery prunes
their contents and reports no checkout names. A true
`nested_checkout_bound_hit` means the count was capped at 4,096. A zero
describes the discovery pass alone. Scoped profiles and incremental
preflight omit workspace counts.

`native_syntax_provider` reports the built-in provider's name and
availability. Custom providers have unknown availability here. The field
excludes free-form provider details. A configured provider can still fail
to parse an individual member.

Java and SQL have advisory outlines. Java recognizes single-line type
and method headers and imports. Where available, native Java declarations
supply scoped ranges. SQL recognizes simple names in single-line
`CREATE` headers for tables, indexes, views, functions, triggers, schemas
and sequences. These declarations can contribute name matches to overlap.
They do not establish query behavior, resolved imports or complete syntax
coverage.

Language capabilities describe the admitted index. Python calls and references
are bounded static observations. JavaScript and TypeScript declarations and
module imports do not establish call edges or exact test callers. A complete
reference query can still have limited language support. Each language lists
its declaration basis, syntax qualifications, indexed edges and bounded
verification basis. Files without a recorded parse error may be path-only.
Configured providers keep their own provenance. Per-target `language` and
`coverage.call_analysis` distinguish bounded Python observations, unavailable
call analysis and unknown provider capabilities. The table displays `?`
for unsupported zero call counts and preserves positive associations.

Every measured declaration requires parsed source and raw indexed line
coordinates that are positive, ordered integers. This includes callees reached
from an otherwise valid target. An invalid explicit target or reached callee
fails the profile before its metrics are accepted. Automatic discovery excludes
ineligible spans before counting and limiting its targets; an empty selection
does not establish negative evidence. Navigation does not drop a reached callee
or coerce its coordinates to manufacture a valid measurement. Source-visibility
checks retain priority over parse and span qualification.
Artifact reuse preserves the provider's serialized coordinates; a cache read
must not round invalid evidence into an admissible declaration span.
The workspace projection stores the entire span as the invalid `[0, 0]` sentinel
if either coordinate lacks native integer type, falls outside SQLite's positive
integer range, or the end precedes the start. The name remains available for
lookup. The raw artifact retains the original values and types. Artifact-key
domain v6 also retires cached projections that coerced or lost optional byte
columns. The durable parser configuration binds the artifact domain, so a
partial sync requalifies unchanged members when that domain changes.

Available revision-matched source bytes also bound the declaration's end line,
including measured callees. This check uses Python universal-newline coordinates
for parsed Python and physical LF coordinates for other indexed languages.
Unavailable source bytes leave the file length unknown and do not supply an EOF
proof; they are never treated as an empty file. FileLen retains its existing
universal-newline display independently of the indexed coordinate basis.

Structural locality applies the same coordinate checks before measuring the
root or any reached callee. Each traversal reuses the measured file bounds.
Named source reads also reject invalid spans. A caller-supplied locality
packet with malformed node coordinates cannot qualify for comparison even
when its evidence digest matches. The delta compares supplied packets and
cannot reconstruct file lengths without source bytes.

Reverse impact and related-test traversal reuse the import owner's indexed
JavaScript/TypeScript file candidates, including in-repository parent segments,
runtime-to-source suffix variants and directory indexes. Re-exports follow the
same bounded graph. Multiple indexed candidates remain advisory associations;
they do not establish an exact runtime module or call target.
The exact authored module string reaches both forward and reverse resolution.
Whitespace inside that string is path data: it is not trimmed into a different
module request. An ECMAScript import edge has no qualified symbol resolver;
`deps()` therefore reports `resolved_symbols=[]` and
`symbol_resolution="unresolved"` even when its file candidates are known. A
matching extension or basename elsewhere cannot establish an imported symbol.

The filesystem fallback withholds specifiers containing query, fragment or
percent-encoding markers. Their authored syntax remains observable, but resolving
URL components is outside that fallback's authority.

CommonJS file associations consume qualified, value-syntax `require()` module
observations from the existing source-binding interpreter and the same admitted
native tree. Supported immutable loader and literal aliases share that
qualification. Conditional or unknown bindings, dynamic import calls and
type-only requests add no CommonJS index edge. Binding-bound exhaustion
withholds the complete CommonJS projection while preserving independently
qualified static ES imports and declarations. The resulting dependency and
test-file relationships describe authored references; they prove neither
execution nor exact JavaScript callers. Native parser and binding-interpreter
identity participate in indexed artifact freshness.

Denied files do not appear in or connect reverse impact, related-test or
navigation verification paths. Outline-only metadata remains eligible. Raw
indexed module candidates still constrain resolution before disclosure is
filtered, so a hidden competitor cannot make a visible owner appear unique.
Explicit denied impact/test roots raise `PermissionError`; admitted files
without an index row still use the existing file-admission owner. Forward
dependency `deps().edges[].resolved_paths` applies the same disclosure boundary
to resolved file locations after resolving the complete indexed namespace. An
import spelling
authored in a visible consumer remains visible, but it does not authorize
disclosing a denied indexed location. Source and outline locations remain
eligible, and hidden candidates still constrain ambiguity and longest-prefix
ownership before filtering.

| Column | Meaning |
| --- | --- |
| FileLen | Physical file lines, counting the last unterminated line. JSON also includes byte size. An unavailable read shows `?`. |
| Span | Inclusive indexed lines from the start to the end of the target declaration. Some providers record only a declaration line. |
| Context | Union of the target and resolved direct callee spans, counted once per file. |
| Files, Symbols | Distinct files and declarations in that context. |
| Unresolved | Observed call sites with unresolved repository bindings. A limit marker contributes no call. |
| External | External or unindexed calls. These and unresolved sites add no callee lines. |
| Tests | Distinct files related by reverse file impact up to depth three, exact test calls, or both. |
| Direct | Files with exact indexed test callers of this target. Inspect assertions to determine coverage. |

The JSON previews up to three paths, exact test callers first and then other
files, alphabetically within each set. `verification_paths_omitted` counts the
rest. Each `verification_path_reasons` entry corresponds to the path at the
same position in `verification_paths`. Both `file-impact` and `exact-caller`
can apply. Use the one-hop locality query for all observed paths and reasons.
Only paths that identify the same file after source lookup contribute to
verification lists and counts. Locality still records the original indexed
caller even when its path cannot be used to retrieve that file.
Unresolved candidates and reference limits still apply.

`summary` counts overlapping spans, shared declarations and related test
paths once across the selected targets. It describes the selected sample.
Every target uses one hop, up to 64 outgoing calls and up to 256 references
per symbol. The table marks truncated calls, bounded candidate searches and
incomplete target reference queries. A `candidates` marker covers both outgoing
calls and unresolved incoming callers. The reference query may have returned
every matching reference even when resolving one of those calls hit the
candidate limit. Locality detail retains `call-limit-reached` in
`unresolved_calls` but excludes that marker from `unresolved_call_count`.
Zero observed calls cannot establish
absence. For a limited row, copy its exact Target into `structural-locality`
with `--max-depth 1`. Its call and reference limits each support up to 1,024.
These options do not increase candidate search or verification depth.

Candidate search has two independent qualifications. A lookup can return all
same-named symbols while an imported receiver remains unresolved. In this
case the detail reports `completeness="incomplete"` and
`truncation="complete"`. Neither uniqueness nor negative evidence is
admissible. Only a clipped candidate list triggers `candidate_search_bounded`
and the table's `limited: candidates` label. Check unresolved calls and
callers separately, even when no limit is displayed.

When `caller_reference_bound_complete` is false, check
`caller_reference_incomplete_reasons` on the target's `coverage`, the locality
node or its focused call view. The codes are sorted and can occur together.
Older packets can lack this field. In that case the cause is unknown.

| Code | What limited the observation |
| --- | --- |
| `reference-limit` | Another indexed row was observed or an alias spelling still needed a lookup when the row budget ran out. |
| `alias-depth-limit` | Following another alias would exceed eight hops. |
| `alias-occurrence-limit` | A file contained more than 16 candidate alias occurrences for a spelling. |
| `alias-unresolved` | An import or alias could not be qualified. This includes competing exports. |
| `binding-unavailable` | The Python binding observer could not supply the required local facts. |
| `source-unavailable` | A reference lacked source visibility or its source could not be used for alias qualification. The reason discloses no file location. |

Only `reference-limit` identifies the row budget as a constraint. For example,
raising the bound from 256 to 1,024 can leave `alias-unresolved` in place.
Complete reference enumeration alone cannot prove that a call resolves.

**Observer scope (OBSERVER).** `RepositoryStructure` projects indexed spans,
existing call resolution and related verification evidence from a synchronized
generation. The measurements describe code a reader may need to follow.
Measuring a person's or model's success, judging whether to split a function
and executing tests remain with the consumer.

### Navigation diagnostics

Use the same selection and overlap options as a normal request.

```bash
hashmarks navigation-profile --path src --overlap --diagnostics --table
hashmarks navigation-profile --path src --overlap --result-mode diagnostics
```

In Python, request diagnostics at the outermost read boundary. In MCP,
send `"result_mode": "diagnostics"` to `navigation_profile`.

```python
report = cm.structure.navigation_profile(
    path="src", overlap=True, result_mode="diagnostics"
)
profile = report["profile"]
costs = report["diagnostics"]
print(costs["sync"]["phase_seconds"])
print(costs["accepted_read"]["phase_seconds"])
```

The opt-in `hashmarks.navigation-profile-diagnostics.v1` response pairs the
unchanged `hashmarks.navigation-profile.v1` packet with runtime measurements.
Pass `profile` to evidence helpers and use its cursor prefix and suffixes as
usual. A continuation can switch diagnostic mode without changing the
underlying measurement. The default mode returns the profile directly.

JSON durations are elapsed seconds. The table shows milliseconds.

| Field under `diagnostics` | What it measures |
| --- | --- |
| `profile_evidence_identity` | The identity of the accompanying profile. Timings and counters never enter that identity. |
| `total_seconds` | Time in the sync and read observation together. Excludes argument parsing, transport and presentation. |
| `sync` | The initial publication's generation, artifact counts, elapsed time, phase costs and digest batch counts. These come from this request, without a separate status read. |
| `observation` | Read time across all attempts, including reconciliation, with attempt and abandonment counts. |
| `accepted_read` | Generation, elapsed time and costs of the final successful attempt. A source change can advance the generation after the initial sync. |

`sync.seconds` covers the whole sync call. `sync.index_seconds` is the
indexing interval used for files and source bytes per second. The sync
record also reports source and workspace map sizes in bytes, their ratio,
file and parse error counts, lexical occurrences and per-surface counts.
`accepted_read.reuse` counts cache hits and misses within the successful
read attempt, including file rows and symbols.

`sync.artifact_reads` and `accepted_read.artifact_reads` separate the
publication from the final read attempt. Each reports `binding` (identity
validation) and `full` (complete artifact) requests to that CodeMap's
artifact store. These are counts, independent of workspace file-row queries.

| Field | Unit |
| --- | --- |
| `hits` | Lookups served from a retained projection without fetching a payload |
| `payload_queries` | Completed SQLite payload SELECTs, including absent keys |
| `payload_rows` | Payloads returned, including any subsequently rejected |
| `upgrades` | Full queries that found only a cached binding, a subset of full payload queries |
| `decodes` | Completed conversions, including results denied retention |
| `lexical_records` | Lexical objects in completed full decodes, excluding parsing and cache hits |

`ArtifactStore.observe_reads()` measures a synchronous operation on one
store. Its counters span invalidations. In contrast,
`decoded_reuse_economics()` resets on invalidation. Compare changes
in hits and misses with hits and payload queries within each stable
interval, excluding other callers and failed SQL. A missing row leads
to no decode. Binding conversion validates lexical fields without
constructing lexical records. A zero count says nothing about work in
abandoned attempts or during intervening reconciliation.

`accepted_read.phase_seconds` contains only the phases that ran. Target
selection chooses exact or automatic targets. Target measurement builds
the one-hop rows and verification evidence. Target validation rechecks
contributors before reusing those rows. Coverage measures the selected
scope. Overlap selection, analysis, validation and projection distinguish
finding the sample, computing groups, checking retained groups and preparing
the requested page. Evidence identity measures the final packet digest.
These intervals omit some setup and bookkeeping.

### Which operations account for overlap analysis time?

Inspect `diagnostics.accepted_read.overlap_work`. Each operation reports
`calls` and elapsed `seconds` in the accepted attempt. The table shows
milliseconds. These separate intervals are included in
`phase_seconds.overlap_analysis`. Their sum can be smaller than the phase
because the enclosing loop, cleanup and bookkeeping also take time.
Parsing is also measured in `python_parsing`. Do not add that time again.

Within the accepted read, `python_parsing.inputs.overlap_misses` breaks down
the `by_origin.overlap` misses, input bytes and parser seconds. Each miss
counts once. `function` means an indexed function or method needs body and
parameter inspection. `assignment` means an equals sign could not be ruled
out as a default. `unproven` covers other fallbacks, including empty inputs,
inputs above 64 KiB, possible declarations and unqualified parser artifacts.
These are reasons to inspect syntax, not counts of confirmed defaults.

`overlap_indexed_only` reports files and live bytes handled without a tree
request, including potential cache hits. The member still consumes its byte
budget. A successful current Python artifact must match the admitted revision.
The live source must contain no `def` substring and every `=` must be covered
by a distinct indexed plain binding with a non-uppercase ASCII name. Class
fields, annotations with values and chained assignments require a tree.
File and symbol observations use the same qualified rows in either case.

| Operation | Unit of work |
| --- | --- |
| `sample_inputs` | Load indexed rows and prepare exact-input reuse for one sample |
| `source` | Admit one member and check its indexed parse status, including early skips |
| `syntax_check` | Load symbol rows once per file and check Python tree requirements |
| `python_parse` | Request one module tree, including cache hits and failed parses |
| `indexed_symbols` | Collect file name, line bounds and qualified symbol sites for one file |
| `python_statements` | Walk one module for declarations and field candidates |
| `python_fields` | Collect module and class defaults in one module |
| `python_defaults` | Collect parameter defaults and check one function selector |
| `body_facts` | Check bounded body syntax and prepare normalization inputs |
| `body_render` | Select and attempt combined exact and shape rendering for an eligible body |
| `body_fallback` | Run the native whole-body dump when combined rendering is unavailable |
| `body_exact_hash` | Encode and hash one exact body |
| `body_shape` | Finalize a shape or its exclusion and any private difference keys |
| `name_groups`, `exact_groups`, `default_groups`, `shape_groups` | Build each family across the sample |

Only operations that ran appear. An empty object means no measured overlap
analysis work, including when overlap is off or retained groups passed
validation. Check `overlap_reused` and the separate validation and projection
phases to distinguish those cases. The counts do not indicate completeness
or establish that a group exists. They contain no paths, values or hashes.

### Which operations account for target measurement time?

To investigate a slow `target_measurement`, inspect
`diagnostics.accepted_read.target_work`. Each entry gives the invocation
count (`calls`) and inclusive elapsed time (`seconds`) for that stage,
summed over the accepted attempt. The table displays milliseconds.
These times **overlap**. For example, a caller lookup can resolve an
import that in turn observes an export. Adding the entries would count
that work several times. Use `phase_seconds` for separate intervals.

| Stage | What one call measures |
| --- | --- |
| `graph` | Select the exact root and observe its bounded one-hop graph |
| `callers` | Qualify reverse references for one measured symbol |
| `reverse_references` | Find candidate call sites, including bounded alias expansion |
| `call_resolution` | Qualify one incoming or outgoing call edge |
| `import_resolution` | Resolve Python import syntax to declaration candidates and check witnesses |
| `export_observation` | Check current source and observe a Python export binding |
| `verification` | Derive verification evidence for one root |

The totals cover all invocations even if the underlying diagnostic span
list reaches its limit. A missing stage did no recorded work. Reusing the
measured targets gives an empty `target_work` object. No names, paths,
source text or call arguments are included in these aggregates.

Within `export_observation`, `accepted_read.python_exports` separates
the cost of rechecking source from the cost of resolving names.

| Field | What it measures during the accepted read |
| --- | --- |
| `requests` | Binding lookups after obtaining a readable Python snapshot |
| `reuses` | Requests served by a retained result for this module, name and exact line cutoff |
| `walks` | Requests that evaluated statements in source order |
| `freshness_seconds` | Seconds spent checking that the indexed member is current |
| `source_seconds` | Seconds spent obtaining the parsed snapshot, including failed reads and parsing |
| `binding_seconds` | Seconds spent getting the export index and looking up the binding |

A name missing from a wildcard-free index requires neither reuse nor a
walk. An unavailable source can contribute read time without a binding
request. Package conflict checks remain in the enclosing export time.
Parser time can overlap source time. None of these counts establishes
whether a caller or export exists.

To see where `source_seconds` went, run
`hashmarks navigation-profile --path hashmarks --limit 16 --overlap --diagnostics --table`.
The JSON equivalent is `accepted_read.python_exports.source_detail`.
It covers only the source and syntax step of export observations in
the accepted read. It is empty when that step did no work.

| Field | What it measures |
| --- | --- |
| `metadata_checks`, `metadata_seconds` | File identity probes and their elapsed seconds, including failed probes and post-read checks |
| `lookups`, `forced_lookups` | Source lookup attempts after a metadata probe, including retries, and the subset bypassing cached source |
| `source_cache_hits` | Lookups answered without entering the file reader |
| `read_attempts`, `read_seconds` | Attempts to read file bytes and their elapsed seconds, including failures |
| `bytes_read`, `unstable_reads` | Raw bytes returned, including bytes discarded on a race, and reads whose before and after identities differed |
| `path_reuses` | Source requests that reused an already absolute native path for metadata checks |
| `grammar_checks`, `signature_builds` | Runtime grammar signature requests and formatting operations during this step |
| `snapshot_reuses` | Lookups served by a revalidated caller snapshot |
| `tree_hits`, `parse_misses` | Session tree hits and uncached parser attempts, including failed parses |
| `parse_seconds`, `longest_parse_seconds` | Total time qualifying and parsing misses and the longest single miss, in seconds |
| `failures` | Export source requests that could not supply a parsed snapshot |
| `other_seconds` | Remaining source time, including path preparation, decoding, hashing and cache bookkeeping |

The four intervals `metadata_seconds`, `read_seconds`, `parse_seconds`
and `other_seconds` sum to `source_seconds` before rounding. The longest
miss is included in parse time. A large single miss can dominate elapsed
time, which includes interpreter pauses. The timer cannot identify the
cause of a pause. The same parses also appear in `python_parsing`.

Compare `read_attempts` with `lookups` to see how often a lookup needs
bytes. Compare `parse_misses` with `snapshot_reuses` to see how often
caller analysis needs new syntax. A file read can still reuse a caller
snapshot after checking its identity and exact syntax key. The hit counts
at different layers therefore overlap. The first lookup of a caller path
still checks readability, even with a warm process cache.

For repeated Python caller work, inspect `accepted_read.python_call_facts`.
These costs are included in target measurement. They refer to source-local
binding facts used to qualify calls, including callers that remain unresolved.

| Field | Unit |
| --- | --- |
| `requests` | Requests for Python call facts, including reuse of detached facts |
| `builds` | New builds attempted, including inputs without a reusable syntax key and attempts stopped by the syntax bound |
| `candidate_visits` | Entries inspected by the descriptor, call-site, initializer and base-origin passes, including rejected candidates |
| `seconds` | Elapsed time across requests, including binding construction on misses |
| `projection_seconds` | Time within those requests spent projecting call facts after successful binding construction |

A scope inspected for both descriptors and bases counts twice. These are
visits to the input collections, independent of how many callers are
returned. A bound that prevents binding construction yields no projection.

`accepted_read.python_parsing` covers the exact-source tree lookups made
by `parse_python_ast` during the accepted read, including overlap work.
`hits` counts matching trees. Its subset `snapshot_hits` counts lookups
that missed the session tree cache and borrowed a completed caller parse
for the exact UTF-8 input and grammar, even at another path. `misses` counts attempts
to qualify and parse an uncached input, including failures. `miss_seconds` measures that
work in seconds. `streamed` counts successful misses that the overlap
reader deliberately left out of the tree cache. It is included in
`misses`. A previously parsed file snapshot can supply syntax without
another tree lookup. The counters exclude synchronization and do not
establish source freshness. Both sections show zero work when unused.

`python_parsing.by_phase` reports the same five fields for each stage
that made a lookup. Each lookup counts once, in the innermost active
stage (`target_measurement` or `overlap_analysis`). The `other` row
covers all remaining lookups in the accepted read. The integer counts
sum to the totals above. Miss time is summed in nanoseconds before
conversion to seconds. With no lookups, `by_phase` is empty. The
breakdown includes no paths or source identities. A streamed overlap
miss can protect retained target syntax from eviction, so the count
alone cannot establish redundant work.

### What requested the parse?

Run `hashmarks navigation-profile --path hashmarks --limit 16 --diagnostics --table`
and look for **Parse misses by request**. The JSON equivalent is
`diagnostics.accepted_read.python_parsing.inputs.by_origin`. Each miss
contributes once to `misses`, `bytes` and `seconds` in the category that
first required the parse. Later uses of the same tree do not add misses.
The table converts seconds to milliseconds.

| Request | Work that requested the syntax |
| --- | --- |
| `call_resolution` | Locating the scope of a named call or receiver |
| `receiver_function` | Parsing one contiguous span of indexed functions |
| `receiver_disjoint` | Parsing one complete function from a group of separate spans |
| `computed_receiver` | Checking a computed receiver such as `factory().save()` |
| `reverse_alias` | Inspecting imports to find possible callers |
| `export` | Obtaining export syntax |
| `forwarding` | Measuring whether a declaration only forwards a call |
| `overlap` | Comparing overlap inputs |
| `other` | Requests outside these categories |

`python_parsing.computed_receiver_proofs` counts scope checks that used
indexed syntax after a live source read. These checks do not resolve a
computed receiver to a symbol. They require a matching successful Python
artifact and either module scope or a unique indexed function or method.
A bounded lookup of at most two rows detects competing declarations.
Missing proof, occurrence suffixes and changed inputs keep the AST path.
The same input can need syntax later, so this counter does not measure
the net reduction in misses. Overlap still qualifies every sampled input.

When overlap is enabled, target measurement uses the same bounded path
selection as overlap analysis. A sampled Python caller keeps its whole tree
for possible reuse after a fresh source check. `overlap_sample` in the
local binding fallback counts identifies this case. Callers outside the
sample, including the first unscanned file, can use the normal indexed
shortcuts. The sample is a performance hint only. Its membership cannot
establish a current file, a binding or the absence of a caller.

### What caused named-call misses?

`python_parsing.inputs.by_receiver` partitions the whole-file
`call_resolution` misses by count, input bytes and parser seconds. Labels
describe the first call that needed syntax. They include `bare`, `self`,
`cls`, `expression_local`, `parameter`, `local_binding` (a function write),
`imported_module`, `imported_member`, `module_binding`, `ambiguous` and
`unresolved`. They reveal no receiver spelling and do not identify a callee.

For up to eight selected calls from one path, each owner needs a unique indexed
top-level function from a lookup limited to two rows. Hashmarks checks
the live source against the indexed parse. The enclosing span must fit
within 16 KiB and the first 16,384 lines of a file of at most 1 MiB.
When that span exceeds half the file, Hashmarks can omit intervening
lines and parse up to four separate slices. Their line ranges must be
disjoint and their combined UTF-8 bytes after newline normalization must
fit the same half-file budget. Each parse uses its own line offset.
Only one new tree is needed at a time. Proofs are published together after
all calls qualify.

For five to eight calls, the member must fit within 32 KiB so that half
the file fits within the 16 KiB window. When a split is needed, Hashmarks
removes the largest gaps by UTF-8 size first, stopping as soon as the
remaining input fits. Nearby functions share a parse, including any code
between them. A fourth cut would require five slices, so the resolver
uses the full file if three cuts cannot meet the budget.

Every call must have a positive parameter or write
and unambiguous expression scope. Unrelated imports are allowed. A possible
receiver import keeps the full resolver. Hashmarks retains only the checked
call results and a weak reference to the snapshot for this group. Each call
still requires its own live reads and visibility check.

`inputs.local_binding_fallbacks` partitions the `local_binding` row by
the first reason the group needed full syntax. Each row gives whole-file
misses, input bytes and parser seconds. For example, `reference_limit`
means more than eight selected calls and `large_group_source` means a
five-to-eight-call group exceeds the 32 KiB member bound.
`over_half_file` identifies a single
function over budget and `combined_over_half` means the separate slices
still exceeded half the file. `unsupported_owner` includes nested owners or
unsupported receiver forms. One group member can explain another's miss.
A fallback says nothing about whether a callee exists.

`inputs.group_proofs` counts accepted calls in multi-call groups. It is
a subset of the function proof counts. `inputs.full_after_proof` counts
later whole-input parser misses, bytes and seconds for matching syntax
keys in this observation, including identical content at different paths.
Tracking covers up to 4,096 distinct keys. When `proof_tracking_limited`
is true, the later-miss counts are lower bounds.

`inputs.large_groups` summarizes syntax preparation for groups of five
to eight calls with a matching indexed source. Each outcome reports group
count, selected calls, distinct caller names per group summed across groups
and full member bytes counted once per group. `qualified` records successful
preparation. `inputs.large_proofs` counts calls accepted after their own
live checks. A later source change can prevent acceptance. These counters
do not contain path or symbol names.

`inputs.half_file_groups` counts groups before binding checks across all
receiver kinds. `single_owner`, `combined_over_half` and `separate_fit`
describe input size eligibility. These counts can differ from the local
binding misses. `inputs.disjoint_proofs` counts accepted calls using
separate spans and is a subset of `group_proofs`.

`inputs.function_proofs` counts accepted checks by binding kind. Sum
`call_resolution`, `receiver_function` and `receiver_disjoint` for named
call parser bytes, misses and seconds, including unsuccessful probes.
Separate spans can increase parser attempts while reducing total input.
All three origins are already included in parser totals.

### Which parser inputs repeat?

Inspect `diagnostics.accepted_read.python_parsing.inputs`. The table
shows **All parse inputs** and **Export parse inputs**. JSON provides
`total`, `exports` and `by_phase`. The export subset counts only misses
while obtaining export source and syntax. It overlaps the phase totals.
An empty object means no misses were observed in that scope.

Each miss compares its grammar and SHA-256 of the unnormalized UTF-8
input with earlier misses anywhere in this accepted read. Different
paths can match. A BOM, different line endings or a changed grammar
make distinct inputs. Hits do not count as earlier misses. The phase
that incurs a repeat records it, even when the first miss occurred in
another phase.

| Field | Meaning |
| --- | --- |
| `misses`, `bytes`, `seconds` | Attempts, input bytes including repeats, and time qualifying and parsing them |
| `max_bytes`, `failures` | Largest single input and failed attempts |
| `first_misses` | First tracked occurrences within this read |
| `repeated` | Misses, bytes and seconds for previously tracked inputs |
| `unclassified` | Misses, bytes and seconds without a retained comparison key |
| `by_size` | Misses, bytes and seconds by input size, omitting unused bands |

Size bands are empty, 1–4,096, 4,097–16,384, 16,385–65,536 and over
65,536 bytes. The tracker keeps at most 4,096 keys. Once full, known
repeats remain recognizable. New keys and grammar labels over 512
characters count as unclassified. First, repeated and unclassified
counts sum to misses. Failed attempts also appear in those counts.
Repeated misses can reflect eviction, deliberate streaming or repeated
failures. They do not prove that reuse would have been safe. No text,
paths or fingerprints appear in the report.

### Did Hashmarks repeat a re-export scan?

Use `diagnostics.accepted_read.python_exports` to count operations in the
accepted read. These counters include repeated requests for the same name.
They count work at the binding lookup and its later re-export probe separately.

| Field | Operations counted |
| --- | --- |
| `source_filters` | Binding lookups that returned unknown without requesting a tree |
| `reexport_filters` | Re-export probes that skipped scanning after checking the live source |
| `reexport_index_filters` | Re-export probes that skipped scanning using an existing binding index for that exact tree |
| `reexport_scans` | Top-level import scans performed, including repeat visits |

Without overlap, a complete ASCII input with no wildcard, backslash or
requested spelling can bypass parsing only when the current bytes and parser
match a successful, source-visible Python artifact in the bounded reconciliation
snapshot. Each probe still checks its own live source. Missing proof falls
back to the parser. A filtered lookup leaves ownership unresolved.

With overlap enabled, export lookups keep whole trees even for paths outside
the sample. A sampled file with identical bytes can reuse that syntax after
its own live check. A complete binding index for the
second read can rule out a redundant import scan when it contains neither the
requested name nor a wildcard. An overlap use below counts a tree, not
another parse. Check `python_parsing.inputs.total.repeated` for repeated
parser inputs. Filter counts alone cannot measure parses saved.

### Which export parses also supplied body analysis?

Inspect `diagnostics.accepted_read.python_parsing.inputs.exports.tree_use`
or the **Export parse inputs** section of the diagnostics table. The
counts cover parser misses while obtaining export syntax. Each successful
parse is tracked by the exact tree object, even if a different path later
borrows that tree. Repeated calls to one consumer count once per tree.
`by_size` uses the same byte bands as the input measurements.

| Field | What it counts |
| --- | --- |
| `tracked` | Successful export parses monitored for later use |
| `untracked` | Successful parses beyond the 4,096-tree observation limit |
| `failures` | Attempts that produced no tree |
| `call_bindings` | Trees passed to build local call facts, excluding detached fact hits |
| `expression_scope` | Trees inspected to qualify a call's expression scope |
| `overlap` | Trees passed to overlap analysis for bodies, defaults and fields |
| `reexport_targets` | Trees scanned for top-level import targets |
| `body_use` | Tracked trees seen by at least one of the first three consumers |
| `no_body_use_observed` | Tracked trees with no such observation in this read |

The consumer counts overlap. A tree used by both bindings and overlap
counts once in `body_use`. A re-export scan alone does not count as body
analysis. These observations record entry into a consumer, even when a
bound stops it early. They do not establish that every node was needed
or that an unobserved use makes a parse safe to skip. The export lookup
itself still needs qualified syntax to distinguish competing writes,
declarations, aliases and wildcard imports.

Caller analysis reuses snapshots by path within a single read. It checks
file identity and `syntax_key` on every lookup. Direct memo hits bypass
`parse_python_ast` and therefore appear in neither `hits` nor `misses`.
The memo retains at most 512 snapshots and 8 MiB of source input within
the enclosing read. It never establishes freshness.

For Python caller analysis, `accepted_read.python_scopes` measures lexical
scope construction during the accepted read. The elapsed time overlaps
the stages above. Reusing previously computed call facts can avoid a
build entirely. A zero count says nothing about repository contents.

| Field | Unit |
| --- | --- |
| `line_indexes` | UTF-8 line offset tables built on demand for binding ranges, including decoded annotation inputs |
| `line_bytes` | Input bytes processed across those tables |
| `universal_indexes` | Tables whose input included a carriage return, requiring CR, CRLF and LF handling |
| `line_index_seconds` | Time to build the tables in seconds, separate from lexical scope construction |
| `builds` | Python scope constructions started, including bounded attempts |
| `bounded` | Builds stopped at the binding syntax node limit |
| `nodes` | Syntax visits charged to that limit, including leaves and expression contexts |
| `scopes` | Module, function, class and comprehension scopes entered, including the module root |
| `reused_entries` | Direct body statements or expressions whose complete write list came from the first visit |
| `rescanned_entries` | Direct entries whose fallback lexical write walk completed |
| `rescan_seconds` | Elapsed time consuming those write streams, included in scope construction |
| `rescans_by_reason` | Completed fallback walks grouped by their first trigger, omitted when none completed |
| `comprehension_resumes` | Comprehension expressions after which the visitor resumed collecting enclosing writes in a completed scope build |
| `class_globals` | Class visits, global declarations, matching bindings and enclosing entry outcomes, omitted when no class entry completed |
| `annotation_only` | Annotations without values and their enclosing entries, grouped by scope kind and omitted when none completed |
| `exception_handlers` | Handler clauses and their direct entries, omitted when no handler entry completed |
| `visitor_from_export` | Direct module entries whose visitor write collection was supplied by exports |
| `visitor_from_function` | Direct function entries whose visitor write collection was supplied by completed local probes |
| `visitor_ordered_exports` | Subset of visitor export hits requiring multiple ordered writes |
| `visitor_writes_saved` | Name occurrences supplied across both visitor hit counts, including duplicates |
| `visitor_duplicate_writes` | Occurrences beyond the first per name within each reused visitor entry |
| `visitor_empty_reuses` | Reused visitor entries that completed without writing a name |
| `visitor_invalidated` | Deferred visitor entries that required a full lexical walk after losing their source, included in `rescanned_entries` |
| `export_reuses` | Module statements whose fallback walk was supplied by a completed export index |
| `export_reuses_by_type` | Those statements grouped by native AST type, omitted when none were reused |
| `function_reuses` | Function statements whose fallback walk was supplied by an earlier function shadow check |
| `function_reuses_by_type` | Those statements grouped by native AST type, omitted when none were reused |
| `function_empty_reuses` | Reused function statements that finished without yielding a write |
| `function_duplicate_writes` | Write occurrences beyond the first per name within each reused function statement |
| `handler_lookups` | Visitor method selections by name, once per dispatched node type per build |
| `generic_walks` | Parent nodes that required Python’s generic field walk |
| `generic_walks_by_type` | Counts by native Python AST parent type, omitted when no generic walk ran |
| `seconds` | Elapsed construction time in seconds, displayed in milliseconds in the table |

A handler lookup selects how to visit a node. The same method can serve
many visits in a build. A generic walk enumerates the fields of one parent.
The counts can overlap, and neither count measures the number of children.
The node limit applies before dispatch, including on method reuse.

The type counts sum to `generic_walks`. For example, an `IfExp` entry
counts a walk of a conditional expression once, regardless of how many
children it has. The keys come from the Python grammar. Custom classes
share the label `other`. JSON includes all observed types. The table shows
up to five, ordered by count and then by name for ties.

Entry counts apply only after the syntax visit completes within the bound.
They count whole entries, including ones with no writes. Comprehension
iteration targets and function parameters are qualified separately.

#### Investigate lexical rescans

Run `hashmarks navigation-profile --path hashmarks --limit 16 --diagnostics --table`
on this repository. The **Lexical rescans** section shows how often each
fallback ran and how much time it took. Read the trigger and the direct
entry type together. A comprehension inside a conditional can cause the
entire `If` entry to be walked again.

Omit `--table` to see every breakdown under
`diagnostics.accepted_read.python_scopes.rescans_by_reason`.
Each group reports `entries`, `writes` (including duplicates), `empty`
(completed walks with no writes), `seconds`, `by_scope` and `by_entry_type`.
Both breakdowns count entries. The table shows milliseconds, all scope
kinds and the three most frequent entry types per reason. It orders reasons
by entry count and breaks ties by name. Timing includes delivery of names
to the binder and overlaps the existing scope time. A zero-write walk
alone cannot establish that a repository binding is absent.

| Reason | First trigger in visitor order |
| --- | --- |
| `comprehension` | The visitor cannot safely resume the enclosing list of writes after a comprehension |
| `annotation_only` | An unexpected module or class annotation layout or target requires the full walk |
| `class_globals` | A class or an immediately executing nested class declared a global |
| `exception_handler` | A handler has an unexpected AST field layout |
| `pattern_match` | Pattern captures require the ordered lexical walk |
| `invalidated` | A deferred visitor entry lost its source before binding |

Only completed rescans contribute. A valid export or function handoff
supplies writes without a rescan. Each entry counts once, so removing one
trigger can reveal a later trigger in the same statement. The reason counts
sum to `rescanned_entries`. Labels use fixed categories and native AST
types, with custom types grouped as `other`.

The **Class globals** section distinguishes classes that declare globals
from classes with matching writes. In `python_scopes.class_globals`,
`visits` counts class definitions. The following counts can overlap.

- `with_declarations` counts classes with a `global` declaration in their
  own suite, including conditional branches.
- `with_nested_declarations` counts classes with such a declaration in
  an immediately executing nested class, at any nesting depth. Method
  bodies break this chain.
- `with_global_writes` counts classes where at least one declared name
  also has a binding in the completed class scope. `global_bindings` counts
  distinct matching names per class. These static counts include
  conditional and competing sites and do not establish runtime execution.

The visitor keeps the class name and header writes in the enclosing
entry when the completed body and its immediate class descendants have
no global declarations. Otherwise a validated handoff or a full walk
supplies the entry. This preserves the lexical rule that escaping writes
precede the class name and header. A declaration alone can require this
check even when there is no matching write.

Class entry totals follow the same rules as the exception handlers below.
For example, two classes in one `If` contribute two visits and one entry.
`visitor_writes` counts all writes in collected entries, including class
names. Use `global_bindings` to investigate global writes specifically.

The **Annotation only** rows separate module, class and function scopes.
In `python_scopes.annotation_only`, each scope kind has its own counters.
`visits` counts annotations without a value and `named` counts those with a
direct name target, including parenthesized names. The visitor still
charges the target and its context to the node limit. At module and class
scope it suppresses only that target's name write. A function-local name
still binds. Attribute bases, subscript expressions and annotations retain
their lexical effects. These are static observations and do not establish
runtime annotation evaluation.

`visitor_entries`, `visitor_writes`, `visitor_empty`, `supplied_entries`
and `rescans_by_reason` follow the same direct-entry rules as exception
handlers below. For instance, an `If` containing two annotations and an
assignment contributes two visits and one entry. Its write count includes
the assignment. A single entry can appear in both diagnostic groups, so
use `rescanned_entries` for the overall total.

The **Exception handlers** section separates handler clauses from enclosing
entries. Two handlers in a `Try` inside one `For` can contribute two visits
and one direct entry. In `python_scopes.exception_handlers`, `visits` counts
clauses and `named` counts those with an alias. Only entries processed after
the full syntax visit fits the node bound contribute.

- `visitor_entries` counts direct entries whose writes came from the visitor.
  `visitor_writes` counts all write occurrences in those entries, including
  duplicates and writes outside the handler. `visitor_empty` counts entries
  whose complete visitor list contained no writes.
- `supplied_entries` counts direct entries supplied by a validated export
  or function observation.
- `rescans_by_reason` counts the remaining handler-containing entries by
  first trigger. These counts are included in the enclosing scope's rescan
  totals. A pattern or comprehension can still require a full walk.

The visitor records each `except` or `except*` alias before the exception
type and body, matching the lexical write walk. This describes static
binding order. A handler alias stays conditional, and repeated writes can
still make a name ambiguous. The diagnostic groups contain no alias names.

The first iterable of a comprehension is visited in its enclosing scope.
Iteration targets stay local. The visitor can resume the enclosing list
when every remaining iterable, filter and result expression supplied a
complete empty write list in the expected layout. Assignment expressions
and incomplete lists retain the ordered walk. A single statement may
contain several comprehensions or require a later fallback, so the number
of resumptions counts expressions and can differ from the change in rescans.

`accepted_read.python_binding_writes` compares direct lexical entries within
the accepted attempt. `started` includes partial local lookups. The four
completion counts are `visitor` (writes collected during the scope visit),
`fallback` (full scope rescans), `export` (module or class index) and
`function` (local shadow checks). Their sum excludes early stops. Recursion,
leaf stores, parameter probes and cache hits contribute no extra entries.

`repeated_entries` counts completions after the first for the same live
scope and entry objects, class-global rule and annotation rule.
`by_first_and_current` identifies the first and current producers.
`repeated_writes` counts names yielded on those repeats, including duplicates.
An empty walk contributes one entry and zero writes. A repeated visitor entry
still needs its syntax visit.

When a completed export or function probe runs first, the visitor can defer
collecting the same names. It still visits every node, records ownership,
qualifies imports and annotations, and charges the full node budget. Only
after successful traversal does the binder recheck the active observation,
tree, source identity, live index, scope, statement and position. A missing
source triggers the full lexical walk. Class bodies and nested scopes keep
their own rules. A partial probe cannot establish an empty result.

The six counts `reused_entries` (collected by the visitor), `visitor_from_export`,
`visitor_from_function`, `export_reuses`, `function_reuses` and
`rescanned_entries` are disjoint. The two visitor hit counts measure avoided
write collection. The two fallback hit counts measure avoided lexical walks.

An export set loses order and duplicate writes. The exporter records
whether the original walk yielded at most one write. Only then can that
set supply a visitor or fallback result. For multi-write visitor entries,
the exporter can retain the original sequence separately, up to 4,096
occurrences and 65,536 spelling characters across the caller observation.
Overflow discards the entire sequence and keeps normal visitor collection.
Multi-write entries requiring lexical fallback still use the full walk.
In `python_binding_writes`, `export_order_entries` counts retained sequences
and `export_order_overflow` counts sequences exceeding either limit.

Within `python_binding_writes`, `fallback_flags` counts statements tracked
for this check, including ineligible statements. The observation allows
4,096 flags, one byte each, with weak references to the tree and index.
`fallback_flag_overflow` counts modules skipped because the whole sequence
would not fit. The flags expire with the observation.

When caller analysis visits a module before export resolution, it can
supply the completed writes of each top-level statement. The export
index checks the live tree, source identity and statement sequence.
It still resolves writes in source order with the requested line cutoff,
including competing imports, conditional bindings and wildcard imports.

Module annotations without values do not bind their targets. A nested
class can write a module global. Class export lookups use different
global-write rules and always build their own projection.

| Field | What it counts |
| --- | --- |
| `module_summary_entries` | Direct module statements published after successful call projection, including empty write sets |
| `module_summary_hits` | Statements used to build a module export index without a new lexical walk |
| `module_summary_overflow` | Whole modules declined because a retention bound would be exceeded |

Already populated indexes need no handoff. Each caller observation can
stage up to 2,048 module statements, 4,096 write occurrences and 65,536
characters of spelling counted once per distinct name per module. These
limits are independent of function summaries. A failed projection cannot
publish a partial module. Missing, mismatched and over-budget summaries
leave the original walk in place. The handoff keeps only weak references
to syntax and snapshots and ends with the caller observation.

When a function shadow check runs first, the scope builder can reuse
a direct statement only after the local walk exhausts that statement.
The handoff keeps every name in order, including duplicates. An empty
sequence records a completed statement with no writes. An interrupted
statement supplies no sequence, even if an earlier statement is complete.
The scope visitor still visits every node and applies the full node limit
before using these sequences. Parameters remain separate.

In `python_binding_writes`, `function_fallback_entries` counts completed
statement sequences retained during the observation. The subset used
in place of a rescan appears in `python_scopes.function_reuses`. Visitor
collection hits appear separately in `python_scopes.visitor_from_function`.
`function_fallback_overflow` counts probes that reached a retention limit.
The handoff holds only the latest local probe input, with at most 256
statements, 1,024 write occurrences and 32,768 characters of spelling.
A different input replaces the handoff. Only weak references identify
the live snapshot, export index, function and statement at its original
position. An unavailable or mismatched entry uses the normal lexical walk.

Function shadowing can reuse the complete set of names written by a
function body. Both the visitor and its fallback must finish before the
call projection can publish the summary. Only the exact live function node
and snapshot can use it in the same caller observation. A detached call
fact cannot supply a summary after eviction.

| Field | What it counts |
| --- | --- |
| `function_summaries` | Complete function bodies published, including empty write sets |
| `function_summary_hits` | Shadow checks answered by those summaries, including repeated lookups |
| `function_summary_overflow` | Whole summaries declined because a retention bound would be exceeded |
| `function_early_exits` | Local walks stopped by a matching write before exhausting its statement |

Parameters are checked separately. An assignment to a parameter counts
as a body write. The ordered binding analysis still sees every occurrence,
including duplicate writes. Only the shadow check uses set membership.

When a local walk stops at a matching write, the observed names can
answer later positive queries for this function. For an unseen name,
the walk starts again at the interrupted statement, including any
remaining targets of that same assignment. Only after reaching the end
can the complete body index rule out a write. No iterator is retained.

| Field | What it counts |
| --- | --- |
| `function_prefixes` | Prefixes retained on early exits, including replacements |
| `function_prefix_hits` | Queries answered positively by a witnessed write |
| `function_prefix_resumes` | Queries that restarted at the interrupted statement |
| `function_prefix_entries` | Sum of completed prefix lengths consulted by hits and resumptions |
| `function_prefix_resumed_entries` | Subset of those completed statements skipped when resuming |
| `function_prefix_overflow` | Prefixes declined because a retention bound would be exceeded |

Prefix lengths exclude the interrupted statement. A positive hit may
refer to an earlier write, so the lengths alone do not measure savings.
Check `by_first_and_current.function_to_function` for repeated walks.

Each caller observation keeps only the most recent admitted prefix.
Reuse requires the same live snapshot, export index, function and ordered
statement identities. At most 4,096 weak statement references can be
admitted during the observation, including interrupted statements.
Prefixes and complete summaries share limits of 4,096 admissions,
16,384 names counted once per admission and 131,072 characters of
spelling. Replacements and staging count toward the limits. The
observation holds weak references to syntax and snapshots and discards
its records on exit. Without a reusable record the original early-exit
walk applies.

These lexical inputs precede any line cutoff. For ordered binding work,
`ordered_queries` counts actual statement walks. Its subset
`repeated_queries` counts walks repeated for the same live scope, name
and exact line cutoff, including an omitted cutoff. `ordered_reuses` counts
lookups served without walking statements. The `by_query` groups report
`walks`, `repeated` and `reuses` separately for `module`, `class`,
`module_before_line` and `class_before_line`, omitting unused groups.
The narrower `python_exports.walks` counts only requests instrumented by
the import resolver.

A single export index retains at most 64 results across the module and
its classes. Each class uses its exact syntax node. The same source name
in a different class or at a different cutoff requires its own ordered
resolution. A cutoff can preserve an ambiguous result with different
targets from the full lookup. Wildcard scopes and unknown results bypass
retention. Caller qualification, package conflicts and live source checks
still apply on hits.

`receiver_lookups` counts searches for the method containing a `self` or
`cls` call through this index. `receiver_index_hits` counts searches that
could use the existing wildcard-free name index. `receiver_statements`
counts candidate statements inspected and `receiver_skipped` counts
unrelated statements excluded before checking method occurrences.
Their sum is the number of statements a full class scan would visit
across those searches. Duplicate declarations still require exact
occurrence and binding checks.

The observer holds weak syntax references for at most 32,768 entry keys
and 4,096 query keys. Missing scopes, additional distinct keys and query
names over 512 characters contribute to `unclassified` or
`unclassified_queries`. Known keys remain comparable. Keys are discarded
on exit. Only counts appear in the report. None can authorize reuse.

If revalidation fails, both validation and fresh analysis can appear.
`targets_reused` and `overlap_reused` describe the derived results actually
used. `overlap_reused` is null when overlap was off. Reuse requires current
source checks. A warm index alone does not establish a warm profile. Use
one live CodeMap to observe reuse across requests.

`source_reads` measures the shared source-member reader within that attempt.
Hits recheck current admission and revision. Misses include unsuccessful
reads. Admission rejections count successful reads that exceeded memo
capacity. Retained members and bytes describe the memo before disposal.
Its time overlaps the phases above. `store_reads` counts instrumented store
operations, which can include batched lookups. Neither measure is a total
of all filesystem probes or SQL statements.

For file-row costs, inspect `accepted_read.store_reads` on a first request
and a repeat in the same CodeMap. A missing counter means the operation
was not recorded. Count each SQL statement in just one of these categories.

| Counter | Unit |
| --- | --- |
| `store_file_row` | Direct full-row lookups |
| `store_file_row_batches` | Full-row batch queries, up to 500 paths each |
| `store_file_reuse_batches` | Compact batch queries for revision checks, up to 500 paths each |

`store_singleton_file_batches` is the subset of both batch counters that
bound only one path. Add it to `store_file_row` to count all single-path
queries in those categories. The existing `store_file_rows` counts method
calls, which can issue multiple queries.

`store_reconciliation_reuse` and `store_reconciliation_point_read` count
revision checks served from a retained row or requiring a lookup. Those
lookups are already counted above. Every check still tests live repository
admission and the applicable source, digest and parser conditions.

`accepted_read.reconciliation` covers single-member checks across the
accepted read, including export validation and other source checks. It
excludes synchronization and the initial SQLite row lookup. The table
displays milliseconds. These times overlap the enclosing navigation and
export timers and cannot be added to them.

| Field | What it measures |
| --- | --- |
| `checks` | Completed admission checks, including unavailable members |
| `digests` | Completed digest lookups for admitted, indexable members |
| `admission_seconds` | Policy, parent markers, symlink checks and leaf qualification |
| `digest_seconds` | Live workspace resolution and member digest lookup, including any rehash |
| `artifact_seconds` | Parser signature, artifact address and module name preparation |

Each timer counts seconds for completed work in that step. A member can
fail admission before the digest step. These counts do not measure unique
paths or prove that any particular member is current.

First-time target measurement shares compact index inputs within a
read-only SQLite snapshot. It retains at most 1,024 matching rows across
selected targets, visible bounded references and indirect imports. A
missing row stays unretained. Overflow falls back to individual queries
without changing the reference or overlap bounds. The snapshot closes
before source reconciliation and the enclosing generation check. No row
or freshness result from that snapshot survives into the next request.

For the total visible-symbol SQL statement count, add single searches,
path-scoped owner batches and repository-wide name batches. For logical
requests, add single searches, batched owners, consumed prefetched results
and reuse hits. The other counters describe subsets or attempted work.

| Counter in `accepted_read.store_reads` | Unit |
| --- | --- |
| `store_visible_symbol_candidates` | All single-search SQL statements |
| `store_visible_symbol_global` | Repository-wide single searches |
| `store_visible_symbol_scoped` | Path-scoped single searches |
| `store_visible_symbol_single_owner` | Path-scoped searches for one uncached receiver owner, included in scoped singles |
| `store_visible_symbol_candidate_batches` | SQL statements for two to eight uncached owners in one path |
| `store_visible_symbol_batched_owners` | Distinct names looked up in each owner batch, summed over batches |
| `store_visible_symbol_name_batches` | Repository-wide SQL statements for two to eight names |
| `store_visible_symbol_batched_names` | Names submitted in repository-wide batches, including bypassed batches |
| `store_visible_symbol_prefetched` | First uses of prefetched name results, including empty results |
| `store_visible_symbol_batch_bypass` | Name batches discarded on reaching the row or text budget |
| `store_visible_symbol_candidate_reuse` | Repeated searches answered from the same SQLite snapshot |
| `store_visible_symbol_candidate_bypass` | Individual results that exceeded the retention budget |

During an active reconciliation snapshot, outgoing calls can share a query
for the spellings in the selected call prefix. This includes both qualified
calls such as `client.save()` and bare calls such as `save()`. Preloading
reads only the index. Bare calls still resolve imports in their original
order. For `from lib import save as publish`, a call to `publish()` may
prefetch `publish` and then search for `save` after live resolution.
The unused spelling can therefore contribute to submitted names without
contributing to first uses.

`accepted_read.call_candidates` counts candidate searches by direction
(`incoming` or `outgoing`) and call form. `qualified` uses the last
component of a dotted target. `bare` uses the original spelling, including
imports whose spelling stays the same. `redirected` means live resolution
selected a different name. Each row partitions these searches into
`single` SQL statements, `prefetched` first uses and `reuse` hits. These
are counts of lookups, independent of how many candidates matched.

Each name keeps its own ordered 65-row limit, including the
lookahead for ambiguity. If a batch exceeds the remaining budget, none of
its rows are retained and ordinary lookups still run. The
`target_work.candidate_batches` phase measures preparation within the
graph walk, including checks that find no eligible batch.

During first-time target measurement, a search can reuse only the exact
spelling, path scope and limit. Each caller receives independent rows in
query order. The 65th row still signals that the 64-candidate search is
bounded. An empty probe says only what that query returned. Call sites
still qualify imports, ambiguity and source freshness independently.
For Python receiver checks, each owner in a batch has its own two-row
limit. A repeated declaration can prevent a unique match even when a
different owner in the batch has no candidates. Only one exact function
with a matching call location can supply a span. Cached results and
singleton misses follow the same rules. A warm request reusing measured
targets can omit these counters.

### How much time do symbol searches spend in SQLite?

`diagnostics.accepted_read.symbol_sql` measures wall time inside the Python
SQLite adapter for visible symbol lookups in the accepted navigation read.
The table reports milliseconds. JSON reports seconds. These costs are
already included in the enclosing navigation work.

| Field | Observation |
| --- | --- |
| `statements` | Calls to SQLite `execute` |
| `searches` | Logical searches submitted, including every name in a batch |
| `rows` | Rows fetched, including ambiguity lookahead and rows later discarded |
| `execute_seconds` | Statement execution, including binding, preparation when needed and initial stepping |
| `fetch_seconds` | Fetching results and creating SQLite row objects |
| `seconds` | Sum of execution and fetch time |

`owner_single` covers one uncached receiver owner on a path. Its `groups`
counts caller searches with at least one such statement. `largest_group`
is the maximum number of those statements for a single caller search.
`owner_batch` covers multiple owners on one path. `global_single` and
`name_batch` cover repository-wide searches. `scoped_single` covers
other path-scoped searches, and `path_lookup` includes short names at
a path. Categories without statements are omitted.

The clock excludes cache hits, SQL construction, Python dictionary
conversion, grouping, retention and live source checks. It includes
adapter overhead and any waits inside SQLite. Streaming queries stop
timing between fetches, including when a budget ends the stream early.
No SQL, file paths or symbol names are retained. The observer never
executes a comparison query. A lower statement count alone cannot show
that a batch reduced latency.

**Observer scope (OBSERVER).** RepositoryStructure combines RepositoryIndex
publication costs with DecisionScope phase totals and source reuse counters.
The report is request-local and descriptive. It carries no source bytes,
paths or per-symbol traces in the diagnostic section. It adds no freshness,
absence, ranking, scheduling or certification authority. Consumers own
comparisons, retention and any performance thresholds.

### Find overlap across files

```bash
hashmarks navigation-profile --path src --overlap --table
```

Set `overlap=True` in Python or `"overlap": true` over MCP. The default profile
skips this scan. With automatic selection, the scan uses the source-visible
parsed files under the requested path, including settings-only Python files.
The target limit still controls the detailed one-hop rows. With explicit
targets the scan covers the files containing those targets, subject to the
same file and byte bounds. For example, two
entry points can identify files to compare even if their helper names differ.

- **Names.** File stems and indexed class, function and method names accumulate
  groups separately. Two common terms can match `loadInvoice` with
  `load_invoice_batch`. Each name contributes up to six sorted terms.
  Single-term names use case-insensitive spelling, with a five-character
  minimum and double-underscore names excluded.
- **Python bodies.** Groups share statement syntax after removing leading
  docstrings, formatting and location information. The comparison covers
  multiple statements or a substantial single statement, and at most 512
  syntax nodes per body. This includes long single-return predicates that
  the old two-statement minimum omitted. Trivial returns remain excluded.
  A shared body can still use different globals, imports, decorators or parameters.
- **Python body shapes.** `python_body_shapes` compares bounded body syntax
  using an explicit `syntax` mode. `identifier-and-literal-normalized`
  consistently renames ordered parameters and simple local bindings and
  normalizes numeric/text literal values. Operators, external names, attribute
  names, call keywords and literal types remain distinct. Bodies containing
  comprehensions or generator expressions can use `literal-normalized`.
  This mode normalizes literals while preserving each identifier as stored
  in the Python AST. Python can normalize Unicode identifiers during parsing.
  The mode makes no correspondence claim about local or parameter bindings,
  even when two names have the same spelling. Different modes cannot share a
  group. Groups expose whether identifier spellings and literal values
  differ, without publishing those values or their fingerprints. Exact-only
  groups remain in `python_bodies`. Every shape group reports
  `semantic_equivalence=not-established`. Matching structure does not prove
  equivalent math, policy, units, side effects or errors.
  Defaults, annotations and decorators on the enclosing function are outside
  this comparison. An annotated assignment inside the body remains part of its
  syntax. In the identifier-and-literal mode, reassigning an ordered parameter
  remains distinct from creating a new local. A local's position is independent
  of unused trailing parameters. Identifier variation covers spellings in the
  body. In both modes, duplicate parameter names, nested declarations, lambdas,
  imports, global/nonlocal declarations, pattern matching and type aliases still
  withhold shape evidence. Parameter and body-node bounds apply to both modes.
  Template strings retain expression text and are compared only as exact
  syntax. If only shape observation fails, an available exact comparison survives.
  Both the packet and table report shape exclusions by reason. They do not
  prove that no similar implementation exists.
- **Python defaults.** Function parameter defaults, annotated module or
  class fields and uppercase assignments group by case-folded name.
  Each direct uppercase name in `FIRST = SECOND = 3` contributes a site.
  Unpacking does not assign the whole expression to each name.
  Module and class suites include assignments inside branches, loops,
  exception handlers, context managers and match cases. Both arms can
  contribute even when only one could execute. The comparison describes
  written syntax and makes no claim about the effective value. A class
  assignment redirected by `global` belongs to the module. Function-local
  and `nonlocal` assignments do not supply class fields.
  The output distinguishes matching constants, different constants and
  unevaluated expressions. A site identifies a parameter, class member or
  module assignment, with the enclosing qualified name when present. The
  observation withholds default values and body hashes.
  Check the actual consumer before consolidating settings. A batch command
  and an interactive endpoint can intentionally use different limits.

| Preview | Groups per family | Sites per group |
| --- | ---: | ---: |
| Default | 8 | 4 |
| Wide | 32 | 8 |

A wide preview shows more of the same observations. It preserves the file
sample, byte limits, group membership and uncertainty. To compare more files,
change `overlap_file_limit` instead. Keep the same preview mode when following
a cursor.

A live CodeMap can reuse one bounded comparison across preview modes and
file limits when the ordered sample, eligible count and first unscanned
path are unchanged. Reuse requires current source checks for every sampled
member and matching generation, repository, policy, provider and parser
identities. Skipped samples are never retained. A different selection,
file limit or preview gets a new cursor binding. Complete one-page results
can reuse derived groups without creating a cursor. The same group, site
and byte caps apply. Failed validation forces a new observation. Each response has independent metadata and preview
rows, so editing one page cannot change another.

### Public reuse by other consumers

Read an existing profile through the public functions in `hashmarks`.
The [runnable example](../../examples/navigation_profile.py) lists the
selected targets and shows up to two pages of repeated Python defaults.

```python
from hashmarks import (
    CodeMap,
    navigation_target_evidence,
    overlap_evidence_page,
    overlap_evidence_pages,
)

with CodeMap(".") as repository:
    profile = repository.structure.navigation_profile
    packet = profile(path="src", overlap=True, overlap_preview="wide")
    targets = navigation_target_evidence(packet)
    for row in targets.targets:
        print(row["target"], row["dimensions"])
    for page in overlap_evidence_pages(packet):
        print(page.family, page.observed_groups)

    defaults = overlap_evidence_page(packet, "python_defaults")
    for group in defaults.groups:
        print(group["key"], group["site_count"])
    if defaults.next_group_cursor:
        following = profile(
            path="src",
            overlap=True,
            overlap_preview="wide",
            overlap_cursor=defaults.next_group_cursor,
        )
        print(overlap_evidence_page(following, defaults.family).group_records())
```

`navigation_target_evidence(packet)` returns a `NavigationTargetEvidence`
view with selection, coverage, summary, freshness and the packet's measurement
`bounds`. Call
`.target("src/orders.py::total")` for one selected row or `.target_records()`
for copies of all selected rows. Pass `path` and/or `limit` to check an
automatic selection, or `targets` to check an ordered explicit selection.
The reader checks the supplied selectors and reported counts using the
producer's selection rules. It cannot establish current repository contents.

`locality_evidence(packet)` reads a structural-locality packet and returns
a detached `LocalityEvidence` view. Use `.target_node()` for the root and
`.node(symbol_id)` for a measured symbol. The view retains measurement
bounds, unresolved calls, external or unindexed calls and original freshness.
A missing node means only that the packet did not include that symbol.

`overlap_evidence_pages(packet)` returns a `NavigationOverlapEvidencePage`
for each family in `hashmarks.OVERLAP_EVIDENCE_FAMILIES` order.
`overlap_evidence_page(packet, family)` reads one family. Its
`next_group_cursor` and `site_cursor(group_index)` already include the prefix.
Use a zero-based group index from the current page. Either cursor can be
`None` when no further page of that kind is available.

Each page's `sample` retains reported file counts, range, skips, file-limit
status and syntax exclusions. Its `bounds` describe the scan and preview.
On the initial request `continuation` is `None`. On later requests it reports
the requested family and offsets on **every** page. Other families show
totals only, so an empty list of groups there does not mean zero matches.
The last site on a page can still belong to a partial file sample.

The helpers copy the disclosed rows and carry the original observation's
identities, bounds and freshness. They perform no repository reads. Call
`navigation_profile` to check current source. A bounded comparison always
retains `negative_evidence_admissible=False`.

### Choose the file sample

The scan defaults to 256 files in path order and up to 8 MiB of source.
An explicit `--overlap-file-limit` (Python/MCP: `overlap_file_limit`) can
change the file bound to an integer from 1 through 4096. It requires overlap
to be enabled; it does not change the byte, body, target or preview bounds.
For example, compare up to 1024 eligible source files in one observation:

```bash
hashmarks navigation-profile --overlap --overlap-file-limit 1024 --table
```

The resolved bound appears in `bounds.overlap_file_limit` and the overlap
observation's `bounds.files`, and participates in the measurement and cursor
identities. This compares early and late files within the same admitted sample;
fetching further group or site previews cannot recover files outside that sample.
Non-Python files with indexed functions, methods or classes contribute names. Java type declarations and SQL objects can also contribute names. Each group spans multiple files.
The response reports the first and last paths sampled, skip reasons, body
limits and the groups and sites within the requested preview. The table
shows shared terms, setting keys and the number of sites omitted by each
preview. The range includes skipped paths. For files beyond the scan, increase
the explicit file bound, narrow the directory, or pass up to 16 explicit targets
from the files to compare.
This produces a new sample and can change the groups. Increasing the target
limit does not widen the scan. A larger file bound still cannot establish
complete observation when source reads are skipped or the byte bound is reached.
A match supplies inspection locations. It cannot prove behavioral equivalence
or establish how difficult a task is for a particular reader.

Overlap skips an indexed path if source lookup would change its spelling.
On POSIX, the literal filename `pkg\entry.py` and the nested path
`pkg/entry.py` can name different files. The former counts toward the file
limit with skip reason `noncanonical-source-path`. It consumes no source
bytes and contributes no sites.

Body sites retain their lexical `qualname`, including methods and nested
functions. Use the optional `target` field directly with `structural-locality`
to inspect the observed declaration. A later definition of `run` may have the
indexed target `src/module.py::run@L12` even though its lexical name is `run`.
The observer supplies a target only when the name and span match one indexed
callable and the selector preserves the exact path and occurrence. Otherwise
the table labels the site as syntax only. Constructing a selector from the
lexical name could lead to a different definition.

The observer checks occurrence labels against source order, including earlier
declarations inside conditional suites. A class or an indexed module binding
can already occupy a bare name. If a provider omits that first declaration
or swaps the labels of two bodies, the later body cannot inherit the first
declaration's selector. Its line and syntax remain available for inspection.

**Observer extension (OBSERVER).** The observed fact is bounded Python syntax
correspondence and its identifier/literal variation. The authority is the
existing revision-qualified source observer and Python AST owner. Coverage,
source read failures, syntax bounds, source visibility and explicit freshness
remain independent. The existing navigation overlap/projection owners expose
the observations; no persistent semantic graph or second source index is added.
Choosing a shared implementation, defining domain consumers, proving behavioral
equivalence and applying a refactor remain consumer responsibilities.

Indexed symbol-name sites require positive ordered raw integer spans within the
observed source's coordinate extent. Invalid spans contribute to
`invalid_symbol_span_count` instead of becoming inspection locations. The table
reports a positive count separately from skipped files. Independently
valid file names, Python bodies and defaults from the same file remain observable;
symbol rejection does not classify the entire file as skipped.

### Continue a bounded overlap preview

The CLI and MCP return a shared `overlap.cursor_prefix`. Append a family's
`next_cursor` to see more groups or a group's `next_sites_cursor` to see more
sites. Join the two parts directly, without a separator. Keep the same path,
limit or explicit target list, file bound and preview mode.

This shell example uses `jq` to request the next page of Python defaults
when more than 32 groups were observed. Run it at a repository root with a
`src` directory.

```bash
first=$(hashmarks navigation-profile --path src --overlap --overlap-preview wide)
cursor=$(printf '%s\n' "$first" | jq -r '
  .overlap | select(.python_defaults.next_cursor) |
  .cursor_prefix + .python_defaults.next_cursor')
if [ -n "$cursor" ]; then
  hashmarks navigation-profile --path src --overlap --overlap-preview wide \
    --overlap-cursor "$cursor"
fi
```

For MCP, call `navigation_profile` with these arguments.

```json
{"path": "src", "overlap": true, "overlap_preview": "wide"}
```

When the defaults family has a next page, call the same tool again.
Replace `TOKEN` with the joined cursor from the first response.

```json
{"path": "src", "overlap": true, "overlap_preview": "wide", "overlap_cursor": "TOKEN"}
```

Each request revalidates the bounded sample's source bytes. For a partial
sample, the cursor also binds each skipped position and its reason. Swapping
two failures can invalidate a cursor even when the totals and visible groups
are identical. Skipped names remain outside the public skip summary. Compatible
observations may reuse derived groups in memory without rescanning their ASTs.
A change to the repository,
policy, provider, canonical parser signature, scope, scan bound or observed groups can
invalidate the cursor. Python's signature includes its interpreter identity;
TypeScript and TSX retain distinct grammar qualification. In
that case start again without a cursor. Only the requested family or group
has preview rows on a continuation. Other families retain their totals.
`bounds.overlap_continuation` gives zero-based offsets. No cursor extends
the file, byte or body bounds. An omitted cursor means only that this page
has no further continuation of that kind.

## Additional Python observations

`CodeMap.structure.absence(prefix, kind="definition", value="run")` checks
an exact indexed Python symbol name under a file or directory. Use
`kind="import"` for an exact indexed import target. For example,
`from pkg import item` contributes `pkg.item`. These queries describe
source-visible Python records in one synchronized generation. They cannot
establish runtime bindings or absence outside that index.

- A positive count with `qualified=False` is a lower bound.
- `present=False` requires a nonempty qualified scope. Failed parses,
  skipped files, discovery warnings, stale observations or a custom
  provider prevent a negative claim. An unqualified zero returns
  `present=None` and `count=None`.
- Check the returned scope, repository identity and freshness before
  comparing results. Live filesystem freshness can remain unknown.

`CodeMap.structure.noncode_verifiers("docs/guide.md")` nominates nearby
Python test paths for a source-visible indexed text member outside scripts.
It checks the containing directory and up to two parents, including
their `tests/` subtrees. Candidates must be parsed, source-visible
`test_*.py` members with a test role. Up to 32 rows are shown by distance
then path. Each includes the number omitted. Proximity cannot establish
impact, ownership, test sufficiency or absence of tests.

## What the packet owns

A `hashmarks.structural-locality.v1` packet binds:

- the exact `path::qualname` target;
- the synchronized repository fingerprint;
- the exact target source identity;
- the measurement configuration identity;
- canonical parser provenance, including the Python runtime and configured
  native grammar signatures;
- bounded reachable symbols and static call edges;
- exact observed caller evidence when the indexed target resolves unambiguously; this is a conservative lower bound, not a proof that no aliased or dynamically bound callers exist;
- unresolved call/caller candidates when exact resolution is not possible;
- syntactic forwarding-only classification where Hashmarks has a supported parser;
- file fan-out, symbol count, navigation depth, context-line closure and cross-file reach;
- structurally related verifier paths;
- freshness, bounds, provider version and one evidence identity.

Hashmarks does **not** infer that a helper is a good abstraction, that a wrapper is justified, that a responsibility should be split, or that the caller should edit anything.

## Fresh measurement

The CLI/API performs an explicit CodeMap sync by default before producing
structural locality or a navigation profile. `freshness.basis = "explicit-sync"`
records the attempted sync. `freshness.state = "current"` with reason
`generation-bound-full-sync` requires that the full sync had no skipped
inputs, its generation matches the measured generation, and the observer
has not reported a change. A skipped input or an intervening publication
leaves this proof unknown; an observed change remains stale. Incomplete
sync is not a reason to discard independent positive observations, but it
cannot establish currentness of the entire synchronized cut.

This explicit, request-local measurement is distinct from live repository
continuity. `find` reports the latter through the existing observer status,
not the fact that an earlier locality request synchronized the map. A
locality/profile response may therefore be current while `find` on the same
generation remains unknown. The latter preserves its absence and uniqueness
qualifiers and names the missing proof in `freshness_evidence_needed`.
Without a complete generation-bound identity observation, the existing
`hashmarks map watch` process can supply a qualified live watcher
observation for the same workspace and state directory. A one-off sync or a
source-local observation alone does not establish that continuity. Neither
freshness basis establishes semantic call coverage.

Python call resolution can depend on files outside the measured declaration
spans. The first syntax read of each such file checks current readability,
including on another request in a caller-held read session. A retained
navigation target measurement requires the same qualified source bytes and
grammar for all its Python call inputs, including aliases, re-exports and
unresolved candidates. A failed, conflicting or noncanonical input prevents
retention. The existing limit of 64 measured files and a separate limit of
512 distinct call inputs bound reuse. Exceeding either limit still permits
the ordinary measurement. Checking a caller adds no declaration lines to the
displayed context.

The Python API may request `refresh=False` for diagnostic use. Such a packet retains the ordinary observer freshness state and may be `unknown` or `stale`. Consumers that need architectural authority should fail closed on non-current evidence.

Python forwarding classification uses the same admitted bytes as the
declaration measurement. One traversal records forwarding facts by declaration
line and name for this read. The parser cache can evict the syntax tree
without losing these facts. A concurrent edit cannot replace the forwarding
fact while retaining the admitted source identity. Unavailable source, a
parse failure or a duplicate declaration location leaves forwarding unknown.
This guarantee is specific to the forwarding measurement.

## Ambiguity

Structural-locality evidence deliberately prefers incompleteness to a false exact edge.

For a static call such as `helper(...)`, Hashmarks resolves the target only when the indexed repository evidence identifies one unambiguous symbol. If two repository symbols can satisfy the same short identity, the edge is emitted in `unresolved_calls` with candidate symbol IDs and is **not** counted as exact reuse, exact ownership, or exact navigation closure.

The same rule applies to caller evidence. A candidate caller that cannot be proven to target the selected symbol remains unresolved. `exact_caller_count` is therefore safe as positive evidence (for example, two exact callers prove at least two callers) but must not be interpreted as global caller-set completeness or as proof that a symbol is single-use.

Each Python call keeps its indexed lexical source. Calls inside a nested function
or method belong to that declaration, and do not become direct calls of its
enclosing function. Decorator, default and class-base expressions belong to the
surrounding definition scope; they are not calls made by the declared body.
For a wrapped call, the edge points to the line spelling the callee name. A
multiline dotted call points to its final attribute. Forward edges, reverse
callers and verifier witnesses share that location. Import edges point to the
start of the individual imported name, including each entry in a grouped import.

Python file impact (`affected` and `tests`) expands a relative import against
the importing member's indexed package, including configured source roots
and package initializers. Forward dependency paths and reverse levels use
the longest module prefix with a unique repository owner. A collision at
that prefix leaves the owner unresolved. A relative import from a top-level
script, or above its top-level package, has no qualified repository path.
The indexed reverse traversal reads relative imports once for each top-level
package it enters and reuses them across depth levels in that request.
When admitted JavaScript/TypeScript relative imports can contribute to the
graph, Python roots use the existing full-graph traversal and its reuse owner.
This preserves script consumers at any allowed depth. Python-only repositories,
external-only script imports and denied script sources retain the Python
shortcut; the guard observes indexed edges without resolving another graph.
When a header calls the name its declaration will publish, the final file
binding cannot prove that earlier call's target. Such calls remain unresolved;
ordinary body recursion and parameter names do not change that boundary.
The per-symbol call limit applies after selecting that source's own calls.
Repeated Python declarations retain separate outgoing calls, imports and type
references. A later occurrence such as `Codec.encode@L6` can appear as the
exact caller of a helper. The preceding overload stub keeps its own evidence,
and resolving a call *to* a repeated name still requires a unique target.
Nested declarations keep the indexed occurrence of their direct lexical parent.
For example, if a second `Codec` starts on line 12, its methods have
`Codec@L12` as their parent. Each method retains its own locator, and dotted-name
lookup still lists each occurrence. Task evidence for a class or function uses that parent key
to describe the declarations in the selected body.

For a bare `helper()` inside a function that defines its own `helper`, the
source binding at the call site can establish the nested declaration as an
exact callee and the enclosing function as its caller. This requires a
preceding, unconditional, undecorated declaration in the same function scope.
Reassignment, a competing binding, and calls before the declaration preserve
uncertainty. Passing the helper as a value supplies no call edge.
Passing a callback to a task group does not establish an invocation edge, and
two observed direct edges do not establish a transitive shortcut or runtime path.

Import qualification uses the exact callable's lexical scope, including enclosing
function bindings. Another class's same-named method or an unrelated nested body
cannot shadow that import. Actual argument, assignment, function, class and
closure bindings preserve unresolved identity; duplicate declarations in the
same qualified scope also remain unresolved.
Python outlines identify functions declared in a class as methods and functions
declared inside another function as functions, retaining their lexical qualified names.
A bare call can refer to a module function even when a nested helper or class
method shares its name. Module-level calls and definition headers require the
supporting binding to occur on an earlier line. A same-line call retains
uncertainty at the index's line precision.
An immediately executed class body can explicitly write a module name through
`global`; those writes also prevent exact import qualification. Ordinary class
attributes and writes inside deferred function or method bodies do not escape
their own scope merely because a class is constructed.
Module lookups lose exact identity when the source has a dynamic namespace
write. A separately bound function-local import keeps its own scope.
Writes through an imported namespace, including `vars(module)` or
`module.__dict__`, qualify both ordinary member calls and direct
`from`-import calls. A write to an unrelated sibling property or a shadowing
parameter cannot by itself withdraw the original caller.
A direct assignment such as `data = {}` inside an `if` or `else` arm can
establish that a subsequent `data[key] = value` in the same arm writes to a
local dictionary. The name must remain bound to that dictionary through the
whole statement, including any loop iterations. This observation does not
carry across the branch join, qualify a deferred read or establish the
identity of another alias.
Names declared `global` in a class cannot establish exact class-member or nested
class identity. Escaped module writes do not overwrite another class's namespace.

Structured, compact and text presentation preserve the complete, already bounded
`nodes`, `edges`, `unresolved_calls` and `external_or_unindexed_calls` collections.
Each collection is one finding: `details` is its native array, `source_refs`
identifies that array in the native packet, and `native_item_count` gives its
member count. Append an array index to that reference to locate a member.
The family's observed/omitted finding counts count collections for these kinds;
they do not count call edges. This removes repeated per-edge metadata without
applying another display cutoff to admitted segments or gaps. Other presentation
sections retain their existing bounds. Native traversal bounds, source qualifiers
and unresolved identity continue to define the observation scope. An empty
observed collection does not establish repository-wide or runtime absence.

Each Python node discloses up to 512 UTF-8 bytes of its indexed signature. A
longer signature has `signature: null`, a UTF-8 prefix in `signature_preview`,
and `signature_truncated: true`. Its `symbol_id` and line span locate the
declaration for an explicit source read. The node's identities still bind
the member revision, including changes beyond the displayed prefix.

For Python class methods, `self.member(...)` and `cls.member(...)` may be promoted to an exact call only when the containing method/class is statically known and the member has one unambiguous owner through the local/import-resolved class inheritance graph. Competing inherited owners, unsupported/dynamic bases, or receiver shapes other than proven `self`/`cls` remain unresolved or external evidence rather than being guessed.

A named base must qualify at the class header. A nested header looks in its
enclosing class namespace before the module, and a later redefinition leaves
the earlier base uncertain. A renamed import retains its underlying class
declaration. Two inheritance paths reaching that declaration contribute one
owner to the caller evidence.
An explicit module import can qualify a dotted base such as `model.Worker`.
The observed import must establish the receiver module. A bare package import
cannot establish that a submodule was loaded. Unambiguous assignment aliases
to imported classes or module-level class declarations retain that origin.

The source binding of a method decorator qualifies its receiver. A single
unshadowed `classmethod` or an explicit alias can qualify `cls`, and an
ordinary method or a qualified `property` getter can qualify `self`. A
`staticmethod` takes its arguments from the caller. Custom or stacked
decorators leave receiver identity uncertain, including a custom attribute
whose final name happens to be `classmethod`.

A `self.member()` or `cls.member()` call also requires a qualified member
reference on the method's receiver parameter at that call site. An observed
assignment through that receiver or its alias can invalidate the member
binding. This includes qualified aliases of the builtin `setattr` and
`delattr` and calls to `object.__setattr__` or `object.__delattr__`. In plain
and async methods, a bound `__setattr__` or `__delattr__` on the instance,
its alias or a qualified `super()` receiver can also invalidate the named
member. This describes a possible mutation, without choosing a runtime setter.
An unrelated receiver with the same spelling does not establish a write. The
call remains visible in `unresolved_calls`; an exact caller
is reported only when the class declaration and the receiver evidence agree.
A source-visible write or deletion on the named class also makes that member
uncertain, including lookup through an inherited base. The same rule applies
when the caller's source writes to a qualified imported class through an alias.
For inherited lookup through a re-exported base, this includes every admitted
import witness from the facade to the defining class. The existing canonical
module qualifier compares relative and absolute spellings before accepting
that member. Each re-exporting file can itself write the requested member.
The lookup retains the caller and all witnessed class spellings across
intermediate base declarations. A caller patch to `Base.helper` can therefore
invalidate an inherited call through `Middle(Base)`, including when the caller
imports `Middle` through a facade. A real override stops that branch before
looking up the ancestor. Sibling writes and shadowed parameters leave the
requested member's identity intact.
The declaration remains readable and the observer does not select a replacement.
For an instance call, a write to the member on the first parameter of a
qualified, undecorated `__init__` can shadow the class method on the instance.
This includes inherited initializer candidates. Competing initializers retain
the observed write without choosing a runtime method order. A directly
qualified `super().__init__()`, `super(CurrentClass, self).__init__()` or
`super(__class__, self).__init__()` also keeps base initializer writes in
scope. An explicit local binding can shadow the implicit class cell.
An unresolved explicit delegation, conditional initializer, assigned
initializer or mutation of the class's `__init__` leaves instance calls
uncertain. An external base alone does not establish a write to an
independently declared subclass method.
The initializer walk retains canonical caller and publishing-source witnesses
through relative imports, facades and intermediate bases. A witnessed write or
deletion of an inherited `__init__` withdraws instance-call certainty even when
the base did not originally declare that initializer. A nondelegating local
initializer stops its ancestor branch; sibling-property writes and qualified
class receivers keep their independent member evidence.
The unshadowed builtin `object` contributes no instance writes.
A direct `Base.__init__(self)`
must match a declared base and the initializer's instance parameter. It
contributes writes only from that base's initializer chain. A keyword can
identify the instance when the local base declares that first parameter as
keyword-capable. Calls through the
class name or a qualified `cls` retain their separate class-member evidence.

For the target member, ordinary methods and qualified static or class methods
can identify a direct callable declaration. With `self.prop()`, the call uses
the value returned by the property. That call stays unresolved, as does a call
through a custom or stacked method decorator.

A decorator on a module-level function or class can also replace the published callable.
Local calls, import aliases and module-qualified calls retain the authored
declaration as a candidate. Its source and import evidence remain available.
Member calls through a class name or inherited base require each class on the
lookup path to have an unwrapped declaration. Methods authored inside a
decorated class still retain their source-local calls to independent functions.

A direct call to a top-level class can still identify its authored declaration
when the sole decorator binds to the absolute import `dataclasses.dataclass`.
This includes qualified aliases and literal Boolean options such as
`@dataclass(frozen=True)`. The observer checks the current repository for a
competing module and checks the defining file, caller and re-export chain for
writes to the decorator. A competing or ambiguous module, an uncertain writer
for that member, or an exhausted binding search leaves the call unresolved.

The [standard decorator](https://docs.python.org/3/library/dataclasses.html#dataclasses.dataclass)
can return a replacement class with `slots=True`. This form, stacked decorators,
positional arguments, expanded or dynamic options and unsupported keywords
remain unresolved. Constructor evidence applies only to the class declaration.
It supplies no generated initializer, method, field or inherited target and
does not establish that the call succeeds at runtime.

## Forwarding-only syntax

For supported Python symbols, Hashmarks reports whether the function body is syntactically just one call/return-call after an optional docstring. This is a structural observation only.

A forwarding-only function may still be required by an external compatibility or protocol contract. Whether that cost is justified belongs to the consumer.

## Delta

Two packets measured with the same target, qualified parser configuration and
measurement bounds can be compared with:

```bash
hashmarks structural-locality-delta --before before.json --after after.json
```

The `hashmarks.structural-locality-delta.v1` result reports:

- introduced and removed symbol IDs;
- dimension deltas;
- verifier-path additions/removals;
- exact before/after evidence and repository identities;
- comparability/incomparability reasons.

Each endpoint must list its observed verifier paths explicitly, including an
empty list when its verifier count is zero. Paths must be distinct, canonical
repository-relative strings. If `verification_path_reasons` is present, it
must have one entry per path. Every node must likewise carry a distinct,
nonblank symbol ID. The two inventories must match the integer counts in
`dimensions.verifier_file_count` and `dimensions.symbol_count`.

An inconsistent inventory makes the result incomparable. For example, an
omitted verifier list in the second packet yields `after-verifier-inventory`.
The affected additions and removals are empty and its count delta is withheld.
Other measurements remain available for diagnosis. Consumer projections
may describe an observed change only when the endpoints are comparable.

Dimension maps must be nonempty and contain matching string-named counter
fields. Each endpoint counter must be a genuine nonnegative integer; booleans,
numeric strings and floats do not qualify. An invalid or missing counter
withholds its difference while independently qualified differences remain
available for diagnosis, including valid negative differences and matching
additional fields. Symbol and verifier counts retain their inventory owner's
qualification reasons; malformed remaining counters or map/key shapes add
`dimensions`. Retained diagnostics do not establish an observed change when
the endpoints are incomparable.

A comparison requires a named target, a producer version, matching qualified
implementation identities and distinct repository digests. A current label
cannot override a stale observation. Explicit synchronization can establish
currentness without a daemon only with the recorded `generation-bound-full-sync`
qualification. An older explicit-sync label without that proof cannot establish
comparability, even if its content digest is valid. An observer-status read
requires a known non-stale result.

Changed parser provenance makes the endpoints incomparable. Missing, malformed
or unbound parser provenance also fails qualification, including older v1
packets that did not record it. Reobserve both endpoints with the same parser
configuration before interpreting a dimension difference as a repository change.
Evidence digests prove packet consistency; they do not supply missing parser
qualification.

The [generic qualification evidence](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-provenance.json)
retains the Python 3.11/3.14 reproduction, its original false-comparability result,
the corrected result and the same-runtime control.

It intentionally contains no architectural score, recommendation, winner, edit instruction, or merge authority.

## Consumer split

The intended ownership boundary is:

```text
repository bytes
    |
    v
Hashmarks structural-locality facts
    |
    +--> external refactor methodology / agent economics
    |
    +--> repository-owned semantic contracts
```

Hashmarks owns what is structurally observable. A consumer such as agentsCookbook may combine those facts with repository-owned semantic evidence to decide whether new helpers, wrappers, shims, adapters, or modules actually earn their existence.


## Direct SCIP semantic relationship evidence

SCIP relationship kinds describe producer flags, independently of CodeMap's
static call/reference graph. In particular, `reference` represents SCIP
`is_reference`: inclusion of related symbols in reference searches. It does
not assert a source occurrence, call edge, or inverse repository relationship.
`implementation`, `type_definition`, and `definition` retain their explicit
SCIP flag meanings and original source-to-target direction. See the
[SCIP relationship protocol](https://github.com/scip-code/scip/blob/main/scip.proto).

For an exact target definition, `structural_locality` carries a bounded
`native_semantic_relationships` observation if an already imported, current
SCIP producer supplies matching `SymbolInformation.relationships`.

- A row retains the original source SCIP symbol, related symbol, exact
  provider-declared flag (`reference`, `implementation`, `type_definition`
  or `definition`), admitted definition location, producer, and source identity.
- Association with the CodeMap target requires matching admitted path,
  display name and definition start line. Otherwise Hashmarks does not guess
  a symbol-to-definition association.
- At most 64 flags per native definition and 128 definitions per path are
  considered. `truncated` is explicit. Relations are neither reversed nor
  transitively inferred, and they are never counted as proven callers.
- The default structural projection retains the import-time and current
  CodeMap revisions and conservatively reports producer source equivalence
  as unknown. Use the qualified relationship mode below for separately
  captured producer revisions, capabilities, and collection scope.
- Provider capability is reported separately from observed flags. Producer
  capability is not currently captured, so unobserved kinds remain
  `unknown-not-unsupported`. Coverage names the exact target-definition
  scope, provider freshness, definition/relationship limits, truncation, and
  candidate-search budget.
- Each target symbol is matched only against retained fresh definitions from
  the same SCIP producer. Unique and ambiguous CodeMap candidates are exposed;
  unresolved and budget-limited searches remain explicit, and an empty
  candidate set never proves absence.
- `negative_evidence_admissible` is always false: indexers may omit
  relationships, so an empty result is not evidence of absence.
- A structural-locality comparison reports added/removed **SCIP producer claims**
  only when the structural endpoints are comparable and both relation
  observations are untruncated with identical nonempty producer bindings. The
  MCP structured/compact/text projection exposes these changes as relationship
  findings while retaining the native delta. It is not evidence of causal
  change or complete Git history.

These are fields on the existing structural-locality evidence packet,
not a new MCP tool or general-purpose semantic knowledge graph. Hashmarks
does not launch or manage language servers for this feature. The data remains
in disposable CodeMap state with the same SCIP generation/freshness authority.

## Qualified direct relationship observations

```sh
hashmarks --workspace . structural-locality contract.py::Interface --result-mode relationships
hashmarks --workspace . structural-locality contract.py::Interface --result-mode relationships --supplied-observations captures.json
hashmarks structural-locality-delta --result-mode relationships --before before.json --after after.json
hashmarks structural-locality-delta --result-mode relationships --before before.json --after after.json --presentation text
```

Python uses `CodeMap.structure.locality(target, result_mode="relationships",
supplied_observations=[...])` and `semantic_relationship_delta(before, after)`.
MCP uses the same structural mode and `evidence_comparison(...,
result_mode="relationships")`. Existing structural and comparison tools own
these modes; no language-server process is started.

Relationship mode also accepts an exact `path::display_name` present only in
the native index, such as a TypeScript method that the lexical parser does not
index. The existing native-definition store must return exactly one admitted,
current definition for that path and name within its bounded read. Duplicate
method names, missing definitions, denied paths, and stale producers remain
unresolved. Hashmarks does not infer a qualified class/member name from SCIP
descriptors. This native lookup applies only to relationship observations;
default structural locality and edit ownership retain their existing owners.

`hashmarks.semantic-relationship-observation.v1` retains direct producer
claims mentioning the exact subject, including incoming SCIP claims in their
original direction and relationship-only records lacking a definition.
Incoming selection does not import the source's unrelated relationships or
infer an inverse, transitive relationship, or component. SCIP local symbol IDs
are scoped to their document. Producer identities remain provenance.

Each observation retains its producer/configuration/capture identities,
capability snapshot, declared collection state, freshness, source bindings,
claims, and accounting. Each claim retains producer symbol or supplied locator
identity, kind, direction, ranges/position encoding, candidate resolutions,
and independent source correspondence. Candidate uniqueness requires a current
indexed declaration, exact revision correspondence, a valid encoded character
boundary, and the declaration name at that position. Unknown encodings,
missing target snapshots, unsaved buffers that differ from disk, ambiguity,
and bounded searches remain unresolved. A unique candidate is locator
correspondence, not independent proof of the producer's semantic claim.

SCIP import accepts an optional `provenance` object (CLI `map import-scip
--provenance manifest.json`) with `configuration_identity`, `collection_state`,
`capabilities`, `source_revisions`, and `source_provenance`. Revisions use the
canonical member digest; manifest revision/provenance maps admit at most 32
members, sharing the existing member-claim bound. Embedded SCIP `Document.text` supplies a separately
labelled UTF-8 document-text digest when no explicit byte revision is supplied.
The hash observed during import never substitutes for a producer claim.
The manifest and orphan claims publish atomically with the existing native
producer snapshot and survive the existing CodeMap reopen path.

`hashmarks.semantic-relationship-delta.v1` retains both validated endpoints.
Qualified claim-set additions/removals require matching subject, repository
scope, observer, producer scope and configuration; complete, untruncated
collection; current producer freshness; and exact retained source
correspondence. Incompatible observations expose reasons and delivered-subset
changes while withholding qualified fact removals. Locator movement, source
bindings/document versions, capabilities, configuration, collection, and
candidate resolution are independent axes. Moving a qualified declaration
does not change its semantic claim identity. Unresolved LSP locators lack
stable declaration identity and retain locator-based identity explicitly.
These are producer-claim comparisons, never repository absence or causation.
Capture changes and all retained evidence variants sharing one fact identity
remain explicit; fact deduplication does not discard their differing locators,
basis, or declaration metadata.

Observation bounds are 32 producer observations, 128 claims per observation,
64 candidates per resolution, and 512 KiB per packet. Input captures are
bounded to 1 MiB in total and 32 snapshots per capture. The SCIP adapter also
retains its existing 64 flags per symbol bound. Counts, truncation, excluded
claims, omitted observations, and byte/count bound reasons remain explicit.
The compact task view returns eight claims, four candidates per resolution,
and four source bindings per observation with presentation omission counts.
Full details use the existing relationship mode. Presentation bounds never
alter qualification. Public validation recomputes content identities and
re-proves deltas from the retained endpoints.

### Supplied LSP captures

The CLI file is an object containing an `observations` array. Each entry has
this narrow capture shape (positions are zero-based):

```json
{
  "schema": "hashmarks.lsp-relationship-capture.v1",
  "producer": "language-server:version",
  "configuration_identity": "caller-owned-config-identity",
  "request": {
    "jsonrpc": "2.0", "id": 1, "method": "textDocument/implementation",
    "params": {
      "textDocument": {"uri": "file:///repo/contract.py"},
      "position": {"line": 0, "character": 6}
    }
  },
  "response": {"jsonrpc": "2.0", "id": 1, "result": []},
  "capabilities": {"implementationProvider": true},
  "position_encoding": "utf-16",
  "collection_state": "fresh-complete",
  "documents": {
    "contract.py": {
      "text": "class Interface:\n    pass\n",
      "revision_kind": "utf8-document-text",
      "text_encoding": "utf-8",
      "provenance": {
        "producer_session": "session:1", "document_lifetime": "open:1",
        "document_version": 3, "source_kind": "buffer",
        "binding_basis": "producer-snapshot"
      }
    }
  }
}
```

Accepted methods are `textDocument/implementation`,
`textDocument/typeDefinition`, and `textDocument/definition`. Results accept
LSP `Location`, `LocationLink`, arrays, or null; explicitly supplied
`partial_results` arrays and JSON-RPC errors are preserved. Implementation
direction is result-to-query; definition/type-definition direction is
query-to-result. An error cannot claim a fresh complete collection. A null
result without complete collection does not prove an empty semantic scope.
Snapshots accept `revision` instead of `text`; text is hashed and discarded
after normalization, while its revision and producer provenance remain.
Contradictory supplied text/revision pairs fail before repository reads.
External locations remain uncorrelated claims without dependency traversal;
denied or unadmitted repository locations are excluded with accounting. Every
supplied document snapshot is retained as a source binding; a snapshot that
cannot be admitted remains an explicit unknown/unsupported binding with its
document count and unadmitted count exposed.
Captures affect only the current observation or comparison and never hydrate
durable provider state or later calls.

Ownership note:

```text
Observed repository fact/evidence: bounded direct producer implementation/type/definition claims, exact native-only relationship subjects, and qualified deltas.
Authority source: explicit SCIP records or caller-supplied LSP captures, correlated with existing stable member and CodeMap authorities.
Completeness/freshness behavior: independent producer collection, source correspondence, repository freshness, candidates, and projection bounds; no negative evidence.
Existing Hashmarks owner extended: CodeMap native evidence, structural endpoint comparison, task evidence, and presentation.
Consumer/execution responsibility explicitly not acquired: server lifecycle, semantic inference, edit/verification decisions, execution, or certification.
Decision: OBSERVER
```

## Additional read-only LSP observations (reference and call hierarchy)

The existing caller-supplied `hashmarks.lsp-relationship-capture.v1`
contract also admits `textDocument/references`,
`textDocument/prepareCallHierarchy`, `callHierarchy/incomingCalls`,
and `callHierarchy/outgoingCalls`.

- Reference requests include `textDocument`, `position`, and a real
  `context.includeDeclaration` boolean. Each result is a reference-site
  **producer claim** pointing to the queried symbol, not a proven index edge.
- Prepare requests contain `textDocument` and `position`. Returned
  `CallHierarchyItem` records are preserved as qualified *navigation
  candidates*, never fabricated call edges.
- Incoming and outgoing requests contain a validated `params.item`
  `CallHierarchyItem`. Responses use the corresponding
  `{from, fromRanges}` or `{to, fromRanges}` protocol shape. Incoming
  evidence retains caller → queried callee, and outgoing retains queried
  caller → callee. `fromRanges` remain caller-provided **call-site** ranges,
  distinct from both declaration/selection ranges.
- Only explicit bounded captures are interpreted. Capabilities, request IDs,
  producer session, source snapshots, UTF-8/16/32 position encoding, partial
  collection, errors, source equivalence and omissions remain separate.
- Unresolved/ambiguous locators, missing snapshots, changed buffers, exterior
  paths and bounded result sets remain non-authoritative; no empty capture
  proves missing repository references or callers.

The native `producer_correspondence` section compares direct, revision-bound
producer claims sharing comparable CodeMap symbols. `aligned_claims` means
two independent producers described a matching *claim*; it does not prove
truth. `distinct_observed_claims` is not a contradiction or negative fact.
Incomparable/partial observations and unresolved endpoints are accounted
separately. The report is a request-local projection and does not form a new
cross-provider graph or an execution policy.

## H06: explicitly captured LSP hover (non-relationship evidence)

The existing `structural_locality(..., result_mode="relationships",
supplied_observations=[...])` method accepts the caller-supplied LSP
`textDocument/hover` request/response pair under
`hashmarks.lsp-relationship-capture.v1`. No LSP server is launched, no
repository discovery is performed on behalf of the agent, and the existing
MCP tool and operation defaults are unchanged.

The capture supplies the same request ID, explicit file URI/cursor, producer,
configuration, declared `hoverProvider` capability, collection state, source
snapshot(s), revision and position encoding required by other direct LSP
observations. Hover requests may also carry the optional `workDoneToken`, a
string or signed 32-bit integer. The token is retained as request provenance;
it adds no progress-tracking or execution responsibility. Hover does not admit
`partialResultToken` or other extra request fields. The response may be:

- an LSP `Hover` with `contents` (plain `MarkedString`, language/value
  marked string, bounded list of marked strings, or `MarkupContent` with
  `kind: plaintext|markdown`) and optional LSP `range`;
- JSON-RPC `result: null`, recorded as `no-hover-returned`;
- a captured JSON-RPC error, recorded as `producer-error`, but never as a
  fresh complete response.

The native observation retains `capability.hover_observation` with exactly
the supplied bounded contents, optional protocol range and one of the states
`hover-returned | no-hover-returned | producer-error`. Markdown and raw
strings remain **untrusted producer text**; Hashmarks does not execute them,
interpret their instructions, convert them into authoritative type/signature
facts, or infer a source-level symbol relationship from the hover range.
`semantic_correspondence: not-established`,
`authority: caller-supplied-producer-claim` and
`negative_evidence_admissible: false` are invariant.

Hover creates **zero relationship claims**. A null, empty or error response
does not prove a symbol has no documentation, type or references. The
qualified cursor and source binding live in the existing observation scope
and `source_bindings`: if the supplied document revision does not match the
current admitted member, producer freshness remains unknown and text is never
promoted into repository truth. The exact request/response bytes still
participate in the caller-supplied capture identity.

Admission rejects malformed JSON-RPC, mixed/extra hover fields, invalid LSP
ranges, unsupported markup kinds, non-text values, unexpected nonempty partial
result batches and oversized content before repository reads. Bounds are
4,096 UTF-8 bytes per text block, eight marked strings and 8,192 UTF-8
serialized bytes total per hover result, in addition to the existing capture
and packet bounds. A user-supplied packet that rehashes maliciously altered
hover authority or includes fabricated hover relationship edges is rejected
by public packet validation.

As with prepared call hierarchy, the hover observation is carried on an
existing read-only evidence surface rather than emitted as an edge. Consumer
routing, tool selection, model visibility, LSP lifecycle and verification
remain external responsibilities.

## Call-site source correspondence

A caller-supplied LSP `incomingCalls` or `outgoingCalls` result carries
`fromRanges` in the **caller document**, which is distinct from the
declaration/selection range of either endpoint. The direct claim's existing
`basis.fromRanges` remains verbatim producer data. New packets add
`basis.call_site_source`: explicit caller path, UTF-8/16/32 position encoding,
source snapshot binding, and a qualified range state.

`source-range-matching` requires the caller's admitted repository member,
an exact captured source revision, positions at valid encoded character
boundaries, and ranges inside the caller's declared `CallHierarchyItem.range`.
`revision-different`, `snapshot-unavailable`, `outside-repository`,
`unadmitted`, `outside-caller-item`, `invalid-position`, `empty-call-sites`
and `unknown`
remain descriptive, non-authoritative evidence. A matching call-site *range*
does not prove that a semantic call exists or that the LSP server was correct.

The source observation is request-local, uses the existing bounded/stable
source-read owner, and does not start an LSP server, execute code, interpret
a call expression or infer any missing calls. Legacy relationship packets
without the optional `call_site_source` remain valid, while claims that
present it must pass the native non-strengthening validator, even if packet
hashes have been recomputed.

## Imported call spelling and verification correspondence

Plain Python call candidates may use the declared name reached through the
existing bounded import/re-export resolver, including `as` aliases and
`from . import name`. Candidate nomination alone proves no relationship: exact
repository declaration identity, source visibility, shadowing, ambiguity, cycles
and the eight-hop bound still qualify resolution. Later assignments do not leave
an earlier function declaration authoritative. Renamed facade chains retain the
actual declaration's path and qualified name.

A function-local `from .prices import total as cost` can qualify a later
`cost()` in the same function. The import must be unconditional and uniquely
bound before the call. Local alias references nominate possible callers for
the same forward check. Calls before or on the import line, conflicting or
conditional bindings, rebinding and writes to the imported member preserve
uncertainty. A single short-name match cannot resolve them.

For direct absolute imports, both `from service.api import send` followed by
`send()` and `import service.api as api` followed by `api.send()` can fall in
`external_or_unindexed_calls`. This requires an unambiguous import spelling,
a source-visible caller, a complete candidate search and no indexed Python
owner under the imported root. The root check includes namespace descendants
and hidden files without exposing their paths. A missing submodule under an
indexed package, a conflicting write or incomplete search preserves uncertainty.
Relative imports keep their repository resolution rules. This classification
establishes neither runtime availability nor repository absence.

An explicit module import can also qualify a direct call. For example,
`import pkg.service as svc` can bind `svc.publish()` to a unique repository
declaration, including one re-exported by `pkg.service`. Qualification uses
the indexed module identity, the imported spelling and the existing member
resolver. Local shadowing, visible writes through the imported receiver,
and competing module paths keep the call unqualified.
An unconditional module import inside a function can qualify a later call
in that function, including a call in a nested definition's default. The
function's binding takes precedence over a same-named module-level import.
Calls before or on the import line, competing assignments, and receivers
shadowed inside an expression retain uncertainty.
A write through a qualified assignment alias, such as `patch = svc` followed
by `patch.publish = replacement`, also leaves `svc.publish()` unresolved.
Relative imports of the written receiver are qualified against the caller's
indexed package, keeping same-named sibling modules distinct.
An exact call to `replacement` requires separate call-site evidence.

An explicit `import pkg.publish` can place a module in the same slot as
`pkg.publish`, a function declared in the package initializer. In that case
`pkg.publish()` cannot establish a caller of the package function. A
qualified member such as `pkg.publish.run()` can still resolve when the
receiver is unambiguous. Conversely, an initializer that re-exports a
function with `from .publish import publish` can make the dotted receiver
ambiguous even when the child source file is known. A bare filename match
cannot settle either question.

The observer uses explicit imports in the caller and supporting sources,
the indexed package identity and the order of declarations in the initializer.
A later or deferred child load can compete with a package publication.
An unconditional declaration following an earlier load can establish a new
binding. Only the module part of a `from` import is itself an explicit module
load. The imported names can be ordinary attributes. The observer never
imports a package or executes its initializer to resolve these cases.

For a computed receiver such as `items[0].save()`, the indexed call spells
the target `<expression>.save`. The named suffix remains visible without
copying the receiver expression into the packet. A separate inner call in
`factory().save()` retains its own evidence for `factory()`.

Static `__all__` declarations define star-export membership, including explicitly
listed leading-underscore names. Implicit exports exclude those names; dynamic
or deleted `__all__` declarations retain unresolved export authority.
A chained assignment can establish that membership when its other targets
only bind names. A computed target or another binding of `__all__` inside an
unpacking target leaves the resulting membership uncertain.
Plain name aliases to the current mutable export list can also change its
membership. An explicit `global` declaration can publish such an alias from a
class suite into the module. A possible alias from a conditional assignment
keeps a later mutation uncertain. A definite fresh literal assignment separates that name
from the old list.
Supported unconditional `append` and `extend` operations preserve explicit
membership. Operations such as `clear()`, slice writes and conditional
reassignment withdraw it while the original declaration remains readable.
A class suite can mutate the module's `__all__` during class construction.
A preceding assignment of a fresh container in that class qualifies subsequent
direct mutations as class-local. A nested class has its own namespace.
Only a comprehension's first iterable shares the enclosing class namespace.
Discarding or truth-testing a generator evaluates that iterable, while its
body remains deferred. A generator passed or stored for possible consumption
retains uncertainty about effects in its body.
A wildcard import inside a compound statement can rebind a name previously
declared or imported at module scope. Until a later unconditional binding
qualifies that name, its call and re-export identity remain uncertain.

The verification projection composes existing impact-test evidence with already
qualified test callers of the selected symbol. It preserves the selected edit
owner, the existing bounds and alternatives; it neither executes tests nor claims
that any verifier is sufficient.


Reverse caller discovery follows explicit import aliases and re-exports through
the existing reference index and the same forward identity qualifier. It reads
cached ASTs only for admitted candidate files. The reference limit bounds the
aggregate candidate search across aliases, and the eight-hop import limit still
applies. A truncated, hidden or unresolved search cannot report complete caller
coverage. The observer probes one row beyond the remaining allowance, including
at 1,024. The probe never contributes a caller. The budget counts rows before
visibility and call filtering. An exact fit can be complete when no extra row
or unexplored alias remains and all other qualifications hold.
There is no whole-tree fallback or persistent alias graph.

The syntax owner distinguishes declarations from later assignments (including
unpacking and augmented assignment), ordinary imports, deletion and conditional
writes. Unsupported or conditional rebinding preserves uncertainty. Annotation-only
targets preserve existing module/class declarations, including inside compound
statements; function-local annotation targets still establish lexical locals.
When an unconditional module assignment replaces a declaration and a subsequent
declaration rebinds that name, local calls and imported aliases refer to the
new declaration's indexed occurrence. The intervening assignment retains its
own source span. Consecutive same-name callable declarations remain ambiguous.
Possible annotation-expression effects retain uncertainty without assuming a
runtime's annotation evaluation timing. Incidental expression writes do not gain
the unconditional authority of actual assignment targets.
Locals inside unrelated nested scopes
do not overwrite module exports. Class/member qualification uses the same ordered
binding analysis. Indexing and qualification share relative-import target spelling;
the Python parser cache version changes so prior derived import artifacts rebuild.

Lambda parameters, lambda-local assignments and comprehension targets qualify
calls in their own expression scope. Lambda defaults and the first comprehension iterable retain the outer
scope; later iterables, filters and results use the comprehension's local bindings.
For a member call on a proven comprehension target or lambda parameter, a
same-named member elsewhere has the same status as for an ordinary function
parameter. With complete candidate search it remains visible as a diagnostic
in `external_or_unindexed_calls`. It supplies neither an exact target nor an
ambiguous repository caller. The receiver's runtime type remains unknown.
The compact call index has line coordinates, so a same-line collision between
outer and shadowed calls remains unresolved.
