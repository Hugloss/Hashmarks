# Navigation-profile mutation follow-up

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

## Two additional correctness findings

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

## Evidence and validation

The [manifest](evidence/navigation-profile-mutation-followup/validation.json)
retains exact fixture sources, selected public call/binding fields, source
hashes, commands, independent review and limitations. These fixture records are
explicit review projections; they do not claim to be complete native packets.
The [test output](evidence/navigation-profile-mutation-followup/validation-output.txt)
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

### Independent review and retained unsuccessful stages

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

## Self-dogfood and NO_CHANGE results

The same public navigation facade still reaches its implementation on both
the [merged baseline](evidence/navigation-profile-mutation-followup/self-profile-before.json)
and [candidate](evidence/navigation-profile-mutation-followup/self-profile-after.json):
40 context lines, two symbols, two files, and zero unresolved or
external/unindexed outgoing calls. The complete packets were captured before
this report and evidence were added. The related-test-file count changes from
315 to 316; that is an association count, not a coverage or sufficiency result.

The integrated coverage, visibility, freshness, overlap continuation and
non-mutating table projection pass **16 public controls** on the merged
baseline: **NO_CHANGE**. The controls deliberately make native
JavaScript/TypeScript syntax unavailable and preserve that exclusion. They are
bounded observations, not a full repository proof.

## Limits preserved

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
