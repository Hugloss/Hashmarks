# Navigation dogfood resweep

This sweep replays the navigation evidence changes after
[PR #551](https://github.com/Hugloss/Hashmarks/pull/551) merged. It compares the
published **v0.37.0** Linux executable with frozen source, checks that earlier
repairs remain effective, and repairs two newly confirmed evidence boundaries:
optional source byte columns and locally bound intrinsic `eval`.

The published release still points to
`be5e5b7f7444492bec6b0c5d6c38e167aade8e74`. The original replay baseline is
`c54e29338ea195a531f407b51d72753c3f72cf00`. While the sweep was running,
[PR #553](https://github.com/Hugloss/Hashmarks/pull/553) and
[PR #554](https://github.com/Hugloss/Hashmarks/pull/554) merged. This candidate
incorporates their combined main commit
`2d02c355576f02002729721fa90f7aac681c66e4`; their repairs are retained rather
than presented as new work here. The corpus baseline, integration parent and
observing implementation have separate identities in the evidence.

## What the real-source replay retained

The [public corpus manifest](evidence/navigation-dogfood-resweep/self/manifest.json)
pins sixteen exact Hashmarks source files, their original paths, Git blob
identities and SHA256 digests. The corpus contains 304,990 source bytes from
the original replay baseline. Observer implementations change between runs;
the observed corpus does not.

| Observation | Result on the frozen corpus |
| --- | --- |
| Automatic navigation selection | Four of 370 eligible callables; 366 omissions remain explicit |
| Explicit owner selection | All six requested targets retained |
| Source spans and navigation dimensions | Retained |
| Verification paths | Retained, with better reasons in current source |
| Exact named source read | Identical |
| Dependency packet | Identical, including 202 observed edges |
| Unknown and negative evidence | Preserved; repository-wide absence is not inferred |

The release-to-source improvement is especially useful for review:
`parse_source` has exact indexed callers in two test files, whereas
`TreeSitterRangeProvider.enrich` has three file-impact verifier paths and no
exact test callers. Current source distinguishes these reasons instead of
letting a relevant file imply a direct test of the selected callable.
`RepositorySource.slice` retains an unresolved caller candidate rather than
claiming complete resolution.

Current source also exposes parser provenance, target language, coverage and
bounded-static Python call analysis. The
[release comparison](evidence/navigation-dogfood-resweep/self/comparison.json)
and [candidate comparison](evidence/navigation-dogfood-resweep/self/candidate-comparison.json)
retain the actual packets and field comparisons. No new generic defect was
found in this bounded natural-source corpus. Sixteen selected files cannot
establish completeness over the full Hashmarks repository.

## Optional byte columns could still strengthen malformed evidence

Earlier fixes protected declaration line coordinates. Optional byte columns
still crossed weaker boundaries:

- SQLite could turn booleans, integral floats and numeric strings into ordinary
  integer columns.
- Serializing an end-only column could discard the pair, which then looked
  indistinguishable from intentionally absent columns.
- Negative, reversed, empty and out-of-range columns could return empty or
  neighboring source; an oversized integer could raise SQLite overflow.
- An in-range endpoint could split a UTF-8 character and return replacement
  characters as a supposedly exact named source excerpt.
- A literal match could acquire an enclosing symbol from those invalid
  columns. Reopening an older workspace before syncing could restore that
  unsupported ownership from an old artifact projection.

The neutral source `value = 1; other = 2` demonstrates why this matters. A
named read of `value` must not use a malformed optional column pair to return
the neighboring assignment. A literal observation of `;` can remain valid
while its enclosing declaration is unknown.

The existing artifact and workspace owners now preserve that distinction.
Artifacts retain both optional fields whenever either is supplied, including
their original values and types. The workspace accepts two absent values or
two native, nonnegative, SQLite-safe integers. An invalid pair is stored as
`(-1, -1)`, which cannot become a whole-line span through `NULL` or coercion.

The Source owner then qualifies endpoints against the captured boundary lines
and UTF-8 byte boundaries. Single-line spans require positive width. Multiline
spans check each endpoint against its own line, so a valid final-line offset
may be smaller than the starting offset. Valid sibling reads, explicit line
slices, multibyte text and LF/CRLF/bare-CR Python source remain available.

Literal ownership additionally requires the current expected artifact key for
the exact captured revision. This prevents an unsynced old workspace from
supplying an owner while keeping the literal observation read-only. The
generation does not change just because the caller asks for a literal.

Artifact-key domain **v6** retires old coerced or lost column projections
through the existing index owner. This entails a one-time rebuild of older
derived artifacts; it adds no second cache or migration framework.

The [before observations](evidence/navigation-dogfood-resweep/hashmarks-resweep-byte-columns-before.json),
[follow-up controls](evidence/navigation-dogfood-resweep/hashmarks-resweep-source-boundary-controls.json)
and [after observations](evidence/navigation-dogfood-resweep/hashmarks-source-column-after.json)
retain invalid cases and positive controls. Oversized line endpoints were
already rejected and remain **NO_CHANGE**. Beyond-EOF line ownership is also
already repaired by #553; the new repair extends qualification to columns and
artifact freshness.

Responsibility decision: **KEEP COHESIVE** in the existing model, persistence
and Source owners. A small same-owner source helper keeps the existing slice
operation within its complexity limit. There is no new parser or parallel
source authority.

## A local `eval` binding can still be the intrinsic evaluator

This valid CommonJS example returned `shadow-loader` in the Node witness:

```javascript
function load(eval) {
  eval("var require = () => 'shadow-loader'");
  return require('../src/owner.cjs');
}
module.exports = load(globalThis.eval);
```

Before this repair, Hashmarks qualified the `require` call and created a
dependency, related-test association and navigation verifier for the file.
The binding inventory excluded locally declared `eval` from dynamic-scope
handling, even though its runtime value could be the intrinsic evaluator.
The [ECMAScript function-call contract](https://tc39.es/ecma262/multipage/ecmascript-language-expressions.html#sec-function-calls-runtime-semantics-evaluation)
depends on the reference name and runtime function identity; a local binding
does not rule out direct evaluation.

The existing binding inventory now recognizes this syntax as potentially
direct `eval`. The module fact remains `unknown` with
`module-loader-callee-unqualified`, and unsupported associations are withheld.
This does not attempt to infer arbitrary runtime values.

| Exact neutral witness | Before | After |
| --- | --- | --- |
| Parameter, parenthesized parameter, default parameter, local `const`, local `let`, captured binding | Six qualified associations despite the shadow loader | Six unknown facts; unsupported associations withheld |
| Optional indirect call, sequence indirect call, unrelated execution scope | Three qualified repository-owner controls | All three remain qualified |

The [before](evidence/navigation-dogfood-resweep/hashmarks-resweep-eval-binding-before.json)
and [after](evidence/navigation-dogfood-resweep/hashmarks-resweep-eval-binding-after.json)
witnesses retain exact fixture bytes and runtime results. Typed wrappers and
property-call controls also have focused regression coverage.

Binding interpreter signature **v8** retires the old relationship projections.
The upgrade regression first proves the incorrect v7 edge is persisted, then
opens the same state and artifact database under v8 with unchanged source,
and finally proves correct warm reuse. Responsibility decision:
**KEEP COHESIVE** in the existing binding inventory and signature owner.

## Measured improvements and remaining gaps

Fourteen independent neutral fixtures each contain one callable. All fourteen
fixture inputs parse successfully through the configured native provider in
the source environment. Declaration projection is a separate capability.

| Fixture languages | Published executable targets | Frozen source and candidate targets |
| --- | ---: | ---: |
| Python, Go, Rust | 3 | 3 |
| JavaScript, TypeScript, TSX, Java, C, C++, C# | 0 | 7 |
| Kotlin, Ruby, PHP, Swift | 0 | 0 |
| **Total** | **3** | **10** |

The four remaining fixtures are useful declaration-projection opportunities.
Their inputs parse, but they supply no indexed declaration or navigation
target. The current profile reports four `no-indexed-declarations` exclusions,
leaves optional syntax qualification unknown and keeps negative evidence
inadmissible. This does not establish that their parsers are unavailable or
that every construct in those languages is unsupported.

The [language observations](evidence/navigation-dogfood-resweep/native-resweep-observations.json)
and [candidate replay](evidence/navigation-dogfood-resweep/native-resweep-candidate.json)
preserve the exact fixtures and limits. Navigation's indexed JavaScript call
analysis remains unavailable in these fixtures; declaration discovery is not
proof of call-graph coverage. Source-binding call-site facts remain a separate
observation surface.

Installed-grammar qualification also remains bounded. Build preflight exercises
fourteen grammar factories; installed CLI/MCP positive fixtures exercise five.
A control that disables native Python and Ruby shows why aggregate navigation
cannot prove all fourteen survived packaging: valid Python uses its AST path,
and Ruby can retain honest unknown evidence after a native failure. This
source-only candidate makes no new standalone-package completeness claim.

## Validation and provenance

Local runs use CPU affinity `[0, 1]`, CPython 3.11.18 and frozen project
dependencies. The released executable's embedded Python runtime was not
observed. These are capability and correctness comparisons, not a same-runtime
performance benchmark.

The original main replay passed 134 native/standalone/MCP tests and 114
relationship tests. Candidate relationship validation has 180 distinct passing
tests. Candidate source validation has 241 distinct passes, two existing
interpreter-feature skips and one environment-blocked watcher test. The final
integration ring passed 91 tests across the new columns, indexed extents and
changed-line evidence. After deduplication, these candidate rings have **472
distinct passing cases**, two skips and one environment-blocked case. Baseline
tests are not added to that total. The independent source-archive extraction
passed another 106 focused tests, reported as replay rather than new cases.

The initial source retention ring caught a scoped caller still passing decoded
text after its helper began accepting captured bytes. Passing the existing raw
capture corrected it, and the exact failing node passed. A new relationship
cache test also initially imposed a stronger call-analysis label than the
legacy state supplied; its assertion was narrowed to the actual edge and
verifier regression, then passed. Both attempts remain recorded.

The watcher could not start its daemon because this host rejected AF_UNIX
socket creation/bind with `PermissionError` (`errno 1`). A minimal independent
capability probe reproduced that restriction. No Source assertion in that test
ran. The sanitized source receipt records the blocked outcome; an unrelated
environment dump from the raw harness traceback is not published.

Final repository preflight passes Ruff, formatting, zero complexity debt and
the production-size gate. Full `ty` and source `compileall` pass. The full
Pyright scan reported one definite-assignment diagnostic in `Source.slice`:
repeating the `qualname` condition did not prove the selected row was bound.
Explicitly initializing that row and guarding on its presence resolves the
diagnostic without changing source-selection behavior. A scoped Pyright
recheck of that owner passes with zero errors and warnings; it is recorded as
a scoped correction, not a second full-project Pyright run. The final archive
replays the affected source and relationship tests after this correction.

The final [validation record](evidence/navigation-dogfood-resweep/validation.json)
binds integration tests, static checks, source hashes and artifact extraction.
The deterministic ZIP contains the complete local source checkpoint
`909c76cead6e7b4f2d5453c3788842b3fa8d2250`; this report, its evidence-only
files and their GitHub review attributes are added afterward. Package, test,
script, benchmark and runtime configuration
bytes remain identical to the qualified checkpoint. The final PR commit and
tree identify the published review separately from that local checkpoint.
The [source receipt](evidence/navigation-dogfood-resweep/hashmarks-source-column-manifest.json)
and [relationship receipt](evidence/navigation-dogfood-resweep/hashmarks-resweep-relationship-proof-summary.json)
retain per-phase results and failures. Broad early self runs against a changing
checkout were discarded; only the frozen-corpus comparisons above are used.

The published Linux executable SHA256 is
`f3496b0e14b5b4b085fdee7b21fc5fa98f2d114661bf912c615421b4ee7d0929`.
Exact package implementation identities distinguish the release, original main
and integrated candidate even though their version strings are all `0.37.0`.
This PR does not change the package version or publish a release.
