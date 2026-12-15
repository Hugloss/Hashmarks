# Navigation-profile self-dogfood fixes

> This records the candidate measured in [#542](https://github.com/Hugloss/Hashmarks/pull/542).
> Consult the [current navigation contract](../reference/STRUCTURAL_LOCALITY.md#navigation-profiles)
> for the integrated fields, presentation and bounds. Historical receipts describe
> their recorded inputs only.

This implementation follows the six findings in
[PR #541](https://github.com/Hugloss/Hashmarks/pull/541). Its tested baseline is the
0.37.0 release source,
[`be5e5b7f7444492bec6b0c5d6c38e167aade8e74`](https://github.com/Hugloss/Hashmarks/tree/ef3de4c51306065bf960b319a05a7bbb3bf57854).
The final branch includes the subsequently merged findings documentation at
`7c4778049d34c082aa0bfcdb203511910e181eeb`; those incoming changes contain no
production or test modifications.
The changes are proposed for review. NP-3's complete structural-locality
qualification remains open, as described below.

## Follow-up: mutation qualification

Continuing the same PR uncovered three further correctness defects. The original
implementation at `aedde3a3c9dcaa1309b05087e1aa53c597d37cd2` remains the frozen
baseline for this follow-up; its earlier evidence is retained below.

| Finding | Observed defect | Repair |
| --- | --- | --- |
| NP-7 | A module-level `from` import could still resolve exactly after a source-visible replacement when the write and import used relative/absolute spellings or a re-export. | Module and function imports share the existing caller-side mutation qualification, using canonical module/member identities. |
| NP-8 | A supporting facade could replace the leaf behind a re-export without that write qualifying the eventual call. | The bounded member owner checks its already-admitted publishing sources against the witnessed members, with each source's own relative-package context. |
| NP-9 | Exhausted mutation aliases could disappear from the observation and incorrectly restore an exact call or caller relationship. | Explicitly exhausted receiver, writer and namespace proofs use the existing unavailable-facts path. Terminal syntax remains observable after eight aliases; following a ninth alias is refused. |

For example, the relative import below refers to the same module as the preceding
absolute import. The initial candidate incorrectly reported the authored
`pkg/impl.py::build` as the exact target of `invoke`:

```python
import pkg.impl as impl

impl.build = lambda: "replacement"
from .impl import build


def invoke():
    return build()
```

The repaired observation leaves the target non-exact. It does not infer a new
runtime target for the replacement. Unrelated sibling writes and writes through
a same-spelled receiver parameter retain their qualified controls.

The bound regressions cover module aliases, builtin writer aliases, `vars`,
namespace-value aliases, and module-level `globals`/`locals` operations. The
initial repair exposed another boundary error in namespace-owner observation;
its failing reproduction is retained too. An eight-alias namespace still
examines its terminal call, dictionary, list or ordinary factory. An exhausted
potential-mutation proof yields unavailable source bindings, unknown
completeness, a null observed-fact count, and non-admissible negative evidence.
Ordinary unsupported callable aliases retain their existing unknown rows.

These are OBSERVER correctness repairs within the existing import and Python
binding owners. No parser, resolver, schema, cache, numeric limit or external
dependency traversal is added. Whole-source mutation qualification remains
conservative: a possible later write does not prove that a previously captured
runtime binding changed.

### Follow-up evidence and validation

The [extension manifest](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-fixes/extension-validation.json)
contains exact fixture bytes, before/after call projections, source hashes,
commands, independent review and the initial head's native CI record. The
[test output](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-fixes/extension-test-output.txt)
retains all three failing regression stages and the combined successful runs.

| Check | Result |
| --- | --- |
| New import/re-export regressions before repair | 10 failed, 16 passed |
| New mutation-bound regressions before repair | 13 failed, 8 passed |
| Subsequent namespace-bound reproduction before its repair | 4 failed, 11 passed; 21 other cases deselected |
| Combined candidate behavior ring | 352 passed; the same 3 local Unix-socket nodes explicitly deselected |
| Python binding, namespace, field, transport and verification consumers | 607 passed; 5 version-dependent grammar cases skipped on Python 3.11 |
| Architecture and documentation ring | 92 passed |
| Canonical preflight, source compilation, ty and Pyright | Passed |

The extension adds **62 regression cases** (26 import/witness cases and 36
mutation/namespace-bound cases), bringing this PR to **140 new cases**. Every
previously tracked test file is unchanged by the extension. The final source
archive replay and its Python 3.12 grammar checks are recorded in the PR
description after packaging this note. Four of the five grammar cases require
Python 3.12; the type-parameter-default case requires Python 3.13. The existing
unavailable-grammar fallback runs on Python 3.11 and is skipped on Python 3.12.

All 16 original import-write fixtures now give their expected results. Seven
previous false exact resolutions withdraw; the unaffected and already-uncertain
controls retain their intended meaning. The
[new self-profile](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-fixes/extension-self-profile.json)
still follows the public facade into its implementation: 30 context lines,
two symbols, two files and zero external/unindexed outgoing calls. It was
captured before adding this extension note and evidence.

The independent projection audit compared all 1,459 tracked path spellings and
545 ownership controls against both original implementations, with zero
differences and no mapping-input changes. Its result is **NO_CHANGE**. The
decorated-callable control also supports retaining the current uncertainty;
NP-3's structural-locality qualification remains **OPEN**.

All seven native CI checks on the initial head completed successfully, including
the four full pytest shards and qualification convergence. That result belongs
to the initial commit only; checks for the extended head appear on the PR.
The overlapping coverage, continuation and standalone packaging proposals in
PRs #543, #544 and #545 remain outside this extension.

## Initial changes and responsibility decisions

| Finding | Implemented change | Classification and retained boundary |
| --- | --- | --- |
| NP-1 | Qualify a preceding, unconditional function-local `from` import through the existing import owner; use it for forward calls and reverse caller nominations. | REFACTOR INTERNALLY. Existing Python scope, import and member-write evidence retain authority. |
| NP-2 | Display an overlap group's shared terms or setting key and explicit displayed/observed site counts. | KEEP COHESIVE. Terminal projection only; native packet contents and identities are unchanged by rendering. |
| NP-3 | Share the ordered impact-role mapping as `change_relationship_projection.change_impact_roles`. | REFACTOR INTERNALLY. Each accumulator retains its visibility, graph, verification and path-selection responsibilities. |
| NP-4 | Share the supplied four-field ownership summary as `freshness_map.project_ownership_summary`. | REFACTOR INTERNALLY. Freshness and cross-repository packet composition remain separate owners. |
| NP-5 | Count physical lines through the existing LF/CRLF/CR source-line owner. | KEEP COHESIVE. Byte counts retain their original meaning. |
| NP-6 | Document root → production → subsystem → explicit-target inspection, separate bounds, and the meaning of related test files. | KEEP COHESIVE. No new selection, sufficiency or refactoring policy is added. |

No production module, parallel resolver, persistent cache or execution authority
is introduced. The two projection rules each decrease from two implementations
to one, with their normalized statement bodies preserved. The four projection
modules have a net reduction of 32 lines; this is a maintenance observation,
not a performance claim.

## Dogfood result on Hashmarks itself

The same explicit public facade now reaches its implementation:

| `RepositoryStructure.navigation_profile` | Released 0.37.0 | Candidate |
| --- | ---: | ---: |
| Context lines | 14 | 30 |
| Symbols | 1 | 2 |
| Files | 1 | 2 |
| External or unindexed outgoing calls | 1 | 0 |

The implementation function also gains the facade as one exact caller. The
[candidate packet](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-fixes/navigation-public-after.json)
retains the observed repository/source identities, dimensions and bounds. It was
captured before the incoming documentation and this qualification report were
added; the
[source/test hashes](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-fixes/validation.json) bind the
measured implementation. The release-side packets remain in PR #541.

This is improved repository-edge recall. Context size is not an effort score,
and the related-test counts are not coverage or sufficiency claims. Other
unresolved caller candidates remain visible.

### Local-import authority controls

The new tests cover relative and absolute imports, renamed imports, re-exports,
multiline statements, and synchronous/asynchronous functions. Calls remain
non-exact for conflicting or conditional imports, shadowing, reassignment,
deletion, closures, global/nonlocal declarations, unavailable targets, cycles,
and calls before or on the import line.

Caller-side writes to an imported member also preserve uncertainty, including
writes to a defining member behind a re-export. Writes to an unrelated sibling
member do not invalidate the qualified call. Reverse discovery retains its
occurrence bound before deduplication and reports incomplete observations when
the underlying binding facts are unavailable. These cases exposed defects in
intermediate candidates and now have passing regressions.

## Projection preservation and locality limits

The [complete before/after observations](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-fixes/projection-observations.json)
retain the nine-file fixture and four public packets: relationship impact, task
impact, freshness map and cross-repository evidence. All four canonical JSON
hashes match, including packet identities; no fields were scrubbed. New tests
also cover nonexclusive role order, missing paths, arbitrary mappings, absent
versus null fields, ambiguous ownership, and field order.

The [locality comparison](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-fixes/projection-locality.json)
uses one fixed observer on corresponding declarations in eight exact source
files. Both sides use depth 2, a 1,024-call bound and a 1,024-reference bound.
This limited source scope is explicit; it does not prove complete callers across
the repository.

- **NP-4:** zero unresolved outgoing repository calls before and after within
  that scope. The shared summary has two exact observed callers and no uncertain
  caller candidates there.
- **NP-3: qualification OPEN.** Each original role mapper and the shared mapper
  retains one unresolved call to `classify_repository_path`. Its `@lru_cache`
  decorator prevents the current observer from proving that the authored
  declaration is the runtime callable. Search bounds are complete, but semantic
  uncertainty remains. The change does not special-case the decorator or reduce
  navigation depth to manufacture closure.

The matching behavior evidence supports reviewing the consolidation. It does
not close the repository's complete structural-locality requirement for NP-3.

## Validation

The [validation manifest](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-fixes/validation.json)
records exact commands, file hashes, runtime versions and exclusions. The
[retained output](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-fixes/validation-output.txt)
includes the unsuccessful baseline service tests as well as successful checks.

| Check | Result |
| --- | --- |
| Unchanged release-source baseline | 212 passed; 3 failed because this host rejected AF_UNIX socket creation |
| Combined candidate behavior ring | 290 passed; those same 3 service nodes explicitly deselected |
| Architecture and documentation ring | 92 passed |
| Import-authority and negative-evidence ring | 178 passed; 1 existing Python-version-conditional skip |
| New regression cases included in the candidate ring | 78: 45 imports, 20 projections, 10 line metrics, 3 table cases |
| `make agent-preflight` | Passed; canonical Ruff 0.16.8, zero complexity findings and no oversized production files |
| Source `compileall` | Passed |
| `make typecheck` | Passed; ty and Pyright, zero Pyright errors/warnings |

The four original direct-owner test files for the projection changes remain
byte-for-byte unchanged and were replayed in the candidate ring. The navigation
profile test file gains the newline cases; the other new cases live in three
new test files. The dependency lock, package version and packaging transform are
unchanged.

The PR description records the deterministic source tree/ZIP identity and the
focused replay from an independent extraction after packaging this note.
The local rings do not replace the complete native suite. The three service
tests still require an environment that permits Unix sockets; no test or product
behavior was changed to conceal that host limitation.

For table presentation, the retained
[production table](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-fixes/production-table-after.txt)
renders the frozen release packet with the new formatter. Group terms and keys
remain escaped for terminal display, and omitted site counts are explicit.

## Scope held steady

Other matches from the findings PR remain separate: identity helpers with
different serialization contracts, wrappers that already share an owner,
constructors with different responsibilities, and repeated settings with
different consumers. Parameter annotations alone still do not establish a
runtime receiver. This PR implements the admitted fixes without broadening
those claims.
