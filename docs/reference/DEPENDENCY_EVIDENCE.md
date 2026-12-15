# Dependency evidence adapters and producer-neutral authority

For the stable package/source-consumer handoff and retained requalification, use
[`DEPENDENCY_PROJECTION.md`](DEPENDENCY_PROJECTION.md). The producer API composes
the authorities described here and retains each authority's original scope.

## Python distribution metadata and source consumers

### Composed dependency and verifier evidence

**OBSERVER:** `CodeMap.dependencies.verification()` observes relationships from
caller-selected dependency nodes through current static imports to source-qualified
verification nominations. It composes existing dependency, source and verification
owners; it does not decide whether a dependency change or test scope is sufficient.

Supply the qualified dependency observation, explicit `source_paths` (1–64),
`node_ids` (1–64), optional `context`, and `verification_limit` (1–1000 per unique
consumer source, default 2). Optional `dependency_pairs` contains at most 64 exact
`{source_node_id, target_node_id}` endpoints from the selected nodes. These are
query claims: only the existing dependency query owner can establish the direct,
unconditional dependency path between them. Conditional/incomplete paths remain
retained observations and do not create composed chains.
An explicit context also limits chains to consumer ownership observed in that
context; the intact consumer packet retains all originally observed contexts.

The registered `hashmarks.dependency-verification.v1` response retains one
`consumer_packet`, one `verification_packets` entry per unique unambiguous
consumer source, and intact native `path_queries` batches. Its `chains` bind
`node_id`, `consumer_node_id`, `source_path`, `dependency_path`, and zero-based
`consumer_index`, `verification_index`, `target_index`, `query_index` references.
`relationship_indices` addresses the exact source-qualified relationship rows
inside the referenced changed-source packet. Direct and bounded indirect
references retain their canonical relationship identities and both endpoint
revisions; a verifier that imports the dependency itself retains its native
`changed-verifier` relationship. Unsupported, stale or inconsistent relationships
cannot create a chain merely because a target nomination is available.
The query index addresses the flattened native query results; direct imports
have a one-node path and `query_index: null`. A dependency of an imported package
is never relabeled as a direct import. Consumer, path and verifier uncertainty
remain in the retained packets. Empty results do not prove absence; overall
consumer completeness remains incomplete and negative evidence is inadmissible.
The packet is bounded to 8 MiB and 16,384 chains; exceeding either bound refuses
the observation and requires a smaller explicit scope, without dropping members.
All source contributions are rechecked inside the existing read lifetime.

`hashmarks.dependency_verification_validation.validate_dependency_verification(
packet, observation)` replays retained composition, native dependency paths,
nomination identities and exact logical membership without repository reads.
Replayed structured values retain their JSON scalar types: booleans and integral
floats cannot substitute for integer query bounds, generation counters or membership counts,
even after a caller recomputes packet content identities.
This is content integrity and correspondence, not authentication, live freshness,
native test collection, execution admission or certification. Current-source
qualification requires a fresh call through the existing observer owners.

The uv adapter accepts optional `distribution_metadata` entries containing an
exact selected `node_id`, `METADATA` bytes as `metadata`, and optional `RECORD`
bytes as `record`. The caller selects and captures those artifacts; Hashmarks
does not discover an interpreter, inspect an
ambient environment, install a package, import dependency code or scan dependency
implementations. `Name` and `Version` must match the one explicit uv selection.
That correspondence preserves the caller's environment/artifact claims; it does
not authenticate the installed distribution or establish source equivalence.

The edge adapter translates listed `.py` members in `RECORD` into the existing
producer-neutral v3 `module-ownership` facts. Distribution names are never treated
as import names. Namespace contributors remain separate owners; stub-only `.pyi`
members, unsupported native extensions, paths outside the import root and
top-level declarations alone do not prove a runtime owner. `RECORD` hash/size
columns are opaque producer syntax covered by the artifact fingerprint; they
are not interpreted or verified against installed file bytes. Each supplied
physical artifact has its own byte fingerprint and source identity. Metadata
completeness, module coverage and repository consumer
coverage remain distinct. Module-ownership coverage is always incomplete for this
adapter: arbitrary namespaces, loaders, optional providers and runtime mutations
cannot be ruled out from these supplied artifacts.

```python
snapshot = uv_lock_dependency_observation(
    lock=lock_bytes,
    distribution_metadata=[
        {
            "node_id": selected_node_id,
            "metadata": metadata_bytes,
            "record": record_bytes,
        }
    ],
)
observation = codemap.dependencies.observe(snapshot)
consumers = codemap.dependencies.consumers(
    observation,
    source_paths=["src/example/bridge.py"],
    node_ids=[selected_node_id],
)
```

`CodeMap.dependencies.consumers` is the registered command-free
`hashmarks.dependency-consumers.v1` observation. Explicit paths choose a bounded
source scope; they do not assert that an import exists. The native Source owner
qualifies bytes/revisions, the shared Python AST cache provides syntax, and actual
static import statements establish returned import rows. Each row retains its
source member, conditional/deferred status, metadata owner ambiguity and source
provenance. Relative/local-shadowed imports do not acquire external ownership.
The existing relationship owner supplies unchanged bounded advisory downstream
relations; no second impact graph is constructed. No row asserts that a runtime
import executed successfully or that a verifier is sufficient.

Python ownership requires the semantic `pypi` ecosystem; the adjacent native
JavaScript/TypeScript profile uses `npm` ownership from supplied package-lock
installation namespaces. Other ecosystems retain explicit unsupported capability.
Module namespaces, such as Maven/JPMS names that happen to have the same spelling,
cannot become Python or npm consumer ownership. These are supported semantic
profiles, not tests of producer kind or adapter name.

The observation rejects stale/foreign/tampered dependency packets and rechecks
source members before returning. Missing, denied or malformed source, missing
metadata and bounded/truncated output cannot establish absence. The result always
keeps `consumer_scope.completeness: incomplete` and
`negative_evidence: not-admissible`. A complete syntax observation of explicitly
named members is not a closed dependency-consumer universe. Consumer admission,
any justified broader proof, process execution, results and certification stay
outside Hashmarks.

Ownership note: observed facts are supplied native distribution/module claims
and current repository import syntax. Authority comes from caller-selected
metadata and native Source observations, with independent completeness/freshness.
The existing dependency, source, import and relationship owners are extended;
no resolver, environment discovery, admission or execution policy is acquired.
Decision: **OBSERVER**.

**Status: normative dependency-evidence architecture.**

Hashmarks dependency evidence has one direction of travel:

```text
Maven evidence ──> Maven adapter ──┐
                                   │
uv.lock evidence ─> uv adapter ────┼──> general Hashmarks dependency evidence model
                                   │
npm package-lock evidence ────────┤
future Gradle/Cargo/etc. ─────────┘
```

Package-manager and resolver semantics belong at the adapter edge. The shared dependency model owns only producer-neutral dependency facts, evidence authority, completeness, provenance, identity, delta, and bounded queries.

## The boundary

An adapter may know how Maven, uv, Gradle, npm, Cargo, an SBOM producer, or another resolver represents dependency information. Core dependency qualification must not.

The adapter translates producer-native material into the general `hashmarks.dependency-resolution.v3` contract. After that translation:

- core code must not branch on producer names such as `maven`, `uv`, `gradle`, or `npm`;
- core code must not interpret producer-specific source-format names;
- a producer-specific field must not be added to the shared schema merely because one adapter exposes it;
- a new ecosystem integrates by translating into existing semantic facts or by first extending the general semantic model with a producer-neutral concept.

If a proposed rule can only be explained as "Maven does X" or "uv.lock looks like Y", it belongs in the adapter unless the same rule can be stated independently of that producer.

## Physical source versus semantic authority

A dependency evidence source has two different identities that must not be conflated.

### Source kind

`kind` identifies the physical or logical producer format. It is provenance.

Examples:

- `maven-dependency-tree`;
- `maven-dependency-list`;
- `uv-lock`;
- a future `gradle-resolution-result` or `cyclonedx-sbom`.

Core dependency semantics treat source kind as opaque. Source kind is not permission to establish a fact.

### Authorities

`authorities` declares which general dependency facts the source is qualified to support.

The current semantic authorities are:

- `selection` — concrete selected dependency-node identity;
- `resolution-graph` — roots and dependency relationships;
- `resolved-inventory` — membership in a resolved dependency inventory;
- `module-ownership` — module-to-distribution ownership evidence.

One physical source may carry several authorities. Adapters must not fabricate duplicate source identities merely to satisfy different semantic uses of the same bytes.

For example, one `uv.lock` source can support selection, graph, and resolved-inventory facts. Maven tree and Maven list evidence may remain separate physical sources because they are separate producer artifacts, while the list source can support both resolved inventory and module ownership.

The general invariant is:

> A fact or completeness claim may be no stronger than the cited evidence source's declared semantic authority, completeness, truncation, context, and provenance.

Source completeness and semantic coverage are separate axes. Source completeness says whether the supplied producer artifact/observation itself is complete and untruncated within its declared context. Coverage says whether a specific semantic domain is exhaustive. A physically complete source may therefore support incomplete `module-ownership` coverage, and carrying an authority never by itself makes that authority complete.

Semantic authorities are producer/caller declarations inside an external observation. Core qualification checks that facts and coverage do not exceed those declarations; it does not infer authority from `kind` or independently certify the external producer. Repository truth remains governed by the normal Hashmarks correlation and repository-evidence boundaries.

`producer_digest` is an adapter-computed or caller-supplied byte fingerprint; core does not independently verify arbitrary external bytes. It does not establish physical artifact identity: two distinct artifacts can have identical bytes. Core enforces unique `source_id` values within an observation, while each adapter is responsible for assigning one source identity to each supplied artifact and reusing that identity across all of its semantic authorities.

The invariant is **not**:

> A fact of type X must come from source kind Y.

## Semantic facts

The shared model owns these concepts independently of producer syntax:

- logical components;
- concrete selections;
- contexts;
- roots;
- dependency relationships;
- resolved inventory membership;
- contextual module ownership;
- coverage/completeness/truncation;
- repository-input binding;
- observation, definition, and resolution identities;
- factual deltas;
- bounded dependency queries and explicit omissions.

Producer-native coordinates, lockfile source tables, Maven scopes/classifiers, workspace encodings, command output prefixes, and similar details are adapter concerns. They may be normalized into general fields only when the general field has the same meaning.

`scope` is an opaque JSON map of semantic conditions under which the same resolution question is asked. It may be empty. Adapters must keep producer format, evidence names, and ecosystem labels out of `scope`; those belong in `producer`, source `kind`, or other provenance fields. Core hashes the canonical map without interpreting its keys. A change to a semantic condition, such as an interpreter constraint, changes the definition.

`definition_identity` covers semantic scope, contexts, and roots without evidence references. `resolution_identity` covers that definition and the semantic components, selections, inventory, and relationships. `observation_identity` also binds producer metadata, physical evidence sources, coverage, module ownership, repository inputs, and repository binding. Changing only the producer therefore preserves resolution comparability while changing the observation identity. Delta remains factual and does not certify either producer.

Qualified observations expose `root_evidence` separately from semantic `roots`, so consumers can revalidate the evidence references bound by `observation_identity`. Public dependency queries, deltas, correspondence, and correlation revalidate normalized structure and content identities before using a supplied packet. This detects alteration or inconsistent reuse; because the hashes are not signatures, it does not authenticate the external producer or turn caller-declared authority into repository truth.

### Derivation authority

Built-in adapters declare a stable `producer.adapter_semantics` token that identifies the semantic interpretation contract used to translate producer-native bytes. This token is not the package version, implementation commit, or producer artifact schema version. Refactors that preserve interpretation keep the same token; a semantic interpretation change requires a new token.

`CodeMap.dependencies.derivation_authority(observation)` is a pure read-only projection over an already-qualified v3 observation. It revalidates the supplied packet and returns schema `hashmarks.dependency-resolution-derivation.v1` with:

- the existing definition, resolution, and observation identities;
- exact repository binding and repository-input equivalence;
- the producer metadata and explicit adapter semantic-contract token;
- Hashmarks qualification semantics `hashmarks.dependency-resolution-qualification.v3`;
- every observation evidence source plus the exact contributing source IDs;
- the producer-neutral semantic authorities supported by those contributing sources;
- a deterministic `derivation_identity` over that authority.

The derivation projection is intentionally not a history store or another repository identity. It can be computed from any explicit, structurally valid qualified packet, including a caller-retained before/after endpoint that is no longer current. It never scans Git history, executes the producer, or persists an observation. If adapter semantics are not explicit, derivation authority fails closed rather than guessing from producer kind or schema version.

### Scoped input and inventory assessment

`CodeMap.dependencies.assessment(observation)` validates a retained v3 packet,
then reobserves only its explicit `repository_inputs` through bounded, byte-backed
Source observations. It returns `hashmarks.dependency-resolution-assessment.v1`.
This operation does not index the repository or execute a resolver.

The result keeps these authorities separate:

- `repository_freshness` describes the original repository/CodeMap binding.
- `source_scope.freshness` compares recorded member revisions with current native
  Source reads for exactly the nominated inputs. Matching stable byte observations
  can establish scoped currentness while repository-wide freshness is unknown.
- `source_scope.source_equivalence` compares the producer's original revision
  claims with current source. Missing claims stay unknown; current bytes never
  retrospectively prove what an external producer read.
- `resolved_inventory.contexts` includes every declared context, including contexts
  with missing inventory coverage. Its completeness and semantic negative-evidence
  qualifications use the existing dependency query coverage authority.

The aggregate `resolved_inventory.negative_evidence` is admissible only when all
declared contexts have complete, untruncated inventory coverage, all nominated
inputs are available and current, and all producer revision claims match.
Incomplete, missing, truncated, denied, oversized, unstable or unbound evidence
cannot establish absence. The source budget is 8 MiB per input; unavailable source
retains its native reason. Revalidation rejects an input changing during the call.
The result is request-local evidence, not a stored observation or execution policy.

### Ecosystem-qualified version predicates

The existing package projection accepts an optional typed `version_predicate`
instead of an exact `version`. It delegates Python/PEP440 and npm range meaning
to their selected library dialects and records match/nonmatch/unclassified facts
for the full observed package candidate set before output bounds. Native package
presence, source currentness, predicate interpretation and consumer completeness
remain separate. Predicate/interpreter evidence participates in retained
projection identity and is rechecked before current-source requalification.
See [Dependency projection](DEPENDENCY_PROJECTION.md#ecosystem-qualified-version-predicates)
for request shape, supported dialects, bounds and unknown behavior.

### Explain projection

`CodeMap.dependencies.explain(observation)` is a pure read-only explanation of one already-qualified dependency endpoint. It returns schema `hashmarks.dependency-resolution-explain.v1` and contains:

- a compact semantic-result summary using the existing definition, resolution, and observation identities;
- the declared contexts and roots;
- bounded counts for components, selections, inventory rows, relationships, and module-ownership rows;
- the complete `hashmarks.dependency-resolution-derivation.v1` projection.

Explanation is endpoint-local. It does not require the observation to match the current CodeMap generation, does not look up an older generation, and does not search Git. A caller can therefore retain one explicit packet during an agent work window and explain it later without Hashmarks retaining a historical timeline.

### Endpoint delta and independent change axes

`CodeMap.dependencies.delta(before, after)` returns schema `hashmarks.dependency-resolution-delta.v3` and compares two structurally valid qualified packets supplied explicitly by the caller. Repository identity and CodeMap generation are both comparison axes, not a request for Hashmarks to reconstruct either endpoint.

The existing semantic component/selection/inventory/relationship delta remains factual. In addition, `change_axes` keeps independent dimensions separate:

- `repository_identity`;
- `repository_generation`;
- `semantic_definition`;
- `semantic_resolution`;
- `observation`;
- `adapter_semantics`;
- `producer_provenance`;
- `repository_inputs`;
- `physical_evidence_topology`;
- `physical_evidence_content`;
- `evidence_qualification`;
- `coverage`;
- `module_ownership`.

Most axes are `changed | unchanged`. `adapter_semantics` and `physical_evidence_content` may be `unknown` when the endpoint does not provide enough explicit provenance, and `semantic_resolution` is `not-comparable` when the semantic definition changes. These are factual comparison axes, not causal claims.

Physical evidence topology and content are deliberately independent. Moving from one physical source identity to another with equal bytes reports topology change while content remains unchanged. Changing a producer digest under the same source topology reports content change without manufacturing a semantic dependency change.

Repository identity may itself differ between endpoints and is reported factually in `change_axes`. Hashmarks does not infer that the endpoints belong to one Git branch, one worktree lineage, or one causal history; the caller selected the endpoints. Different generations and repository identities are therefore explicit endpoint evidence, not historical storage.

For comparable endpoints, the delta also exposes
`component_selection_transitions` as a compact producer-neutral projection over
the same qualified selection facts. Each row is keyed by stable
`component_id` and contains only semantic selection changes for that surviving
component:

- `removed` contains before-only selection summaries;
- `added` contains after-only selection summaries;
- `changed` contains explicit before/after summaries when the same `node_id`
  changed semantically.

Selection summaries retain `node_id`, `version`, `source`, `marker`, and
`contexts`, but omit physical evidence references because the parent delta
already carries endpoint authority and provenance. Components added or removed
as a whole remain represented by `components_added` /
`components_removed`; they are not duplicated as component-selection
transitions.

This projection is grouping, not interpretation. Hashmarks does not pair several
old selections with several new selections, choose a winner, compare ecosystem
version ordering, or label a transition as an upgrade/downgrade. A consumer may
render the unambiguous one-removed/one-added case as `old -> new`, while
simultaneous versions, variants, sources, markers, and context changes remain
explicit lists. Relationship-only changes produce no component-selection
transition, and non-comparable definitions expose no transition projection.

**OBSERVER:** comparable deltas also expose `selection_changes` with `added`, `removed` and
`changed` endpoint facts; changed entries retain separate `before` and `after`
rows. Each row carries the exact normalized `component`, `selection`,
`component_selection_count`, `inventory`, `roots` (root-evidence rows),
`incoming_relationships` and `root_relationships` (incoming relationships from
declared root nodes). Consumers can read an endpoint's package name, version and
scoped incoming facts without joining raw tables or reconstructing root meaning.
Markers, contexts and evidence-source references remain intact. The existing
delta binds both qualified endpoint observation identities and repository
bindings. These projections describe declared facts within those endpoints;
empty rows do not upgrade coverage, prove global absence, or decide which
dependency changes are acceptable. Existing dependency queries retain path and
negative-evidence qualification authority.

`hashmarks.dependency_delta_validation.validate_dependency_delta(delta, before,
after)` replays the existing native delta owner over the two qualified retained
endpoints and compares the exact canonical result, including all selected facts.
It performs no repository reads and does not authenticate the caller, refresh an
endpoint, or decide whether the change is acceptable.

### MCP projection modes

The existing read-only `dependency_codemap` MCP tool keeps `result_mode="observation"` as the default and preserves its existing `hashmarks.mcp-dependency-codemap.v1` response shape.

Two opt-in transport projections reuse the Python/domain owners directly:

- `result_mode="explain"` returns `hashmarks.dependency-resolution-explain.v1`;
- `result_mode="compare"` requires a bounded caller-supplied qualified `previous_observation` and returns `hashmarks.dependency-resolution-delta.v3`.

Queries are valid only in observation mode. A previous observation is valid only in compare mode. The MCP process does not retain endpoint history, search Git, reconstruct a previous repository, or invent a separate comparison schema.

The v3 snapshot surface is fail-closed: unknown top-level and typed fact/source/coverage fields are rejected rather than silently normalized away. A v3 relationship has `kind: dependency`; other kinds are rejected, including when a supplied observation is replayed through queries or delta. Dependency-correlation request and row mappings are fail-closed for the same reason; caller metadata that is not part of the correlation contract is not silently discarded. `producer` metadata and semantic `scope` remain intentionally opaque JSON maps. Pure observation queries/deltas may be replayed from a structurally valid packet, but correspondence/correlation that combines dependency evidence with live repository intelligence requires the packet's repository identity and CodeMap generation to match the current CodeMap.

`dependency_import_correspondence()` treats `source_path` and `import_target` as caller-selected query claims. For each context, it uses the first observed module-ownership row in exact-to-parent candidate order; an observed empty or incomplete exact row does not borrow authority from a parent. The result names every selected context/module pair and retains its evidence-source references, qualified dependency observation identity, producer, and repository binding. It does not assert that the source file contains the requested import.

`dependency_evidence_correlation()` emits `hashmarks.dependency-evidence-correlation.v2`. Its generated bundle IDs derive from normalized row content, with deterministic occurrence suffixes for duplicate rows, so request and anchor ordering do not change the nested evidence-definition identity. Each dependency link names its bundle, dependency observation, and exact evidence-source IDs. The envelope retains the producer, repository binding, and referenced source descriptors once as `dependency_provenance`. These remain caller-owned dependency claims correlated with repository evidence, not causal conclusions.

## Coverage and negative evidence

Coverage `kind` is a semantic domain, not a producer/source format. The current coverage domains are `selection`, `resolution-graph`, `resolved-inventory`, and `module-ownership`.

`selection` coverage owns exhaustiveness of selected-node/context membership and therefore bounds `contexts` query completeness. Graph coverage owns graph traversal/absence, inventory coverage owns inventory membership/absence, and module-ownership coverage owns module-owner absence. One domain must not stand in for another merely because a current producer emits them together.

Each dependency query accepts only fields used by its operation. Bounds must
be integers. Supplied identifiers must be nonblank strings. After trimming
surrounding whitespace, node, target and component IDs and contexts have the
same 512-character limit as their observation fields. Module names have a
4,096-character limit.

Omit an optional filter to leave that dimension unrestricted. For example,
`{"operation": "inventory"}` enumerates the inventory within the result bound.
An explicit `null`, empty string or whitespace-only filter rejects the query
batch, even when the observation has only one context.

Graph traversal never crosses declared context boundaries: an observation with multiple contexts requires an explicit context. Within one context, marker-qualified relationships and edges incident to marker-qualified selections remain facts but are not flattened into unconditional node topology. Traversal follows unconditional edges only and reports reachable conditional edges as `conditional-edge` omissions; a query starting from a marker-qualified selection reports `conditional-selection` unless it asks for the trivial zero-length identity path. Such omissions make the result incomplete and prevent authoritative negative evidence. Relationship multiplicity by marker/effective scope remains in the observation and delta, while unconditional node-topology traversal collapses duplicate source-target edges.

Each result in a dependency query batch owns its returned rows, including
nested evidence references, module owners and graph selections. Consumers may
edit a result without changing the observation or another result, even for
repeated requests. The copy applies only to retained rows. Coverage and absence
still use the full relevant observation before preview limits.

A missing component ID is admissible absence only when selection coverage is complete in every declared context. An explicit module-ownership row with no owners retains `state: unresolved` to describe link cardinality; it supports an absent-owner query result only when both that row and the relevant module-ownership coverage are complete. Incomplete or unknown rows do not become negative evidence because another source declared complete coverage.

A coverage claim must:

1. name a supported semantic coverage domain;
2. cite evidence with matching semantic authority;
3. remain within the cited source context;
4. never claim `complete` when any cited source is incomplete or truncated;
5. preserve empty-but-complete observations when emptiness itself is valid negative evidence.

Every cited source must support the claimed fact or coverage domain; one qualified source cannot lend its authority to another source listed in the same row. Complete graph coverage does not require a root: an empty graph and a graph whose producer identifies no root are both valid observations. Absence is admissible only within the separately complete, untruncated coverage domain and declared context.

Dependency negative evidence, ownership, queries, deltas, and correspondence retain `producer_authority: caller-claimed`. Their `qualified-external-observation` authority describes Hashmarks' structural qualification of a caller claim, not independent proof of the producer's truth. MCP and correlation envelopes that combine repository and external evidence label the dependency subprojection explicitly.

Do not infer negative evidence from the mere existence of a producer artifact. Negative evidence comes from qualified semantic coverage.

## Adapter rules

Every dependency adapter must satisfy all of the following:

1. **Execution-free translation.** Consume already-produced repository/external evidence. Do not invoke the package manager or resolver inside qualification.
2. **No dependency-source archaeology.** Do not recursively inspect installed dependency implementation bytes.
3. **One physical source, one source identity.** Do not duplicate one artifact into fake source identities just to represent several semantic authorities.
4. **Explicit semantic authority.** Declare the general facts each source can support.
5. **Preserve ambiguity.** Do not select one owner, version, workspace member, or target when producer evidence is ambiguous.
6. **Preserve context.** Producer-native contexts are normalized, not collapsed.
7. **Preserve completeness and truncation.** Adapter convenience cannot strengthen incomplete evidence.
8. **No causal inference.** Dependency delta and correlation describe factual change/correspondence, not the cause of a failure.
9. **No producer-specific core rule.** If core needs a new rule, state and test it using neutral terminology before changing an adapter.
10. **Cross-producer parity.** Equivalent semantic facts from different adapters must yield equivalent general query/delta behavior even when provenance differs.
11. **Semantic IDs cannot smuggle provenance.** Adapter-generated `component_id` and `node_id` values may encode package/component identity, selected version/variant, and other producer-neutral selection semantics, but must not include adapter names, evidence `source_id`, source-format `kind`, producer digests, or other provenance merely to make IDs unique. Two adapters that claim to describe the same ecosystem identity semantics must normalize compatible IDs or explicitly document why their observations are not identity-compatible.

## Current adapters

### Maven

The Maven adapter consumes already-produced dependency-tree JSON and dependency-list text.

- tree evidence is a Maven source format that can support `selection` and `resolution-graph`;
- list evidence is a Maven source format that can support `selection`, `resolved-inventory`, and `module-ownership`;
- Maven tree/list bytes establish positive facts, but do not by themselves prove semantic exhaustiveness because Maven goals support caller-selected filters; complete graph/inventory coverage requires an explicit caller declaration for the supplied context;
- complete list coverage additionally requires a recognized list header and fully parsed content; Maven's `none` marker and a header-only list can describe an empty complete inventory only when that context was explicitly declared complete, while errors, dependency-resolution warnings that negate metadata completeness, or unexplained content do not;
- module-owner absence is admissible only when the list's module annotations establish complete module-ownership coverage;
- Maven-specific parsing, scopes, classifiers, diagnostic prefixes, and module annotations stay inside the adapter.

Core Hashmarks must not require Maven tree/list source kinds.

### uv

The uv adapter consumes committed/provided `uv.lock` bytes.

A single `uv.lock` artifact is one physical source and may support `selection`, `resolution-graph`, and `resolved-inventory`. It must not be split into synthetic graph/inventory sources when the underlying evidence bytes are identical.

The lock's base, optional-extra, and development dependency tables all contribute graph edges. The adapter retains the one lock context and distinguishes grouped edges with `effective_scope` values such as `extra:mcp` and `dev:lint`. An unsupported group shape cannot yield complete graph coverage.

The current adapter admits only uv lock schema version 1 shapes it can model faithfully. Top-level `resolution-markers` are preserved as producer provenance when package selections themselves do not carry fork membership, and marker-qualified relationship facts remain intact. Node-topology queries traverse only unconditional edges; when a reachable node has marker-qualified outgoing/incoming edges, those edges are not flattened into unconditional reachability and the result records a `conditional-edge` omission, making completeness incomplete and preventing negative evidence from becoming admissible. Package-level `resolution-markers` are rejected because selection fork membership is not yet represented by the general model. Declared conflict sets are also rejected rather than flattened because they encode mutually exclusive extras/groups that Hashmarks cannot yet preserve. Top-level `supported-markers` and `required-markers` are normalized into producer-neutral semantic scope (`supported_environments` / `required_environments`) because they change the environment domain or support constraints of the resolution question; changing them therefore changes definition identity even when the selected package facts happen to remain identical.

uv-specific source mappings, dependency target resolution, markers, and workspace-root interpretation stay inside the adapter.

## Adding another ecosystem

Before adding a Gradle, npm, Cargo, SBOM, or other adapter:

1. identify the producer-native artifacts and their exact provenance;
2. state which existing semantic authorities each artifact can support;
3. separate semantic resolution-domain constraints from producer bookkeeping: normalize the former into general `scope`, keep the latter in provenance, and reject producer constructs whose semantics the general model cannot represent;
4. validate producer identity/coordinate field types before normalization; do not turn malformed booleans/numbers into authoritative strings;
5. treat completeness as an authority claim, not a parser side effect: if the producer can emit filtered/subset artifacts whose filters are not encoded in the bytes, require explicit completeness evidence instead of inferring exhaustiveness from syntax;
6. translate into the existing general facts;
7. add producer-neutral contract tests first when a genuinely new semantic fact is required;
8. emit a `relationships` row only for a traversable dependency edge with `kind: dependency`; keep constraints, conflicts, recommendations, diagnostics, and other non-topological producer facts out of graph traversal;
9. add adapter-specific parsing tests second;
10. add cross-producer behavior tests where another adapter can express the same fact;
11. verify that no core dependency module imports the new adapter or branches on its producer/source kind.

A new adapter is not complete merely because it parses its native format. It is complete when producer-native detail terminates at the adapter boundary and the resulting observation behaves like any other producer of the same semantic facts.

## Regression expectations

Meaningful defects at this boundary require semantic regressions. Especially protect:

- source-format kind remaining opaque to core authority;
- one source carrying multiple semantic authorities;
- fact-to-authority validation;
- coverage-to-authority validation;
- context isolation;
- ambiguity preservation;
- completeness/truncation non-strengthening;
- cross-producer query and delta parity.

Do not add tests whose only purpose is checking adapter names, filenames, or version strings. Tests should prove observable dependency-evidence behavior or an authority invariant.
