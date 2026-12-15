# Navigation relationship follow-up

Date: 2026-12-13. This continues the learning-app findings from
[#545](https://github.com/Hugloss/Hashmarks/pull/545) after their consolidation in
[#546](https://github.com/Hugloss/Hashmarks/pull/546). The parent is
`38c8a6bc5f5d7bee17caa8d4680e892b313f38c0`. The earlier PR is already merged;
this candidate is a separately reviewable follow-up to that integrated state.

## Findings and repairs

### Qualified CommonJS observations stopped before the dependency index

Five neutral fixtures exposed the same disagreement: `source.bindings()`
already qualified a CommonJS module request, but `deps()`, reverse impact,
related tests and navigation profiles had no corresponding file association.
The supported forms were destructuring, namespace assignment, a side-effect
request, an immutable loader alias and an immutable concatenated literal alias.

The existing binding interpreter now exposes a narrow module-call projection
over its complete bounded lexical inventory and the already admitted native
tree. The provider admits only qualified value-syntax `require-call`
observations with a literal specifier and no retained conditions or reasons.
They enter the existing import index with `confidence="source-binding"` and
reuse the existing file-candidate resolver and reverse graph.

This also closes three implementation gaps discovered during the repair:

- Optional-call qualification is shared with the ordinary binding observation,
  so `require?.(...)` cannot lose its condition when projected into the index.
- Binding-bound failure withholds the whole CommonJS contribution while
  preserving independently qualified static ES imports and declarations.
- The ECMAScript artifact signature includes the existing binding-interpreter
  identity. Reopening unchanged source refreshes the old artifact once; later
  unchanged observations reuse it. Other language signatures remain unchanged.

The native syntax-only observation remains syntax-only. Its static ES edges
retain `confidence="native"`; the TypeScript compiler input projection still
admits those edges under its own existing contract. A new CommonJS file
association does not establish a native compiler resolution, an exact
JavaScript call, or a runnable `node:test` nomination.

### Forward dependencies disclosed denied indexed locations

A visible consumer's import could disclose `hidden.py` or `hidden.js` through
`deps().edges[].resolved_paths`, even when that indexed member had
`visibility="deny"`. Existing symbol disclosure correctly withheld the denied
symbol, and the previous reverse-relationship repair correctly withheld the
denied member from reverse traversal.

The existing relationship owner now filters resolved locations through one
generation-bound batch of file records after the import owner resolves against
the full raw namespace. The authored import spelling remains visible. Source
and outline locations remain eligible; denied or missing locations are
withheld. Hidden duplicate modules and longer-prefix owners still constrain
resolution before disclosure, preventing a denied competitor from turning an
unresolved import into a unique visible owner.

The regression fixtures cover file and symbol queries, Python and ECMAScript,
source/outline/deny policies, ambiguous modules, longest-prefix barriers, and
warm allow-to-deny-to-outline-to-allow transitions. Direct denied-query error
semantics and the separate native evidence contracts are unchanged.

## Ownership and interpretation

**OBSERVER; KEEP COHESIVE.** This connects existing source-binding observations
to the existing repository relationship index and corrects disclosure in its
existing owner. Callee qualification remains inside the binding interpreter.
There is no second parser, import resolver, graph, cache, execution policy or
test-result authority.

A qualified request describes an authored source relationship. It can occur
inside an authored conditional branch without proving that the branch runs.
Conditional/unknown binding observations, shadowed or mutable loaders, captured
aliases with conditions, dynamic/escaped specifiers, dynamic import calls,
TypeScript import-equals and type-only/ambient requests remain unprojected.
Unavailable or recovered syntax cannot restore an earlier request.

Related test files remain bounded file-impact associations. Exact JavaScript
call analysis stays `unavailable`, exact caller counts stay zero in the neutral
fixtures, and negative evidence stays inadmissible. CommonJS execution, module
identity, behavioural test coverage and test sufficiency are not established.

## Qualification evidence

The [observation receipt](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/navigation-relationship-followup/observations.json)
binds the production and regression file bytes, retains eleven neutral
before/after observations, and records the exact validation commands. The
[negative baseline output](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/navigation-relationship-followup/baseline-regressions.txt)
preserves the failures against pristine parent production source. The imported
source location, parent commit and clean tracked diff were checked before the
baseline run. The same final regression test bytes were used on both versions.

| Check | Result |
| --- | --- |
| New regressions on parent | 15 failed, 22 passed |
| Same 37 regressions on candidate | 37 passed |
| Focused changes plus unchanged binding-owner tests | 157 passed |
| Relationship and navigation tests | 182 passed |
| Syntax, transport, admission and affected consumer tests | 189 passed |
| Parser and documentation integration tests | 52 passed |
| Distinct candidate tests across the four batches | 580 passed |
| `make typecheck` | ty passed; Pyright reported zero errors and warnings |
| `make agent-preflight` | Ruff/format passed; zero complexity and file-size excess |
| Source `compileall` | Passed |

Validation used Python 3.11.18, committed `uv.lock`, the test/typing/MCP
environment and CPU affinity `[0, 1]`. The focused batch includes unchanged
`tests/test_ecmascript_bindings.py`, preserving the existing binding owner's
ordinary observations while exercising the new projection. The broader
consumer batch includes the previously repaired denied-source task-impact and
function-boundary cases.

The two new regression files can be replayed with:

```bash
taskset -c 0,1 .venv/bin/python -m pytest -q \
  tests/test_dependency_visibility.py \
  tests/test_ecmascript_commonjs_relationships.py
```

The PR records the deterministic source archive identity and independent
extraction import/test result. These are bounded candidate checks; they do not
constitute release or standalone distribution qualification.

## Frozen learning-app replay

The consumer remains pinned at commit
`381cfae99a311515d994c5837f9ee35c1436c1ef`, tree
`5420f02892826d38db5f536252aca7ddadaad4be`. The original findings remain in
[learning-app #611](https://github.com/Hugloss/learning-app/pull/611). The
consumer worktree was clean before and after the replay. Private source,
symbol names, file paths and raw consumer packets are withheld from this
public report; only aggregate observations are retained here.

Eleven original CLI profiles were replayed on pristine parent source and the
candidate, using the same bare/syntax Python 3.12.16 environments and two-CPU
affinity. The syntax environment used tree-sitter-language-pack 0.13.0 and
tree-sitter 0.27.0. State and parsed-artifact caches were isolated per version
and environment. The local correctness suite separately used the committed
dependency lock described above.

| Profile with native syntax | Selected targets | Related test files before | Related test files after |
| --- | ---: | ---: | ---: |
| Repository sample | 5 | 0 | 40 |
| Application source | 5 | 0 | 40 |
| Application MVP source | 5 | 0 | 40 |
| Public code | 5 | 0 | 6 |
| Scripts | 5 | 0 | 4 |
| Tests | 5 | 0 | 0 |
| Public code, limit one | 1 | 0 | 3 |
| Explicit service targets | 5 | 0 | 38 |
| Explicit starter targets | 2 | 0 | 36 |

Counts are distinct related test files within each selected sample. Profiles
overlap and must not be summed as unique repository tests. Thirty-one of the
43 total sampled target rows gained file-impact associations. This includes
repeated targets across profiles. JavaScript indexed import references rose
from zero to 1,744; this count includes authored external specifiers and does
not establish 1,744 resolved repository modules.

All 43 rows retained their selections, source identities, spans, file
measurements, language/call qualifications and non-verification dimensions.
Only verifier-file counts changed in target dimensions and summaries. Scope
coverage changed only in indexed import-edge counts. Overlap measurements were
identical; their continuation cursor prefixes changed with the qualified index
identity. Preview omission counts remain explicit, including the samples with
many related tests.

Both bare-environment profiles retained their prior measurements. The root
still reports 394 JavaScript files without native syntax, and the application
source scope still has no eligible targets in that environment. Five neutral
CommonJS fixtures gained one dependency and one related test each; the six
uncertain/unsupported controls remained unprojected. Their original binding
qualifications were identical before and after.

These observations support the bounded file-relationship repair. They do not
establish behavioural coverage, full JavaScript call resolution or complete
test discovery. No performance claim is made from the diagnostic timings.

## CI integration follow-up

The full-suite run on
[`d0bc0f4`](https://github.com/Hugloss/Hashmarks/actions/runs/49128200181)
identified two integration updates outside the initial focused test batches:

- The existing polyglot parser regression still expected the qualified
  `require('./dep')` reference to be absent. Its exact ordered assertion now
  requires both native ES references and the CommonJS reference with its
  `source-binding` confidence. Declaration assertions remain unchanged.
- The new qualification report needed registration in the repository's single
  documentation catalogue. The link was added to `docs/README.md`.

Both complete affected test files pass: **52 tests**. Production source and
all 37 new regression test bytes remain unchanged. An earlier CI whitespace
check also required normalization of trailing spaces in the retained pytest
failure log; every failure and assertion remains recorded. The PR links the
final-head CI result and final source archive identity.

## Continued review on PR #549

The next review starts from commit
`8d7029c21dc5280c779ddfd6d3596c1e2e18a7c6`, tree
`34e4c7c116412b0fa9459d439937311e90546b1e`, after the preceding candidate passed
all seven CI checks. The evidence above remains the record of that iteration.
The [extension receipt](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/navigation-relationship-followup/extension-observations.json)
binds the changed production and regression bytes for this continuation.

### A module name could acquire an unrelated symbol

Both `require('./owner.cjs')` and an equivalent ESM import could return
`decoy.py::cjs` under `resolved_symbols` because the module suffix happened to
match a global symbol name. Missing and external module names could acquire
similarly unrelated matches. The indexed import row establishes an authored
module reference; it does not carry qualified ECMAScript symbol identity.

ECMAScript import rows now retain their file associations while returning
`resolved_symbols=[]` and the existing `symbol_resolution="unresolved"` marker.
TSX follows the same grammar boundary. Qualified Python imports and non-import
call candidates retain their existing contract.

### Trimming a module string changed the requested file

Forward resolution and the full file graph both stripped the authored target.
For example, `require('./owner.js ')` incorrectly associated the consumer with
`owner.js`. Leading spaces also produced false associations. A real request for
`'./package '` resolved to `package/index.js` instead of `package /index.js`.

Both existing owners now preserve the exact ECMAScript module string. Negative
controls distinguish unmatched surrounding whitespace from genuine spaces
inside file and directory names. The pure JavaScript candidate helper remains
unchanged; the separate path-boundary work in PR #550 is not duplicated here.

### Python reverse traversal could lose script consumers

A CommonJS or ESM reference to `src/owner.py` appeared in `deps()` and the full
file graph, but disappeared from `affected()`, `tests()` and navigation
verification paths. The Python shortcut considered only Python importers even
when admitted script edges could reach the root at a later traversal depth.

A scalar existence query in the existing store owner observes non-denied,
indexed JavaScript/TypeScript relative import edges. When such edges exist,
the relationship owner uses its established full graph and cache. This also
preserves a script test -> Python consumer -> Python owner chain at the correct
depth. Outline visibility remains eligible and denied sources remain excluded.
Python-only, external-only script and denied-script controls retain the indexed
Python shortcut, including after warm addition and removal of a script import.

The guard is conservative: an unrelated relative script import can also select
the full graph. There is no second resolver, graph, cache or index, and no
performance claim. These are authored file associations; importing a Python
file from script syntax does not prove that a runtime can execute that request.

### Additional qualification and unchanged controls

The same **41 new regression cases** were copied byte-for-byte to the clean
pre-extension source. That baseline produced **33 failures and 8 passes**;
the repaired source passed all 41. The
[failing baseline](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/navigation-relationship-followup/extension-baseline-regressions.txt)
retains every failure. Its source import location, commit/tree and clean tracked
diff were verified independently of the candidate checkout.

| Check on this extension | Result |
| --- | --- |
| New regression cases on pre-extension source | 33 failed, 8 passed |
| Same cases on candidate | 41 passed |
| New regressions, earlier CommonJS/visibility cases and Python dependency controls | 82 passed |
| Relationship, navigation, reverse traversal and import-authority cases | 236 passed |
| Distinct affected tests across those two batches | 318 passed |
| Documentation link checks | 2 passed |
| Distinct local tests across all three batches | 320 passed |
| Source `compileall` | Passed |
| Type checking | ty passed; Pyright zero errors and warnings |
| Ruff, formatting, complexity and file-size checks | Passed; zero debt/excess |

The [binding controls](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/navigation-relationship-followup/qualification-controls.json)
retain a separate **NO_CHANGE** investigation: 53 neutral source cases and four
cold/warm/shadow/restore transitions matched the existing qualification
boundaries. It covered dynamic scopes, later shadows, optional and captured
aliases, literal byte bounds, alias depth and complete-inventory ordering.
These are investigation observations, not additional pytest cases. The five
binding/provider owner hashes in that receipt remain unchanged in this extension.

All eleven frozen learning-app profiles were replayed on both versions with
isolated state and caches and two-CPU affinity. All **43 sampled rows** preserve
selection order, source identity, spans, dimensions, file metrics, language/call
qualification, verifier paths/reasons/counts, summaries and overlap measurements.
All 22 packet evidence identities were recomputed and verified. Only provider
implementation identities and derived evidence identities changed in all eleven
profiles, plus overlap cursor prefixes in seven. Freshness generations and
state/basis remained unchanged. This replay preserves the earlier measured
CommonJS improvement; the new defects are proven by the neutral regressions.

Reproduce the new cases with:

```bash
taskset -c 0,1 .venv/bin/python -m pytest -q \
  tests/test_ecmascript_dependency_qualification.py \
  tests/test_cross_language_reverse_impact.py
```

The PR records the final source archive and independent extraction result for
this extension. Private consumer locators and raw packets remain outside the
public evidence. This remains source-candidate qualification, with exact
JavaScript callers, runtime loader identity and behavioural coverage unproven.
