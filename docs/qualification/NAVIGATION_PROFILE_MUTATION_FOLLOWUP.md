# Navigation-profile mutation follow-ups

## Extension of the same PR: namespace and inherited-member composition

This iteration extends [PR #548](https://github.com/Hugloss/Hashmarks/pull/548)
from its frozen head `baab894a8e0cee57fbf880b5edb5a16be6df0627`. That head's
seven native checks passed in [this CI run](https://github.com/Hugloss/Hashmarks/actions/runs/49127510472).
Those results are historical; the extension has separate source and archive
validation. The original NP-10 and NP-11 findings remain below with their
original receipts.

| Finding | Observed defect | Repair |
| --- | --- | --- |
| NP-12 | A supported literal `getattr(obj, "__dict__")` mapping write did not compose with the existing namespace mutation observer, permitting unsupported exact call and caller relationships. | Share the ordinary getter's attribute-name qualifier, preserve the original expression's proof bounds, and observe competing builtin mutations before qualifying dependent namespaces. |
| NP-13 | Inherited calls through a re-exported imported base could ignore a caller-side write at the defining or intermediary import witness. | Pass the caller and requested member to the existing canonical import-witness qualifier, replacing the narrower duplicated check. |

### Namespace mutation composition

The baseline already observes writes through `impl.__dict__` and `vars(impl)`.
It nevertheless keeps the following imported call exact when the namespace is
obtained through the already-supported literal getter:

```python
import pkg.impl as impl

getattr(impl, "__dict__")["build"] = replacement


def invoke():
    from .impl import build

    return build()
```

The extension withdraws that exact target and reverse caller. Assignment,
deletion, supported mapping methods, bounded aliases, computed keys and
whole-namespace operations use the existing mutation owner. Unaffected sibling
properties, copied mappings, unsupported getter forms and shadowed getter
parameters retain their own evidence.

Independent review found a defect in the first staged implementation: a write
to `builtins.getattr` through a getter namespace was collected alongside another
getter namespace. Qualifying both before recording the builtin write could
invent a mutation of the second receiver. The final regression includes direct
and aliased builtin namespaces and both source orders. The ordinary getter
qualifier remains the authority; the observer does not evaluate arbitrary
attribute names or invoke Python code.

The original expression still owns the combined namespace-alias, name-alias,
expression-depth and supporting-range limits. Removing a namespace wrapper
does not grant a fresh proof budget. A getter whose builtin identity is already
rejected supplies no namespace relationship and does not require the rejected
operation's attribute-name proof. This also repairs unnecessary bound failures
in the corresponding rewritten-getter controls.

### Imported inherited-member composition

The inherited lookup fixture follows an explicit chain:
`pkg.facade.Exported` → `pkg.bridge.Published` → `pkg.base.Base`.
After the consumer writes to the defining or intermediary class's `helper`,
the baseline can still identify `Worker.invoke`'s `self.helper()` or
`cls.helper()` as exactly `Base.helper`. One relative facade spelling also
bypasses the narrow check.

The existing import resolver already retains the admitted witnesses and can
qualify their canonical module identities against caller-side writes. Reusing
that path repairs inherited lookup with one insertion and eleven deletions.
The nine original public probes withdraw five false exact relationships and
preserve four controls. All nine retain identical source mutation observations
and complete reference enumeration. Subclass overrides, sibling writes,
shadowed parameters, decorated bases and competing inherited owners preserve
their existing qualifications.

Both changes are **KEEP COHESIVE** correctness repairs. They add no parser,
resolver, global mutation analysis, runtime execution, schema, cache, numeric
bound, dependency traversal or consumer policy.

### Extension evidence and validation

The [extension manifest](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-mutation-extension/validation.json)
retains exact fixture sources, explicitly selected public fields, complete
native-packet hashes, frozen source identities, commands and review history.
The [retained output](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-mutation-extension/validation-output.txt)
includes baseline failures, the rejected implementation, and final successful
checks. Selected fixture fields are review projections, not complete packets.

The extension adds **97 cases**: 57 namespace cases and 40 inherited-member
cases. The same final tests produce **58 failed / 39 passed** on the explicitly
verified immutable PR head and **97 passed** on the repaired source. Together
with the original 69 cases, this PR now adds **166 regression cases**. Every
previously tracked test file is unchanged during this extension.

| Candidate check | Result |
| --- | --- |
| Combined behavior ring | 536 passed; the same three local AF_UNIX service nodes deselected |
| Binding and consumer ring | 607 passed; five native-grammar skips on Python 3.11 |
| Independent main controls | 16/21 on baseline; 21/21 on final candidate |
| Independent getter self-rewrite controls | 3/3 on baseline; 1/3 on rejected candidate; 3/3 on final candidate |
| Isolated composition with pinned PRs #549 and #550 | 244 passed; clean source/test application |
| Architecture and documentation ring | 92 passed |
| Canonical preflight | Ruff 0.16.8; zero complexity and production-file-size debt |
| Source compilation, ty and Pyright | Passed; zero Pyright errors or warnings |

All test processes used CPU cores `0,1`. The per-owner iteration rings also
passed 443 namespace and 268 inheritance tests; these overlap with the combined
validation and are not an additional unique-case total.

The composition uses #549 at `8d7029c21dc5280c779ddfd6d3596c1e2e18a7c6`
and #550 at `56c59905a395cee1f5d8e44ba5dde00539b0e554`. The isolated source/test
composition tree is `e761ca33f1d1b669623be87f23d78a671c2417ff`. No integration
branch or remote PR was changed by this check. Documentation was reviewed
separately. These observations apply to those pinned heads, not future changes.

The final deterministic source ZIP is replayed from an independent extraction
on Python 3.12. Its exact tree, ZIP hash and results are recorded in the PR
body after packaging this report. That replay also exercises four cases skipped
by the Python 3.11 parser. Native Python 3.13 type-parameter-default syntax
remains unqualified locally. The three AF_UNIX service exclusions retain their
previously documented environment scope; they are not reported as passing.

### Self-dogfood and retained limits

The same two public navigation targets were captured on the
[frozen baseline](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-mutation-extension/self-profile-before.json)
and [repaired source](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-mutation-extension/self-profile-after.json)
before adding this report and its evidence. The facade retains **40 context
lines, two symbols, two files, and zero unresolved or external/unindexed
outgoing calls**. Its related-test-file association count changes **316 → 317**;
that is not coverage or a claim that the selected tests are sufficient.

The implementation target retains **139 context lines, four symbols, two files,
zero unresolved outgoing calls and five external/unindexed calls**. Both
coverage projections remain unchanged, including one unresolved caller
candidate and complete reference enumeration for each target. These retained
unknowns are not converted into exact or negative evidence.

The extension keeps source observation separate from runtime behavior. A
namespace write observed in source is not proof that a particular class mapping
accepts it at runtime. Complete reverse-reference enumeration does not prove
an exact caller when mutation evidence withdraws that identity.

NP-3's decorated-callable uncertainty and NP-4's original admitted-source scope
remain unchanged. The dependency lock, release version, CI configuration and
packaging transform are unchanged. No hosted workflow was manually dispatched.

### Retained unsuccessful stages

The new evidence retains the failing baseline runs, the initial getter staging
regression found during independent review, and its correction. An early
receiver-parity test also compared an additional getter call outside the
intended member projection; its final assertion compares the actual member
calls and was replayed on both baseline and candidate.

The shared workspace briefly exhausted disk space while saving the completed
baseline self-profile and creating a new test file. Work paused, four
task-owned reproducible observer-state directories from completed earlier runs
were removed, and the affected operations were repeated. Sources, archives and
retained test receipts were preserved. This was an environment interruption,
not evidence of a product defect or performance change.


## Original PR #548 iteration: NP-10 and NP-11

The following section preserves the original iteration and its qualification scope.

This continues the self-dogfood in
[PR #542](https://github.com/Hugloss/Hashmarks/pull/542) after it was merged through
[integration PR #546](https://github.com/Hugloss/Hashmarks/pull/546). The immutable
baseline is `38c8a6bc5f5d7bee17caa8d4680e892b313f38c0`, which includes the import,
coverage, overlap and presentation changes from that integration. The
[earlier qualification report](NAVIGATION_PROFILE_SELF_DOGFOOD_FIXES.md) and its
receipts retain their original scope.

All seven native checks passed on the final #542 head `ba4d921`:
[CI run](https://github.com/Hugloss/Hashmarks/actions/runs/49118495677). Those
checks describe that earlier head; this follow-up has separate validation.

### Two additional correctness findings

| Finding | Observed defect | Repair |
| --- | --- | --- |
| NP-10 | A module-qualified call through a re-export could ignore a caller-side replacement of the defining member, although the corresponding `from` import was already qualified. | Retain the existing member walk's admitted witnesses and pass them to the existing canonical caller-write qualifier, preserving field suffixes and supporting-source collection. |
| NP-11 | `getattr` discarded an exhausted attribute-name proof when returning its nonliteral-name diagnostic. Mutation qualification could then lose the bound and restore an incorrect exact call or caller relationship. | Retain the underlying reason codes alongside the existing diagnostic. The existing mutation guard withdraws unavailable binding authority. |

For NP-10, `pkg/exports.py` re-exports `build` as `exported`. The baseline
incorrectly resolved this caller to the authored `pkg/impl.py::build`:

```python
from . import impl

impl.build = lambda: "replacement"
import pkg.exports as facade


def invoke():
    return facade.exported()
```

The candidate retains an unresolved target and removes the exact reverse caller.
It also preserves imported-field consumer behavior: replacing a requested field
withdraws its locator, while an unrelated field retains its qualified source and
supporting members.

For NP-11, the fixtures use `getattr(pkg, computed_name)` as the receiver of an
attribute assignment, `setattr`, or a `vars` mapping write. The name still
evaluates to the same literal in each fixture, but its source proof exceeds an
existing bound: nine aliases, a 40-level expression, or 41 balanced literal
leaves. These are actual bounds without monkeypatching. The limits remain eight
aliases, expression depth 32, and 64 supporting ranges.

Both changes are **KEEP COHESIVE** correctness repairs within the existing
observer owners. The production diff is 13 added lines and three removed lines
across two files. No parser, resolver, schema, cache, numeric bound, dependency
traversal or execution responsibility is introduced.

### Evidence and validation

The [manifest](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-mutation-followup/validation.json)
retains exact fixture sources, selected public call/binding fields, source
hashes, commands, independent review and limitations. These fixture records are
explicit review projections; they do not claim to be complete native packets.
The [test output](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-mutation-followup/validation-output.txt)
preserves unsuccessful stages and successful checks.

The follow-up adds **69 regression cases**: 26 module-import and field-consumer
cases, plus 43 computed-receiver cases. Every previously tracked test file is
unchanged. The final new tests produce **41 failed / 28 passed** against the
explicitly verified immutable baseline, and **69 passed** against the candidate.

| Candidate check | Result |
| --- | --- |
| Combined behavior ring | 439 passed; the same three local AF_UNIX service nodes explicitly deselected |
| Binding and consumer ring | 607 passed; five version-dependent grammar skips on Python 3.11 |
| Integrated coverage, overlap, interface and visibility ring | 103 passed |
| Architecture and documentation ring | 92 passed |
| Canonical preflight | Ruff 0.16.8; zero complexity and production-file-size debt |
| Source compilation, ty and Pyright | Passed; zero Pyright errors or warnings |

All local test processes were pinned to CPU cores `0,1`. The grammar skips
comprise four cases requiring Python 3.12 and one requiring Python 3.13. The
final source archive replay uses Python 3.12, includes those test files and
rechecks the final documentation. Its exact source tree, ZIP hash and results
are recorded in the PR description after packaging this note.

The original 12 module-call fixtures improve from eight passing and four false
exact resolutions to 12 passing. The original nine getter/write fixtures retain
the six literal/eight-alias controls and withdraw the three false exact
nine-alias resolutions. The broader regressions also exercise expression and
supporting-range bounds, refresh, parameter shadowing and unaffected siblings.

#### Independent review and retained unsuccessful stages

The independent repair review passes **19/19 controls**, compared with **15/19**
on the frozen baseline. It covers class-field suffixes and support, star-import
facades, conditional writes, source visibility, ordinary getter facts and
deletion through a computed receiver.

Validation also found errors in new test expectations and in one invocation:

- An initial import test demanded reverse candidate rows beyond the existing
  original-name nomination contract. The final test requires an unresolved
  forward target, no exact reverse caller, and the actual reference bound.
- An initial baseline invocation ran from the candidate directory despite its
  `PYTHONPATH`. The corrected run verifies the imported baseline owner and hash.
- A new freshness test queried `source.bindings` before reconciliation. Its
  `member-revision-mismatch` refusal is now asserted before explicit sync and
  recovery.
- The first combined type check found membership over an object-typed JSON field
  in a new test. The existing checked-array helper now narrows that field before
  the same assertion. All 69 final cases were replayed on baseline and candidate.
- An independent deletion control initially required an incomplete reference
  bound whenever binding facts were unavailable. Its corrected assertion retains
  the distinction between reference enumeration and semantic uncertainty.

These unsuccessful stages remain in the evidence. They did not require extra
production behavior to satisfy the original expectations.

### Self-dogfood and NO_CHANGE results

The same public navigation facade still reaches its implementation on both
the [merged baseline](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-mutation-followup/self-profile-before.json)
and [candidate](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-mutation-followup/self-profile-after.json):
40 context lines, two symbols, two files, and zero unresolved or
external/unindexed outgoing calls. The complete packets were captured before
this report and evidence were added. The related-test-file count changes from
315 to 316; that is an association count, not a coverage or sufficiency result.

The integrated coverage, visibility, freshness, overlap continuation and
non-mutating table projection pass **16 public controls** on the merged
baseline: **NO_CHANGE**. The controls deliberately make native
JavaScript/TypeScript syntax unavailable and preserve that exclusion. They are
bounded observations, not a full repository proof.

### Limits preserved

Reference enumeration and semantic call certainty remain separate. A direct
module call can retain a complete reference bound and an unresolved caller
candidate while exact callers are withdrawn. A function-local import whose
binding facts cannot be observed may instead retain an incomplete reference
bound. Neither result proves an exact runtime relationship.

Ordinary nonmutating getters remain observed unknown facts when appropriate.
Some gain an underlying diagnostic reason and a corresponding derived evidence
identity. The repair does not evaluate arbitrary runtime attribute names or
establish a receiver that the supported source forms cannot identify. Whole-source
mutation qualification remains conservative about execution order.

NP-3's decorated-callable uncertainty and NP-4's original admitted-source scope
remain unchanged. This follow-up does not alter or requalify either projection.
The dependency lock, package version and packaging transform are unchanged.
