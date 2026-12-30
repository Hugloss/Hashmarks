# Changelog

## Unreleased

- Navigation diagnostics break down overlap analysis by operation. Identical samples can reuse validated groups across file limits and one-page results, and Python body rendering reuses fixed grammar labels.

- Navigation keeps whole Python trees for sampled overlap files while allowing bounded receiver checks elsewhere. Python binding analysis builds line offsets on demand and reports their cost in diagnostics.

- Navigation diagnostics measure SQLite execution and fetch time for symbol searches, including singleton receiver owners and batches. They also report how singleton lookups are distributed across caller searches.

- Navigation batches bare call spellings alongside qualified calls while preserving live import resolution order. Diagnostics distinguish unchanged and redirected names, single queries and reuse.

- Navigation batches repository-wide searches for qualified outgoing calls. Diagnostics separate single searches, owner batches and name batches, including budget fallbacks.

- Python receiver checks retrieve up to eight owners per SQL statement with independent ambiguity checks. Navigation diagnostics separate SQL statements from the number of owners searched.

- Python caller analysis shares up to four syntax slices across five to eight calls in small files. Navigation diagnostics report group sizes, fallback reasons and calls accepted after live checks.

- Python caller analysis can skip gaps between indexed functions when their combined input fits half the file. Navigation diagnostics report separate parse costs and groups still over budget.

- Navigation diagnostics explain why local Python receivers need full files and measure subsequent full parses. Up to four calls can share a bounded function span while keeping per-call freshness and ambiguity checks.

- Navigation diagnostics break down named Python call parses by receiver. A verified function can establish local shadowing with a smaller parser input while retaining live source checks.

- Navigation diagnostics group Python parse misses by requesting operation. Computed receivers can reuse a verified indexed scope after a live source check.

- Python scope construction reuses class declarations and header writes when the class and its immediately executing nested classes have no global declarations. Navigation diagnostics separate declarations, matching global bindings and rescans.

- Python scope construction avoids a second walk for annotations without values while preserving expression writes and function-local bindings. Navigation diagnostics show annotation-only work by scope.

- Python scope construction collects exception aliases during the original syntax visit. Navigation diagnostics separate handler clauses from the enclosing entries that supplied their writes or needed another walk.

- Navigation diagnostics now explain Python lexical rescans by reason, elapsed time, scope and statement type. Scope construction avoids rescanning enclosing statements when comprehension writes are fully accounted for.

- Python scope visits reuse completed export and function writes while preserving traversal and ownership. Navigation diagnostics report skipped write collection, retained order and invalidated inputs.

- Python scope construction reuses completed statement writes from earlier function shadow checks. Navigation diagnostics separate these hits from lexical rescans.

- Python function shadowing checks reuse previously witnessed writes and resume unseen names at the interrupted statement. Navigation diagnostics report positive hits, resumed searches and retention limits.

- Python scope analysis reuses completed module export writes when their original order and multiplicity are known. Navigation diagnostics separate this reuse from visitor results and fallback rescans.

- Python export lookups reuse completed module statement writes from caller analysis. Navigation diagnostics report how many statements were published and reused and how many modules exceeded the budget.

- Python caller analysis reuses complete function body writes for shadowing checks on the same live snapshot. Navigation diagnostics report summaries, hits, budget limits and early exits.

- Python navigation reuses ordered bindings within the same class or module and line cutoff. Diagnostics show how often each scope reuses results and how many statements receiver lookups skip.

- Navigation diagnostics separate repeated Python lexical writes from ordered lookups with the same scope, name and line cutoff.

- Navigation diagnostics show which Python trees parsed for exports also fed call bindings, expression scopes, overlap or re-export scans, including counts by input size.
- Navigation skips redundant Python re-export scans and can avoid parsing a facade when overlap is off and its current, qualified source cannot spell the requested binding. Diagnostics count skipped and completed scans.

- Navigation diagnostics separate SQLite artifact queries, returned payloads, binding upgrades, full decodes and lexical record construction during sync and the accepted read.

## 0.39.1 — 2026-12-26

- Published source packages use a reviewed documentation set. Navigation benchmarks now use a generic workspace scope by default.
- The evaluation suite includes independent Python and TypeScript examples with separate task and grading inputs.

## 0.39.0 — 2026-12-26

- Focused MCP views accept presentation options and keep their native structured responses. The source and calls views select full evidence automatically.
- Navigation profiles skip incoming caller searches for depth-one callees while detailed locality still reports them. Artifact diagnostics count hits, misses, retentions and rejections.
- Python verification reuses bounded, immutable reference facts across CodeMap sessions after checking the exact source, grammar, observation limit, typing mode and producer. Damaged cache rows fall back to source analysis.
- The paired navigation benchmark reports median peak memory and identifies outlying trials. Any public evidence mismatch still disqualifies the comparison.
- The OpenCode diagnostic pairs Python and TypeScript tasks with native-tool controls. It distinguishes confirmed tool events from call sites in submitted code and preserves unknown usage.
- Navigation diagnostics now show Python parse misses by input size and distinguish first, repeated and unclassified inputs. Overlap can reuse caller syntax from another path after verifying the current bytes and grammar.
- Navigation diagnostics now break down Python export source time into metadata checks, file reads, parsing and other work. Lookups reuse prepared absolute paths and grammar signature formatting while rechecking the file and runtime inputs.
- Navigation reuses a member's policy decision during each freshness check and avoids repeated artifact-key encoding. Diagnostics separate admission, digest and artifact preparation time. Each visit still checks the filesystem and parser.
- Caller analysis reuses complete Python export bindings from the same parsed module. Navigation diagnostics now count reused bindings and ordered walks and separate freshness, source and binding time.
- Python callers can query exact indexed symbol and import occurrences and inspect nearby tests for non-code files. Incomplete searches preserve uncertainty.
- Navigation reports advisory Java and SQL declarations, source provider availability and aggregate nested checkout counts from workspace discovery.
- Added root manifest observations and an optional YAML declaration provider for explicitly selected text fields.
- Added disposable CodeMap construction, compact native file and directory observations, packet encoding and producer identity comparison.
- Navigation reuses caller syntax during target measurement and overlap after checking the current source and grammar. Python parsing diagnostics show how many tree hits came from caller snapshots.
- Navigation profiles now show how many call rows and overlap files the limits excluded. Bounded caller previews retain their search qualifications. Detached navigation and locality views preserve the original source and measurement identities.
- Python traversal now reads more AST layouts directly, including suites, match patterns and f-string expressions. Unknown layouts retain the native traversal.
- Navigation diagnostics now break Python parse costs down by target measurement and overlap analysis. Caller analysis reuses a byte-bounded, operation-local snapshot memo revalidated by syntax key on every read, avoiding repeat parses after the session tree cache evicts.
- Navigation profiles now derive Python call facts from the existing scope and call collections. One-pass overlap scans reuse matching syntax without evicting target trees for single-use inputs. Diagnostics show call projection work and Python parse costs.
- Python traversal now reads 13 more common AST layouts directly, including function parameters and dictionary unpacking. Navigation diagnostics break down generic child walks by node type.
- Python lexical scope construction reuses visitor methods within each tree and enumerates common child layouts directly. Navigation diagnostics now count handler lookups and generic child walks. Every visited node still counts toward the syntax limit.
- Python caller analysis now collects lexical writes while visiting syntax. Navigation diagnostics show how many statements and expressions needed another walk, along with construction time, node counts and bound hits.
- Navigation diagnostics now show call counts and nested timings for target graphs, callers, reverse references, call resolution, Python imports and exports, and verification evidence. Python import and caller analysis reuse ordered binding statements from the same parsed source.
- First-request navigation reuses repeated visible-symbol searches within one read-only SQLite snapshot. Diagnostics count queries, reuses and budget bypasses. Each caller still resolves its own imports, ambiguity and freshness.
- First-request navigation batches indexed rows for targets, callers and overlap samples. Native diagnostics show full and compact batch queries, including single-path batches, and distinguish reused rows from individual revision lookups.
- Navigation profiles now offer opt-in diagnostics in the CLI, Python and MCP. Inspect sync costs, selection, target and overlap work, source reuse and store reads for one request. The ordinary evidence packet and cursor rules stay unchanged.
- Index synchronization now reports phase durations and digest batch fallback counts in `map sync` and `map status`. Digest checks use native integer metadata directly and still sample each file on every batch visit.
- Warm index reconciliation streams compact SQLite results in batches of up to 500 distinct paths. It avoids named-row wrappers and temporary result lists while preserving all five reuse checks.
- Warm index reconciliation now compares compact index rows directly and uses individual digest reads only when a batch lacks a result. The same five reuse checks still apply to batch and single-file lookups.
- Repository discovery prepares parent paths once for sibling files in ordinary directories. Every file still gets fresh checks for symlinks, nested checkouts and Python environments.
- Warm navigation profiles now fetch indexed file rows in batches when rechecking targets and overlap groups. Each source still gets its live admission and revision checks.
- Repository admission now normalizes each file or directory name once per request. Parent and leaf checks still read current filesystem metadata, including when a link or checkout appears between files.
- Repository discovery builds each child directory path once. On POSIX, it also rechecks literal backslash directories between files so a new symlink, nested checkout or Python environment stops the walk from admitting later siblings.
- Warm synchronization and member reconciliation reuse prepared file paths for digest checks. Filesystem metadata and content checks still run as before.
- Warm synchronization reuses the JSON encoding of parser metadata and Tree-sitter version pairs. Each file still gets a fresh artifact key from its current digest, grammar and provider signature.
- Navigation coverage now counts callables, calls and imports using partial SQLite indexes. Existing CodeMaps add the indexes on first open without rebuilding repository evidence.
- Automatic navigation target selection now checks each indexed path once before ranking its callables. It skips files without symbols and uses Python's whitespace rules for both paths and qualified names.
- Python overlap analysis avoids a second AST dump for ordinary literals. Exact body comparisons still use Python's full syntax dump.
- Navigation overlap collects Python body-shape facts while counting syntax nodes. It keeps the same comparison keys, scope exclusions and node limits.
- Python caller analysis skips nested definition bodies when checking headers and avoids revisiting simple reads and literals when looking for assignments. This reduces work on the first navigation profile after opening an index.
- Warm navigation and repository discovery reuse parent, marker and member path spellings. Each file still gets fresh checks for links, nested checkouts and Python environments.
- Navigation, search and scoped sync recheck parent directories before accepting repository members. Replacing a directory with a symlink now withdraws its indexed children even when the file bytes are unchanged. Existing CodeMaps refresh their admission scope once.
- Warm navigation profiles reuse filename parts and directory marker paths. Synchronization still checks each marker and samples the current parser provider for every artifact key.
- Repository discovery checks each candidate's file type and size together after admission checks. This reduces warm navigation work and rejects a leaf replaced by a symlink during policy evaluation.
- Navigation profiles skip Git base snapshot accounting while still synchronizing the workspace on every request and continuation. Explicit index syncs keep their existing Git behavior. Discovery now uses the same policy decision for admission and visibility on canonical file paths.
- Scoped navigation profiles use the existing path index for coverage counts and overlap sampling. A request for a file, directory or explicit target set can skip unrelated file rows.
- Task and search queries can discover newly added source files and tests without a full repository walk. After the initial sync, CodeMap checks directory metadata and lists changed directories and new subtrees. Older indexes need one full refresh to establish these hints.
- Changing a task's result limit now preserves freshness checks for previously observed files. When a competing definition returns, task evidence can report ambiguity again without a manual repository sync.
- Exact symbol and ownership lookups now use indexed Unicode lowercase names, including qualified names. Opening an older CodeMap or switching Unicode data versions rebuilds the two affected indexes automatically.
- Task ownership preserves Unicode identifiers and qualified names. A request for `écharge_fee` can no longer select `charge_fee` as an exact match. Case variants and Python-normalized spellings participate in ambiguity checks before result limits apply.
- Navigation profiles now recheck the Python files used to resolve callers, aliases and re-exports before reusing target measurements. Overlap cursors reject a change in which sampled files were skipped, even when skip totals stay the same.
- Rechecking an unchanged task reuses the prepared file path and sizes bounded reads to the observed file length. Verification still reads and hashes every present input, checks for growth and rechecks missing files.
- Repeating a task in one read session now rechecks the configuration used to qualify tests. A changed pytest import context or TypeScript compiler input can withdraw an earlier match, including one outside the displayed candidate list.
- Repeated verification lookups reuse path spellings and parent paths. Hashmarks still checks current admission and symlinks, and skips nested repository and environment markers beneath missing files and regular files.
- Python verification reuses parsed pytest settings when `pyproject.toml` bytes match. It still checks the current file, nearer configuration and the distinction between native pytest settings and `ini_options`.
- Python verification skips parsing unchanged files when their reference facts are still cached. It checks the current source and grammar before reuse and parses the same captured bytes on a miss.
- Repeated task-evidence requests reuse immutable Python test references after syntax trees leave the parser cache. This reduces memory use and repeat scans while preserving repository-specific import and ownership checks.
- Task evidence distinguishes unresolved imports from uncertain direct and indirect test references. Python verification now checks each import and call site separately and can follow a class re-export to a proven method declaration.
- Cold indexing reuses identifier splits within each file and groups SQLite writes by token. Existing indexes, line-level search evidence and derived identities remain compatible.
- First and reopened navigation profiles spend less time checking shared artifacts, resolving local Python names and comparing Python bodies. Oversized bodies stop at the existing syntax bound even when a single expression has thousands of children.
- Repeated navigation profiles spend less time rechecking Git-backed indexes and counting symbols and edges within a scope. Each page still synchronizes the repository and revalidates the sampled source.
- A cached artifact whose identity fields disagree with its lookup key can no longer publish declarations into a new workspace map. Hashmarks parses the current source for that member.
- Navigation overlap includes conditional module and class defaults. A body with a conflicting indexed occurrence keeps its syntax location without a misleading target.
- MCP preserves exact source literals and verification member paths. Server instructions, tool schemas, readiness and launch arguments share the same selection rules. Explicitly empty tool or query-surface lists now fail validation in the Python launch helpers.
- After a scoped source read, standalone task and change-impact queries discover the repository before drawing conclusions about related tests. A pinned partial read keeps verification coverage incomplete.
- Navigation distinguishes an unresolved Python receiver from a clipped symbol search. An explicit submodule load can prevent a same-named package function from gaining an exact caller.
- Structural locality rejects surrounding whitespace in exact selectors across Python, CLI and MCP. MCP preserves spaces in reported filenames so distinct changed files stay distinct.
- Navigation profiles flag limited searches for incoming callers. Structural locality now counts unresolved call sites consistently with the profile when traversal reaches its call limit.
- Caller searches distinguish a full page from an actual cutoff and report why evidence is incomplete. Non-Python targets now withhold caller locations from files without source visibility.
- Python call evidence recognizes writes to a dictionary created and used inside one branch. A write after the branches merge can still leave an imported target uncertain.
- CodeMap excludes nested Python virtual environments with custom directory names. Incremental scans preserve repository files when a similarly named sibling sorts before the directory's contents.
- Overlap recognizes chained uppercase defaults and shows excluded symbol locations separately from skipped files. The Python evidence readers retain measurement bounds, sample exclusions and continuation offsets.

## 0.38.0 — 2026-12-15

- Compare substantial single-statement Python bodies and spot functions that differ only in local names or scalar literals. Comprehensions and generators keep all identifier spellings in `literal-normalized` comparisons. A shape match alone cannot establish equivalent behavior.
- Use `--overlap-preview wide` to see up to 32 groups per family and eight sites per group. Follow a group or site cursor to inspect more of the same sample. Use `--overlap-file-limit` to expand the default 256-file sample within the existing byte and syntax limits.
- Read targets and overlap groups from a navigation profile with `navigation_target_evidence()`, `overlap_evidence_page()` and `overlap_evidence_pages()`. These Python helpers return independent copies. Live requests recheck the contributing files before reusing a comparison.
- Python call evidence follows function-local imports and distinguishes direct dataclass construction from uncertain calls. Replacing a function, decorator or `pathlib.Path` through an alias now affects call and test evidence even after the alias is deleted.
- Change impact keeps reverse callers ahead of forward imports. Only observed reverse paths contribute a reverse distance. Changed-file evidence also recognizes reads through annotated path collections and respects assertion exits.
- Navigation skips paths that would retrieve a different file, including literal backslashes in POSIX filenames. The overlap report counts skipped files and gives the reason.
- Dependency query results keep their own copies of returned evidence. Omit an optional filter to leave it unrestricted. Explicit `null`, blank and overlong filters now reject the query batch.
- Standalone builds include native syntax support. Release checks exercise JavaScript, TypeScript and TSX syntax and C# and Java method ranges through the CLI and MCP.
- The source archive includes the qualification reports and reproduction guides. Their links point to the recorded evidence in the repository.

## 0.37.0 — 2026-12-13

- Compare functions with `hashmarks navigation-profile` or the `navigation_profile` MCP tool. See direct calls, unresolved references, overlapping source ranges and related tests. Add `--overlap` to compare matching Python bodies and repeated defaults across files.
- Python context follows qualified imports and re-exports to the declaring file. Caller and field evidence preserves uncertainty when namespace writes, shadowing or conflicting declarations prevent an exact match.
- Python verification tracks module-relative resources and test helpers more precisely. Diagnostic spans retain their byte positions across newline conventions. Change summaries surface modified paths and invalidated relationships first.
- Use `hashmarks context --compact` for single-line JSON. MCP JSON replies omit indentation, and Python context avoids repeating source bodies and shared assignments while retaining locators.
- Python lookups retain fewer syntax trees and reuse qualified binding facts and complete symbol groups. Increasing the evidence budget preserves already selected mandatory roles, including distinct symbols in the same file.

## 0.36.6 — 2026-12-02

- Diagnostic correlation preserves exact filenames with leading spaces, rejects fractional line numbers and distinguishes a line beyond EOF from a real blank or comment line.
- Correlation refreshes the indexed files behind a symbol or line match after edits. Revision and span comparisons require qualified current evidence before they can report a match or mismatch.
- Python verification recognizes default pytest names such as `testAmount` and distinguishes tests from functions decorated with an imported `pytest.fixture`. Changes to `pytest.toml`, `.pytest.toml` and a native `[tool.pytest]` table now carry the applicable test-file relationships.

## 0.36.5 — 2026-12-02

- Diagnostic correlation preserves repeated Python declarations when a file path is supplied. A line inside one declaration or an exact source locator such as `worker.py::Worker.run@L4` can identify its occurrence. Conflicting path, module or line claims remain visible.
- Changed-test evidence recognizes `__test__` writes on test functions and methods and leaves their collection status to pytest. A helper-local variable named `__test__` no longer hides a test from changed-code verification.

## 0.36.4 — 2026-12-02

- Python caller, field and import lookups now distinguish same-named declarations across lexical scopes. Changed-code and test-selection evidence also follows relative imports and preserves uncertainty when a target cannot be resolved.
- Python source reads and outlines preserve occurrence-specific locators and source ranges for repeated declarations and overloads. Signature previews, caller evidence and task packets use bounded context and avoid repeating task text.
- Removing or replacing a directory now invalidates cached identities for its descendants. Rechecking an unchanged evidence identity preserves its observed freshness state.

## 0.36.3 — 2026-11-12

- Reuse each changed member's qualified source role when observing shared verification support, reducing repeated source and configuration reads. Preserve exact evidence, uncertainty and the final source/configuration ledger recheck; changes during observation still require reconciliation before publication.

## 0.36.2 — 2026-11-06

- Observe explicit repository fixture-directory inputs copied by tests through qualified default `shutil.copytree` calls. Retain descendant input identity, reader/source revisions and incomplete consumer scope; copied inputs do not establish execution, assertion coverage or test sufficiency. Dynamic, filtered, shadowed and unsupported copies remain unqualified.

## 0.36.1 — 2026-11-05

- Reject boolean/integer and float/integer substitutions when revalidating retained dependency query, membership, source and provenance receipts. Canonical JSON correspondence preserves the existing schema/container checks; valid native observations remain unchanged.

## 0.36.0 — 2026-11-05

- Compose qualified dependency, importing-source and verifier relationships through one bounded producer observation. Retain exact source, target and relationship provenance; ambiguous, stale or conditional evidence cannot become a positive verification claim. Execution and sufficiency remain external.
- Expose dependency selection changes with their endpoint component, inventory and relationship facts, plus pure retained-delta and verification validators. Consumers can preserve producer meaning without reconstructing graph joins.
- Observe quoted Python annotation references with separate source and decoded-expression coordinates. Preserve lexical shadows, unsupported syntax and type-only conditions without evaluating annotations or importing their targets.
- Observe explicitly selected npm manifest fields and lock bin declarations, and bounded Make target/prerequisite/source-candidate relationships. Native expansion, installation, effective executable selection and execution remain unestablished.
- Enforce explicit byte-transfer limits in FileStore, Source and declaration-provider rechecks before payload accumulation. Oversized or growing inputs cannot publish partial byte or digest evidence.

## 0.35.4 — 2026-11-05

- Observe Python module data and named type aliases through the canonical declaration, export and binding owners. Unsupported native Python syntax stays unavailable, without a parser fallback.
- Qualify test import relationships against explicit, source-bound pytest import contexts while preserving packaging roots, ambiguity and every participating configuration revision or absence.
- Resolve nested TypeScript projects, aliases and configuration references through the native compiler. Preserve exact admitted configuration inputs, bounded reads and selected compiler entry-file provenance.
- Retain qualified used-import and JSX binding relationships through bounded source consumers, including explicit hop/visit exhaustion. Unused, shadowed, rebound, type-only and unsupported references do not become runtime verification claims.
- Describe complete type-only TypeScript source and native project membership separately from runtime test relationships. Static facts preserve parser, compiler, source and configuration identity; verification sufficiency, execution and coverage remain external.
- Collect independent ordinary full-suite CI failures without cancelling sibling shards. Exact membership and required convergence are unchanged; early checks retain first-failure feedback.

## 0.35.3 — 2026-11-05

- Preserve lexical byte ordering for shell declarations and uses on the same physical line, without admitting later or ambiguous assignments.
- Retain forward references in recursive Make declarations as conditional authored candidates; immediate Make assignments and shell ordering retain their separate uncertainty barriers. Effective native expansion remains unproven.
- Balance closed single-line shell control syntax in the existing tokenizer owner. This prevents repeated context accumulation while retaining every source fact and the existing packet bounds; unsupported, quoted and unclosed control syntax stays explicit.
- Capture multiline quoted words and simple quoted here-doc data with exact byte extents, then resume later source statements. Here-strings remain distinct lexical operators; dynamic or unclosed data forms remain incomplete and never become command evidence.

## 0.35.2 — 2026-11-04

- Preserve authored unresolved Python alias origins and conditional parameter-use provenance without claiming a resolved runtime target, including lexical shadowing and rebinding barriers.
- Observe bounded Make/shell source-word candidates and their declaration/invocation provenance, with an opt-in file projection for larger authored files. Conditional, dynamic and native execution semantics remain explicitly unproven.
- Expose ecosystem-qualified dependency query identity through the public Python API. PyPI uses native packaging name semantics; npm names retain exact spelling. Retained projections reject incompatible name-identity semantics before source work, preserving opaque component and resolution identities.
- Retain source-bound pytest selection declarations and uncertainty for custom verifier patterns. Repository-source roles never claim native test collection or test absence; native pytest remains collection authority.

## 0.35.1 — Refresh-safe observation diagnostics

- Enable native diagnostics directly on `CodeMap.reads.observe()` while preserving generation-bound reads, source reconciliation and the original callback result. Explicit nested opt-in fails before the callback; ordinary nested observations inherit the outer profile.
- Retain the final session profile and a bounded scalar summary of observation attempts, reconciliation cost and outcomes. Distinguish accepted, abandoned and failed reads without retaining attempt histories or presenting stale prior diagnostics as a new observation.
- Keep receipts detached, process-local and diagnostic only. Whole-call elapsed time includes the supplied callback; producer spans describe narrower attribution. Telemetry retention, execution policy and verification-result authority remain with external consumers.

## 0.35.0 — Qualified dependency version predicates

- Observe Python/PEP 440 and npm version predicates through the existing dependency package projection. Preserve raw versions, ecosystem/context identity, match/nonmatch/unclassified counts and bounded selection evidence; range nonmatch does not become package absence.
- Bind retained predicates to the loaded native library, explicit prerelease policy and supported input profile. Requalification rejects changed interpreter meaning, while unsupported syntax, unsafe numeric precision and incomplete observations remain explicit.
- Publish bounded Make/shell static binding candidates from the existing source owner, retaining expansion, ordering and runtime uncertainty.
- Preserve required runtime dependency metadata in wheels, source distributions and editable builds, and retain that metadata in standalone artifacts. Canonicalize source-archive permissions across checkouts while preserving executable intent. Python and npm predicate engines remain library-owned; package resolution, advisory decisions and execution remain external.

## 0.34.2 — Expanded source binding evidence

- Extend `hashmarks.source-bindings.v1` through binding interpreter v2 with ordered native call arguments, authored import and module syntax, Python class bases, and literal-to-call-argument containment. Preserve exact source ranges and independent qualification for every detail.
- Describe parameter-based property paths through separate symbolic references while keeping supplied runtime values unknown. Default and local-helper argument bindings remain conditional evidence rather than unconditional callable identities.
- Observe property write destinations and native ECMAScript method signatures, including their direct class or interface container and ordered parameter/type details. Keep receiver mutation, unsupported types, overloads and merged declarations explicit without resolving runtime behavior.
- Raise the Python, CLI and service result ceiling to 100,000 facts while retaining the MCP limit of 50 and existing source/interpretation bounds. Call arguments, class bases and method parameters retain independent 256-detail limits, counts and truncation; a complete outer sequence does not imply complete nested or semantic coverage.
- Correct the native dependency projection example to translate admitted Source bytes with their canonical member revision, preserving current input correspondence and incomplete consumer scope.

## 0.34.1 — Source binding observations and reliable Windows reinstallation

- Preserve an existing Windows executable when it already matches the fully verified release bytes, including while another reader denies deletion. Candidate checksum and requested-version checks still run, and different installed bytes still use the normal replacement path.
- Add `CodeMap.source.bindings()` and `hashmarks.source-bindings.v1` for qualified Python and ECMAScript declarations, references, import bindings, bounded aliases and string values. Reuse admitted native syntax across Python, CLI, MCP and service surfaces while preserving lexical shadows, conditions, source identity, freshness and unknown runtime targets.

## 0.34.0 — Repository asset and changed-set evidence

- Observe bounded text/binary content, media signatures and Git LFS pointer declarations through the existing Source member authority. Keep declared object identity distinct from observed pointer bytes without downloading objects or validating image integrity.
- Compose source-bound asset references from supported Markdown links and literal Python file reads. Preserve literal-only occurrences, repository roles, incomplete source coverage, explicit bounds and unknown dynamic consumers; execution and documentation policy remain external.
- Use one configured native ECMAScript syntax owner across indexing, Source, verification and TypeScript resolution inputs. Missing or failed syntax remains unavailable without structural tokenizer fallbacks; operation-local reuse retains exact source and provider identity.

- Add a stable package/source-consumer projection and retained requalification through the existing dependency and Source owners. Preserve original bindings, historical inventory scope, current input correspondence, ambiguity, explicit bounds and qualified absence without consumer-side table joins.
- Translate supplied npm package-lock v2/v3 installation metadata and observe native JavaScript/TypeScript static imports, side effects and re-exports. Preserve aliases, type-only syntax, unsupported workspace/local cases and incomplete runtime/consumer scope without resolving or executing packages.
- Add one public, command-free changed-set verification contract composing source-qualified targets, exact returned logical membership, shared-support applicability, workspace context and optional runtime/source correlation.
- Preserve support/helpers, ambiguous ownership, bounded or unknown consumer scope, re-export contributors and source drift without introducing command or execution authority.
- Bind nested Python/frontend nominations to their applicable manifest inputs and requalify Python workspace roots through the canonical index reconciliation path.

## 0.33.0 — Native Python repository and dependency evidence

- Preserve nested Python packaging roots and qualified verifier relationships when reopening an index. Reuse indexed manifest candidates and current repository admission without adding full discovery on reopen.
- Translate explicitly supplied Python distribution METADATA and RECORD bytes into the existing dependency module-ownership contract. Keep distribution/import names distinct, preserve ambiguous owners, and leave unsupported runtime providers unqualified.
- Observe bounded Python source consumers and existing downstream relationships with exact source revisions. Retain caller-claimed dependency provenance, incomplete consumer scope and external execution authority; these observations do not certify verification sufficiency.
- Recognize structural literal repository-file readers as verifier relationships, preserving exact target/reader revisions, readsite provenance and bounded unknown scope.
- Align Python type contracts with native behavior and qualify both configured type checkers through the existing CI fast gate.

## 0.32.2 — Literal repository-file reader evidence

- Observe structurally qualified test reads of exact repository-owned files through an unshadowed pathlib import and a repository-root anchor. Reuse the existing verification owner rather than treating matching path text as a read relationship.
- Preserve target and reader revisions, readsite provenance and whole-file test nominations. Keep candidate and syntax bounds explicit; ambiguous, shadowed, unsafe, unreadable and unsupported forms remain unqualified.
- Revoke warm reader relationships after source changes or removal, and retain incomplete negative-evidence scope. Test execution, sufficiency and result authority remain with the external consumer.

## 0.32.1 — Repository-evidence conformance

- Preserve Python import identity across annotation-only targets while keeping possible annotation and conditional expression effects ambiguous. Check import identity, forward calls, and reverse callers together without weakening lexical shadowing.
- Align Go and Rust advisory outlines with physical LF source coordinates and invalidate their retained parser artifacts. Keep indexed ranges, Source reads, UTF-8 byte receipts, edits, and cache reopen consistent.
- Qualify Node test nominations from exact top-level static `node:test` imports through the existing native syntax provider. Comments, strings, similar module names, malformed source, and unavailable syntax cannot become import authority.
- Expand source and evidence conformance proof while preserving unknown freshness, bounded evidence, source correspondence, and external execution authority. Keep model-free retrieval measurements separate from coding-outcome claims.

## 0.32.0 — Qualified verification evidence and CodeMap correctness

- Add source-bound verification nominations, member witness receipts, and public validation while keeping repository freshness, source correspondence, and external execution results separate.
- Preserve exact Python and polyglot test selectors and flat verification membership without silently widening their scope. Qualify authored pytest and Vitest declarations through their existing syntax owners.
- Improve initial MCP discovery, qualified ownership, and next-read evidence. Bound and escape readable source-controlled text while preserving native packets, ambiguity, and evidence qualifications.
- Correct exact Unicode symbol retrieval and Python import/call identity for expression-local bindings, explicit private star exports, class globals, and definition headers. Unsupported or ambiguous identity remains unresolved.
- Align JavaScript/TypeScript outlines, symbol bodies, lexical matches, and grep context with physical LF source lines, invalidating retained derived artifacts where needed. Keep TypeScript parameter patterns separate from enclosing variable declarations.
- Share qualified Go module declarations across import ownership and verification nominations without inferring runtime or dependency ownership.

## 0.31.2 — Local operation without Unix-domain sockets

- Report missing or unsupported native Unix-domain sockets through the existing daemon-unavailable boundary. Default local identity and CodeMap reads continue to work on Windows without inventing daemon observation or freshness evidence; explicitly required daemon mode still fails.
- Qualify default map sync and status with the installed Windows standalone before publication, alongside existing installer, upgrade, checksum and handoff checks.

## 0.31.1 — Readable initial repository evidence

- Make default MCP `task_evidence` initial replies readable through the existing grouped-text projection while preserving the lossless structured packet, explicit presentations, and complete v5 mode. Retain ambiguity reasons, questions, alternatives and independently supplied source qualifications in readable text; align omitted-mode schema lookup with the MCP initial default. Clarify test relevance and the external voluntary-adoption/economics follow-up for #289; no adoption or performance gain is claimed.
- Rewrite the existing MCP orientation/find/task-evidence catalog guidance in plain coding-agent intent language: broad orientation, exact known-name lookup, and unknown-path behavior localization with owning file/function, relevant tests, next-read, and freshness. Keep the same tool catalog, semantic owners, and <220-character discovery budget.

## 0.31.0 — Producer-owned integration observations

- Expose a detached typed verification-selection projection with contract and evidence identities so embedding consumers validate producer semantics once and retain their own admission and execution policy.
- Qualify dependency input currentness, declared-context inventory coverage, and negative evidence through the existing dependency owner, preserving source correspondence and repository-wide freshness separately.
- Add a local directory observation that preserves native contents identity and physical materialization counts while supporting caller cancellation/progress without creating execution authority.
- Align the Hashmarks/Oh-Goon handoff on exact flat membership and external execution ownership, and correct documented service transport availability.

- Make the MCP `task_evidence` first-turn default the bounded lossless `initial` packet while keeping the complete v5 packet available through explicit `result_mode="default"`. Direct Python task evidence keeps its existing default; this reduces default agent-delivery cost without changing repository semantics or forcing tool use.
- Add a coherent selected-input observation to `RepositoryIdentity`, returning canonical identity, the resolved manifest, member revisions/kinds, and explicit inventory counts from the same observation.
- Add source-bound observations of externally collected native verification membership and public consumer validation, preserving full selectors, empty collections, and incomplete or stale evidence. Collection and execution remain external.
- Add explicitly selected Make/shell and Python/uv manifest declaration providers over the existing revision-bound provider context. These report authored syntax and unresolved semantics without executing build tools or resolving dependencies.
- Add `CodeMap.source.range_receipt()` for exact original byte ranges, full-member revision binding, and canonical freshness, including byte-preserving CRLF, BOM, and empty-range behavior.
- Add bounded JavaScript/TypeScript alias, binding, object-destructuring, assignment, property, and call syntax through `CodeMap.source.ecmascript()`, reusing the existing native parser and Source member read. Exact syntax retains unresolved semantic and runtime targets.
- Complete local/auto/daemon and CLI input observations; expose declaration discovery, exact byte receipts, ECMAScript observations, and supplied membership through their documented CLI/MCP/service routes. Transport schemas and result modes reuse the central operation contract.
- Repair the Verification architecture contract for its borrowed canonical Correlation component, with regressions that prove shared Source, Bindings, Correlation, and read-scope ownership.
- Correct Python integration guidance to distinguish direct CodeMap components from flat service-client methods and to use the canonical `current`/`stale`/`unknown` freshness vocabulary. Document supported imports, installation, transport scope, and neutral standalone examples.

## 0.30.0 — Explicit Python API owners and backend evidence

- Replace the flat `CodeMap` Python API with named components for indexing, source, search, context, ownership, verification, tasks, changes, declarations, dependencies, and other repository evidence. `CodeMap` remains the composition root and context manager; retired flat methods have no compatibility aliases. See [Public API and stability](docs/reference/API_STABILITY.md) for the migration contract.
- Advance task evidence to `hashmarks.task-evidence.v5`, with separate retrieval, ownership, source, verification, freshness, and ambiguity evidence. Add bounded initial disclosure, exact source excerpts, and candidate/test declaration context while keeping retrieval relevance separate from ownership proof.
- Add selected Python backend and interface declarations for handler decorators, inputs, returns, model/class fields, environment expressions, and caller-nominated producer/consumer pairs. Expose explicit declaration discovery through CLI/MCP with current source revisions, bounded coverage, and unresolved runtime semantics.
- Add source-bound LSP/SCIP relationship, call-site, hover, and symbol metadata observations, plus exact changed-line and external-diagnostic correspondence. Preserve producer claims, source equivalence, incomplete coverage, and runtime uncertainty as separate facts.
- Expand read-only MCP evidence with exact source observations, evidence bindings, findings, structural locality, and explicit endpoint comparisons. Share operation schemas, defaults, error reasons, and tool identities across adapters; add structured/compact/text presentations, caller-selected tool/query surfaces, and machine-readable readiness.
- Strengthen atomic index publication, generation-bound read scopes, watcher and worktree continuity, post-change freshness, project-name ambiguity, and explicit project provenance. Preserve verifier freshness and qualified source evidence through compact presentation and service transport.
- Add the optional `syntax` extra for bundled Tree-sitter language support and extend backend workflow and public-surface regression coverage. Python remains `>=3.11`, and the optional MCP dependency remains `mcp>=2.2.0`. Repository qualification and exported evaluation evidence do not establish measured agent-performance improvements.

### Upgrade notes

- Migrate direct Python calls such as `codemap.sync()` to `codemap.index.sync()`, `codemap.outline(...)` to `codemap.source.outline(...)`, `codemap.source(...)` to `codemap.source.read(...)`, `codemap.task_evidence(...)` to `codemap.tasks.evidence(...)`, and `codemap.discover_repository_declarations(...)` to `codemap.declarations.discover(...)`. `CodeMapServiceClient` retains flat transport methods such as `client.sync()` and `client.task_evidence(...)`; it does not expose the direct CodeMap component families.
- Update task-evidence consumers for the current v5 packet. The initial profile uses `hashmarks.task-evidence-initial.v2` and is a bounded projection of the default evidence. Post-change operations reject obsolete task-evidence packets before synchronization; obtain a fresh current packet before continuing.
- Import structural-locality comparison from `hashmarks.codemap.structural_locality_delta`; the former callable package alias is removed. Generated caches remain disposable, and incompatible native caches require fresh import. See the [API reference](docs/reference/API_STABILITY.md) and [native evidence compatibility notes](docs/reference/STATIC_INTERFACE_EVIDENCE.md) for details.

## 0.26.1 — Repository evidence without hidden name authority

- Remove archive, legacy, deprecated, and vendor directory spellings from retrieval and ownership decisions. Preserve ambiguity for competing owners and follow qualified package re-exports through bounded import evidence.
- Remove project and framework names from generic task-query boosts, expansions, and plan classification while keeping explicit repository contracts and producer adapters intact.
- Treat `.fastidentity` as repository content unless it is the configured state directory, including identity, CodeMap, Git overlay, and watcher observations. Rebuild a reopened CodeMap when an admission change makes previously excluded files eligible.

## 0.26.0 — Consumer contracts and dependency transition evidence

- Add producer-neutral `component_selection_transitions` to dependency-resolution deltas, grouping comparable selection changes into compact before/after evidence while preserving ambiguity and keeping package-manager resolution, causation, recommendation, and execution authority external; qualify it against real Maven transitive-upgrade, mediation, exclusion, BOM, multi-module, profile, and uv multi-version cases.
- Expand held-out repository-quality qualification across Hashmarks plus Python and TypeScript repositories, and harden owner/verifier evidence for exact identifiers, bounded ambiguity, stale-owner removal, TypeScript generic functions and overloads, and consistent core/MCP projections.
- Promote supported top-level consumer binding through `native_producer_implementation_identity()`, `validate_native_consumer_bundle()`, and `validate_repository_intelligence_evidence()`; Hashmarks now owns current repository-intelligence schema/producer-semantic validation while execution, result, retry, scheduling, and certification authority remain external.
- Clarify that agentsCookbook owns native agent benchmarking while Hashmarks is a benchmark subject, so project/user OpenCode registration is not treated as benchmark authority.
- Harden release qualification for embedding consumers by downloading the exact published GitHub Release wheel, verifying it against `SHA256SUMS.txt`, installing it into a clean Python environment with native `uv`, and smoking the supported public producer-binding/validation APIs after publication; retain exact standalone Linux/WSL and Windows qualification alongside it.

## 0.25.1 — OpenCode effective-registration diagnostics

- Keep `hashmarks install --opencode` delegated to OpenCode's native MCP CLI, then inspect OpenCode's effective configuration and report whether the exact installed Hashmarks command is `active`, `shadowed`, or `unverified` without editing project configuration.
- Detect project-level OpenCode configuration that shadows the installed standalone registration, including source-development commands such as `uv run --frozen --no-sync hashmarks --workspace . mcp`, and surface the conflict instead of silently implying the installed executable is active.
- Add focused regression coverage and align benchmark/setup documentation with the authority boundary: end-user OpenCode registration remains OpenCode-owned, while benchmark subject selection owns and proves its exact trial executable separately.
- Harden MCP concurrency under live repository mutation by giving only already-classified recomputable BUILDING/generation races a five-second bounded retry window, and qualify the exact 1440-call stress before publication with durable failure evidence.

## 0.25.0 — Bounded evidence authority and native update handoff

- Add reusable derived-authority surfaces for dependency resolution and repository declarations: explicit endpoint comparison, derivation/explain APIs, semantic subject and role identity, bounded deltas, and MCP exposure while keeping Git mutation, precedence/winner selection, and knowledge-graph behavior outside Hashmarks.
- Make negative-evidence admissibility a global invariant: bounded retrieval, ownership, verification relevance, module correlation, structural locality, and plain-symbol searches now preserve useful positive evidence but withhold absence, uniqueness, and exactness whenever the relevant candidate scope is incomplete.
- Harden external evidence and Splunk CSV dogfood with native CSV framing for valid exports, UTF-8 BOM and large-field handling, deterministic bounded identity/order/truncation, exact source-byte binding, traceback grammar and occurrence preservation, core component-budget reuse, and request-wide admissibility.
- Add explicit, privacy-preserving update awareness and native upgrade handoff: automatic checks require opt-in, update cache is throttle-only, externally managed installs defer to the native package manager, standalone upgrades resolve one exact consent-time command/payload, and unsupported ownership fails closed.
- Strengthen semantic non-interference across cross-provider correspondence and declaration identity: provenance names are not foreign keys, cycles do not create consensus, replay is not semantic state, provider namespaces and roles remain isolated, and simultaneous uncertainty axes stay explicit rather than collapsing into authority.
- Add derived-authority economics measurements and real uv/Maven dogfood, and expose native explain/dependency comparison modes for consumers without introducing repository history, branch, merge, rollback, or mutation machinery.

## 0.24.0 — Cross-platform standalone release

- Add a checksum-verified native Windows x86_64 standalone CLI/MCP release alongside the existing Linux x86_64 artifact used by Linux and WSL2, with a native PowerShell installer and independently qualified platform receipts.
- Bind `install.sh` and `install.ps1` into publication-manifest v3 and `SHA256SUMS.txt`, materialize the public asset set from the manifest, rebuild retry drafts deterministically, and read every draft asset back from GitHub byte-for-byte before publication.
- Add pre-merge cross-job publication rehearsal plus exact-tag post-publish install smoke on Ubuntu and native Windows, while keeping one real WSL2 smoke as the first-release host/filesystem check before Windows/WSL onboarding is advertised.
- Harden standalone install and upgrade lifecycle behavior so checksum/version/smoke failures preserve the existing executable, default repository-local state stays Git-invisible and owner-private where supported, and unsafe default-state symlinks are rejected.
- Strengthen retained repository/dependency evidence authority across freshness maps, deltas, declaration discovery, dependency consumers, nested evidence, and retained packets so stale, tampered, cross-scope, or unauthenticated evidence fails closed while ambiguity and qualified absence remain explicit.
- Add simple checked-in benchmark entrypoints through `make benchmark` and `uv run hashmarks-benchmark` so local and agent-hosted benchmark runs share the same repository-owned profile.

## 0.23.0 — Qualified standalone MCP release

- Converge repository-file admission across derived evidence: targeted Python import-root refresh, manifest-based project discovery, native project-node/edge persistence, and manifest freshness now reuse the canonical policy/pruning/symlink/visibility owner. Denied project files cannot survive as current project evidence, and live allow→deny policy changes fail closed until admitted evidence is rebuilt.
- Publish the first checksum-verified standalone Linux x86_64 Hashmarks CLI/MCP release through GitHub Releases, with the curl installer and `hashmarks install --opencode` end-user flow introduced during the 0.22 release work.
- Repair the native MCP interoperability contract so the advertised tool catalog includes `repository_declarations`, matching the actual read-only server surface.
- Make the normal PR release-profile lane install the optional MCP runtime before running the full native suite, so MCP-gated regressions fail before release promotion instead of first appearing inside the Publish workflow.
- Preserve reviewed PR-driven release promotion, exact-source retry authority, GitHub-native release assets, and the no-PyPI publication boundary.

## 0.22.0 — Unpublished release candidate

- Add a checksum-verified standalone Linux x86_64 Hashmarks CLI/MCP executable published through GitHub Releases, plus a curl installer that does not require Python, uv, pip, or PyPI on the target machine.
- Add `hashmarks install --opencode` to register the exact installed Hashmarks executable through OpenCode's native MCP CLI with `--workspace . mcp`.
- Keep GitHub Release publication independent from PyPI: release qualification still builds and verifies wheel/sdist artifacts, but public release publication uploads the qualified Python artifacts, manifests, checksums, and standalone executable to GitHub Releases without an automatic PyPI side effect.
- Replace the declaration-provider context's raw workspace path with bounded admitted repository-file enumeration that reuses the shared repository admission/pruning/symlink discovery owner without requiring parser support for the producer format. Provider enumeration queries/results are observed and revalidated, so dynamic completeness/discovery cannot quietly depend on an untracked filesystem snapshot.

- Add an explicit producer-side repository declaration discovery SPI and deterministic discovery wrapper: caller-selected providers may detect/normalize producer syntax, while Hashmarks keeps provider provenance/detection separate from declaration semantics, requires declaration evidence to be read through a revision-binding provider context, fails closed on provider input races/errors, performs no ambient plugin loading, and keeps arbitrary provider execution outside MCP.
- Add producer-neutral cross-artifact repository declarations: explicitly scoped correspondence across files/formats, exact repository-evidence binding, canonical normalized equality/difference, ambiguity preservation, coverage-qualified absence, stable definition/observation identities, factual deltas, and a read-only MCP surface without source-of-truth precedence or winner selection.
- Fail closed on malformed dependency-v3 observations and requests, stale repository bindings, cross-context graph traversal, and unsupported relationship kinds instead of treating uncertain evidence as authoritative.
- Preserve uv marker-qualified dependencies as conditional graph evidence without flattening them into unconditional reachability or absence; retain environment-domain scope and reject lock forks or conflicts the shared model cannot represent.
- Require explicit, context-bound Maven completeness declarations before using tree or list output as negative evidence, and reject warnings or incomplete output that undermine those claims.
- Keep dependency component and selection identities free of producer provenance, with expanded Maven/uv dogfood and cross-producer regressions for graph, version-change, and removal behavior.
- Make local wheel/sdist preflight non-destructive to existing `dist/` artifacts and remove duplicate CLI/Make entrypoints and unused Ruff-parity tooling.

## 0.21.0 — Development

- Strengthen real uv/Maven dependency-change dogfood with exact version, graph-target, and module-owner assertions, including an offline uv lock whose dependency appears only in an extra and a dev group.

## 0.20.0 — Development

- Begin the 0.20.0 development line.
- Generalize dependency-resolution evidence as `hashmarks.dependency-resolution.v3`: package-manager/source-format `kind` is opaque provenance, semantic authorities are explicit, one physical artifact may support several authorities, Maven/uv-specific syntax terminates in adapters, and semantic coverage remains separate from source completeness.

## 0.18.0 — Locked qualification authority and documentation cleanup

- Make the committed `uv.lock` the exact repository development/qualification resolution authority while `pyproject.toml` remains dependency-intent authority; normal setup, CI, MCP development registrations, pre-commit, and release qualification consume the lock with frozen uv operations.
- Bind release qualification provenance directly to the exact `uv.lock` bytes and remove the old gitignored/local-lock compatibility model rather than preserving a parallel dependency representation.
- Remove internal HM phase chronology, handoffs, historical receipts, superseded plans, and pre-public agent-loop archaeology from the maintained documentation tree; Git and merged pull requests remain the historical record.
- Remove committed copies of generated agent-evaluation fixtures/results and the phase-era HM285 measurement-authority checklist; canonical synthetic fixtures now have one owner in evaluation code and are materialized per run, while semantic tests protect behavior and Git/PR history preserves old snapshots.
- Make evaluation protocol/fixture family identifiers semantic and package-version-neutral instead of embedding obsolete `v0.10.x` release numbers in current benchmark identities.
- Remove remaining RCR/guardrail chronology, closed refactor receipts, and obsolete pre-public/v0.11 compatibility wording from maintained contributor policy while preserving the current responsibility-first and authority-boundary rules.
- Remove remaining unpublished/pre-public anecdotes and standalone historical-evidence appendices from current API/integration/invariant/onboarding docs; current semantic contracts stay explicit while Git/release history remains the archaeology source.
- Replace transitional migration/containment policy with a current boundary-violation rule: out-of-profile surfaces are defects to reject, split, narrow, or remove rather than responsibilities to preserve.
- Repair the final dangling repository-local documentation link left by the hard docs cleanup and add a regression that requires live Markdown link targets to exist.
- Make `docs/README.md` the single complete catalog for the live documentation tree, remove the redundant nested maintainer index, and require every maintained docs page to be indexed exactly once.
- Replace the internal-agent oracle-separation source-text preservation test with behavioral proof that the worker ledger rejects secret input and the grader refuses unsealed traces before producing oracle-derived results.
- Replace the refactoring-policy archaeology blacklist with positive regression proof for the current measured-product-value, no-parallel-phase-history, single-spelling, and responsibility-decision contract.
- Mark every documented Make command as a phony command target; four evaluation targets could previously be shadowed by same-named filesystem entries, and a derived regression now keeps documented commands both defined and phony.
- Replace the broad-search SQL source-text preservation test with direct `search_candidates` behavior proof for name/signature/path recall, deterministic ordering, and repeatability without freezing a specific SQL implementation.
- Finish the hard test cleanup by replacing CLI delegation source-text assertions with parser/execution behavior proof, relying on the existing MCP server/surface error-boundary regression instead of transport-SDK substring checks, and removing regressions whose only purpose was to preserve the absence of already-deleted compatibility/history artifacts.
- Consolidate the ownership-intelligence adversarial regression corpus into one canonical test module and remove the phase-numbered phase2/phase3 files without dropping any of their 13 scenarios.
- Keep only current product/reference, integration, maintainer, and qualification documentation in the live tree, and keep the changelog limited to public release history.

## 0.17.0 — External evidence correlation and real-data qualification

- Add a bounded producer-side Splunk CSV dogfood adapter under evaluation tooling, preserving exact source identity, parser health, multiline records, traceback path/line/symbol evidence, repeated-event identity, bounded aggregation, and explicit completeness/truncation without turning Hashmarks into a log-ingestion platform.
- Harden external-evidence correlation so bundle/anchor container order is presentation-only: anchors are canonically ordered by `anchor_id`, while any semantically meaningful producer ordering must be carried explicitly in metadata or provenance.
- Preserve and correlate recovered runtime traceback evidence through explicit path mappings, while keeping interpretation and causation external to Hashmarks.
- Restore the native-vs-Hashmarks context-economics JSON-to-CSV projection on current main with stricter input-schema validation, duplicate identity rejection, explicit UTF-8 handling, and output digests.
- Qualify the release against the retained masked Splunk export and keep the resulting dogfood evidence and focused regressions in-repository without committing the masked payload itself.

## 0.16.0 — Authority non-interference and evidence qualification

- Separate repository authority proof from bounded retrieval and presentation so limits, candidate truncation, compact projections, persistent reopen, and MCP projection cannot manufacture or erase ownership authority.
- Preserve caller-reported changed evidence explicitly, including missing or excluded paths, and extend canonical source evidence coverage to CSS, SCSS, Sass, and Less.
- Separate finding observations from interpretation and counter-evidence so contradictory evidence can change actionability without erasing the underlying observation.
- Continue release qualification with fresh downstream Oh-Goon dogfood, mutation/adversarial proof, ranking/retention measurement, and economics before final 0.16.0 closure.

## 0.15.0 — Repository authority and agent evidence closure

- Add public repository evidence bindings for opaque consumer IDs over exact physical line ranges and whole repository members, with stable definition/observation identities, declared dependency and relationship evidence, binding deltas, per-binding change coverage, explicit bounds, context-policy isolation, and fail-closed stable-read/member-revision checks. These remain repository intelligence only; consumer execution/certification policy stays external.
- Normalize the serialized freshness state axis to `current | stale | unknown` across current pre-1.0 evidence projections. Proof strength such as `proven` is kept separate from freshness state, and `invalidated` remains a delta consequence rather than a second freshness spelling.
- Add a canonical semantic-owner/state reference plus CI architecture guards so new CodeMap mixins, member-observation semantics, and freshness/delta projections cannot silently create undocumented parallel owners.
- Split CI into independent cheap/static, workspace-authority, and evidence-binding diagnostics while allowing full matrices to continue after unrelated diagnostic failures; add one final qualification-convergence gate and cancel stale PR runs instead of duplicating push+PR work.

- Rework the public GitHub/PyPI landing surface for launch discovery: the README now leads with repository intelligence, codebase search for coding agents, repository context, local MCP usage, change impact, and copy-ready Claude Code/Codex/OpenCode/Pi configuration; package metadata and public docs use the same search-facing vocabulary without competitor/comparison framing or keyword stuffing.
- Bind every durable CodeMap state directory to exactly one canonical workspace. Reusing one explicit external `--state-dir` across different repositories now fails closed before any query/write instead of leaking or replacing another repository's evidence; `map clean` preserves that binding.
- Move bounded repository-race retry (`BUILDING`, decision-generation changes, unstable file sampling) into one transport-neutral owner shared by MCP and the public repository CLI. CLI queries now retry those known races centrally and return one-line caller errors if the bounded budget is exhausted instead of leaking tracebacks from leaf commands.
- Centralize SQLite first-open concurrency policy (`busy_timeout`, WAL, synchronous mode) so simultaneous cold-start processes wait for journal initialization rather than failing with `database is locked`.
- Tighten release publication verification so the publish directory must contain exactly the expected wheel and sdist, with no unbound extra entries, and translate release-contract CLI validation errors once at the script boundary.
- Make public onboarding install-first: README and Getting Started now lead with `pip install hashmarks` and the installed `hashmarks` CLI, while `make init` / `uv run` are explicitly source-development workflows.
- Lock the PyPI sdist to an intentional public-source surface: package sources, current public docs, examples, README/changelog/license/build metadata only. Repository-only tests, benchmarks, qualification scripts, `AGENTS.md`, Makefile, and `docs/development/` archaeology are no longer shipped accidentally.
- Add an exact sdist-member policy and prove that an extracted sdist rebuilds the direct wheel byte-identically. Installed-artifact smoke now exercises the real generated `hashmarks` console script plus `doctor`, `map sync`, `orient`, and `find` from a disposable repository.
- Qualify the declared pytest floor at `pytest==8.4.0` in CI and run installed wheel/sdist artifact qualification on every advertised Python 3.11–3.14 job, not only the Python 3.14 release environment.
- Add capability-aware constrained-host diagnostics for restricted CI/container environments: `HASHMARKS_CONSTRAINED_HOST=1 make test` reuses deterministic repository-owned shards, disables unrelated host pytest plugins, explicitly gates missing MCP SDK/installed-console/Git capabilities, excludes external-DNS/certification/slow/scale work, and reports `HOSTED-DIAGNOSTIC-PASSED` without ever becoming native release authority.
- Add bounded `test-diagnostic-batch` / `test-diagnostic-shard` targets and an AND-only `DIAGNOSTIC_EXTRA_MARKER` so short-lived hosted environments can make systematic progress without bypassing mandatory safety exclusions.
- Keep OpenCode, Claude Code, Codex, and Pi integration project-local: `opencode.json`, shared `.mcp.json`, and `.codex/config.toml`; host status separates registration, discovery, project trust/adapter readiness, and real-call evidence without requiring a global Hashmarks registration.
- Harden MCP calls for simultaneous host processes by boundedly retrying only known transient repository races (`BUILDING`, decision-generation changes, and files changing while hashed). Every retry recomputes from current durable state; unrelated failures still fail immediately and there is no stale-result fallback.
- Add strict host-status parsing and source/config/host-bound real-call receipts so misleading host output or stale historical evidence cannot produce a false PASS.
- Add exact-wheel real-call qualification harnesses for OpenCode, Claude Code, Codex, and Pi, while keeping those external-host/model checks outside the normal OSS test dependency surface.
- Add a bounded multi-process/live-mutation regression to the normal `make test` suite, plus a heavier `make mcp-concurrency-stress` release gate.
- Keep MCP transport errors at one boundary: `HashmarksMcpSurface` remains SDK-independent and raises `McpSurfaceError`; `mcp_server.py` translates that domain error to the SDK's `ToolError` once for every registered tool, preserving model-readable validation messages without transport-specific try/except blocks in repository methods.
- Centralize repository read serialization/retry behind one `_read()` owner on the MCP surface, preserving the existing bounded transient-race policy without duplicating lock/retry scaffolding across tools.
- Exercise the installed `hashmarks` console script in normal OSS tests against isolated temporary repositories/state, asserting the actual `doctor` and CodeMap schemas instead of weakening assertions when daemon state is absent.
- Move live OpenCode/Claude/Codex/Pi host qualification executables under `scripts/host_qualification/` so release harnesses do not leak into the product script root.
- Centralize expected CLI failure translation: repository commands delegate to one repository-CLI boundary and the top-level CLI converts caller-visible failures to process exits once, instead of repeating `try/except -> SystemExit` in leaf handlers.
- Centralize daemon and warm-CodeMap JSON request exception serialization behind one local IPC request boundary, so both services share one decode/dispatch/error policy.
- Remove a no-op catch-and-immediate-reraise block from manifest registration and add architecture tests that forbid new leaf CLI exception wrappers, no-op rethrows, and unreviewed broad `Exception`/`BaseException` catches outside explicit rollback/cleanup/provider/transport boundaries.

## 0.14.0 — Repository-scope authority and precision closure

### Repository-analysis scope

- Make repository-owned material the default analysis authority across cold discovery, incremental/targeted sync, explicit findings, explicit query currentness, verification planning, and persisted query state.
- Treat imports, package declarations, lockfiles, and dependency references as bounded repository evidence rather than permission to recursively inspect dependency implementations.
- Exclude pruned dependency/runtime trees such as `.venv` and `node_modules` consistently across discovery and explicit-path surfaces while preserving segment-safe repository-owned lexical neighbors.
- Reconcile historical persisted rows against the current analysis-scope contract so stale out-of-scope evidence cannot survive upgrades or context-policy changes.

### Findings and ownership precision

- Reduce concurrency-risk over-nomination by distinguishing definitely fresh function-local owners and scoped state owners from shared mutable state without package-specific suppression.
- Preserve conservative ambiguity for caller-derived or otherwise unresolved owners rather than reducing finding counts by special-casing third-party libraries.
- Strengthen exact identifier ownership, import/re-export identity, test-shaped source ownership, and generation-bound composition reuse while retaining fail-closed uniqueness semantics.

### Evidence economics and durability

- Reuse repository-intelligence snapshots, ownership/import resolutions, task action composition, and owner-chain derivations only inside explicit generation-bound decision sessions.
- Add durable measurement/evaluation receipts and repository-analysis findings surfaces without turning Hashmarks into an agent harness, execution engine, or workflow orchestrator.
- Keep persisted freshness, provenance, repository identity, verification relevance, and analysis-scope reconciliation bound to authoritative repository generations.

### Product boundary

- Explicitly freeze the rule: **do not chase remaining findings in external libraries**. External code may be used as bounded development/qualification corpora only to expose generic Hashmarks defects that can be reduced to neutral repository-analysis semantics and regression fixtures.
- Keep reasoning, planning, editing, tool execution, recovery, git/worktree lifecycle, model routing, and orchestration outside Hashmarks.

## 0.13.0 — Initial public release

- Developer dependency locks are local gitignored uv state; release source identity is not coupled to `uv.lock`.
- The stdlib build backend propagates owner-supplied PEP 639 license metadata/license files and `[project.urls]` into wheel/sdist publication metadata.

### Repository intelligence

- Added a compact, identity-bound change-intelligence brief for explicit change sets, projecting changed revisions/symbols, bounded impact, ownership, verification relevance, freshness, and cross-project provenance without execution authority.
- Added deterministic verification-selection explanations and bounded non-selection (`why_not`) evidence using stable producer reason classes rather than generated prose.
- Added a derived Evidence Freshness Map that reuses existing generation/revision/provenance authority to report current, invalidated, unknown, and dependency-bound repository evidence without creating a second freshness store.
- Added a semantic Repository Delta Intelligence projection between admitted change-intelligence generations, emitting only changed repository facts while preserving exact producer identities and adding no historical state store.
- Added compact, standard, and audit evidence profiles as deterministic density projections over one authoritative repository-intelligence snapshot identity; profiles are derived-only and add no duplicate repository truth.
- Added a bounded cross-repository evidence packet that composes admitted project-impact provenance, affected ownership/verification relevance, dependency freshness, and explicit unresolved evidence without cloning, orchestration, or execution authority.
- Added a thin Repository Intelligence Query Surface that consolidates F1–F6 access behind one deterministic facade while delegating unchanged producer semantics and adding no duplicate repository truth.
- Added a deterministic Intelligence Economics Receipt that measures serialized profile/delta evidence economics and bounded evidence coverage from Hashmarks-owned producer facts only; it explicitly excludes agent runtime, model-token, tool-call, execution, billing, scheduling, retry, and certification authority.
- Consolidated the CodeMap service protocol so F1–F8 repository-intelligence products are remotely exposed only through the Repository Intelligence Query Surface; direct `CodeMap` producer methods remain authoritative local composition surfaces.
- Renamed the older wall-time/cache query measurement helper to repository query runtime diagnostics, keeping diagnostic runtime measurements semantically separate from the deterministic Intelligence Economics Receipt.
- Canonical file, directory, manifest, snapshot, and repository identities.
- Incremental `CodeMap` for repository paths, symbols, imports, references, calls, projects, tests, ownership, and reverse impact.
- Bounded orientation, outline, task retrieval, exact source, dependency/reference, affected-path, and verification-relevance views.
- Generation-bound freshness, observation, invalidation, and fail-closed reconciliation semantics.
- Content-addressed structural artifact reuse across compatible Git worktrees while mutable workspace state remains isolated.
- Strict producer/consumer evidence contracts, provenance, conformance, and qualification receipts.

### Public-contract cleanup before publication

- Removed unpublished agent-loop, failed-attempt/recovery/session, generic work-execution, execution-result-cache, and execution-step identity surfaces from the installed product contract.
- Moved external-agent evaluation harnesses and retained corpora to development/benchmark infrastructure rather than installed APIs.
- Defined explicit product-boundary, API-stability, tool-compatibility, and GitHub contribution contracts.
- Added deterministic package builds, installed wheel/sdist smoke qualification, and CI compatibility matrices.

### Release notes

- Python `>=3.11` is supported by the package metadata; CI is intended to qualify Python 3.11–3.14 on Linux.
- Qualification tooling uses minimum-supported versions rather than narrow patch/minor pins: pytest `>=8.4`, Ruff `>=0.12`, and uv `>=0.10.0`; newer versions are accepted unless qualification proves a concrete incompatibility.
- The software license and final repository URLs are release-owner decisions and are intentionally not invented by the build metadata.

- Development performance/maintainability: incremental stale-row reconciliation now collapses redundant requested prefixes and uses binary-search entry into sorted discovered paths instead of rescanning every discovered path for every request prefix. Added a CodeMap maintainer guide that maps implementation ownership and common request flows for developers who already understand the product boundary but not the internal mixin/module topology.
