# Navigation profile retention sweep

## Scope and source identity

This sweep reuses Hashmarks on its own repository, replays the earlier regression
fixtures, and turns confirmed observer defects into neutral source fixtures.
It does not grade an agent, prescribe edits to a consumer, or execute consumer
verification through Hashmarks.

The initial immutable baseline was
[`c54e293`](https://github.com/Hugloss/Hashmarks/commit/37d0cd489d37933cf5fae06294daf3671e7ce7f6),
after [#548](https://github.com/Hugloss/Hashmarks/pull/548) and
[#551](https://github.com/Hugloss/Hashmarks/pull/551) merged. During this sweep,
[#553](https://github.com/Hugloss/Hashmarks/pull/553) and
[#554](https://github.com/Hugloss/Hashmarks/pull/554) also merged. The repair
candidate incorporates both, with parent
[`2d02c355`](https://github.com/Hugloss/Hashmarks/commit/442e537f72e614cd0d18032c7f6d0c2d4293ed5a).
The two baselines remain separate evidence authorities.

The latest published release observed at the start was still **v0.37.0**, at
`be5e5b7f7444492bec6b0c5d6c38e167aade8e74`. The source improvements on `main`
are newer than that release. This report does not qualify a newly published
binary or claim that release users already have these fixes.

## Retention result

The initial baseline passed **572 tests across 20 selected existing files**,
with no skips, deselections or failures. The selection includes the later
inherited-member and builtin-writer additions to #548, plus the consolidated
parser, coordinate, source-boundary and CommonJS fixes in #551.

| Earlier finding family | Retained observation |
| --- | --- |
| Function-local imports and caller/re-export mutations | Qualified forward and reverse relationships, refresh behavior and ambiguous/bounded cases remain covered. |
| Mutation proof bounds and getter namespaces | Exhausted evidence does not restore an exact target; copies, sibling properties and shadowing retain their controls. |
| Imported inherited members | Canonical caller and publishing witnesses continue through intermediate bases; genuine overrides keep their owner. |
| Navigation presentation, role/ownership projections and physical lines | Existing projections and LF/CRLF/CR observations remain covered. |
| Parser provenance and raw coordinates | Durable indexes, reopen/partial-sync behavior and malformed coordinates remain qualified. |
| Source/overlap boundaries and mixed-language relationships | Independent valid observations survive bounded exclusions; CommonJS lexical and evaluation limits remain visible. |

This proves retention of the selected regression surface at the pinned baseline.
It is not a full-suite result or proof that all compositions are covered. The new
cases below were missing from those passing regressions.

## New findings

### Inherited initializer witnesses

An imported base can acquire an initializer through a caller or publishing
source. The inherited-initializer walk previously lost canonical import
witnesses, so an instance call could remain exact despite a visible replacement
that might shadow the requested method. Relative imports, re-exports and an
intermediate base exposed the gap; an absolute direct spelling already behaved
correctly.

For example, a consumer can write `base.Base.__init__ = replacement`, where the
replacement writes `self.helper`, then derive `Worker` from a relative import of
that same base. `Worker.invoke` must not identify the original `Base.helper` as
the exact instance-call target.

The repair carries caller and publishing witnesses through the existing
initializer walk. It also checks a witnessed `__init__` write when the original
base did not declare an initializer. A nondelegating initializer stops its
ancestor branch. Class receivers, sibling writes, shadowed parameters and an
unrelated external base keep their independent evidence.

The **47 new regression cases** produced **32 failures and 15 passes** on
`c54e293`, then **47 passes** with the repair. Six independently constructed
branch, diamond, publishing-witness and stop controls changed from **3/6 correct
forward and reverse results** to **6/6 correct** in each direction.

### Composed builtin namespace writes

A rejected `vars(builtins)` call could still be treated as a qualified namespace
write. That invented a competing builtin mutation and suppressed a genuine
later mutation of an imported member. The result was a false exact forward
target and reverse caller.

The key fixture composes a direct replacement of `builtins.vars`, an attempted
write through `vars(builtins)`, and a later `getattr(impl, "__dict__")` write to
`impl.build`. Direct, aliased and reversed source spellings are all relevant:
source order alone does not establish a builtin's identity.

The repair defers `vars` namespace writes until direct competing writes are
known. The existing observer retains each write's supporting builtin, qualifies
self-rewrites first, preserves its `vars` namespace priority, then qualifies the
remaining builtin writers. Writes from the same admitted operation stay
together, including a namespace update containing both a self key and a sibling
key. The symbolic fallback uses that same qualified namespace owner.

The **60 new regression cases** produced **51 failures and 9 passes** on
integrated main, then **60 passes** with the repair. Independent review caught
two baseline-safe cases that an intermediate patch made falsely exact; both
were added as regression controls and restored before final validation. The
failed intermediate observations are retained. This is a bounded change to the
existing observer, without a new resolver, runtime ordering or fixed-point
propagation.

### Malformed measurement dimensions

A caller could reseal a locality packet after replacing a count with a boolean,
float, string, negative integer or null, deleting a count, or replacing the
dimension map with an empty map. The original comparator could still report
the endpoints as comparable. Mixed-type keys could also raise an exception
during packet identity calculation.

The repair qualifies count types, nonnegative endpoint values and matching
nonempty string-key sets. A valid negative *difference* remains supported.
Matching additional valid count fields are also allowed; this is not a fixed
exhaustive native-field schema.

After #554 merged, the repair was reconciled with its inventory owner. Symbol
and verifier counts remain qualified against their actual inventories, using
the existing endpoint-specific inventory reasons. Independently valid numeric
differences can remain available as diagnostics when another count is invalid.
An incomparable packet cannot become an `observed_change` finding in the MCP
presentation. Generic malformed counters add the existing `dimensions` reason.

The packet digest proves internal consistency, not measurement authenticity.
This repair does not authenticate caller-supplied values or prove that every
possible future native field is present.

The final **68 new regression cases** produced **54 failures and 14 passes** on
the integrated `2d02c355` baseline, then **68 passes** with the repair. The 14
baseline passes include already-rejected malformed containers and valid
controls, rather than representing 14 new defects. The new cases include CLI,
native relationship and MCP presentation compositions. Six original malformed
counter probes still failed on integrated main and now reject qualification;
the empty-map probe had already become incomparable through #554's inventory
checks and remains so.

## Four cross-operation cases remain OPEN

Two operation patterns still produce a false exact forward target and reverse
caller, each in both source orders. They failed before this repair and still
fail on the final candidate:

```python
setattr(builtins, "vars", noop)
vars(builtins)["getattr"] = noop
getattr(impl, "__dict__")["build"] = replacement
```

```python
getattr(builtins, "__dict__")["vars"] = noop
vars(builtins)["setattr"] = noop
setattr(impl, "build", replacement)
```

The first supported rewrite rejects the middle operation. That rejected
operation must not invent another builtin rewrite and suppress the final
supported mutation. The retained fixtures show that exact `impl.build`
identity is still incorrectly promoted. Complete caller-reference enumeration
does not repair that semantic gap.

These four cases are not counted as passes or repaired uncertainty. They are
concrete next repair targets for composing builtin-callee provenance across
operations while preserving same-operation writes, source-order independence,
namespace copies, lexical shadowing and the existing observation bounds. Four
additional atomic `update` / `__ior__` probes are retained as observations;
they are not included in the independent pass totals.

## Real repository observations

The initial self-profile used the actual immutable Hashmarks checkout, not a
synthetic stand-in. Four explicit targets exercised the facade, profile owner,
mutation observer and imported-base owner. A separate bounded automatic profile
covered `hashmarks/codemap` with overlap enabled.

| Baseline target | Context lines | Reached symbols | Unresolved outgoing calls | External/unindexed calls |
| --- | ---: | ---: | ---: | ---: |
| `RepositoryStructure.navigation_profile` | 40 | 2 | 0 | 0 |
| `navigation_profile.navigation_profile` | 145 | 4 | 0 | 5 |
| `PythonBindings._observe_property_writes` | 143 | 7 | 1 | 10 |
| `RepositoryStructure._python_class_header_base` | 47 | 3 | 0 | 5 |

The automatic overlap observation admitted **187 source files**, found **3,421
eligible callables**, selected five and explicitly omitted 3,416. It observed
26,861 call edges, 2,929 import edges and 4,331 symbols within that source scope.
Coverage reported no exclusions within its admitted indexed scope. Relationship
completeness was not
established and repository-negative evidence remained inadmissible. These
counts describe the supplied source and bounds; they are not quality scores.

The final candidate repeats the same public requests on the repaired source.
Its automatic profile admits the same 187 files and observes 3,426 eligible
callables, selecting five and explicitly omitting 3,421. Its coverage records
26,925 call edges, 2,939 import edges and 4,336 symbols. Relationship completeness
remains unestablished and negative evidence remains inadmissible. The overlap
body analysis records 19 bodies above its 512-node bound; group and site
projections remain limited to eight groups per family and four sites per group.

The facade, profile function and class-header target retain 40, 145 and 47
context lines respectively. The mutation observer grows from 143 to 176 context
lines and from seven to eight reached symbols, while retaining one unresolved
outgoing call. That additional inspection context is a cost of the new
qualification logic. These are descriptive observations across different source
and provider implementation identities, not a formally comparable locality
delta, quality score or performance result.

The candidate was observed after implementation/test freeze and before the
final editorial report and retained evidence files were added. The packets bind
that exact observed snapshot; the production and new-test bytes are unchanged
in the review candidate.

The four-target overlap request admitted only its three source files and
observed 139 indexed callables. Its smaller scope is not equivalent to the
automatic subsystem observation.

The `change_impact_roles` profile still leaves its call to the decorated
`classify_repository_path` unresolved. The source classifier uses `lru_cache`;
Hashmarks does not assume that a decorator preserves callable identity. This
retains the original **NP-3 OPEN** limitation. NP-4's earlier eight-file
locality-comparison scope is also unchanged by a regression replay.

Repeated and conditional declarations retain distinct `name@L…` coordinates
and automatic targets; a unique-declaration control remains unchanged. These
three probes require **NO_CHANGE**.

## Review and verification boundaries

All local runs use the committed `uv.lock`, Python 3.11.18 and CPU affinity
`0,1`. Concurrent work shared those two cores. The durations are execution
receipts, not a benchmark, and support no speedup or slowdown claim.

After canonical formatting, the final candidate passed **1,113 tests across
33 selected files**, with no failures, errors or skips. This includes all 20
retained-regression files, the 175 new cases and the affected Python,
SCIP, inventory and MCP consumers. Source compilation and the repository
preflight also passed; their completed results are in the candidate evidence.
The full typing result is recorded in the PR description.

A deterministic source ZIP is replayed from an independent extraction before
publication. The PR description records its exact tree, archive digest and
focused replay result; those self-referential archive details are kept outside
the archive. The [reproduction notes](evidence/navigation-retention-20261213/REPRODUCE.md)
and [manifest](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-retention-20261213/manifest.json) identify the
retained fixture, profile, negative-result and validation evidence.

The sweep does not qualify a standalone executable, Windows behavior, every
consumer repository or the full repository suite. It changes no version,
dependencies, lock, packaging transform or CI workflow. Historical reports and
their original receipts remain pinned to their original source revisions.
