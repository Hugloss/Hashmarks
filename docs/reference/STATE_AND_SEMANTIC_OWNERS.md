# Repository state and semantic ownership

**Status: normative maintainer reference.** This document maps repository-intelligence state families to their canonical owners. It exists to prevent a new consumer surface from accidentally inventing a second freshness, delta, relationship, or observation model.

Hashmarks may expose many projections, but a projection does not become a new semantic owner merely because it has a new schema.

## Rule: reuse before adding

Before adding a new state field, state word, delta, identity, freshness result, completeness result, or relationship classification:

1. identify the repository fact being represented;
2. find its canonical owner below and in `docs/maintainers/CODEMAP.md`;
3. extend or project that owner instead of recreating the fact;
4. if no owner exists, document the new owner and why the existing owners are insufficient in the same change;
5. keep new consumer-facing schemas derived from the owner rather than creating parallel generation, cache, graph, or history authority.

A new schema is **not** evidence that a new semantic owner is needed.

Component construction also preserves authority binding. Index obtains workspace
binding from the existing store owner; DecisionScope derives its store and
observation source from Index; Source derives Files/stores from that Index and
requires its exact read scope. Single-input owners derive Source rather than
accepting another independently supplied one. Multi-owner compositions reject
different read-scope authorities. This is a local constructor contract, not a
global admission service or a new repository generation.

Read-scope publication and cleanup also belong to DecisionScope. Fallible
diagnostic initialization must finish before a scope is published; diagnostic
collection failure must release the scope, generation, observation and primitive
reuse state. A failed new collection cannot present an older receipt as its
result. Diagnostic failures propagate without creating repository or execution
authority.

## Cross-owner operations

The [changed-set verification contract](CHANGED_SET_VERIFICATION.md) is owned by
`RepositoryVerification.changed_set`. Its source/test/support classification,
bounded relationships and logical target projection reuse the existing
verification owner. Imports retains bounded import-walk contributors; Source
owns their revisions and rechecks. Index owns Python roots, Native owns retained
project qualification, and Correlation owns runtime/source correspondence.
Conftest/configuration applicability never becomes proof of fixture consumption.
The projection adds no persistent graph, generation, execution or history owner.

For `pyproject.toml`, verification may reuse the parsed pytest table by exact
member bytes after Source qualifies the input. Nomination still checks for
`tool.pytest.ini_options`. Selection can also observe native `tool.pytest`
settings. Each projection receives its own option values. Paths, revisions,
nearer absences and applicability remain specific to the current observation.

Tasks retains a private copy of the verification inputs for each reusable
action map. Verification records the paths, qualified absences and revisions
it observed for pytest import contexts, test roles, compiler configuration and
runner nominations before candidate disclosure. Source rechecks them within
the current read scope. A mismatch or an unqualified check prevents a cache
hit. The existing observation and index generation remain pinned. A new
composition must qualify verification and ownership again. Neither the
public verification request nor the action packet carries the reuse data.

A canonical owner is a responsibility, not necessarily one class or file.
`CodeMap` constructs resources and named components; it inherits no domain
implementation. Internal domain traits belong to their actual component and
never use CodeMap as shared state or a service bag. Construction may initialize
owned state without acquiring that state's semantic or invalidation authority.

The following boundaries define the current component contract. They do not
introduce a dispatcher, interface registry or additional repository authority.

| Responsibility | Existing operation / owner | Contract for consumers |
| --- | --- | --- |
| Stable bytes and content digest | `file_store.py::FileDigestStore.read_bytes_stable` | Returns bytes and their digest from one stable read, or fails with an unavailable/unstable read. It does not establish repository admission, index freshness, or publication. |
| Supplied qualification handoff | `qualification_handoff.py::validate_native_qualification_handoff` | Checks the supplied structure and provenance without collecting tests. The public import through `qualification_units` uses that same function. |
| Developer qualification economics | `_development/qualification_economics.py` | Uses the same single membership and classification snapshot as `qualification_units`. Ordinary observation loads no economics code. The optional qualification root selects the measurement explicitly. |
| Qualification handoff repository binding | `qualification_units.py::validate_native_qualification_repository_binding` | Reuses the existing handoff validator and recomputes current native handoff identity/membership through the same owner. It validates repository evidence only; environment tool requirements/results, release authorization and certification have no owner in this primitive. |
| Identity observation source | `repository_observation.py::RepositoryObservationSource.observe` | Reads one atomic observation through its narrow reader. Unavailable/incompatible transport returns unknown (`None`); the source does not cache observations or depend on CodeMap/indexing. Read scopes own reuse. |
| Repository-file admission | `repository_file_discovery.py::RepositoryFiles.is_admitted`, `iter_files`, `visible_file`, `visible_manifests` | Independently constructed owner of admission/traversal and the loaded policy. `CodeMap.files` is a read-only component reference. Host/control roots are canonicalized once. Discovery and Source can share lexical parent and leaf paths, keyed by exact workspace and relative spelling. Each probe checks current admission and filesystem state. Member symlinks remain excluded. Parser support, readable bytes, and complete semantic coverage are separate questions. |
| Qualified member observation | `repository_source.py::RepositorySource.member` | Composes admission, member revision, availability, and optional bytes. Binding, declaration, and correlation consumers reuse this independent Source owner; ingestion uses stable bytes directly and cannot call back through Source. |
| Consumer evidence bindings | `repository_evidence_bindings.py::RepositoryBindings`, exposed by `CodeMap.bindings` | Owns opaque binding observation, exact endpoint comparison and changed-scope coverage over Source and its read scope. It has no Tasks, packet or root dependency. `repository_evidence_binding_validation.py::validate_bindings_packet` owns pure retained-binding integrity checks, reused by binding delta, declarations and diagnostics. Definition, member revision and completeness remain independent. |
| External evidence correlation | `evidence_correlation.py::RepositoryCorrelation`, exposed by `CodeMap.correlation` | Borrows Source and Bindings to qualify external locator claims and compare explicit endpoints. `evidence_correlation_model.py` owns pure projection values; `evidence_correlation_replay.py::CorrelationPacketValidation` owns retained-packet integrity. Diagnostic validation reuses those pure checks without constructing a live correlation service. External claims, source equivalence, completeness and repository freshness do not strengthen one another. |
| Repository declarations | `repository_declarations.py::RepositoryDeclarations`, exposed by `CodeMap.declarations` | Owns the existing declaration observation, discovery, derivation and explanation implementations. It borrows Bindings, with Source/Files/read scope from that same owner. Provider selection is call-local; previous observations affect only comparison. No provider foreign keys, inferred correspondence, semantic graph or retained provider state are introduced. |
| Public declaration source selection | `repository_declaration_selection.py::source_declaration_providers` | Translates explicit CLI/MCP source selections into existing backend/interface providers. It validates the request shape, then delegates path/name/semantic bounds to those producers. It reads no source, keeps no state, and owns no syntax, discovery registry or evidence authority. |
| Dependency observations | `repository_dependencies.py::RepositoryDependencies`, exposed by `CodeMap.dependencies` | Owns the existing internal dependency observation, correlation, derivation, comparison and bounded source-consumer implementations. It borrows Source, qualified Imports, repository Correlation and advisory Relationships within one read scope. Package predicates classify retained selection versions through explicit library dialects before output bounds; package-presence and current-input qualification retain their existing owners. Producer syntax terminates in adapters; semantic authority, physical source kind, completeness and coverage stay distinct. There is no root/task dependency or resolver execution. |
| Dependency consumer projection | `dependency_projection.py::DependencyProjectionMixin`, within `RepositoryDependencies` | Composes existing qualified dependency queries, scoped assessment, native Source and consumer observations. Requalification validates the retained envelope before source reads, preserves the original v3 binding/member baseline, and rechecks all nominated inputs. Current membership is separate from historical coverage; current consumer joins retain the strict original graph binding. It stores no history and owns no resolver, new graph or execution policy. |
| Changed-path composition and reuse | `repository_changes.py::RepositoryChanges`, exposed by `CodeMap.changes` | Owns existing impact, refresh, post-change, brief, freshness, snapshot and delta implementations. It borrows Tasks and Relationships, with Source/Index from the same task owner. Snapshot and impact memos belong to one exact read scope. Compositions bind the first qualified input generation and reject publication drift; cached snapshots validate that same binding before return. Explicit endpoint comparison never recollects another current endpoint. |
| Cross-repository projection | `cross_repository_evidence.py::RepositoryCrossRepository`, exposed by `CodeMap.cross_repository` | Consumes Changes and its exact task facts. Caller-nominated boundaries, identities and explicit relationships remain evidence; no service discovery, inferred graph or lifecycle state is introduced. |
| Evidence economics | `intelligence_economics.py::RepositoryEconomics`, exposed by `CodeMap.economics` | Consumes one Changes snapshot and the pure profile projection. Optional delta economics compare that same endpoint; invalid retained input rejects before current observation. Byte measurements do not choose execution, retries, schedules or certification. |
| Aggregate views and status | `repository_intelligence_query.py::RepositoryViews`, exposed by `CodeMap.views` | Composes named Changes, CrossRepository, Economics and Structure operations. `evidence_profiles.py::EvidenceProfileProjection` formats supplied snapshot values without live repository services. Full status combines Index facts with existing native/watch qualification in one committed workspace-store read snapshot. Index status uses the same store mechanism and remains index facts only. Status callbacks cannot publish through the reader connection. |
| Read-only worktree fusion | `worktree_overlay.py::WorktreeOverlay` | Borrows base Index, Search and DecisionScope plus an optional immutable artifact database path. It owns only its local CodeMap and retains no borrowed base root. Sync and fused reads bind both the base publication generation and fingerprint; only caller-requested resync adopts another binding. No worktree creation, Git mutation or execution control belongs here. |
| Generation-bound read scope | `decision_session.py::DecisionScope.session` and `.observe`, exposed by `CodeMap.reads` | Owns primitive query reuse and diagnostics for one existing store generation and atomic identity observation. Nested scopes share an immutable `ReadScope` value. `.observe` recomputes only the read stage after member drift, preserving the caller's original before snapshot and sync facts. Index reconciliation atomically checks the expected generation and returns the exact publication adopted by the next read. Nested observations propagate refresh requests to their outer owner; another writer or repeated drift fails closed. Task-evidence preparation uses `reconcile_decision` around its staged read. Ended scopes cannot supply another scope's final task/snapshot/impact/ownership memo; those paired memo values remain domain-owned. The static `ReadScopeOwner` port has no state, registry or runtime policy. |
| Parsed artifact | `parsers.py::parse_source`, `artifact_key_for` | Interprets supplied source under the supplied content revision and parser signature. File-backed ingestion must bind the supplied digest to the bytes actually parsed. Mechanisms do not own repository admission or generation. |
| Native source syntax | `providers.py::TreeSitterRangeProvider.syntax_tree`, `source_grammar`; projections in `ecmascript_syntax.py` | The configured provider owns parsing and rejection of malformed/recovered syntax. Grammar selection distinguishes JavaScript/JSX, TypeScript and TSX. Indexing, public Source, verification and TypeScript resolver inputs share admitted syntax and its module declarations. Source bytes/revision and provider/grammar identity remain binding; operation-local tree reuse adds no repository observer or persistent cache. |
| Python module syntax | `python_ast_cache.py::parse_python_ast`, `read_python_source`, `read_python_ast` | Full-module parsing uses the native Python grammar through one owner. A stable read supplies exact input identity. Only successful parsing can establish new syntax facts. `python_ast_session()` permits bounded operation-local reuse keyed by exact source and grammar signature. Shared trees are immutable to consumers. Reuse establishes neither member identity nor freshness. |
| Qualified source-local bindings | `source_bindings.py::SourceBindingsMixin.bindings`, exposed by `CodeMap.source.bindings` | Extends Source with bounded Python/ECMAScript declaration, reference, alias, string and conditional default/argument facts over admitted syntax. Full bounded lexical scope is qualified before result clipping. Source owns revision/freshness; native parsers own syntax; language interpreters own supported source-form qualification. Runtime targets and imported implementations remain unestablished, semantic coverage incomplete, and negative evidence inadmissible. No persistent binding graph or import-resolution dependency is introduced. |
| Parsed artifact reuse | `store/_artifacts.py::ArtifactStore`, `store/_decode_reuse.py::ParsedArtifactReadReuse` | One bounded, SQLite-invalidated view holds either the full decoded artifact or its key, source digest, language and parser. A current workspace row can use the compact fields to confirm Git base reuse. A write requires a full artifact. `parsers.py::matches_artifact_key` re-derives the address for the member grammar before Index accepts cached evidence. The compact fields confer no source freshness or publication authority. |
| Index publication | `indexing_lifecycle.py::RepositoryIndex.sync` and `store/_map_store.py::WorkspaceMapStore.publication_transaction` | Index owns ingestion, reconciliation, import roots and discovery coverage. Both full indexing and member reconciliation call `derived.py::derive_file_nodes` once per write. The store checks the path and artifact binding, compares previous nodes under the writer transaction and publishes rows and metadata atomically. `sync.discovery_scope` records a versioned proof of a matching full discovery pass without skipped inputs. A successful scoped sync may retain that baseline; a skip invalidates it. Earlier unversioned markers do not prove this scope. A change to the qualification advances the existing generation even when file digests stay the same. A sync with skipped inputs does not bind the identity generation or authorize clean watcher continuity. The marker establishes neither freshness nor complete semantic coverage. Consumers call `CodeMap.index`. Index remains independent of Source, read scopes and relationship caches. |
| Persistence facade | `hashmarks/store/__init__.py` | The only public import surface for storage: `WorkspaceMapStore`, `ArtifactStore`, `WorkspaceStateMismatchError`, `RepositoryIndexEconomics`, `MAX_REFERENCE_QUERY_ROWS`, `FileReuseRow`, `ArtifactReads` and `configure_symbol_indexes`. Private modules (`store/_map_store.py`, `store/_queries.py`, `store/_artifacts.py`, `store/_decode_reuse.py`) own the SQLite map store, query mixin, artifact store and decode reuse. Storage never imports CodeMap, Git observation or `subprocess`; outside production code never imports `store._*`. |
| Git observation | `codemap/git_observation.py` | `git_base_identity` observes the tree of HEAD. `git_overlay_paths` reads porcelain status. An empty set means Git reported no changes outside excluded state paths. It cannot prove unchanged bytes. Failed or incomplete observations return `None`. Map sync reports an observed count, including zero, or a null count with `overlay_observation` set to `unknown` after a failed status probe or `skipped` when no status probe ran. `git_common_dir` identifies the shared Git anchor when available. |
| Cache locations | `codemap/cache_locations.py` | `default_artifact_db` shares a cache only for a proven Git common directory. Otherwise artifacts live in the bound state directory. A state-local artifact store skips shared base snapshot reads and writes. CodeMap defers creating a missing default database until the first artifact write. If opening or writing the managed shared cache fails with an access/read-only error, CodeMap may use its already-bound state-local artifact database; a successful sync records that selected database for reopening. No base snapshots are published from the local fallback. An artifact I/O failure that cannot be recovered does not publish an empty complete index. Explicit databases open immediately and never fall back. The 24-hex address rule remains valid for Git worktrees and existing workspace keys. Explicit shared cleanup can still retire old keys without migrating them. |
| Persistence records | `hashmarks/records.py` | Sole defining owner of the data exchanged across the storage boundary: `ParsedArtifact`, `ArtifactBinding`, `SymbolRecord`, `EdgeRecord`, `LexicalRecord`, `EvidenceVisibility`, `qualified_symbol_span`, `DerivedNode` (with its schema/producer constants), the transient `DerivedFileNodes` binding, `ProjectNode`, `ProjectEdge` and `NativeFileEdge`. Records carry no parsing, derivation or storage behavior and never import CodeMap or storage. |
| Qualified import identity | `import_resolution.py::RepositoryImports` | Produces bounded repository import/re-export identity. Retrieval, relationship, and verification consumers preserve unresolved/ambiguous results rather than resolve again by short name. |
| Native evidence | `native_evidence.py::RepositoryNativeEvidence`, exposed by `CodeMap.native` | Owns producer import/enrichment, repository admission before publication, and source/provenance freshness qualification through its internal `EvidenceFreshnessMixin`. It consumes Files, Source, DecisionScope and the existing store publication transaction directly; it has no CodeMap or relationship-owner back-reference. Producer translation stays in native adapters. |
| Structural observations | `structural_locality.py::RepositoryStructure`, exposed by `CodeMap.structure` | Owns bounded structural search, source-qualified direct calls/callers, locality and related test-path projection. It borrows Source, Imports, Native and Relationships directly. The filesystem lifecycle analyzer receives Source, Imports, Relationships and one typed direct-call resolver rather than a component back-pointer. Typed packet values and their existing serialization identity live in `structural_locality_model.py`; pure supplied-packet comparison lives in `structural_locality_delta.py`. No task policy or verification-selection owner is a dependency. |
| Candidate retrieval and reuse | `find_engine.py::RepositorySearch`, exposed by `CodeMap.search` | Owns indexed find/task retrieval, ranking, single-flight, bounded query results and retrieval-contributor freshness. Its internal retrieval/diagnostic implementations share this owner. Selected/recent authority paths belong to Tasks. Search exposes immutable cached contributor inputs for reconciliation without claiming currentness; foreign components cannot mutate its caches. A find result carries its original normalized route into presentation. |
| Repository ownership and proof | `ownership_graph.py::RepositoryOwnership`, exposed by `CodeMap.ownership` | Owns repository risk/relationship observations, import-path reuse, candidate nomination and final ownership proof. Internal `ownership_candidates.py`, `ownership_candidate_evidence.py`, `ownership_candidate_resolution.py` and `ownership_nomination.py` preserve the existing algorithms. Analyzers consume Source, Imports and exact relationship/query capabilities rather than CodeMap or Ownership as a service bag. Nomination and proof reject an expired or different read scope. |
| Owner-bound verification | `evidence_verification.py::RepositoryVerification`, exposed by `CodeMap.verification` | Consumes a scoped `VerificationRequest` containing normalized task input, explicit nominee/admitted/unresolved status and supplied owner/test candidates. It has no Tasks or CodeMap dependency and cannot select edit authority. Relevance, declared test plans and explanation/correspondence projections preserve completeness, reference identity and unknowns. |
| Verification identity uncertainty | `verification_relevance_model.py::_VerificationRelevanceState` | Accumulates import, direct and indirect reference uncertainty within a single verification observation. `verification_reference_syntax.py` may reuse immutable Python reference facts for the same exact bytes, grammar, binding bound and typing mode. Each observation rechecks local typing shadowing and qualifies origins through RepositoryImports. Ownership consumes the resulting verifier qualifier and its observed causes before presentation limits. No additional durable state is introduced. |
| Task observations and authority freshness | `repository_tasks.py::RepositoryTasks`, exposed by `CodeMap.tasks` | Owns normalized `TaskObservation` reuse, task action/entry/verification views, receipts and bounded selected/recent authority-path freshness. One active read scope binds the observation and its normalized query; ended scopes cannot replay it. Ownership nominates/finishes proof and Verification returns qualifiers through explicit values. Explicit Python-file field disclosure borrows RepositoryDeclarations in that same read scope; syntax and qualification remain declaration-owned. Bounded lexical source excerpts borrow Source's exact bytes/lines. Bounded test-declaration disclosure borrows current Index/Reads spans and revision; ambiguity, selected tests and sufficiency remain unchanged. Source owns the shared mechanics of caller-supplied contributor reconciliation/restoration. No execution or certification state is introduced. |
| Context disclosure and reuse | `repository_context.py::RepositoryContext`, exposed by `CodeMap.context.build` | Owns disclosure assembly, instruction-query seed nomination, context single-flight and the meaning of its borrowed `ContextCache`. Source still owns qualified bytes and explicit instruction-path observation. Stateless supplied-action disclosure/role accounting belongs to its `WorkContextProjection` implementation in `work_context.py`; it needs no CodeMap or repository resource construction. |
| Repository relationships and reuse | `evidence_graph.py::RepositoryRelationships`, exposed by `CodeMap.relationships` | Owns dependency/reference/project/affected/test observations and the meaning, contents, and validity of its reverse-graph cache. Cache hits require the published generation and the same freshly qualified native-edge inputs. Index no longer calls or writes this upper cache. A no-change sync may reuse it; source/manifest disqualification of native evidence must invalidate reuse even without a new generation. Search owns recent-change query bias; Tasks owns task-seeded adjacency. Neither responsibility is a dependency of this component. |
| Task retrieval | `task_retrieval.py::_find_task_evidence_impl`; bounded disclosure in `task_evidence_retrieval.py` | Produces ranked candidates and explicit bounds. Retrieval rank and source supplements are not ownership or verification proof. |
| Task-owner qualification | `RepositoryOwnership.nominate`, `qualify`, existing `ownership_decision.py` | Ownership establishes the candidate and finishes its qualified proof from supplied verification facts. Tasks composes and projects those values. Intermediate candidate selection is distinct from the final ownership proof; later source-local test disclosure cannot replace task-owner-bound reference facts. |
| Verification relevance | `evidence_verification.py::_verification_relevance` | Consumes the already-selected edit surface and qualified references/locality. Returns relevance, uncertainty, bounds, and selection evidence; never test sufficiency or execution results. |
| Consumer projection | `evidence_packet.py`, `task_evidence_initial.py`, `evidence_presentation.py` | Composes or projects owner-produced facts while preserving qualification and omission accounting. A format cannot independently resolve ownership or source authority. |
| Operation/schema identity | `operation_contract.py` | Domain operations and CLI/MCP/service adapters consume the same registered operation/mode/schema. Domain validation, untrusted-wire validation, and presentation conformance remain distinct boundaries. |

When a meaningful boundary changes, document the operation's owner, typed inputs
and outputs, bounds and revision requirements, state effects, callers and
dependencies, errors, preserved invariants, replaceable mechanism, and direct
owning tests. An existing typed function plus its tests can express this
contract; a new interface class is not required.

Trace operation dependencies rather than treating the mixin inheritance list as
a semantic dependency graph. In particular, qualified member reads may request
index reconciliation. Indexing must not call back through that reconciliation
path merely to obtain bytes; it uses the stable-byte mechanism after admission.
Keep coordination with the existing composition owner, and preserve fail-closed
validation at every untrusted boundary.

### Source syntax and tokenizer ownership

One canonical source parser owns each language family's syntax. ECMAScript
consumers use the configured `TreeSitterRangeProvider` through its existing
syntax capability; they must not construct native parsers or introduce a local
tokenizer. CodeMap's existing composition owner constructs the configured
provider once; a consumer must not call `TreeSitterRangeProvider.auto()` to
silently acquire a different parser. `source_grammar(path)` owns native grammar
selection, including the distinction between `.ts` and `.tsx`; the broader
source-language catalog does not override that grammar. The provider rejects
recovered error trees before any dependent structural fact is published.

`ecmascript_syntax.py` projects fields from the admitted native tree. Index
symbols/imports, public Source facts and verifier import classification must
agree on that syntax. A comment, inert string, malformed program or unavailable
parser cannot create a structural import or declaration through a regex
fallback. Exact source-byte offsets and type-only syntax remain explicit;
syntax does not by itself prove a runtime target or complete semantic coverage.

Within a coherent operation, a consumer passes the already admitted tree to
downstream projections instead of reparsing unchanged bytes. Reuse is bound to
the same bytes, native grammar and provider signature. Another source revision,
grammar or provider cannot inherit that result. Separate indexing and read
operations may parse again through the same owner; there is no global AST
cache, path/mtime identity, additional provider registry or new generation.
`TreeSitterRangeProvider.syntax_session()` supplies bounded, context-local reuse
to the existing read/observation lifecycle. The scope starts before readiness
and source reconciliation, so cold indexing and subsequent Source/verification
projections can share one capture within that observation. Nested operations
share the scope; normal exit and exceptions clear it. Its tree-count and byte
bounds may evict entries and require another parse, changing cost but never
evidence. Failed syntax stays a qualified failure, and a provider change during
capture cannot be stamped onto old facts. Source performs a second canonical
member observation and provider-signature check before returning syntax facts;
intervening drift suppresses the facts and remains unavailable/stale.
Existing Source member qualification/rechecks and indexed artifact signatures
continue to own revision and freshness behavior.

TypeScript's native compiler still owns configuration and module-resolution
semantics. Its resolver consumes canonical source import declarations rather
than rediscovering occurrences with a second source preprocessor. Compiler
resolution provenance remains separate from source syntax and cannot repair an
unknown syntax observation. Python's native AST/token facilities remain
language-specific. Full-module AST creation goes through
`python_ast_cache.parse_python_ast`. The eager `read_python_ast` reader and
the verifier share the same 16-entry file cache. `read_python_source`
captures the original text, exact byte digest and grammar after a stable
read. The verifier can check for matching immutable facts before requesting
the tree. A miss parses the captured text without reopening the path.
Grammar changes invalidate reuse during the read or parse. Cache counters
describe file snapshot lookups, which can now skip parsing.

An existing read/observation scope can
reuse exact UTF-8 input under the native Python grammar signature through
`python_ast_session()`, bounded to 32 trees and 8 MiB of source. Nested scopes
share this operation-local reuse, exit and exceptions clear it, and eviction
may require another parse. File metadata remains only the existing tooling
cache's acceleration key; Source still supplies canonical member bytes and
revision, and no Python cache supplies repository freshness. Lexical retrieval
terms and approximate model-token budgets are separate projections and never
establish structural source facts.

Caller analysis retains at most 512 source snapshots and 8 MiB of input
within one navigation read. Target measurement can borrow a completed
parse from that memo after Source admits the current bytes. Overlap takes
the same memo. Digests already present in the bounded reconciliation
rows can nominate a caller snapshot for another sampled path without
additional queries. The handoff keeps at most one reference per sample
path and consumes it once. It adds no trees or source snapshots.
Neither consumer promotes borrowed trees into the session cache.
The profile releases remaining candidates even when overlap fails.

The Python source reader reuses an exact native path only when its
spelling already matches the absolute lookup key. It still samples the
file identity on every lookup and checks it again after reading bytes.
The grammar signature formatter retains one string keyed by interpreter
implementation and version. Every grammar check still samples both
inputs. Export diagnostics count this work only while obtaining syntax
and retain no filenames, text or syntax identities.

A navigation overlap scan considers each selected path once. It uses
the already-loaded indexed digest counts to decide whether to retain a
newly parsed Python tree for repeated content in that sample. This is
only a retention hint. Every path still requires its own live source and
revision checks, and only the exact text and grammar key can supply a
tree. A stale digest hint cannot authorize reuse. A unique input may hit
an existing tree. On a miss it can be
observed without displacing other entries. The default parser behavior
and both cache limits remain unchanged.

The optional parse observer counts input bytes and repeated misses
across phases. It discards its bounded comparison keys on exit, including
exceptional exit. Neither those keys nor any diagnostic count can select
a tree, qualify a member or alter evidence or cursor identity.

The same observer tracks later use of up to 4,096 successfully parsed
export trees through weak references. A consumer must see the actual
module object to count. Reparsed identical text and detached call facts
cannot transfer a use to another tree. Collected trees leave only
aggregate counts. Eviction does not renew the tracking budget, and
ending the observation clears the remaining weak references.

The ownership guard in `tests/test_semantic_ownership_architecture.py` resolves
absolute/relative imports and aliases, rejects consumer access to native parser
construction, and exercises renamed bypass controls. Behavioral source and
verification regressions separately prove that parser unavailability and
comment/string decoys cannot revive the retired structural fallbacks.

### Python import and caller syntax

`PythonExportBindings` in `python_exports.py` indexes statements by
the names they can write, in source order. The same snapshot can reuse
class bodies and complete function write sets. A wildcard requires the
full ordered scope. Module and class global writes have separate rules.
The index grows with the admitted syntax, independent of how many absent
names a consumer asks about. Each module index can retain up to 64 complete
binding results for authored names, including ambiguous results with all
their competing targets. Line cutoffs, wildcard scopes, class lookups and
unknown results bypass this memo. Reaching the limit leaves the ordered
lookup available. Nothing here retains a second module tree.

Reuse stays bound to the parser tree, absolute path and source identity.
Source-only helpers observe their supplied tree on each call.
`RepositoryImports` still checks current source, alias witnesses and
package conflicts. Structural locality still resolves every call site
and applies the original reference, ambiguity and truncation rules.

`PythonScopes` in `python_binding_scope.py` collects ordered writes during
its existing node visit. Each direct statement or expression keeps its
own write occurrences, including duplicates. Definition headers belong
to the enclosing scope. The body gets its own collection. Classes,
comprehensions, exception handlers, pattern matches and annotation-only
assignments at module or class scope can require a full entry walk.
For these cases the visitor discards the partial collection and uses
the existing `python_exports.py` write rules for that entry.

During construction, `PythonScopes` selects a visitor method once per
concrete node type. It clears the bound methods on success and on error.
`python_ast_cache.known_python_children` enumerates direct children only
for recognized parser field layouts. An unfamiliar layout or missing
required child returns control to Python’s native field traversal.
Scope-specific handlers continue to own definition headers, argument
tracking and comprehension order. Every child passes through the same
visit limit and scope assignment, including operators and contexts.

The direct readers in `python_ast_cache` match both the concrete node
class and its ordered `_fields` tuple. Each lookup checks the current
node. Child sequences remain lazy, so a traversal can stop at its bound
before reading later fields. Dictionary keys precede all values, even
with unpacking. Required keyword-only parameters have no default node.
The readers skip those empty slots and retain operator and context nodes.

Binding qualification begins only after the entire syntax visit fits
the node bound. The temporary collections are consumed during construction.
They supply no subsequent read, alias resolution or freshness decision.

After binding and mutation qualification, `python_call_bindings.py`
uses the lexical scope list to find function and class declarations.
Every call already occurs in visitor order among the mutation candidates.
The projection filters those entries for calls, preserving duplicate and
nested sites. A reference to `__init__` only nominates an initializer
candidate. The original owner, receiver and base checks still decide
whether delegation is supported. Only detached facts can outlive the tree.

### Qualified source binding interpretation

[`source.bindings()`](SOURCE_BINDINGS.md) extends Source's admitted-member
observation with source-local lexical qualification. Python and ECMAScript
interpreters consume full supplied bytes and syntax from their existing native
owners. They do not construct parsers, tokenize another source copy, read files
independently, or infer source facts from display previews. Scope and binding
tables live only for that bounded interpretation; they are not repository
graphs or persistent indexes.

Source owns the common packet, member/provider recheck, generation and identity.
The versioned language interpreter owns the meaning of supported expression
forms and explicit unknown reasons. The operation/schema registry identifies
the public response, while service, CLI and MCP only validate and transport it.
These adapters cannot strengthen a conditional fact, unknown target, incomplete
semantic coverage or stale observation.

The operation qualifies all required bounded lexical scope before projecting
facts. It carries neutral source targets, exact scopes and ranges, supporting
evidence, conditions and reasons. Defaults and one-edge local argument
relationships remain separate conditional facts; a parameter call stays
unknown. Mutable global names do not become runtime call targets.
`RepositoryImports` remains the import-resolution owner and already depends on
Source. Source bindings therefore do not call back into Imports or chase any
imported implementation. There is no new semantic registry, parser, generation,
consumer-policy owner or execution authority.

### Status observations during publication

`WorkspaceMapStore.read_snapshot()` owns the temporary SQLite read transaction
and connection lock used by `RepositoryIndex.status()` and
`RepositoryViews.status()`. Nested status reads share that transaction; they do
not create another generation or retain a snapshot after the call. An existing
write transaction cannot supply status, and callbacks cannot mutate the reader
connection. Exceptions release the snapshot and restore the connection settings.

First-time navigation target measurement also uses this transaction through
`WorkspaceMapStore.reconciliation_snapshot()`. The store holds up to 1,024
positive compact rows for the current measurement. Each row supplies the
indexed digest, artifact key, visibility, module name and derived-node
presence. RepositoryIndex still decides whether the path needs reconciliation
against live admission, metadata and parser inputs. Full rows used by
navigation and overlap retain their normal DecisionScope lifetime.

For one reconciliation visit, RepositoryFiles returns the checked regular
file and its policy visibility together. A policy replacement during the
live probes requires a new decision. Before reusing a row or publishing
a replacement, the index checks that the same policy still applies. A
changed scope requires synchronization under the new policy. The index
size limit also applies to direct member reconciliation. Each admitted
visit repeats the parent, marker, leaf, workspace resolution and digest
checks. No admission result carries over to another visit.

The parser can retain up to 256 artifact addresses keyed by the exact
digest, language, grammar, parser signature, schema and domain. Digest
strings over 128 characters or metadata fields over 512 characters bypass
that cache. Callers still sample the current digest and provider signature
before looking up the address. Reusing the encoding cannot qualify a file.

The SQLite view can retain up to 512 exact visible-symbol searches, 8,192
candidate rows and 4 MiB of UTF-8 text across keys and rows. These limits
are independent of decoded path groups. The key includes query spelling,
path scope and requested limit. The store keeps the entire ordered probe,
including empty results and truncation lookahead, or skips retention and
queries again on the next use. Structural locality still owns call-site
binding and completeness. No decision about absence or uniqueness is shared.

The store discards both kinds of inputs before leaving the snapshot, including
on errors. The surrounding read owner can then reconcile changed source or
reject a concurrent generation change. A repeated request revalidating an
existing target snapshot uses the ordinary independent revision lookups.

The workspace generation, fingerprint, build/economics metadata, row counts,
watch continuity, and retained native-evidence records come from the selected
committed snapshot. A writer on another connection can publish while status is
being collected. The current response keeps its original snapshot, and the next
call can observe the newer publication. This also keeps publication metadata
consistent when a no-change sync does not advance the repository generation.

`RepositoryIndex.sync` measures its own work in the existing index economics
record. `phase_seconds` reports four non-overlapping elapsed durations.
`discovery` covers the initial full or requested walk. `digest_batches`
includes preparing digest inputs and collecting results. `reuse_rows`
measures the compact store query. `file_reconciliation` covers the subsequent
per-file loop and bulk writes, including individual digest fallbacks. Other
sync work is outside these four intervals.

The sibling `digest_batches` object counts calls attempted, calls that raised
a handled file or instability error, and files that required individual
digest lookup. Missing results also cause individual lookup, so
`fallback_files` can be positive with zero failed batches. These counters
belong to one sync and carry no admission, freshness or completeness authority.
Status exposes the latest completed sync, with no phase history. Older records
can omit the breakdown.

Status may describe never-synced or incomplete state without initiating indexing.
Identity-daemon observations, provider availability, live source qualification,
and shared artifact-cache counts retain their existing owners and observation
semantics; the workspace transaction does not make them globally atomic.
`DecisionScope` and standalone publication-binding reads retain their existing
generation-drift rejection contracts. The owning regressions are
`tests/test_codemap_status_snapshot.py`, `tests/test_repository_views_component.py`,
and `tests/test_codemap_watcher.py`.

## Runtime imports and shared rules

The runtime inventory in `tests/test_component_architecture_contract.py`
includes imports in functions and excludes proven typing-only branches. Run
its cycle and storage checks together. A missing input, new cycle or obsolete
exception fails the check. The table identifies the dependencies that once
required exceptions. Import cycles established dependency direction. They did
not by themselves establish a crash or a performance cost.

| Group | Former dependency and consequence | Owner to use now |
| --- | --- | --- |
| C1 | `lsp_hover_capture` needed `validated_range` from `semantic_relationship_model`, which called back into hover validation. | `source_coordinates` validates positions and ranges. Hover still checks supplied hover packets. |
| C2 | `diagnostic_observation` called `diagnostic_source_revision`, which imported the endpoint reader from the assembler. A second path went through `diagnostic_path_delta`, correlation replay, bindings, Source and line correspondence back to revisions. Counting lines required importing Source. | `diagnostic_endpoint` validates supplied endpoints and revision claims. `source_coordinates` counts universal Python newlines for parsed rows and physical LF lines for fallback rows. Binding, navigation and change evidence can read these rules independently of Source. |
| C3 | `structural_locality` requested `navigation_profile`, which loaded `navigation_overlap`. Overlap and its `navigation_body_shape` reader reached back into traversal for symbol IDs and docstring exclusion. | `structural_locality_model` supplies both facts. Traversal stays in `RepositoryStructure`. |
| C4 | `make_shell_declarations` called `make_shell_static_bindings`, which depended on declarations for word parsing and limits. | Both consumers read `make_shell_words`. Neither evaluates commands. |
| C5 | `task_evidence_contract` loaded `task_evidence_initial` to decode a collection. The builder imported the contract to read the initial projection. | `task_evidence_contract.decode_initial_collection` validates the table and preserves extra fields. The builder owns disclosure and compression. |
| C6 | `evidence_context` called `descriptor_identity` in `evidence_reacquisition_integrity`. Integrity checks in turn depended on the context producer to interpret descriptor inputs. | Both read `evidence_reacquisition_model`. Equal descriptors cannot prove current freshness. |
| C7 | `evidence_presentation` loaded `repository_intelligence_query` to wrap query responses, while the query producer needed formatting and validation. | `evidence_presentation_response` composes validated native results and optional projections. Query envelopes retain their own producer checks. |
| C8 | `mcp_contract` built and closed a server to inspect the catalog. Both `mcp_server` and the SDK route through `mcp_surface` needed contract declarations. | `mcp_launch.current_contract_summary` opens and closes the SDK server. `mcp_contract` owns the catalog and response checks. |
| C9 | `_development.test_shards` called `qualification_classification`, which imported the public `test_shards` alias for isolation lists and the selection fingerprint. That alias loaded the selector again. | `_development/isolation_nodeids.py` and `_development/repository_content_identity.py` define the shared inputs. Both selector import paths resolve to the same module. |

### Operation routes

Use `operation_contract.registered_operations()` for the supported operations
and `operation_modes()` for their schemas. The fixed-mode producer checks in
`tests/test_operation_contract.py` and the mode-specific routes in
`tests/test_operation_owner_map.py` identify the implementing functions.
The latter checks the registered repository CLI handlers and MCP methods.
Identity, daemon, installation and update commands remain in `hashmarks.cli`.

- CLI `orient`, `map findings` and `map authority-ownership` select
  `repository_context`, `repository_findings` and `repository_ownership`.
  Map lifecycle and enrichment commands, `deps` and `refs` have their own
  output contracts. They do not use the semantic operation printer.
- CLI declaration selection exposes discovery. Its single-member Source
  command exposes member, range, ECMAScript and binding modes. MCP additionally
  exposes scoped occurrences and literal sets. MCP routes repository evidence
  and endpoint comparisons to the underlying binding, verification,
  diagnostic and relationship owners.
- The task evidence MCP catalog selects the initial projection by default.
  The library and CLI default to the full packet. The CLI presentation
  boundary validates each native result once. Producer and receiver checks
  still apply independently.
- Library helpers for ownership relations, task briefs, action maps,
  verification nomination, dependency projections and refresh are composed
  by consumers. A registered schema alone does not publish an MCP tool or
  CLI command.

### Shared inputs and independent decisions

| Review | Decision | Evidence boundary |
| --- | --- | --- |
| D1 | Retain separate call, scope and reconciliation cost observations. | Each context restores its own typed totals after nested or exceptional use. No source material enters the totals. |
| D2 | Use `dotted_name` for name-rooted attribute spellings. | A call or subscript receiver has no qualified spelling. The import and cache analyzers must still prove the binding. |
| D3 | Retain separate lifetimes. | RepositoryIdentity drops owned handles, map, watcher and engine in that order. CodeMap releases its resource stack. WorktreeOverlay closes its local map and borrows the base. |
| D4 | Use `repository_diagnostics._role_paths` for action and packet projections. | Compare edit, verify and contract paths independently. Missing role paths remain unknown. |
| D5 | Delegate verification planning to `RepositoryVerification._task_selection_plan`. | Both task projections use the same selected or unavailable evidence. A path grants no execution authority. |
| D6 | Share `_ownership_analysis_inputs` for admission, refresh and row observation. | Import and concurrency findings retain independent analyzers and response schemas. |
| D7 | Use `diagnostic_path.canonical_optional_path` for producer-supplied paths. | Invalid diagnostic locations stay unknown. Caller-reported edits are validated strictly by `normalize_reported_changed_paths`. |

### Large-owner classification

All five remain **KEEP COHESIVE**. The highest measured McCabe complexity
in each file was 8. The importer counts below include direct absolute,
relative, local and typing-only Python imports in the production package.
The named tests exercise the owner directly. Revisit these decisions when
a distinct invariant or lifetime needs a separate owner.

| File and entry point | Callers and state | Direct test |
| --- | --- | --- |
| `evidence_verification.py` · `RepositoryVerification.for_owner` | 14 importing modules. Tasks and Dependencies use one verifier over admitted source, imports, correlation and the borrowed reference cache. | `test_repository_verification_component.py` |
| `structural_locality.py` · `RepositoryStructure.locality` | 14 importing modules. Navigation and Ownership consume a bounded read. Packet data, call measurement and comparison have separate owners. | `test_repository_structure_component.py` |
| `repository_source.py` · `RepositorySource.member` | 23 importing modules. Imports and native evidence rely on the same member revision and disclosure rules. Index owns the durable rows. | `test_repository_source_component.py` |
| `indexing_lifecycle.py` · `RepositoryIndex.sync` | Five importing modules. Source and the decision scope use its published generation. Storage owns SQL, and separate owners supply Git observations and cache paths. | `test_repository_index_component.py` |
| `python_bindings.py` · `python_bindings` | Six importing modules. Source and verification use the same admitted syntax. Symbolic writes and scope observations live only for that analysis. | `test_python_source_bindings.py` |

## State families are separate axes

Similar-looking state words are not interchangeable. A consumer must know which axis a value belongs to. New public schemas must reuse the canonical state spelling for an existing axis rather than introduce a local synonym.

| State family | Meaning | Canonical owner | Extension rule |
| --- | --- | --- | --- |
| Repository continuity | Whether the observer has a clean, dirty, or unknown repository observation | `hashmarks/observation.py::ObservationState` and `observation.py::RepositoryObservation` | Reuse the atomic observation. Never reconstruct continuity from separate samples. A standalone CodeMap watcher must first acquire the persisted continuity authority with an atomic owner/fence claim; every later publication must match that fence, and a replacement owner advances it so stale writers cannot overwrite current continuity. |
| Repository / CodeMap generation | Which admitted derived repository state a projection is bound to | CodeMap store + `decision_session.py` | Reuse the existing generation. Do not create feature-local generations. Clearing a bound store atomically advances this same generation and preserves its counter, so rebuilding cannot resurrect an older cached/read-scope authority. Retained native/project enrichment that can affect a decision must publish its rows and freshness binding atomically under this same generation authority. Mutation-then-read operations must bind the entire post-mutation composition to the exact generation they published; generation drift before or during composition fails closed. A worktree overlay must capture the exact base generation and workspace fingerprint at overlay sync; fused reads fail if either base authority moves, and only an explicit overlay resync may adopt a new base. |
| Repository identity | Content/repository identity independent of a consumer projection | canonical identity owners; existing packet repository binding projected by `DecisionScope.repository_identity()` | A projection may reference identity; it does not redefine it. Neutral `packet_digest`/`evidence_identity` functions in `repository_observation.py` preserve existing digest domains/encoding without owning domain semantics. |
| Member revision | Content identity of one admitted indexed repository member | CodeMap file row / repository-intelligence snapshot path revision | Reuse the indexed revision semantics. A projection must distinguish missing, unindexed/unknown, denied/unsupported, and present members rather than treating them as one state. |
| Evidence availability | Whether a requested repository fact is known present, known absent, unavailable/unknown, or unsupported | repository-intelligence evidence producers; endpoint delta vocabulary is coordinated by `repository_delta.py` | Do not invent synonyms in a new packet. Add a new value only at the owning evidence layer. |
| Freshness | Whether a previously observed fact is still current for the claim being made | transport-neutral `hashmarks/freshness.py` owns the serialized vocabulary/classifier; `evidence_freshness.py`, `freshness_map.py`, and repository-delta projections consume that authority | The serialized state vocabulary is exactly `current`, `stale`, or `unknown`. Proof strength such as `proven` belongs in a separate proof/provenance field; `invalidated` is a delta consequence, not a freshness-state synonym. Never turn unknown into current. |
| Completeness | Whether the observation covers the declared scope strongly enough to make negative claims | repository observation + repository snapshot/delta completeness | The serialized state vocabulary is exactly `complete`, `incomplete`, or `unknown`. Keep completeness independent from presence and freshness; a bounded or incomplete observation cannot prove absence outside its scope. |
| Repository semantic delta | What repository-intelligence facts differ between admitted endpoint observations | `repository_delta.py::RepositoryDeltaMixin` | New domain-specific deltas are projections over this authority, not a second notion of repository change. |
| Relationship evidence | Repository-derived dependency/reference/ownership/project relationships and their provenance | relationship/graph producers; stable snapshot relationship identity in `repository_delta.py` | Reuse relationship identity/provenance. Observation bounds changing is not a repository relationship change. |
| External diagnostic observation | Imported lint/test/type/timing facts bound to repository evidence | `repository_delta.py` external diagnostic observation/delta helpers | Keep execution result authority external; Hashmarks records the observation only. |
| Consumer binding definition | Opaque consumer-declared repository evidence scope | repository-evidence binding projection | Definition identity is separate from repository observation identity. Changing the declaration is not a repository change. |
| Consumer binding impact | Which declared bindings intersect changed repository evidence | repository-evidence coverage/delta projection consuming canonical repository observation/delta facts | Report projection facts and reasons; do not create a feature-local change authority. |
| External evidence claim | Request-scoped caller observation that may point into repository truth | `evidence_correlation.py` owns only the claim/correlation projection; repository facts remain with existing owners | Preserve the claim separately. Opaque metadata never becomes repository authority by naming convention. |
| Evidence correlation resolution | Whether a bounded path/line/symbol/module claim maps uniquely, ambiguously, not at all, or conflicts with admitted repository evidence | `evidence_correlation.py` over canonical member observation plus bounded indexed symbol/module queries | State vocabulary is `resolved-unique | resolved-ambiguous | unresolved | claim-conflict`; it describes correspondence, never causation. |
| Source equivalence | Whether explicitly qualified external source identity matches the correlated repository member/range identity | `evidence_correlation.py` comparison over repository-evidence binding identities | State vocabulary is `proven | mismatch | unknown`. Keep it independent from repository freshness and correlation resolution. |
| Declaration correspondence/value | Whether provider-normalized declarations are scoped as the same conceptual fact and whether their resolved normalized values are equal, different, ambiguous, or insufficient for comparison | `repository_declaration_contract.py` + `repository_declarations.py`; exact repository evidence remains owned by repository-evidence bindings | Provider correspondence/value claims stay provider-claimed. A cross-provider correlation producer owns a separate namespaced claim rather than merging source identities. Core does not infer correspondence, semantic compatibility, transitive equivalence, reachability, graph paths, connected components, cycle consensus, majority authority, precedence, migration, foreign-key joins, cascade deletion, or a winning value. Provider names in basis/provenance are opaque metadata, not referential-integrity keys. There is no global semantic edge/knowledge-graph owner; explicit correspondence disappears when its producer claim disappears. Previous observations are one-call comparison inputs and never hydrate, restore, cache, or persist correspondence state across calls or CodeMap reopen. Provider-resolved values participate in comparison only while every cited exact repository evidence row is `known-present`. |
| Declaration semantic subject identity | Deterministic namespaced identity of the declared conceptual subject, independent of request-local group labels and exact evidence location | `repository_declarations.py` over explicit `semantic_namespace + concept + scope`; discovery binds namespace to provider name | Extend the declaration owner; do not create a universal ontology, provider alias/migration table, or infer cross-namespace correspondence. Provider build/provenance version is not identity; semantic scope is. Exact declaration and observation identities remain separate. |
| Declaration semantic role identity | Optional deterministic identity of one provider-declared role inside a semantic subject, independent of request-local declaration labels and exact evidence location | `repository_declarations.py` over `semantic_subject_identity + semantic_role` | Roles are opaque provider vocabulary. Never infer them from paths/values/names, never use them as coverage/absence authority, and preserve duplicate-role ambiguity. The same identity may reappear in a later explicit endpoint without implying continuous existence or creating retained history/tombstone authority. |
| Declaration semantic-subject delta | Factual correlation/change of the same namespaced semantic subject and any explicitly role-tagged children across explicit endpoints | `repository_declaration_delta.py` over existing declaration identities/values and repository-evidence delta | Correlate only unique subject/role identities; duplicate multiplicity is ambiguity, never an ordering/winner rule. Untagged children remain request-local. No history store or second repository delta owner. |
| Declaration absence | Whether an expected declaration is proven missing inside a declared semantic scope | `repository_declaration_contract.py` over provider coverage plus explicit expected declaration membership | Absence is authoritative only for complete, explicitly non-truncated coverage. Otherwise unseen expected declarations remain unknown. |

## Evidence strengthening admission and persistence contract

Before an evidence domain adds production state or a new semantic owner, its change must record:

```text
Repository fact being represented:
Concrete repository-intelligence use case / defect:
Existing semantic owner(s):
Missing fact:
Canonical owner after this change:
Repository-derived or external observation:
Persistence class:
Freshness owner:
Completeness owner:
Identity owner:
Delta / comparability owner:
Sensitivity / redaction handling:
Public Python surface: NONE / <surface and justification>
MCP surface: NONE / <surface and justification>
Explicit non-goals:
```

The persistence class is one of:

1. **canonical repository input** — admitted repository bytes or explicit repository-owned metadata;
2. **reconstructible derived state** — indexes/caches/projections that can be rebuilt from admitted authority;
3. **qualified external observation** — caller/producer evidence, request-scoped by default; persistence requires a separate admitted repository-intelligence contract;
4. **consumer/workflow history** — outside Hashmarks authority and never persisted as repository truth.

A useful consumer workflow is not by itself evidence for a new Hashmarks owner. When an existing owner already represents the fact, extend or project it instead.

### Shared evidence axes

A domain may introduce typed facts, but it must identify how these independent axes are represented: authority/origin, definition/scope, identity, freshness, completeness, provenance, ambiguity, bounds/truncation, delta/comparability, persistence, and sensitivity. Reuse the canonical state families in this document rather than introducing local synonyms.

This is a shared vocabulary rule, **not** a universal polymorphic evidence schema. Domain facts remain typed and owned by their domain producer.

### Negative evidence and comparability

Absence is authoritative only for an explicitly declared scope whose relevant producer and Hashmarks projection completeness axes are all complete. Partial evidence may prove observed presence; it cannot prove absence outside the complete scope.

Before a semantic delta is reported, the owning domain must distinguish the same question observed twice from a changed definition, changed scope, changed producer semantics, or otherwise non-comparable observations. Definition/scope change must not masquerade as repository change.

### Public-surface rule

An internal semantic owner does not automatically earn a top-level `CodeMap` method or MCP tool. Public/API/MCP promotion requires a distinct consumer responsibility that existing bounded surfaces cannot represent without weakening semantics. A new schema or transport shape never creates a second semantic owner.

### Dependency/distribution handoff

The admitted dependency-evidence work must keep four layers distinct:

1. repository-declared dependency intent (for example manifests);
2. repository lock state as canonical repository bytes;
3. externally produced dependency-resolution graph observations;
4. externally produced installed/import-module ownership observations.

`project_graph.py` remains the owner of repository/workspace project topology. `import_resolution.py` remains the owner of repository import identity. The dependency-evidence owner may correlate those repository facts with qualified external distribution/resolution observations, but it must not index dependency implementation source, run a resolver/package manager, mutate an environment, infer module ownership from name similarity, or turn dependency correspondence into causal/upgrade advice.

Workspace/local projects may simultaneously have repository-project identity and resolution-node identity; appearing in a resolution graph does not make repository-owned code an external dependency.


### Maven artifact adapter

`hashmarks.adapters.maven_dependency_observation` is an execution-free qualification adapter for already-produced Maven dependency evidence. It translates caller-supplied dependency-tree JSON and dependency-list text into the typed dependency-resolution v3 observation contract.

The adapter is not a second dependency semantic owner. It must not invoke Maven, resolve packages, inspect dependency implementation source, parse a POM as resolved truth, or infer repair/vulnerability/causal conclusions. Tree evidence owns graph relationships and effective Maven scope; list evidence owns resolved inventory and reported Java-module ownership. A package present only in list evidence remains inventory-only rather than being invented into graph reachability. Maven contexts such as compile/runtime/test remain observation contexts and are not interchangeable with each edge's effective scope.

### uv lock adapter

`hashmarks.adapters.uv_lock_dependency_observation` is an execution-free qualification adapter for already-produced `uv.lock` bytes. It translates lock selections, sources, inventory membership, and lock-declared dependency relationships into the existing dependency-resolution v3 observation contract.

The adapter does not invoke uv, synchronize an environment, inspect dependency implementation source, or parse `pyproject.toml` as resolved truth. Lock package source identity is preserved as part of concrete selection identity; a directory selection remains distinct from a registry or other source selection even when name and version match. Name-only dependency references are admitted only when they resolve uniquely within the supplied lock. Ambiguous lock references are rejected rather than guessed.

The lock is qualified as resolution/inventory evidence, not installed-import ownership evidence. Absence of module ownership in a lock therefore does not become a negative module-ownership claim. Repository binding remains explicit through `repository_inputs`; the adapter does not infer source equivalence from nearby manifest files.

## Orthogonal state rule

The npm lock adapter translates supplied v2/v3 installation metadata into the
same dependency facts. Native install namespaces supply positive candidate
ownership; explicit aliases preserve component identity separately. Unsupported
local/workspace/link entries reduce coverage. `dependency_consumers.py` composes
native Python or ECMAScript source facts and the existing import/relationship
owners; it does not resolve npm runtime, subpath, workspace or TypeScript aliases.
See [Dependency projection](DEPENDENCY_PROJECTION.md) for the public contract.

Do not overload one field with multiple axes.

For example, these are different facts:

- the member exists;
- the requested locator is inside the member;
- the selected bytes are readable text;
- the member revision changed;
- the selected range changed;
- a declared dependency changed;
- indexed relationships changed;
- the observation is complete;
- the evidence is current.

A packet may expose several of them, but each must remain independently observable. An edit elsewhere in a file must not become a direct-range change merely because the containing member revision changed.

## Definition versus observation

A consumer declaration and the repository observation made from it have different identities.

```text
binding definition
  ├─ opaque binding id
  ├─ declared members/ranges
  ├─ declared dependencies
  └─ requested observation bounds
          │
          ▼
repository observation
  ├─ repository/source identity
  ├─ generation
  ├─ member revisions
  ├─ range identities
  ├─ relationship evidence
  ├─ freshness/completeness
  └─ producer provenance
```

Changing the definition, query limit, or optional projection setting is configuration change. It must not masquerade as repository content or relationship change.

## Projection rule

A public Python, CLI, MCP, or interchange schema may make existing repository evidence easier to consume. It must name its source owner and preserve that owner's authority, state, bounds, completeness, freshness, and uncertainty.

MCP `result_mode` is transport vocabulary only. It selects among already-admitted typed projections; it does not create a semantic state family, observation identity, cache, or history owner. Default modes must preserve the established response shape, and any compare mode must require explicit caller-supplied endpoint authority rather than server-retained history.

When a projection needs a fact that an existing owner already knows, add a reusable primitive to that owner or call its existing primitive. Do not recompute the fact from raw files merely because the projection has convenient access to the workspace.

## Maintainer extension checklist

Before creating a new CodeMap mixin or repository-intelligence schema, answer:

```text
Repository fact being exposed:
Existing semantic owner:
Existing state family reused:
Existing identity/provenance reused:
Freshness owner:
Completeness owner:
Why a new projection/schema is needed:
New state vocabulary introduced: NONE / <values and owning module>
New semantic owner introduced: NO / <owner and justification>
```

If the answer to **Existing semantic owner** is unclear, stop implementation and trace the current owner first.

## Binding work

Repository evidence bindings are a consumer-facing projection over existing Hashmarks repository intelligence. They may own the binding declaration and binding-specific projection shape. They do **not** own a second repository observer, repository generation, member revision model, relationship graph, freshness model, or repository change set.

The binding implementation must therefore converge on the existing owners above before it becomes public.

## Dependency/distribution evidence work

`dependency_resolution_contract.py` owns only the v3 schema identity, semantic-authority vocabulary, and fail-closed dependency field allowlists, including the adjacent dependency-correlation request vocabulary. `dependency_resolution_evidence.py` owns qualified external dependency-resolution observations. Its admitted fact is correspondence between caller-supplied, producer-neutral resolution evidence and existing repository evidence. Dependency observations remain request-scoped by default; retaining workflow labels or historical observations is consumer-owned unless a separate persistence contract is admitted.

It owns:
- the typed dependency-resolution observation contract;
- logical component identity separately from concrete resolved selection identity;
- resolved inventory membership separately from graph reachability;
- multi-context dependency relationships, roots, and effective-scope observations;
- compact producer-evidence references and context/semantic-authority coverage;
- resolution definition, resolution graph, and full qualified-observation identities;
- comparability and factual component/selection/inventory/relationship delta for equivalent definitions;
- endpoint comparison across explicit caller-supplied packets without reconstructing repository history;
- independent repository-identity, repository-generation, semantic, adapter, producer, physical-evidence, coverage, and ownership change axes;
- derivation and explain projections over existing qualified observation authority, without a history store or second provenance graph;
- bounded dependency traversal with explicit omission accounting;
- explicit repository-input correspondence using canonical repository member observation;
- repository-generation binding by reusing the existing repository identity/generation owner;
- explicit module/distribution ownership observations without name-based inference.

It does not own:
- repository-declared dependency intent or lockfile authority;
- repository project topology (`project_graph.py`);
- repository import identity (`import_resolution.py`);
- a second repository freshness or repository delta model;
- package-manager execution, environment synchronization, dependency source indexing, or remote discovery;
- module/distribution ownership inference;
- vulnerability authority, causal diagnosis, upgrade advice, or repair recommendation;
- consumer phase labels such as `before`, `after-fix`, or `final`.

Inventory membership does not prove graph reachability, and absence from a graph or inventory is admissible within the caller-declared scope only when the corresponding context/semantic-authority coverage is explicitly complete and non-truncated. Producer evidence may support individual selections, inventory memberships, and relationships without becoming repository authority. Semantic scope and roots define resolution comparability; producer identity is bound to the full observation, not the semantic definition. Complete graph coverage can describe an empty or rootless graph.

A producer claim that a resolution came from a repository input is not source-equivalence proof. Without an independently comparable member revision, source equivalence remains `unknown`; matching and mismatching revisions produce `proven` and `mismatch` respectively.

### Dependency derivation/explain and endpoint-delta admission record

```text
Repository fact being represented:
  provenance of one qualified dependency observation and factual differences between
  two caller-supplied dependency observation endpoints
Concrete repository-intelligence use case / defect:
  explain which repository/evidence/adapter authority produced a result and distinguish
  semantic change from repository-identity/generation, interpretation, or evidence-only change
Existing semantic owner(s):
  dependency_resolution_evidence.py; canonical repository identity/generation;
  dependency source authority/coverage; repository delta state families
Missing fact:
  compact derivation/explain projection plus orthogonal endpoint change classification
Canonical owner after this change:
  dependency_resolution_derivation.py for projection shape;
  dependency_resolution_delta.py for factual dependency endpoint comparison
Repository-derived or external observation:
  qualified external observation bound to explicit repository authority
Persistence class:
  qualified external observation + reconstructible request-local projection; not persisted
Freshness owner:
  existing repository binding / repository observation authority
Completeness owner:
  existing dependency evidence-source and semantic coverage contracts
Identity owner:
  existing definition/resolution/observation identities plus deterministic derivation identity
Delta / comparability owner:
  dependency_resolution_delta.py projecting existing repository-identity/generation and dependency facts
Sensitivity / redaction handling:
  unchanged; projection contains only already-admitted dependency/repository evidence
Public Python surface:
  CodeMap.dependencies.derivation_authority(),
  CodeMap.dependencies.explain(), CodeMap.dependencies.delta()
MCP surface:
  existing read-only dependency_codemap tool;
  result_mode=explain projects dependency_resolution_explain();
  result_mode=compare projects dependency_resolution_delta() over a caller-supplied previous endpoint
Explicit non-goals:
  history retention, Git traversal, branch/merge/rollback, causal diagnosis,
  package-manager execution, second repository generation, universal provenance graph
```

No new persistence authority or repository state family is introduced. The serialized
`change_axes` values are comparison vocabulary local to the dependency delta projection:
`changed | unchanged`, with `unknown` only where explicit provenance is absent and
`not-comparable` only for semantic resolution under a changed definition. They do not
replace repository freshness, completeness, continuity, or semantic-delta owners.

## Evidence correlation work

Evidence correlation is a request-scoped projection over external claims plus existing repository authorities. Its only new semantic ownership is the declaration/correspondence layer: the exact claim supplied by the caller, the conservative resolution state, and qualified source-equivalence comparison.

It must reuse:

- canonical repository member observation for presence/admission/revision;
- bounded indexed symbol and exact module evidence for structural correspondence;
- repository evidence bindings for range/member identities, relationships, freshness, completeness, and provenance;
- repository evidence binding delta for before/after repository change.

It must not create a second repository observer, source identity, freshness model, completeness model, relationship graph, repository delta, persistent runtime-evidence store, or causal interpretation layer.

Producer adapters may derive request-local source-artifact, source-occurrence, normalized-observation, and bounded evidence-projection identities so that transport provenance does not masquerade as observation or repository identity. Those identities remain producer/caller evidence vocabulary: they are deterministic projections of supplied evidence, not a new Hashmarks repository identity owner. Repository locator identity continues to be owned by the existing evidence-correlation claim plus repository correspondence authority.

Producer parser diagnostics are likewise scoped to the syntax layer the adapter actually validates. CSV strict/recovered/malformed state is transport-envelope evidence only; it is not application-payload validity, semantic correctness, or repository authority. Opaque embedded payloads remain `not-assessed` unless a separate typed contract explicitly owns their validation.

Changing producer serialization may change exact artifact/occurrence provenance without changing the normalized observation or bounded evidence projection. Repeated occurrences may share one normalized observation identity. None of these identities authorize retained history, incident identity, Git traversal, branch/ref ownership, merge/rollback semantics, or repository mutation.

## Repository declaration work

`repository_declaration_contract.py` owns the producer-neutral request contract, scope/correspondence/value-state normalization, exact-value equality/difference classification, coverage-qualified declaration absence, and core request/packet byte budgets. `repository_declarations.py` binds those provider claims to existing repository-evidence bindings and issues declaration/group observation identities. `repository_declaration_delta.py` owns only factual before/after comparison of declaration semantics and composes the existing repository-evidence-binding delta rather than inventing another repository/observer change authority.

`repository_file_discovery.py` owns repository-file admission and traversal for CodeMap consumers: internal/pruned/symlink exclusion, context-policy admission, repository-relative identity, and bounded visible traversal. It is format-neutral and does not own parser eligibility, declaration semantics, or repository-evidence byte identity. `indexing_lifecycle.py` consumes that admission surface and adds parser/language/size/index persistence semantics. Packaging-derived Python import roots, project-manifest enumeration, project-node/edge admission, and manifest freshness must consume this same admission owner rather than maintain producer-local filesystem visibility/pruning rules. Project/native producers keep semantic parsing authority, while `RepositoryNativeEvidence` owns the final project-evidence admission filter before persistence and its internal freshness implementation qualifies evidence only after repository-file admission.

On CodeMap reopen, the existing indexed file inventory supplies nested Python manifest candidates; each candidate is admitted again through the current repository-file policy before interpreting packaging roots. The inventory is not admission or freshness authority. Reopening an unchanged index does not add full repository discovery or synchronization; native sync retains discovery of newly introduced manifests and normal policy/projection convergence.

After a full discovery pass, `sync.discovery_directories.v1` stores the
device, inode, modification time and change time of traversed directories
in the existing CodeMap metadata. Before an unpinned task or search,
RepositoryFiles checks these hints and lists changed directories and new
subtrees. RepositoryIndex queries the existing file inventory and sends new
paths and previously tracked directories that left the sample through
normal scoped sync. The hints confer no file identity, negative
evidence or additional coverage. The index publishes them with the full
baseline and conditionally replaces them after successful incremental checks.
Missing or invalid hints on an older full baseline require one full refresh.

RepositoryFiles checks parent components in order before probing markers
or accepting the leaf. The analysis scope binds the exclusion of symlinks
at every component, so old maps requalify rows on first use. A matching
file digest alone cannot preserve admission through a replaced parent.

The check for additions depends on directory metadata changing
when entries change. It cannot detect every edit to an existing file or
replace a caller's explicit sync on a filesystem that conceals changes.
Existing contributor checks, policy reconciliation, daemon observations
and full discovery keep their own freshness responsibilities.

`repository_declaration_provider.py` owns the explicit provider SPI, the Hashmarks-owned revision-binding provider read context, bounded provider input/path-enumeration observations, and provider input/evidence envelope validation. `repository_declaration_discovery.py` deterministically composes caller-selected providers into a discovery wrapper around the canonical declaration packet and reuses `repository_file_discovery.py` to enumerate admitted files across producer formats; it then revalidates provider reads/enumerations around nested declaration qualification. The public provider context does not expose a raw workspace filesystem handle. Provider detection/provenance/warnings/input/enumeration observations remain separate from declaration semantics; there is no ambient provider registry, plugin entry-point loading, MCP provider execution authority, provider sandbox, retry/timeout owner, or provider-result certification authority. Provider code is caller-selected trusted in-process extension code under a read-only contract.

This is a new semantic projection owner for **declaration correspondence**, not a new repository observer. It must reuse canonical repository member/span observation, repository identity/generation, freshness, and evidence-binding identities. Semantic extraction, normalized values, expected membership, correspondence, and coverage remain provider claims unless a separate Hashmarks authority explicitly establishes them.

Semantic-subject identity extends this same declaration owner. `repository_declarations.py` deterministically derives `semantic_subject_identity` from explicit `semantic_namespace + concept + scope`; direct callers supply the namespace while discovery binds it to provider name. Request-local group IDs and evidence locators do not define the subject. Declaration-definition identity references the issued subject identity and continues to own the exact declaration/evidence definition, while observation identities own qualified observed state. `repository_declaration_delta.py` may correlate a subject only when that identity is unique at both explicit endpoints; multiplicity remains ambiguity. **New semantic owner introduced: NO.** No history store, retention layer, branch/ref model, or repository mutation authority is introduced.

`repository_declaration_derivation.py` owns only a typed read-only derivation/explain projection over an already-qualified declaration packet. It reuses declaration/group identities and canonical repository-evidence binding identities, validates the retained endpoint structurally, and exposes exact supporting repository evidence without re-reading the workspace. It is not a second declaration semantic owner, evidence-binding owner, repository observer, history store, or provider-execution path.

Repository fact being exposed: traceability of one qualified declaration observation to its existing declaration/group identities and exact repository-evidence bindings. Existing semantic owner: `repository_declarations.py` + repository-evidence bindings. Existing state family reused: repository identity/generation, evidence availability, freshness, completeness, declaration definition/observation identity. Existing identity/provenance reused: declaration/group identities, binding definition/observation identities, bindings packet identity, provider provenance. Freshness owner: canonical repository evidence binding. Completeness owner: declaration coverage + repository evidence binding. Why a new projection/schema is needed: compact derivation/explainability without re-parsing provider formats or requiring current repository state. New state vocabulary introduced: NONE. New semantic owner introduced: NO.

Persistence class: **qualified external observation / derived-not-persisted**. Public Python surfaces: `CodeMap.declarations.observe(...)`, `CodeMap.declarations.derivation_authority(...)`, `CodeMap.declarations.explain(...)`, `CodeMap.declarations.discover(...)`, and the explicit declaration-provider SPI. MCP surface: the existing read-only `repository_declarations` tool exposes observation mode by default and an opt-in explain mode that delegates to `repository_declaration_explain()`; declaration compare is not promoted beyond the current repository-evidence binding delta contract. Explicit non-goals: universal metadata/provenance ontology, source-of-truth precedence, majority voting, fuzzy/model correspondence, edits, generated metadata repair, execution, retained history, Git traversal, and consumer workflow policy.
