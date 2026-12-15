# Learning-app navigation retention and method evaluation scope

Date: 2026-12-13. This repeats the learning-app dogfood after the integration of
[#551](https://github.com/Hugloss/Hashmarks/pull/551). It retains the earlier
[coverage](NAVIGATION_PROFILE_COVERAGE.md) and
[relationship](NAVIGATION_PROFILE_RELATIONSHIP_FOLLOWUP.md) findings, then
checks a new lexical-scope defect with neutral source specimens.

## Inputs and proof boundaries

The latest published release at the start of this sweep was still **v0.37.0**,
commit `be5e5b7f7444492bec6b0c5d6c38e167aade8e74`. The repairs measured below
are source candidates; they are not a new release qualification.

| Input | Exact revision or identity |
| --- | --- |
| Earlier learning-app implementation, PR #549 | `7e676edfe6b8c0e39be65ac3a4585cd94367c094` |
| Integrated #551 baseline | `c54e29338ea195a531f407b51d72753c3f72cf00` |
| Final review base, including #553 and #554 | `2d02c355576f02002729721fa90f7aac681c66e4` |
| Frozen learning-app commit | `381cfae99a311515d994c5837f9ee35c1436c1ef` |
| Frozen learning-app tree | `5420f02892826d38db5f536252aca7ddadaad4be` |
| Repaired scope owner SHA256 | `44934d13f24c277c4fa9ec2a12285aeaa684a83cd39649893ca04f0e2fa85bfc` |
| New regression file SHA256 | `0f9f28232fd5d25a342a53377425693bb1ebf9eecd9132d32f9d2f254631c5e5` |

The consumer was reconstructed and checked against all 668 original Git blobs,
its tree and its original commit. It remained unchanged. The original findings
are in [learning-app #611](https://github.com/Hugloss/learning-app/pull/611),
which requires repository access. This public report contains aggregate
consumer measurements and neutral fixtures. It contains no private consumer
source, symbol names, file locators or raw packets.

Both sides of the fresh source comparisons use the same Python 3.12.16 bare
and syntax environments from the current `uv.lock`. Native syntax uses
tree-sitter-language-pack 0.13.0 and tree-sitter 0.26.0. State and artifact
caches are isolated by version and capability environment. The original
release receipts used tree-sitter 0.27.0 and different resolved packaging
dependencies, so those historical observations are context rather than a
fresh controlled release comparison. All execution is restricted to CPUs 0
and 1. Recorded durations are diagnostic; no speedup is claimed.

While this sweep ran, #553 added Python physical-line/extent qualification and
#554 tightened locality-delta and verification-plan validation. The final
branch includes both. None of their 19 changed files overlaps this repair.
The original cold comparisons and 688-test proof remain bound to #551 plus
the exact repair bytes. A separate final integration check and a warm consumer
replay qualify the combined branch without rewriting that earlier evidence.

## Retention on the improved implementation

The fresh #549-to-#551 replay completed all 11 CLI profiles on each version,
with 43 selected target rows per version. Existing selection and order, source
identity, spans, dimensions, file metrics, language qualifications, verification
paths and reasons, omitted counts, summary, freshness and overlap measurements
were retained. All 11 candidate profiles also completed successfully; all 43
rows and every non-identity observation field match the integrated baseline.
The [consumer receipt](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/learning-app-navigation-resweep/consumer-replay.json)
binds both controlled comparisons to their source manifests and retains the
aggregate observations.

The final branch also completes all 11 profiles against a byte-verified copy
of the candidate's closed state and artifact caches. All 43 rows and every
non-identity field, including freshness, parser provenance and measurement
identities, are retained. Only provider/evidence identities change in all 11
profiles, with seven corresponding cursor-prefix changes. All 278 production
and dependency files remain unchanged during this final replay. The consumer
remains clean. The receipt separates this warm proof from the cold comparisons;
there are 44 successful CLI commands across the four recorded source states.

The packets are not byte-identical. All 11 integrated-main profiles add parser
provenance. Nine syntax profiles add `overlap.invalid_symbol_span_count=0`.
Provider, measurement and evidence identities change, and seven continuation
cursor prefixes change with their bound identity. The comparison records these
differences explicitly; it does not erase them to report equality.

| Native-syntax sample | Selected rows | Distinct related test files retained |
| --- | ---: | ---: |
| Repository sample | 5 | 40 |
| Application source | 5 | 40 |
| Application MVP source | 5 | 40 |
| Public code | 5 | 6 |
| Scripts | 5 | 4 |
| Tests | 5 | 0 |
| Public code, limit one | 1 | 3 |
| Explicit service targets | 5 | 38 |
| Explicit starter targets | 2 | 36 |

These are distinct files within each sample. Samples overlap and their counts
must not be summed into a repository total. The previously recovered
associations on 31 of 43 sampled rows remain present. The syntax index retains
1,744 JavaScript import references and zero JavaScript call edges. An authored
import reference is not necessarily a resolved repository module.

The bare-runtime controls retain the capability explanation: 394 JavaScript
files lack native syntax in the whole-repository observation, and the empty
application-source selection reports its parser exclusions. Native syntax
continues to expose 3,152 eligible repository callables and 368 eligible
application-source callables. Exact JavaScript call analysis remains
unavailable; related test files remain incomplete structural associations.

Separately, **492 retained regression cases pass on pristine #551 main**.
These cover the earlier CommonJS and visibility repairs, path and URL
boundaries, parser provenance, source coordinate qualification, overlap bounds,
coverage and continuation. This is measured retention, not a claim that every
possible repository or syntax form is supported.

| Original finding | Current disposition |
| --- | --- |
| H1: zero call/test counts hid language capability | Improved: all 38 sampled JavaScript rows qualify call analysis as unavailable; file-impact associations are retained. Exact JavaScript call resolution remains unsupported. |
| H2: missing syntax looked like an empty repository scope | Improved: bare observations disclose 394 unavailable JavaScript files at repository scope and 36 in the empty application-source scope; terminal guidance explains the capability gap. |
| H3: overlap and target bounds were difficult to interpret | Improved and bounded: observed coverage, group/site continuations and partial-sample guidance are explicit. Dedicated eligible/omitted overlap counts remain a possible presentation improvement. |
| H4: language-specific setting families can display zero outside their language | Still an optional applicability-metadata proposal: there is no per-family supported/not-applicable field. No strengthened negative-evidence claim was reproduced. |

## New defect: method definition expressions used the method parameter scope

Computed names evaluate in the enclosing scope while a method is being
defined. The binding inventory previously assigned them the method's own
parameter scope. A same-named parameter could therefore hide an enclosing
write or shadow a genuine enclosing loader request.

```javascript
const registry = { [require = replacement] (require) {} };
require('./owner.cjs');
```

Before the repair, the assignment was attributed to the parameter. The later
outer request remained qualified and supplied a false dependency, reverse
impact, related-test and navigation association. In the converse case:

```javascript
const registry = { [require('./owner.cjs')] (require) {} };
```

the actual enclosing request was wrongly shadowed by the parameter and its
association disappeared. Updates, direct `eval`, immutable loader/literal
aliases, class methods and static methods expose the same boundary. A small
Node witness independently confirms the object/class key behavior and the
unchanged method-body control.

The [witness source](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/learning-app-navigation-resweep/runtime-witness.cjs)
and [Node result](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/learning-app-navigation-resweep/runtime-witness.json)
retain that independent check.

The independent review found a sibling in admitted TypeScript/TSX parameter
decorators:

```typescript
class Example {
  method(@decorate(require = replacement) require: unknown) {}
}
require('./owner.cjs');
```

Here the native tree places the decorator below a required or optional
parameter. Its expression also evaluates in the enclosing scope. Constructors,
direct eval and genuine decorator requests need the same qualification.

### Repair and retained limits

**OBSERVER; KEEP COHESIVE.** The existing `BindingInventory` recognizes computed
method names, nested method decorators, and decorators on that method's own
required/optional parameters. Those expression nodes inherit the enclosing
scope. Method parameters, defaults and bodies retain their method scope, and
functions nested inside keys or decorators retain their own callable scopes.
Parameter membership is checked against the native method's `parameters`
field. The repair adds no second parser, inventory, resolver, graph or cache.

The existing binding-interpreter identity advances from **v7 to v8**. Its
ECMAScript artifact signature already consumes that identity, so unchanged
source cannot reuse the old semantic result. The public schema is unchanged.
The reference contract and existing producer-identity assertion are updated.

The same final 131 regression cases yield **94 failures and 37 passing
controls on pristine main**, then **131 passes on the repair**. The tests
exercise JavaScript, TypeScript and TSX; source and outline visibility; and
the public source/dependency/impact/test/navigation path. Exact symbol
resolution remains unresolved, exact JavaScript calls remain unavailable,
and negative evidence remains inadmissible. These observations do not execute
the consumer, prove a runtime target, or establish behavioral test coverage.

## Persisted cache transition

Four neutral two-file repositories were observed in separate processes using
the same repository state and artifact databases. No consumer file changed.
Each stage explicitly synchronized the index before reading public evidence.

| Fixture | v7 dependency / verifier count | v8 dependency / verifier count |
| --- | ---: | ---: |
| Computed-key loader write | 1 / 1 | 0 / 0 |
| Computed-key direct eval | 1 / 1 | 0 / 0 |
| Genuine computed-key loader request | 0 / 0 | 1 / 1 |
| Method-body write control | 1 / 1 | 1 / 1 |

For every fixture the first v7 observation parses two artifacts, its warm
repeat reuses both, the first v8 observation parses both, and the v8 warm
repeat reuses both. File digests and source hashes stay identical. Artifact
keys change across v7/v8 and stay stable within each warm pair. Source binding,
forward dependency, reverse impact, related tests and navigation agree.

The [cache receipt](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/learning-app-navigation-resweep/cache-transition.json)
retains the input text, hashes, producer identities and all four stages.

## Additional controls and bounded gaps

The frozen consumer contains five computed method keys in three JavaScript
files, all well-known `Symbol` members with empty parameter lists. None has a
computed-key call/write or a decorator. Thus this consumer establishes
retention; the neutral fixtures establish the newly discovered defect and
repair. No application rewrite is justified by this finding.

The navigation sweep retained repeated declaration identity, nested owners,
source locations, Unicode-normalized identifiers and literal-type distinctions.
Continuation recovered all **54 sites in nine setting groups across 11
observations**, preserving its scope, identity, totals and setting roles. No
navigation selection or continuation repair was justified.

The existing direct-statement setting collector does not include module/class
assignments inside `if` or `try`. Its current observed-file/group counts do
not promise exhaustive setting coverage. This remains a recorded supported-form
limit, with no negative-evidence promotion or speculative traversal extension.

Independent scope probes additionally cover 16 parameter-decorator cases,
19 nested-scope cases, 22 initialization/optional-call condition cases and two
fresh public relationship cases. These are probe observations, not additional
pytest cases. The
[neutral control receipt](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/learning-app-navigation-resweep/navigation-controls.json)
records their outcomes and evidence hashes.

Two unsuccessful diagnostics are retained in the qualification record. An
initial cache suspicion reused intermediate candidate state that already
advertised v8; it was not a v7-to-v8 upgrade failure. Fresh state and the
immutable v7 transition above resolved that ambiguity. Separate scratch
native-tree inventory attempts exited with signal 11 while reporting native
point coordinates; the completed inventory used byte offsets and parsed all
394 JavaScript files with default garbage collection. No Hashmarks CLI failure
was established by those scratch attempts, and no library-level cause or
production repair is claimed.

## Validation and reproduction

| Check on the frozen #551 baseline plus this repair | Result |
| --- | ---: |
| New method-scope regressions | 131 passed |
| Retained relationship/navigation batch | 492 passed |
| Disjoint binding identity/freshness batch | 65 passed |
| Distinct candidate pytest membership across those batches | **688 passed** |

The earlier pristine-main 492 cases have exactly the same membership as the
retained candidate batch. They are not another 492 distinct cases. Standalone
probes, consumer profiles and repeated extraction/integration checks are also
reported separately.

After incorporating #553 and #554, the five affected upstream integration
files pass **136 tests**. Canonical Ruff and formatting pass with zero
complexity or production-size excess, and source `compileall` succeeds.
Documentation links and the complete catalog pass both checks.

Local `ty` passes. The final installed Pyright run reaches its 300-second bound
without producing a result and is terminated: **Pyright is incomplete locally,
not passed**. The earlier interrupted typecheck is also retained as
non-authoritative. The final diagnostic confirms use of the installed Pyright
bundle and Node; it does not establish a dependency or network failure. The
PR's canonical static gate supplies the separate final typing result.

The [validation receipt](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/learning-app-navigation-resweep/validation.json)
binds exact source/test hashes, commands, environments, batches and results.
The [negative baseline log](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/learning-app-navigation-resweep/baseline-regressions.txt)
retains the original 94 failures. The same final regression bytes were copied
into a pristine detached baseline; tracked production source and the actual
imported scope-owner path were checked before the run.

```bash
taskset -c 0,1 .venv/bin/python -m pytest -q \
  tests/test_ecmascript_method_evaluation_scope.py
```

Local correctness qualification uses Python 3.11.18 and the frozen test,
typing and MCP dependency environment. Canonical Ruff, type checking,
complexity/file-size gates, source compilation and documentation links are
recorded alongside the bounded tests. The PR records the final source tree,
deterministic source ZIP and independent extraction smoke. These checks do
not claim a full test-suite run or a standalone release build.
