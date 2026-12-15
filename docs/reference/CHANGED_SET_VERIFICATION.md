# Changed-set verification evidence

**Status: supported public Python producer contract.**

`CodeMap.verification.changed_set(...)` returns
`hashmarks.changed-set-verification.v1`. It composes existing repository
verification, source, import, project and correlation owners into one bounded
result. A consumer does not need to reconstruct verification relationships
from low-level graph edges.

```python
from hashmarks import CodeMap

with CodeMap(".", state_dir=".hashmarks") as repository:
    repository.index.sync()
    evidence = repository.verification.changed_set(
        ["src/catalog/total.py", "tests/conftest.py"],
        limit=100,
    )
```

Changed paths are caller-supplied repository-relative paths. The operation
normalizes, deduplicates and sorts them; it does not inspect Git, select a
change, run a test or decide whether the evidence is sufficient. There is no
new root alias, CLI command or MCP tool for this component operation.

## Result and authority

| Field | Meaning |
| --- | --- |
| `changes` | Per-path canonical source observation, source-qualified role, project/workspace context, existing relevance and explanation, qualified relationships, optional asset observations and consumer-scope qualifications. |
| `targets` | Deduplicated logical verification targets, their canonical command-free nominations, stable member identities and context. An unavailable nomination retains its reason and supplies no membership. |
| `membership` | Existing `hashmarks.verification-membership.v1` identity for exactly the returned, available logical targets; `null` when none qualify. This is not native collected membership or a complete set of consumers. |
| `collection` | Optional unchanged observation of a caller-supplied native collection report, through `observe_membership()`. |
| `correlation` | Optional unchanged canonical runtime/diagnostic correlation packet, through `RepositoryCorrelation.observe()`. |
| `repository`, `freshness` | Existing repository/source/generation binding and the canonical `current`, `stale`, or `unknown` freshness vocabulary. |
| `completeness`, `truncated`, `bounds` | Consumer coverage and projection qualifications, including omitted reference candidates and omitted targets. |
| `evidence_identity` | Deterministic identity over this exact projection and its nested evidence. No observation history or execution state is stored. |

The changed-file contract nominates whole logical file targets, retaining the
nomination's test-file/package/project scope. It does not guess one function
from a whole-file change or flatten a test class into an invalid node selector.
The existing standalone `nomination(path, symbol=...)` operation remains
available for explicit supported node requests.

`execution_authority`, `result_authority` and `certification_authority` are
`external`. The result contains no canonical argv, working directory, batch
layout, worker selection, timeout, retry or scheduling decision. Legacy advisory
`plan()` is not consulted by this operation or by its relevance candidates;
candidate availability uses source-qualified nominations, not installed tools.

Shared indexed relevance keeps its caller's selected binding intact. Optional
availability remains unqualified when current source or metadata cannot support
a nomination; it does not refresh away the existing task evidence staleness
signal. The changed-set producer owns reconciliation of its observed source
contributors and then obtains strict current target nominations.

Support applicability consumes the changed member's already qualified source
role within the same observation, avoiding a second source/configuration read
and interpretation. The final source-member ledger recheck still validates that
role and its configuration inputs before publishing the packet; intervening
changes require reconciliation rather than reuse of an older role.

## Relationships and support scope

Ordinary source relationships reuse the existing bounded reference owner.
Direct references and bounded indirect references retain their
qualified import identity, reference strength and supporting source revisions.
Re-export facades and intermediate import declarations are retained from the
same import walk, not rediscovered by another graph. Syntax-qualified test
helpers can be intermediate source consumers; they are not themselves promoted
to test membership merely because their path is under `tests/`.

For Python, each source use must resolve to the observed import in its own
lexical scope. A helper-local import cannot establish a sibling test's use.
A qualified absolute import of `typing.TYPE_CHECKING` identifies the type-only
branch, including an alias or the `else` branch of a negated guard. For an
`if` or conditional expression, a qualified leading prefix of a flat `and` or
`or` guard can also establish that later operands and one arm are unreachable.
Earlier possible source uses remain visible. An unknown prefix leaves branch
identity open. A local flag, rebound import, or repository-owned `typing` module retains ordinary
conditional source evidence. These relationships describe source uses. Native
execution of a conditional branch remains unobserved. The verifier treats
statements following a direct `return`, `raise`, `break` or `continue` in the
same suite as unreachable. Exit operands, loop headers, sibling branches, loop
`else` clauses, handlers and `finally` suites retain their own source evidence.
A synchronous `for` over an explicitly empty tuple, list, dictionary,
string or bytes literal skips the target assignment and body. A `while` with a
false scalar literal condition, including direct `not` negation, also runs zero
iterations. Their `else` suites retain qualified import uses and literal reads.
A true scalar literal `while` condition excludes its `else` from verifier
references. Other loop conditions can change between checks. A direct `return`
or `raise` in a guaranteed `else` also rules out later statements in the surrounding
suite. A conditional closes its surrounding suite when the arm selected by
literal truth exits, or when all possible arms exit. A source-qualified typing
guard can also close the runtime arm for import references. A single exiting
arm of an unknown condition leaves later uses possible. A `try` suite that cannot
fall through skips its `else`. Its handlers and `finally` still have independent
source evidence. Later statements are excluded when `finally` exits or every
normal and handled route exits. The call index retains the
authored static call sites separately from this verification qualification.
An assertion's failure message contributes no verifier reference or file-read
evidence when its condition is a truthy scalar literal (including direct
`not` negation), a lambda, or a generator expression. Eager inputs of the
condition, such as a lambda default, retain their own evidence.
For both import references and literal reads, a provably false assertion
exits its suite after the condition and failure message are evaluated.
This includes `assert False`, `assert not True` and `assert False and flag`.
Such an exit skips the associated `try` suite's `else` but keeps handlers and
`finally` independently observable. Unknown conditions leave later uses possible.
A failure message preserves eager inputs such as lambda defaults and outer
generator iterables. Constructing either object does not invoke its body.
These are static observations under assertion-enabled semantics. They do
not establish runtime flags, execution or a passing test.
For Python `and` and `or`, both import-use and literal-read evidence stop at a
decisive literal operand, including direct `not` negation. An unknown operand
can still allow later evaluation. The verifier retains its source uses and the
later possible uses without deciding runtime truth. For a reachable conditional
expression, the verifier observes the condition first. A scalar literal such
as `False` or `0`, including direct `not` negation, limits import-use and
literal-read evidence to the selected arm. Import uses also honor a source-qualified `typing.TYPE_CHECKING`
condition. Unknown conditions preserve both arms as possible uses.
Inside a Python function,
a local variable's annotation supplies type syntax. The verifier observes the
assignment target and initializer separately for reachable references.
With an authored `from __future__ import annotations` or the native Python
3.14+ deferred evaluation semantics, function, class and module annotations
supply type relationships. Indexed definition-time calls and verifier references
still include evaluated defaults, decorator expressions and initializers.
Python 3.12+ type statements and generic parameters retain their source syntax.
A type-alias value, generic bound or constraint, and Python 3.13+ type-parameter
default evaluate on access. Their declaration alone supplies no immediate
call or verifier relationship. Later introspection remains outside this source
observation.
For supported Python comprehension uses, the verifier observes iterables and
filters in evaluation order. An explicitly empty synchronous iterable or a false
literal filter precludes later clauses and the result expression, including
both the key and value of a dictionary comprehension. Earlier possible uses
retain their source evidence.
A standalone lambda or generator expression is discarded. A direct assertion
of either object tests its truth without calling the lambda or iterating the
generator. In these positions the verifier and call index retain creation-time
expressions, including lambda defaults and the generator's outermost iterable.
Assigned or passed objects may have consumers elsewhere in the source.
In a task packet, an exact test node comes from a supported top-level test
declaration containing a qualified reference or literal read. A qualified
import use in an eager list, set or dictionary comprehension can identify its
enclosing test when each loop binds a simple name from a nonempty literal
collection of constants and has no filters. Qualified uses in the suite of a
plain local class can also identify the enclosing test, including method
defaults and decorators. An explicit class base or metaclass can introduce a
different class namespace. Method bodies, generator bodies and callback bodies
retain file scope.
When several such tests exist, the existing task-term comparison can
distinguish them. A
tie, class method, or use confined to a helper retains the file target.
Flat node nominations and task locators require an unambiguous module binding
to the test declaration. Reassignment, deletion, a competing import or a
collection flag on the module or the selected function (including a bound
alias) prevents that narrowing. A flag on an independent declaration or a
sibling function's local binding of the same name leaves the selected test
intact. File-level source evidence remains separate from native collection.
Changed-set membership continues to identify whole files.

Python module data bindings and named type aliases participate in that same
source relationship owner. Tuple and list assignments include the lexical
names they bind, including nested and starred targets. Each unpacked name
has its own lookup key and short target spelling. Its source read returns
the shared assignment statement. Attribute and subscript writes bind no
module name. These records identify authored declarations, not callable
targets or runtime values. A native Python parser that cannot interpret an
alias's syntax leaves the observation unavailable. An explicit, source-qualified
pytest `pythonpath` declaration may qualify test imports within that observation;
it does not change packaging roots or select pytest's effective configuration.
The relationship retains the configuration inputs and their observed absences,
including the separate contexts of participating test helpers.

JavaScript/TypeScript relationships combine canonical source binding uses with
native TypeScript module resolution. Nested configuration references, compiler
identity and the exact admitted configuration inputs remain provenance; ordinary
lexical matches, unused imports and unresolved bindings do not become direct
references. A simple uppercase JSX component name may identify its lexical
binding without establishing an element factory or runtime target.
Used-import intermediates retain each source member in the relation. This
request-local walk is bounded at eight source hops and 256 visits; an exhausted
bound preserves incomplete observation, never consumer absence or coverage.

`classification.static_project` separately describes a fully observed TypeScript
type-only source and its native project membership. It does not invent a runtime
test relationship, establish consumer coverage or decide which static check is
sufficient. Missing syntax/compiler capability, recovery, unsupported source or
unqualified project inputs leave the field absent. A qualified fact carries the
exact source member, parser capability/signature, native project membership,
configuration source members and the selected compiler entry-file digest. That
digest describes the loaded compiler entry file only, not its dependency closure.

A changed verifier has an explicit `changed-verifier` relationship to itself.
Python verifier roles require source declarations in a canonical test domain;
the default function and method prefix is `test`. A decorator qualified by its
source import as `pytest.fixture` marks a fixture declaration. Test helpers,
fixtures, factories and data remain support. Native polyglot test-file
classification uses the existing syntax provider and repository test domains.
Missing capability, malformed source and denied evidence remain unknown.

Qualified `conftest.py` and pytest configuration may expose
`pytest-conftest-scope` / `pytest-configuration-scope` applicability relationships
to indexed Python verifiers beneath their directory. Standalone `pytest.toml`
and `.pytest.toml` declarations and `[tool.pytest]` in `pyproject.toml` share
the same configuration owner used to read a verifier’s selection options. These are **related
structural applicability**, not proof that every test consumes a particular
fixture. Fixture overrides, plugins, dynamic fixture lookup, generated tests,
runner collection and runtime configuration selection are not inferred. The
packet preserves unknown consumer coverage and observed unsupported features.
Ordinary imported factories/helpers reuse import evidence; structurally proven
repository file reads reuse the existing literal-read owner.

### Authored Python roles and native selection

Each role retains `native_collection="not-observed"`, external collection
authority and `negative_evidence_admissible=false`. A `source` or support role
describes the observed source subset; it never proves that native pytest will
not collect that member. Plugins, hooks, command-line overrides and native
configuration resolution remain outside this source observation.

`native_selection` preserves bounded ancestor configuration declarations and
their exact source-member ledger, including authored Python name patterns,
`testpaths`, `norecursedirs` and `addopts`. It does not choose a configuration
winner, apply patterns or interpret arguments. Explicit Python name-pattern
declarations and source `__test__` flags leave the role unknown. The producer
recognizes writes to the module or its classes, and writes to a `.__test__`
attribute whose receiver may be collected. Reads, annotation-only targets and
function-local variables do not set a selection flag. Other options remain
raw source evidence; even `addopts` may change native selection.

Consumers that require actual changed-test membership obtain a source-bound
native collection observation through their existing external collection owner.
Unknown source roles or a missing nomination cannot substitute for that native
membership or establish native test absence.

## Repository assets

For an observed asset, `changes[i]["asset"]` describes its content kind,
repository roles and supported references from other repository members.
Content metadata comes from the existing Source observer. Consumer candidates
reuse the maintained repository index and supporting members are bound to their
canonical source revisions; this does not add another repository walk, index or
persistent asset graph.

Refresh the existing index with `repository.index.sync()` before a new
observation when files may have been added. Opening a retained CodeMap alone
does not rediscover new consumers. The changed-set operation rechecks its
known supporting members; it does not introduce an implicit repository scan
to turn an old candidate inventory into complete consumer coverage.

Qualified consumer relationships remain distinct from literal occurrences that
have not been established as a read or link. A reference from a Markdown document,
an application file and a test fixture have different repository roles. A
documentation directory or image extension does not establish that an asset has
only documentation consumers. The evidence preserves unknown dynamic consumers,
unsupported reference forms and projection bounds.

Candidate discovery intersects indexed lexical tokens from the asset basename.
Within those candidates, the supported positive syntax is a local relative
inline Markdown image/link or an unshadowed literal `pathlib` read anchored to
the repository root or the reading Python module. For example,
`Path(__file__).with_name("table.bin").read_bytes()` identifies the sibling of
that module. A literal child of `Path(__file__).parent` and an earlier,
uniquely bound module-level path constant can identify the same reader/input
relationship. The packet carries the reader, source location and member
revisions. Resource contents, runtime use and application meaning remain with
the consumer. Unsupported reference syntax and ordinary mentions can remain
`literal-only`; computed paths, dynamic loaders and files outside the maintained
index are not an exhaustively observed consumer set.

The reader checks the shared Python binding evidence for writes to
`pathlib.Path` across import spellings in the same source file. A write through
`vars(module)`, `module.__dict__` or an alias of `setattr` can replace the
constructor even if the writer alias is later deleted. A conditional
reassignment can leave a namespace alias pointing at `pathlib`. A write that
may affect `Path`, an unknown key in that namespace or a binding search that
reaches its limit withholds both the path declaration and the read. A literal
mention can still appear as `literal-only`. Writes to a different member or a
copy of the namespace leave an otherwise qualified constructor intact.

Function exits bound that function's suite. Module-level path declarations and
reads following the function definition retain their own source locations.

**Observer ownership: OBSERVER.** Within the existing bounded asset search,
`python-module-relative-path` records where Python source constructs the exact
asset path in an assignment, return value or call argument. Its line and UTF-8
byte columns locate the expression in the observed source revision.
`python-literal-file-read` records the stronger evidence of an explicit
`read_text()` or `read_bytes()` call. Only a qualified test read can supply
the corresponding file-read verification link. The application owns the
meaning of the resource and any observations of its use during execution.

For a question about one asset, pass its native observation to the compact
presenter.

```python
from hashmarks.evidence_presentation import present_repository_evidence

change = repository.verification.changed_set(["pkg/encoding.bin"])["changes"][0]
if asset := change.get("asset"):
    view = present_repository_evidence(asset, format="compact")
```

The existing Python read observer also recognizes finite tuple/list collections
of those literal paths, either inline or through an earlier unique binding.
A module or local assignment with a single name and an initializer has
the same collection evidence with or without a type annotation. For example,
`files: list[Path] = [ROOT / "docs/guide.md"]` supplies the same literal path
as the equivalent plain assignment. An annotation alone cannot initialize a
collection. Local and deferred type expressions supply no eager read.
A uniquely bound `for` receiver can establish a read of a collection member
inside that loop only. Collections are limited to the existing 64-read-site
bound; mixed dynamic members, escaped or mutated collections, shadowed names,
and outer loop exits remain unqualified. A nested loop's own `continue` does
not change an earlier read in its enclosing loop. These are source-qualified
positive relationships with the existing reader/source revisions, not execution
observations or proof that the verifier is sufficient. Unsupported syntax does
not establish absence.

**Observer ownership: OBSERVER.** A source-qualified default
`shutil.copytree(ROOT / "fixtures/subtree", destination)` inside a test may
also identify an admitted descendant as an explicit fixture input, including
Python or TypeScript source. This is a repository input relationship, not proof
that the copy succeeds, that the test executes or asserts every descendant, or
that the test is sufficient. The relationship carries the current reader and
source revisions and the declared source directory; execution and result
authority remain external.

This fixture-input observation domain belongs to `changed_set`; its internal
request selects the additional observation, not consumer policy. The legacy
task verification graph retains its Python symbol/import correspondence scope.
An input copied for a test does not establish a symbol call or owner, and its
bounded consumer search does not change the completeness of that separate
domain. Changed-set fixture-consumer scope remains unknown/incomplete even
when no copy input is returned; an empty result establishes no consumer absence.

This observation requires an unshadowed standard-library import, the same
repository-root-qualified literal source syntax, and exactly two positional
arguments with default copy behavior. Custom filters/copy functions, keyword
options, computed sources, shadowed or rebound names, deferred calls and
unsupported control flow remain unqualified. The maintained index and existing
bounded task-term candidate search locate possible readers, including ancestor
directory terms when a test does not spell a descendant basename. No recursive
discovery or complete fixture-consumption claim is added. Direct reads of
Python source retain their existing separate qualification limits; a textual
source assertion does not acquire copy-input authority.

The asset packet reports its actual limits: currently 64 candidate members,
64 returned references, 1 MiB per supporting member and 4 MiB of supporting
source bytes. `source_coverage` qualifies the selected source observations, not
the entire repository. A missing, denied, unreadable or oversized candidate
marks that coverage incomplete; candidate, byte and result bounds remain
explicit. Even complete selected-source coverage leaves global consumer
`completeness` unknown.

The asset projection has no `safe_to_skip` or merge decision. Empty or exclusively
documentation-shaped returned references do not prove complete absence of other
consumers. `negative_evidence_admissible` remains false, and incomplete or unknown
coverage cannot be promoted to a repository-wide negative claim. A consumer may
apply its own explicit, bounded documentation policy, but must retain the
producer's qualifications instead of presenting that policy as exhaustive proof.

LFS pointer declarations remain distinct from observed object bytes. Hashmarks
never hydrates missing objects or invokes checkout filters while classifying an
asset. A missing, denied, oversized or stale source remains qualified as such;
it cannot acquire image authority from its filename.

## Workspace context

Each changed path and target carries producer-qualified context. Nominations
observe the nearest relevant Python/frontend manifest and every nearer absent
candidate, so introducing a nearer manifest invalidates retained source
binding. Denied or unreadable metadata cannot be skipped to justify an ancestor.

Python source roots come from Index's existing packaging/workspace interpreter.
Context requalifies ancestor pyproject inputs before projecting them; pyproject
reconciliation reuses canonical index sync and module reprojection. Reopening
the same index preserves unchanged roots and evidence identities.

Manifest location, Python import root and native project identity are different
facts. Native project identity comes only from the existing qualified retained
project evidence. An unobserved/stale project remains unknown, and ambiguous
owners remain ambiguous. Freshly reading `package.json` does not manufacture a
current native project graph. Consumers use these qualifications instead of
inventing project ownership from path prefixes.

## Bounds, uncertainty and freshness

The request accepts at most 256 changed paths and `limit` from 1 to 1000. The
existing reference projection returns at most 16 candidates per changed path;
its other search/depth bounds remain explicit in `relevance`. Shared-support
inspection observes at most 512 indexed candidate paths. Context observes at
most 32 ancestor directories and returns at most 32 projects/source roots.
The final packet is limited to 1 MiB; oversized requests/results fail explicitly.

Reference search completeness, support-scope completeness, context completeness,
returned membership and whole consumer coverage remain distinct. The result
does not claim exhaustive dynamic consumer coverage. Its top-level
`negative_evidence_admissible` is therefore false, including when `targets` is
empty. A bounded result cannot establish that no verification is relevant.
The exact source observer may independently prove that a named file is absent;
that narrower fact does not prove absence of test consumers.

The operation borrows one generation-bound read scope and rechecks observed
supporting members before returning. Source drift restarts through the existing
reconciliation owner; repeated drift fails closed. These are bounded
observations, not an atomic filesystem snapshot or a freshness lease after
return. Retained nominations can be rechecked with
`verification.observe_nomination_source_binding(nomination)`.

## Runtime and collected evidence

Pass `correlation_bundles=` and optional `path_mappings=` using the existing
[evidence correlation contract](EVIDENCE_CORRELATION.md). The nested packet
preserves caller provenance, mappings, source equivalence, ambiguity, bounds and
independent freshness. It does not infer that a change caused a diagnostic.
Omitted runtime input remains `null`, not a complete negative observation.

Pass `collection_report=` using the existing
[membership handoff contract](VERIFICATION_MEMBERSHIP_HANDOFF.md). Supplied
source claims and collector completeness remain external claims. The observer
does not collect tests or substitute current source revisions for revisions an
external collector failed to supply.

The existing evidence-presentation producer renders this packet and delegates
nested source, nomination, collection and correlation facts to their canonical
presenters. Consumers should preserve that producer meaning.

## Observer ownership note

**OBSERVER:** the new fact is source-qualified changed-set verification and
support applicability, needed by consumers that previously had to reassemble
repository graph semantics. `RepositoryVerification` owns the composition and
support interpretation; Source, Imports, Index, Native and Correlation retain
their existing authorities. The state is a request-scoped reconstructible
projection with no new persistent cache or history. Freshness and revision
identity remain Source/read-scope-owned; verification bounds and consumer
coverage remain verification-owned. Repository admission and disclosure apply
before syntax interpretation. The supported Python component method serves
this distinct consumer responsibility; MCP promotion is not part of this change.
Execution, sufficiency, outcomes, certification, Git lifecycle and OH-Goon
workflow policy remain explicit non-goals.

**OBSERVER extension:** content kind, LFS declarations and supported asset
references describe captured repository material. Source owns the byte facts;
the existing verification composition owns their consumer projection. No
OH-Goon filename, documentation exemption, image-decoding policy or execution
decision is part of the reusable producer contract.
