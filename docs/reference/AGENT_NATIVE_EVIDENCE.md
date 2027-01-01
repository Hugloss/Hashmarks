# Agent-native evidence presentation and exposure

Hashmarks separates producer evidence from its presentation. Formatting is a
pure projection of an already observed packet: it performs no repository reads,
changes no producer identity, and acquires no reasoning or execution authority.

The current stabilization milestone records 6,000 estimated tokens as an
advisory optimization target for each complete initial compact/text CLI or MCP
reply, following the user's explicit clarification. MCP measurement includes
its full consumer-visible text and structured content. Larger replies are
reported for later improvement and do not justify hiding facts or delaying
stabilization. Existing backend qualification reports retain their recorded
size-policy result. This development measurement changes no source authority,
projection semantics, caller context defaults or runtime execution ownership.

For changed-set asset evidence, `present_repository_evidence(change["asset"],
format="compact")` presents the supplied asset on its own. The changed-set
presentation delegates to the same projector. Each displayed consumer points
to its native record and retains its relation kind, source location, member
revision and qualification. The separate consumer scope carries the producer's
discovery bounds and omission reasons. Display counts describe rows already
present in the packet. The asset identity remains attached, the full supporting
member ledger stays in the native packet, and execution remains external.

Project-impact provenance retains distinct explicit links between the projects
selected by the existing bounded reverse traversal. Parallel link kinds and
both declared sides of a diamond remain distinct. Provenance does not add
projects, change minimum depths, infer shortcut edges or consume project slots.
Verbose, compact and cross-repository projections preserve those admitted links;
an incomplete project population remains incomplete.

Admitted package declarations with the same npm name retain separate
manifest-qualified project identities. Their metadata and enrichment warnings
identify name ambiguity, and dependencies using that ambiguous name do not
choose a target. Unique ordinary package names retain their name-based identity.
Removing a duplicate requires fresh provider observation before the name becomes
unique. Denied manifests do not participate in visible name resolution.

## Optional MCP formats

All MCP tools accept `presentation` with the ordered values
`none`, `structured`, `compact`, and `text`. The default remains `compact` for
`repository_intelligence_query` and `none` for the other tools.
Snapshot density (`compact`, `standard`, `audit`) is an independent selector.

The CLI commands `task-evidence`, `navigation-profile`, `structural-locality`,
`structural-locality-delta`, and `post-change` accept the same optional
`--presentation` selector. Their default remains native JSON. Service task and
post-change responses carry the same native evidence; query/service formatting
continues to use the existing query selector.

`none` returns the native response unchanged. For the other tools, a selected
format returns this envelope:

```json
{
  "schema": "hashmarks.evidence-presentation-envelope.v1",
  "operation": "find",
  "result_mode": "default",
  "result": {"schema": "hashmarks.find.v2", "results": []},
  "presentation": {"schema": "hashmarks.evidence-presentation.v1"},
  "authority": "descriptive-only",
  "execution_effect": "none"
}
```

The example abbreviates the projection. `repository_intelligence_query` keeps
its existing query envelope: the canonical producer is `result`, with a sibling
`presentation`; it never receives a second envelope. Its own query identity
covers the requested presentation, while producer identities remain unchanged.
The warm service transports the selector; a requested format ignored by an older
service produces an explicit unsupported-presentation error.

The operation contract owns both presentation schemas. MCP advertises optional
presentation separately from native response modes and validates the enclosing
operation, result mode, native schema, projection schema, source identity,
selected format, and descriptive authority. Input schemas advertise enums for
presentation, query surfaces, and profile names. Tool names and read-only
annotations remain unchanged.

## Projection contract

Every displayed finding has `family`, via its group, plus `kind`, `assertion`,
`basis`, `details`, `source_refs`, and `source_context`. `details` retains the
exact native value, including locations, versions, targets, reasons, native
recommendations, and counter-evidence. `source_refs` are escaped JSON pointers
relative to the supplied producer packet. Flattened locators remain available.
Native recommendations remain attributed source claims; the renderer generates
no actions.

Subject families are `source`, `relationship`, `dependency`, `diagnostic`,
`verification`, `correspondence`, `qualification`, `repository_structure`,
`retrieval_evidence`, `ownership_evidence`, and `evidence_measurement`.
Assertions are independent: `observed_fact`, `observed_change`,
`candidate_correspondence`, or `producer_claim`. Dependencies, external
observations, and declaration correspondence retain caller/provider authority;
formatting never promotes them into repository truth or causality.

`source_schema`, `source_evidence_identity`, and `source_identities` refer to
existing producer identities and endpoint identities. When the producer has no
aggregate evidence identity, that field is null and `identity_limitation`
explains the limitation. The renderer never fabricates one. Qualification and
provenance are preserved in `source_context`, outside displayed-row caps.
Completeness, freshness, coverage, truncation, ambiguity, and negative-evidence
admissibility retain their native meanings and remain independent.

Compact and text projections can share large context values within a single
observation. A finding or a nested context entry with
`source_context_ref="/source_context/0/details"` inherits that root dictionary.
Overlay the finding's `source_context` or the nested entry's `details` on top,
including explicit nulls and false values. The pointer refers to the projection.
Native `source_refs` still refer to the producer packet. There are no chains,
external lookups or cross-packet references. The initial task codec and
structured presentations retain their existing layouts.

Use `validate_evidence_presentation(packet, projection)` on the received view.
For consumers that need independent rows,
`hashmarks.evidence_presentation.expand_presentation_contexts(projection)`
returns a detached copy with inline contexts. Expansion restores the existing
bounded selection only. It cannot restore omitted rows or qualify a claim.

`structured` displays at most 48 findings per family; `compact` and `text`
display at most five. Arrays retain producer order; keyed mappings use sorted
keys so JSON transport cannot change the selection. Each group reports
`count_observed_in_packet` and exact `omitted_from_presentation`. These count
projected native records, not the repository universe. A compound native claim
retains its internal details; row caps are not byte or token budgets.
`coverage: projection-only` never proves repository completeness.
`unprojected_sections` names native sections not represented by a projector.
Unsupported schemas return explicit unsupported coverage. Malformed required
collections fail clearly. Empty text says “No displayed findings in this
projection”; it never claims repository absence.

Explicit source-member line requests use the existing 48-row presentation
bound in every format. Their producer-bounded anchors precede literal matches,
so all supported requested lines remain visible even when literal matches fill
the display. This changes no source qualification or negative-evidence rule.

Initial compact verification groups can share repeated qualifier combinations
through `qualifier_columns` and `qualifier_sets`. A finding's `details.qualifiers`
is an index into that group's sets; zip its selected set with the declared
columns to recover the exact supplied values. Other details and absolute
`source_refs` remain attached to that finding. This representation is used only
when it reduces serialized bytes. It does not merge candidates, alter reference
authority, omit a qualifier, or change the native packet. Uniform groups may
instead retain the existing `locator_qualifiers` mapping.

Initial verification locators retain supplied `test_symbol` and `test_revision`
alongside reference strength, selection authority, edit relationship and
negative-evidence qualification. A null test symbol stays null; a missing field
stays missing. Structured, compact and text use the same locator projection.
Text encodes each locator as a JSON record with its native source reference.
For three or more displayed candidates, text can place JSON-identical
qualifiers present on every locator in one preceding record labelled
`Verification qualifiers for every displayed candidate`. Overlay each
candidate on that record to recover its exact locator. Distinct or missing
qualifiers stay local. Short lists keep their individual qualifiers, and the
shared representation is used only when it reduces the rendered bytes.
Shared qualifier tables preserve those values without granting test sufficiency
or execution authority.

Task-local verification candidates may also carry `test_declarations`: up to
three indexed function/method declarations matching multiple task-name families,
with exact symbol spans, current file revision, visibility qualification and
explicit observed/returned/omitted counts. Coverage stays incomplete. These are
lexical candidates; they do not replace `test_symbol`, resolve tied tests, prove
runtime reachability or change selected verification. Initial readable locators
retain the declaration context. Identical repeated qualification copies can be
removed when their values remain beside the same referenced record.
When three or more candidates include declaration scopes, initial text may
give one field mapping for those scopes. Apply the mapping inside each
existing `test_declarations` object using that candidate's own `path` or
`test_revision`. Only fields equal to the enclosing value in every displayed
scope qualify for this encoding. Declarations, spans and omission counts stay
with their original candidate.

Text encodes the same selected findings, locators, qualifications, source
identities, references, and exclusions as its structured backing. JSON escaping
keeps multiline native values identifiable without inventing new assertions.
Semantic comparison text leads with the subject, endpoint comparability and
reasons before its exact-record encoding. `+` and `-` lines identify either
**qualified producer claims** or changes to **delivered producer subsets**,
as labelled beside the lines. They never assert repository absence or form an
applicable Git patch. `~` lines keep locator, source-binding, capability,
configuration, collection and resolution changes separate. An incomparable
comparison stays explicit even when there are no paired producer deltas.

Dependency comparison projections select `change_axes` and component selection
transitions before large component and relationship lists consume the row cap.
Text starts with comparability, causation qualification, and exact change axes;
displayed transitions preserve the producer's removed/added selections. This
ordering does not classify transitions as upgrades or downgrades. The native
packet remains complete, and omitted presentation rows remain counted.

## Current producer coverage

The projector covers all eight query surfaces: change intelligence, verification
explanation, freshness, snapshot, profile, delta, cross-repository evidence, and
economics; all three profile densities are supported. It also covers native
responses from repository context, find, task evidence, change impact,
post-change, source observation (member/scope), structural locality, repository
findings, repository evidence (observation/coverage), dependency CodeMap
(observation/explain/compare), correlation, and repository declarations
(observation/explain).

Source revisions and body-only delta changes remain visible even when symbol
signatures do not change. Snapshot-member changes do not imply file creation or
deletion. Diagnostic disappearance remains a producer claim, and possible
source moves or diagnostic relocations remain candidates. Dependency additions,
removals, transitions, and change axes retain endpoint provenance. Declaration
claims stay explicit and producer-owned: no transitive correspondence,
provider-name joins, or previous-observation replay state is introduced.

## Discovery evidence for coding agents

The existing `task_evidence` producer already separates retrieval, ownership,
source evidence, next-read discrimination and verification. Optional presentation
now additionally emits distinct, native-pointer-backed findings for admitted
owner, owner candidate, owner source evidence, unresolved discrimination read,
selected verifier, and verification plan. These are **presentations of existing
records** rather than new owner selection or verification execution.

The source row's context includes the native owner path, owner status and
proof-scope completeness because the compact source record itself omits its
containing owner path. An ambiguous candidate/next-read is a
`producer_claim`, not a qualified owner, and a selected verifier or plan
remains a producer claim. The complete native ownership/verification records
remain visible in the original result. All projections preserve source
pointers, current freshness and their producer-owned qualifications.

In a full task-evidence text view, the `/ownership` overview can refer to a
large Python owner or candidate locator that is already displayed in its own
finding. The overview's `record` retains its other fields. For each
`value_refs` entry, copy the value at `value_ref_base` plus the source
pointer into the destination pointer in `record`. The individual role finding
contains the same value at that source reference. The native response and
the structured finding details remain complete.

In an initial task packet, Python ambiguity candidates and verification-origin
locators retain short signatures. A longer signature carries a UTF-8 preview
of up to 512 bytes, a null `signature`, and `signature_truncated: true`. The
omission ledger identifies the exact signature field in the full packet.
Candidate order, ambiguity and source locators remain available for follow-up.

For a task that explicitly names a current source-visible Python file, its
retrieval row also carries `field_declarations`. Tasks borrows the canonical
RepositoryDeclarations owner and its built-in static Python producer; it does
not parse fields independently. Tasks matches field names across the observed
classes before selecting up to three classes. An explicit `Client.timeout`
discloses matching fields of that indexed lexical class. The selector may
include enclosing classes and the file's indexed module name. Repeated
declarations can match at different lines. Additional bare field names still
participate. With a qualified match, only matching groups use display slots.
Otherwise a literal field name takes priority over partial identifier matches,
and source order breaks ties and fills unused slots. The retained classes
appear in source order with observed/returned/omitted counts. Each value
retains the producer's supported annotations, initializer references, source
lines, unknown runtime binding, incomplete semantic coverage and unresolved
correspondence. The source revision, repository qualification, provider
provenance and originating discovery identity remain attached. Empty syntax
does not establish absence; provider failure yields unavailable disclosure with
incomplete coverage. Outline/denied files disclose no field values.

For one imported selector such as `Settings.timeout` in `consumer.py`,
the retrieval row stays on the named consumer. Its `field_declarations`
identifies the requested `selector`, the actual `declaration_path`, and the
current `supporting_source_members` of the import observation. The source
revision, class location and field lines belong to the declaration file.
Those lines cannot suppress independent source excerpts in the consumer.
The existing import resolver qualifies top-level aliases and re-exports
within eight hops. A fully qualified module selector without an explicit
file can add this disclosure only on an already retrieved, unique module
row within the first three results.

The qualified selector must bind one visible, unwrapped class and match a
directly declared field. Ambiguous, cyclic, rebound, hidden and over-bound
imports cannot select same-named local fields. A request mixing imported
and local selectors can return unavailable disclosure. Such a result
establishes no absence. The field observation leaves the selected edit
owner, verification surface and retrieval limit unchanged.

The initial profile retains at most three fields from those source groups.
Tasks applies the same literal-name and partial-term priorities to the field
slots and uses source order when no field name matches. The explicit file
path and output-format directive do not supply field terms. This is
disclosure relevance only.
Full packets retain every field in each selected group. Initial omissions
count excluded fields and retain their original group/field indexes. Coverage stays incomplete
and exclusions never establish absent declarations. Existing owner and verifier
facts are preserved independently of this bound.

Initial compact/text field scopes keep the selected field records readable.
`metadata_ref_base` names their scope in the decoded native packet; a
`metadata_ref` is a JSON pointer relative to that base. Recover each complete
mapping from that exact reference and overlay its displayed keys, recursively
for groups and values. Repository/provider qualifications and future metadata
remain in the native packet; source revision, incomplete coverage and the
non-authoritative/runtime-unknown qualifiers remain readable. This representation
performs no source read and changes no supplied fact. This
supplement changes no owner or verification selection and acquires no runtime
configuration or execution authority.

### Task-local source excerpts

Tasks can attach `source_observation` and separate `source_selection` to a
retrieval row for an explicit current source-visible Python file. Cached AST
identifier loads nominate positions from a bounded Source member read. A
multiline attribute contributes its name at the line spelling that attribute.
Source emits
the unchanged native source packet. At most 4,096 AST nodes and three anchors
are considered, with one context line per anchor and a 262,144-byte input bound.
Selection prefers more matched normalized task-word families, then rarer
families within the scanned file, with source order breaking ties. Single-term
sites remain candidates so a directly relevant assignment is not hidden behind
an arbitrary multiword requirement. This is retrieval ordering only and does
not infer a control-flow edge, runtime guard, ownership or test sufficiency.
Already disclosed field spans are excluded from duplicate nomination. Source
coverage/freshness and selection coverage are independent; truncated lookup
remains visible even when it returns no anchors. Files containing a bare CR
omit this optional excerpt because Python syntax and raw source anchors use
different line coordinates there. Qualified symbol reads use Python's line
coordinates. No result proves absence.

The initial readable source view retains exact anchors, member binding,
freshness, completeness, truncation and negative-evidence qualification.
Its `metadata_ref` names the complete original mapping in decoded native data;
overlay its displayed fields to recover the exact source packet. Additional
source-shape/identity/limit metadata remains in that native packet. Text and
compact views use the same projection, with selection uncertainty alongside it.
Text renders printable Unicode in field declarations and source excerpts
directly. Records containing a nonprintable separator retain JSON escaping so
each evidence record occupies one physical output line.
When neighboring anchors display the same long excerpt from the same source
line, initial text can print the literal once. Its `excerpt_text_refs` maps
each omitted `text` field's JSON pointer to the first displayed literal's
pointer in the same source view. Expand any shared anchor and excerpt
qualifiers first, then copy those strings into their referenced fields before
overlaying the view on `metadata_ref`. Every occurrence retains
its own line, role, column bounds and truncation. This encoding is used only
when it shortens the rendered record.

### Qualified owner labels must match producer proof

An agent-visible `qualified_owner` row is now displayed only when the
**same native `task_evidence` packet** declares all of:

- `ownership.status == "resolved"` and
  `ownership.proof_scope_complete is True`;
- `ownership.authority == "repository-ownership-only"` and a nonempty
  `ownership.owner.path`;
- `freshness.state == "current"` at the top-level canonical task endpoint.

These checks do not re-resolve a repository owner, authenticate producer
claims, or grant execution authority. They govern **presentation labels only**.
A stale/unknown/missing freshness state, unresolved/ambiguous status, missing
owner path, or incomplete proof can no longer appear as an unqualified
`observed_fact` under the misleading `qualified_owner` name.

When a producer packet still contains an owner/source object under those
conditions, it remains visibly available as `unqualified_owner` and
`unqualified_owner_source` with `assertion: producer_claim` and exact native
`/ownership/owner` and `/ownership/source_evidence` pointers. The
`task_ownership` source context preserves the original status, scope proof,
authority/proof identity, owner path, freshness state, and descriptive
`display_qualification`. Candidate and discrimination read rows always remain
producer claims; verifier selection and plan remain separate producer claims.
No missing proof or freshness is silently filled in by the renderer.

The full native packet, `evidence_receipt`, original scope semantics, and
uncertainty remain intact. This strengthens the **display boundary**, not
CodeMap owner resolution or the agent's next-tool policy. Regression:
`tests/test_task_owner_presentation_qualification.py`.

For `source_observation`, the compact source group displays exact literal
`occurrences` before `member_observations`. An explicit scope with many
members must not displace the actual matches under the five-row display cap.
Observed source counts and `omitted_from_presentation` still refer only to
the supplied packet; they never prove repository-wide completeness or absence.

This is not another parser, regex engine, multi-literal index, test runner,
or agent-routing layer. The consumer uses `task_evidence` for unknown-path
semantic localization, `source_observation` for exact literals in known
paths, and native source reads when the full implementation matters.

### Direct SCIP relationship discovery on an admitted owner

`task_evidence` optionally emits `semantic_relationships` only when the
canonical ownership result has a resolved, complete, admitted owner and
Hashmarks can observe SCIP relationship flags or explicitly supplied LSP
captures mentioning that exact indexed symbol. This is a **separate repository evidence claim**,
not a different ownership selector or a reason to choose an action.

The compact record reports an exact `path::qualname` subject, direct observed
relationship count and kinds, producer bindings, truncation, and the
existing `structural_locality` detail surface.
`detail_arguments` supplies the exact `target` and
`result_mode: relationships`, including on the nested compact evidence.
`observed_relationship_count_scope` explicitly identifies which count the
summary represents: `exact-owner-scip-definition-outgoing` for captured SCIP
definition flags, or `explicit-producer-claims-associated-with-owner` when
there is no exact SCIP definition. The independently reported
`associated_observed_relationship_count` counts the direct producer claims
retained in `evidence`, which may include incoming SCIP relationships and
request-local LSP captures. Its
`associated_observed_relationship_count_scope` describes that wider scope.
The two counts can differ without contradiction: a symbol can have **zero
outgoing flags** while another definition contains a direct claim pointing
to it. These counts are bounded observations, never exhaustive edge counts
or agent-priority signals. Its `evidence` field adds up to
eight direct claims, provider capability/collection/freshness qualifications,
source correspondence and unresolved candidates, plus explicit presentation
omission counts. `evidence_refs` point to the packet's admitted ownership,
source evidence, and verifier evidence without changing their selection.
It never includes the full
relationship graph, callers, source bodies, or a second semantic index.
A provider-current import is not proof that the external SCIP index was
generated from the same source bytes: `source_equivalence` and
`completeness` remain `unknown`, with
`negative_evidence_admissible: false`. Repository freshness is carried
separately (`current` or `unknown`); a stale task packet is not enriched.

An exact, current SCIP definition that reports no relationship flags is
**observed evidence**, not the same thing as no provider observation:
`observation_state: definition-observed-no-direct-claims` records zero
observed flags and the SCIP producer binding. A positive count uses
`direct-claims-observed`. Both remain non-exhaustive producer claims;
neither zero flags nor an absent record proves that no relationships exist.

`repository_revision_observation` records whether the current CodeMap file
digest matches the repository bytes Hashmarks observed at SCIP import
(`same-as-import-observation`, `differs-from-import-observation`, or
`unknown`). This is **not** evidence that the SCIP producer analyzed those
bytes and never upgrades `source_equivalence: unknown` into proven identity.

No admitted owner, no unique current indexed symbol, no current SCIP
definition or a deny policy means a SCIP discovery claim is absent.
Retained stale SCIP claims keep their explicit stale qualification in the
full evidence; supplied empty/error LSP captures keep collection/source evidence.
For individual resolutions, full source bindings, and qualified deltas, query
`structural_locality` with that exact subject and `result_mode="relationships"`.
The optional `supplied_observations` argument (CLI `--supplied-observations`)
uses the [captured LSP contract](STRUCTURAL_LOCALITY.md#supplied-lsp-captures)
and remains request-local.
`supplied_observation_accounting` retains capture identities and received,
retained, and omitted counts when captures are supplied. An unqualified owner
or stale task keeps explicit exclusion accounting rather than silently
discarding those inputs.

The structured evidence presentation exposes
`/semantic_relationships` as `scip_semantic_discovery` with
`assertion: producer_claim`, before the aggregate related-evidence
projection. The existing source/owner/verification authority and MCP tool
count are unchanged.

The default structural-locality presentation displays its SCIP summary and
supplied direct claims before call edges, preserving their `producer_claim`
assertion under the shared display cap. Direct claim rows carry the containing
producer's qualification in `source_context.relationship_observation`; these
qualifications also survive outside row caps. The displayed collection-state
qualification points to that exact native scalar rather than a filtered copy
of the complete observation. Task presentation identity uses the producer's
`evidence_packet_identity`.

### Semantic evidence after a source change

`post_change` emits `semantic_relationships` when either task endpoint exposed
semantic evidence. Its `before` and `after` contain bounded task summaries,
original observation identities, counts, scopes, source bindings and producer
qualifications. `changed` describes those evidence observations; it does not
assert a semantic claim-set change. Changed evidence is named in `invalidated`;
unchanged evidence is named in `reused`.

Direct claims are omitted from these summaries with
`claims_omitted_from_summary` accounting. Existing task presentation omissions
and coverage remain separate. `claim_set_comparison: not-performed` and
`negative_evidence_admissible: false` prohibit reading a missing endpoint as
relationship absence. A null endpoint means unavailable in that task
projection. Source edits can turn an observed empty SCIP definition into an
unavailable observation, or retained claims into explicitly stale evidence.
Request-local LSP captures from the prior packet remain comparison input only;
they are never replayed into the current task observation or durable state.
Use the exact relationship detail mode and its endpoint comparison for claim
additions/removals.

### Caller-nominated producer/consumer syntax (C01–C04)

The opt-in `StaticPythonInterfaceDeclarations.consumer_pairs` provider adds
one neutral `repository_declarations` group for two independently source-bound
function-body observations. It reuses existing literal dict-return and subscript
load syntax and emits no inferred runtime compatibility, route registration,
consumer reachability, missing-field conclusion, or relationship graph edge.
Exact paths/functions and receiver are explicitly nominated by the caller.
The pair's `correspondence` and `comparison` remain unresolved/ambiguous,
its coverage incomplete, and negative evidence unavailable. A consumer can
use each exact declaration binding for investigation; choosing a repair and
authenticating the pair are external responsibilities.

### Caller-nominated literal key-site projection (C05–C08)

The explicit Python interface declaration provider can opt in to
`include_pair_key_site_projection=True` for a previously caller-nominated
producer/consumer pair. In the existing bound consumer declaration value,
`literal_key_site_projection` presents up to eight consumer literal
read sites against eight producer literal return sites, preserving exact
source ranges and three independently qualified relations:
`same-literal-key-at-site`, `different-literal-key-at-site`,
`producer-return-syntax-unresolved`. Both dimensions carry observed,
retained and omitted counts. All observations stay
`coverage=incomplete` with `runtime_compatibility=not-asserted`,
`missing_field_conclusion=not-admissible`, and
`negative_evidence_admissible=false`. Source binding, privacy,
freshness and previous-observation replay remain owned by the existing
repository declaration operation, with no runtime route correspondence
or API compatibility verdict.

## Changed-path impact routes

In `hashmarks.task-change-impact.v1`, a row with `via=reverse-impact` reports
the minimum `depth` observed for that role and path across the bounded
changed-root observations. The producer merges reverse routes by depth and
path before applying the shared surface cap. Verification is displayed first
in `change_impact` (the native surface order and structured/readable presentation
families); JSON object key order is not authority. A qualified changed-function
reference may break a same-depth verification tie as described below. The
`changed` list retains the caller's order. Bounds and visibility can omit other
routes, so this depth does not establish the shortest route in the whole
repository.

When a task owner chain also reaches the same row, `via=task-owner-path`,
`depth` and `relation` describe the owner chain. The optional positive
`reverse_depth` retains the separate observed reverse distance within
`bounds.depth`. An owner-only row or a selected verification command cannot
supply that distance. Missing `reverse_depth` on an owner row leaves reverse
reachability unknown, including for historical packets. Verification selection
and execution decisions remain with their existing owners.

Only `reverse-file-graph` observations supply reverse distances. After reverse
routes, task owner paths and selected verification, one-hop neighbors can fill
remaining surface slots in path order with `via=task-graph-adjacency`. For
example, a module imported by a changed file can appear as an adjacent path.
Its `depth=1` describes that adjacency. It cannot shorten a reverse route or
supply `reverse_depth`. When the observed relations disagree across changed
roots, the adjacency row omits `relation`.

## Backend changed-line evidence: direct correlation without impact inference

The existing `change_impact` owner can optionally include
`changed_line_evidence`, with individually source-revision-bound spans,
bounded symbol intersection rows, exact direct-relationship follow-up
arguments, unresolved cases, and hard coverage limits. This never asserts that
a syntactically overlapping symbol is behaviorally impacted and does not
produce a test-coverage claim. There is one bounded positive ordering effect:
for one reported changed Python member, a current explicit span intersecting
one uniquely indexed top-level function from the task observation may compose
with an existing source-qualified `reachable-symbol-use` verifier candidate.
If another observed test at the same reverse distance has no such positive
witness, the qualified path precedes it before the surface cap. The optional
`changed_symbol_reference` record names the target and exact changed-line
pointer, verifier revision and existing reference strength, with coverage
`not-asserted`. It does not change the selected verifier, claim complete
reference coverage, or let a farther path displace a nearer reverse path.
No explicit/qualified span, file/class/nested ownership, repeated declarations,
multiple changed members, unresolved source or mere import do not supply this
ordering witness. A missing witness or symbol overlap, even on a current
indexed member, is not negative evidence about runtime behavior or semantic
relationships.

The agent-native `source` projection has a stable native pointer to
`/changed_line_evidence`; native and compact conformance share the same
observation. Existing `post_change` packets remain the independent
before/after owner: changed semantic evidence there records observation
transition, not a downstream effect. A later direct
`structural_locality(target="path::qualname", result_mode="relationships")`
request requires its own current proof; the range evidence cannot smuggle
LSP/SCIP edges into change-impact.

### Backend decorator-only edits (B06)

Python decorators occur before a function/method/class declaration's canonical
indexed `start_line`. A changed `@router.get(...)`, for example, is not
necessarily within the indexed handler range. Optional changed-line evidence
now keeps that ordinary indexed-symbol intersection **unchanged** and adds
`observations[].decorator_associations` for Python source.

Each association derives from a direct current-source Python AST decorator
range that intersects the reported span and uniquely matches an indexed
declaration at its own start line. It supplies a `path::qualname` follow-up
target with independently labelled `overlapping_decorator_ranges` and
`indexed_symbol_range`. It does **not** make the decorator part of the symbol
range. Source visibility, member revision and the second stable read are
shared with the enclosing observation. Request-local syntax parsing is capped
at 256 KiB and association retention at 16 per span; unknown, unresolved and
omitted cases are explicit and never constitute negative evidence.

A decorator association is *only syntax*. It proves neither API/framework
registration nor that an edit occurred, a method was called, a route is
reachable, a test covers the code, or downstream behavior changed.
Non-Python members do not gain this field. No new persistent parser state,
relationship index, MCP tool or agent operation is introduced.

### Changed backend decorator context (B07–B10)

Within an exact B06 `decorator_associations.associations[]`, a
`decorator_context` names the reported-span-intersecting decorators and a
bounded set of adjacent decorators attached to that **same** declaration.
Each observation keeps its own source range,
`intersects_reported_span`, `form` and simple callee syntax; `arguments`
can retain a directly written first positional string or `path`/`name`
keyword string, plus unknown/over-bound and argument-expansion state.
Neither a receiver named `router` nor a member named `get` proves
framework identity, route registration, runtime behavior or a call edge.

The context is **not** exposed on outline-only evidence: the state becomes
`source-visibility-required` and its observation array is empty. At most
six decorators per indexed declaration are retained, edited decorators
taking priority under truncation. Omitted counts prevent absence claims.
Changed-line and owner/verifier evidence are unchanged. Source revision
binding and read-after-query race qualification remain with the existing
changed-line observation; the presentation is a projection, not a separate
freshness authority.

### Source-bound handler body context (B11–B14)

An exact indexed `changed_line_evidence.observations[].decorator_associations.
associations[]` from an explicitly reported Python decorator span can now
include an `indexed_declaration_signature` (bounded to 1,024 characters) and
`handler_body_context`. The latter **reuses**
`StaticPythonInterfaceDeclarations`'s handler-body AST visitor, preserving
its `literal-dict-return` versus `unresolved-return` distinction, exact
site lines, literal keys in source order, and `name["key"]` subscript syntax.
Nested functions and classes are excluded from the parent body visitor.

The context carries `coverage: incomplete`,
`runtime_response_shape: unknown`,
`cross_artifact_correspondence: unresolved` and
`negative_evidence_admissible: false`. Eight sites per kind can be
retained; observed/omitted counts prevent accidental absence claims, and
producer-side overflow returns a local unresolved state. A decorated class
is not a function body. The enclosing member revision and read-after-observe
qualification are exactly those of the original B03/B06 packet.

Only canonical source-admitted, exactly indexed members disclose syntax.
No declaration body fields appear for `outline` or `deny` policy. These
direct facts do **not** prove Python runtime values, registered endpoints,
actual edits, effective response types, error compatibility, or test coverage.

## Qualified endpoint comparisons

The read-only `evidence_comparison` MCP tool transports two explicit,
caller-supplied producer packets to their existing CodeMap comparison owners.
Its `result_mode` is one of `structural`, `bindings`, `diagnostics` or `relationships`.
Each mode retains its native schema; no additional persistent history, new
observation or Git lifecycle is created.

- `structural` invokes the existing locality delta. Unmatched provider,
  target, evidence identity, measurement settings, freshness or repository
  state yields explicit incomparability, not a proven structural change.
- `relationships` invokes the existing direct producer-claim comparison.
  Subject, scope, producer configuration, collection, freshness and source
  correspondence qualify claim-set comparisons. Incompatible endpoints keep
  delivered-subset changes separately from qualified additions/removals.
- `bindings` invokes the current repository binding delta, which rejects
  invalid, foreign or mismatched binding packets.
- `diagnostics` accepts existing producer-claimed diagnostic observation
  packets with normalized diagnostic identities. Added/removed identities
  remain observations; disappearance is not a proven fix. Producer collection
  completeness, environment, path scope and candidate relocation authority
  stay visible. `changed_paths` is accepted only in this mode.

Diagnostic comparisons now also expose `diagnostics.path_locality`, which
separates added and removed diagnostics *on* reported edited members from
diagnostics observed on *other* members. An empty or partial edited-path list
does not become complete negative evidence; unreported scope remains unknown.
The locality rows retain diagnostic identity, before/after membership, external
collection qualification, and an explicit `causality: not-asserted`.
The native packet and agent-native formatter preserve this distinction without
turning cross-file coincidence into a proved dependency or an execution result.

Two packets are required and individually bounded. This tool never starts
a diagnostic producer, runs tests, mutates Git, derives historical snapshots,
or chooses an agent action. The structural presenter renders incomparable
endpoints as qualification evidence rather than observed change claims.
Their native comparability flag and reasons remain visible outside row caps;
suppressed change collections are listed in `unprojected_sections` with native
item counts. Comparable dimension deltas retain the exact native mapping and
its source reference.

## Qualification and ownership

See [Format qualification](../qualification/AGENT_EVIDENCE_FORMATS.md) for
production-response and information-matched encoding trials. Tests establish
preservation and transport correctness; they do not establish model preference
or agent comprehension gains. External harnesses own model runs, grading, and
capture of the actual post-host model-visible response.

Observed repository fact/evidence: existing producer packets and their bounded
presentation, including previously hidden details and qualifications.
Authority source: existing CodeMap/domain producers and operation contracts.
Completeness/freshness behavior: preserved independently of display bounds.
Existing Hashmarks owner extended: evidence presentation, MCP, and query transport.
The post-change owner additionally describes bounded semantic-evidence
observation transitions; it does not compare truncated task claim sets or
acquire provider, consumer, execution or persistent-history authority.
Consumer/execution responsibility explicitly not acquired: interpretation,
actions, agent execution, scheduling, and certification.
Decision: **OBSERVER**.

## Producer-to-presentation conformance

`hashmarks.evidence_presentation_conformance.validate_evidence_presentation`
is a pure, repository-free conformance check. It reproduces the existing
`structured`, `compact` or `text` projection from a supplied native packet
and rejects a mismatched presentation, including dropped uncertainty, forged
`source_refs`, changed assertions, and omitted qualifications. The producer
packet is still the semantic authority; this check does not attest a host's
submitted model request.

`none` remains an unwrapped canonical native response. Formatted MCP
responses retain the native result **as well as** their bounded presentation,
so choosing `compact` is not proof of total payload/token reduction.
No projection-only model transport is enabled without separate measured
admission and an independently sufficient omission/identity contract.

Initial compact source excerpts and initial text with multiple source anchors
may carry `line_anchor_qualifiers` beside
`line_anchors`. Overlay each anchor on that mapping to recover its exact fields.
An anchor may similarly carry `context_excerpt_qualifiers`; overlay each context
row on that mapping. Shared fields are present and JSON-identical in every
displayed row, and factoring is used only when smaller. Missing keys, null,
false and numeric zero remain distinct; row order, text, hashes and source
pointers are conserved. The native source observation remains unchanged.
Duplicate qualification context is omitted only when its exact fields are
already retained in the displayed source record. Standalone Source responses
retain their existing line/context representation.

Cross-producer relationship correspondence is shown with
`assertion: producer_claim`: agreement of two tool claims is not independent
source proof or admissible negative evidence. Host execution, request-inclusion
receipts, attention, causal attribution and compaction stay consumer-owned.
