# Navigation profile coverage qualifications

> This records the candidate measured in [#545](https://github.com/Hugloss/Hashmarks/pull/545).
> Consult the [current navigation contract](../reference/STRUCTURAL_LOCALITY.md#navigation-profiles)
> for the integrated fields, presentation and bounds. Historical receipts describe
> their recorded inputs only.

Date: 2026-12-13. Scope: the H1/H2 coverage defects found while using the
v0.37.0 release on `learning-app`. This is a bounded implementation candidate,
not a release qualification or a claim of complete relationship analysis.

## Observed problem and repair

The released profile could show JavaScript declaration spans alongside zero
call/caller counts without explaining that its indexed call analysis was
unavailable for that language. A missing native parser could also make a scope
appear empty, or disappear behind successfully selected Python declarations.

The candidate retains the v1 numerical fields and adds two qualifications:

| Observation | Candidate behavior |
| --- | --- |
| Indexed call/caller analysis | Each target declares its language and analysis availability. Python observations remain incomplete; other current indexed languages report unavailable/unknown analysis. |
| Related verification files | Existing indexed callers and bounded impact associations remain visible, qualified as incomplete. Positive ESM and retained native file relationships are preserved. |
| Parser exclusions | The synchronized index supplies source-visible scope counts and grouped parser diagnostics before the target limit. Explicit selection covers its distinct target files. |
| Presentation | The terminal distinguishes unqualified zero call counts with `?`; JSON, MCP and evidence presentations retain the producer qualifications. |

Diagnostics show at most eight language/reason groups and 160 characters per
reason. Total exclusions and omitted groups remain explicit. Denied and
outline-only members do not contribute. A file with no parser diagnostic is
not automatically described as successfully structurally parsed.

**Ownership: OBSERVER.** Existing repository structure, relationship, index
query and presentation owners describe capability and incomplete evidence.
The change adds no parser fallback, inferred relationship, setup action,
execution policy or test-result authority. Negative evidence stays inadmissible.

The [reference contract](../reference/STRUCTURAL_LOCALITY.md#parser-and-relationship-coverage)
documents the fields and their interpretation.

## Consumer replay

The consumer source was frozen at commit
`381cfae99a311515d994c5837f9ee35c1436c1ef`, tree
`5420f02892826d38db5f536252aca7ddadaad4be`. Its original release observations
are retained in [learning-app PR #611](https://github.com/Hugloss/learning-app/pull/611),
which requires access to that repository. Private source, symbol names and raw
consumer packets are not copied into this public qualification note.

Candidate source was loaded into the same Python 3.12.16 bare/syntax runtime
environments used for the released-wheel observations. The syntax environment
used tree-sitter-language-pack 0.13.0 and tree-sitter 0.27.0. All runs were
restricted to two CPUs. No timing or speedup claim is made.

| Frozen consumer observation | Released v0.37.0 | Candidate |
| --- | --- | --- |
| Bare runtime, whole repository | 119 eligible callables; parser exclusions absent from profile | Same 119 eligible; 394 JavaScript parser exclusions among 583 source-visible indexed files |
| Bare runtime, application source scope | Zero eligible callables; unexplained empty result | Same zero eligible; all 36 indexed source files qualified as native syntax unavailable |
| Syntax runtime, whole repository | 3,152 eligible callables | Same 3,152 eligible; zero parser exclusions |
| Syntax runtime, application source scope | 368 eligible callables | Same 368 eligible; zero parser exclusions |

All **11** recorded native profiles replayed successfully: two bare-runtime
profiles, six syntax-enabled automatic scopes, one smaller target limit and two
explicit selections. Across **43 selected target rows**, the candidate preserved
selection, source identity, line span, file size, numerical dimensions, related
test paths and omitted-path counts. Summary, traversal bounds and requested
overlap observations also matched. New fields participate in the profile's
existing evidence identity; the candidate does not reuse the old packet identity.

## Focused regression evidence

The public regressions use small neutral repositories. They cover unavailable
syntax, malformed syntax, empty parsed source, literal scope boundaries,
visibility, explicit-file deduplication, supported Python zero/positive counts,
CommonJS limitations, positive ESM and retained native TypeScript associations,
parser recovery, bounded diagnostic groups, terminal escaping and presentation
source references. The TypeScript fixture uses the existing bounded compiler
API specimen through Node; it does not install an external corpus.

The following batches passed under Python 3.11.18 with the committed dependency
lock, restricted to two CPUs:

```bash
taskset -c 0,1 .venv/bin/python -m pytest -q \
  tests/test_navigation_profile.py \
  tests/test_navigation_profile_selection.py \
  tests/test_navigation_overlap.py \
  tests/test_navigation_profile_coverage.py \
  tests/test_navigation_profile_presentation.py \
  tests/test_mcp_native_interop.py::test_mcp_navigation_profile_preserves_selection_and_native_response
# 55 passed

taskset -c 0,1 .venv/bin/python -m pytest -q \
  tests/test_evidence_presentation_contract.py \
  tests/test_operation_contract.py \
  tests/test_structural_locality.py \
  tests/test_source_syntax_consumers.py \
  tests/test_ecmascript_index_ssot.py
# 160 passed
```

## Remaining work

The candidate exposes the gaps accurately; it does not implement ECMAScript
call/caller resolution or CommonJS `require()` association. Related test files
remain structural evidence, with incomplete import/graph coverage. Separate
work can extend those existing semantic owners while keeping these qualifiers
honest. Local Python import resolution, physical line counting, overlap-table
detail and standalone syntax packaging remain separate changes described in
the other dogfood findings. No application refactor or full-suite/release
qualification is claimed by this candidate.
