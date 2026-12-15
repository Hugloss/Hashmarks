# Classification method observations

## Question and scope

This source qualification asks whether navigation overlap can provide useful
inspection leads when several domain consumers contain related implementations.
It does not grade an agent, select a generic owner, or establish that a method
should be extracted. Consumer contracts and refactoring decisions remain with
the external reviewer.

The frozen dogfood corpus was classification-engine commit
`3522a0955a3c06686ed304dc981e91576dfed3ab`, tree
`71cc2a9fe4fd1f0c79c1665451a4d6bac807ca9a`. The existing observer baseline was
Hashmarks commit `55ed2be1cba4a334d61e6b61c865716d9c854387`.
Repository identity for the observed corpus was
`sha256:630d2bbabeca1e8ad14980c08e6b52eaea5e5ed15a3cc3d488aca60f8b60a67f`.

The corpus contains 620 Python files. Hashmarks admitted syntax for 616;
four existing test files had parse failures. The observations below include
tests. Source bodies, literal values, and detailed private-corpus locators are
not copied into this public qualification note. Synthetic fixtures in
`tests/test_navigation_reuse_evidence.py` reproduce the new contracts publicly.

## Observed changes

All three observations use the same frozen source bytes. The candidate numbers
below refer to the original observer at `47d65aa`. Subsequent corrections to
binding positions, shape exclusions and indexed locations are covered by
repository fixtures. Fresh-main remeasurement is recorded separately below.
The sample is ordered by eligible file path. Group counts describe bounded
syntax observations. They establish neither accepted refactorings nor the
total amount of duplication in the repository.

| Observer and explicit scope | Files observed | More eligible files | Exact body groups | Normalized body-shape groups |
| --- | ---: | --- | ---: | ---: |
| Baseline, default bound 256 | 256 | Yes | 1 | Unavailable |
| Candidate, default bound 256 | 256 | Yes | 9 | 11 |
| Candidate, requested bound 1024 | 616 | No | 38 | 51 |

The comparison at 256 files separates the new evidence from the effect of
expanding file coverage. The increase to 616 files is not an algorithmic
accuracy improvement. There were no source-policy or byte-read skips within
those selected eligible samples. The unchanged body bound excluded 120 bodies
in the 256-file sample and 143 in the expanded sample. Other shape exclusions,
including trivial bodies and unsupported nested binding scopes, remain explicit
in the output. `negative_evidence_admissible` remains false.

The new evidence exposes renamed callback-failure boundaries and duplicate-key
builders, including different fixed error messages. Exact body observations
also expose substantial one-return identity predicates previously excluded by
the two-statement minimum. Qualified body locations can feed the existing
locality query for inspection of enclosing classes, nested functions and
consumer relationships. The consumer must still resolve ambiguous declarations.

Manual review also found related mathematical procedures whose probability
floors, weighting caps, tie rules or denominators differ. Such relationships
may not have matching body shapes. Similarity is not necessary or sufficient
for a shared implementation, so this observation supplements source and
call-relationship inspection rather than replacing them.

## Reproduction

Against an authorized checkout of the frozen corpus, compare the ordinary
sample and an explicitly expanded sample:

```bash
hashmarks --workspace /path/to/corpus navigation-profile --overlap --limit 1
hashmarks --workspace /path/to/corpus navigation-profile --overlap --overlap-file-limit 1024 --limit 1
```

The overlap group and site cursors page the selected sample. They do not scan
later files. Keep the same file bound when following a cursor. Changing source
or observation bounds invalidates the cursor. `--limit` bounds the ordinary
navigation targets, not the overlap file sample.

For inspection, pass the site's `target` to `structure.locality` when available.
Otherwise retain its path and line as a syntax location. Default-parameter overlap and source reads remain
separate evidence when a body group does not cover signatures or decorators.

## Contract and validation

The canonical source observer and Python AST owner admit the input. The new
helper consumes that admitted AST without parsing, evaluating or mutating it.
It preserves operators, control flow, member names, call keyword names and
free-name spelling. The identifier-and-literal mode consistently renames
parameters and supported local bindings, and normalizes selected scalar literal
values by type. Unsupported binding scopes withhold that mode while retaining
eligible exact evidence. The resweep below adds a narrower literal-only mode
for comprehension-bearing bodies.
Private comparison fingerprints never appear in a group record.

Every normalized group reports identifier and literal variation plus
`semantic_equivalence: not-established`. The default file bound remains 256;
an explicit bound can be 1 through 4096. The 8 MiB source and 512-node body
bounds remain unchanged. Configuration participates in observation identities
and continuation validation across Python, CLI and MCP surfaces.

The focused navigation/locality/API ring passed 736 tests. A separate observer,
ownership and product-boundary ring passed 98 tests. These results qualify the
changed repository-evidence contracts; they are not a full-suite result for
the external corpus or evidence of improved classification accuracy. Final
candidate checks and extracted-source smoke results are recorded in the PR.

The consumer-side audit and any shared-method extraction belong in the
classification-engine change. Hashmarks retains only the observation capability
and its bounded-source qualification.

## Resweep from merged main

The next sweep starts from Hashmarks main
`c24a94b2c7c80ff8866684c06a644b3d8da1772d`, after the earlier method-observation
change and subsequent location/binding corrections were merged. The primary
corpus is still classification-engine `3522a0955a3c06686ed304dc981e91576dfed3ab`.
Keeping those source bytes fixed separates observer changes from consumer edits.
The [aggregate receipt](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/classification-resweep-20261214/receipt.json)
retains source identities, measured counts, scope and limitations without private
corpus paths or source bodies.

### Retained observations and inspection targets

Fresh main remeasured the original 9 exact / 11 shape groups at the default
256-file bound, and 38 exact / 51 shape groups at the explicit 1024-file bound
(616 admitted files). The expanded sample retained 143 node-limit, 751 trivial,
and 2022 unsupported-scope exclusions. There were no source-policy or byte-read
skips. Four existing test files still failed parsing under both Python 3.11 and
3.12; the sweep does not claim complete syntax coverage of all 620 Python files.

All seven retained review cases were found again: callback error containment,
duplicate-key builders, substantial one-return predicates, owned mapping
iteration, nested union-find helpers, immutable setters, and thin prediction
adapters. These include cases that require consumer-specific policy and cases
where an existing thin adapter is desirable; their detection is not approval
to extract them. All 19 distinct returned sites had observer-produced inspection
targets. Three earlier nonmatching controls were not requalified for absence
by this preview replay, and no precision or recall estimate is implied.

A separate target-availability pass inspected 6228 declarations in the 616
admitted files, including 65 decorated declarations. No missing safe target
was observed in that corpus. Six locality round trips through the public API
covered decorated methods, properties, a nested helper, a repeated conditional declaration, and a
property setter; each returned the exact indexed occurrence supplied by the
observer. This is coverage of that corpus, not a guarantee that every possible
Python declaration has a lossless selector.

The shared-callback consumer change was checked as a separate source cohort at
`09a70179b913e0a0959a99fd60613e01dbf3b381`. Its three thin wrappers retained
forwarding-only evidence and exact calls to the shared helper. The helper had
five exact indexed callers: three production consumers and two tests. Its
dynamic callback and external exception constructor remained unindexed; the
observer did not invent repository owners for them. That consumer cohort is
not included in the frozen-main overlap counts above.

### Original comprehension gap

Fresh main withheld all normalized evidence from a body containing a
comprehension or generator expression. Consequently, two otherwise identical
generator-based validators could be missed when their fixed error-message
literals differed. They did not match exactly, and the normalized observation
reported `unsupported-scope`.

An exploratory review of 900 non-test definitions found 263 bodies whose only
unsupported binding construct was a comprehension or generator. Literal-only
comparison exposed two additional cross-file production families: a pair of
digest validators with different fixed messages and four key-admission helpers
with different numeric caps. These are inspection leads; the differing policy
values still require an explicit consumer contract.

The new `literal-normalized` mode keeps each identifier as stored by the
Python parser and retains the body AST structure. It compares the existing scalar literal categories
without renaming parameters, local variables, comprehension targets or free
names. A renamed comprehension variable therefore remains a nonmatch. The
other unsupported scopes, duplicate-parameter checks, template-string handling,
parameter limit and 512-node body bound retain their existing handling. The
mode participates in the private comparison identity and the emitted group,
and every group still reports `semantic_equivalence: not-established`.

The initial replay at `250f180` used the same corpus and a two-CPU affinity.

| Scope | Fresh-main exact groups | Candidate exact groups | Fresh-main shape groups | Candidate shape groups |
| --- | ---: | ---: | ---: | ---: |
| Default, 256 files | 9 | 9 | 11 | 12 |
| Explicit 1024, 616 admitted files | 38 | 38 | 51 | 54 |

All 54 candidate shape groups were paged: 51 use the original normalization
and three use the new literal-only mode. The two production families above
returned all six sites, with usable inspection targets and visible literal
differences. The third group contains four prediction test doubles across two
test files; it is not an additional production extraction candidate. The
expanded unsupported-scope count fell from 2022 to 1298, while the 143 node-limit
and 751 trivial-body exclusions stayed unchanged.

All seven retained cases and their 19 sites matched again. The 16 saved
fresh-main shape previews also retained their returned membership and counts;
14 were complete groups and two were bounded previews. This comparison does
not assert that every membership in all 51 baseline groups was requalified.
The 16 saved exact-group previews also retained their returned membership and counts.
Runtime source hashes were stable throughout the candidate replay. Source
policy skips, byte skips and `negative_evidence_admissible=false` were unchanged.

Public synthetic fixtures cover all four comprehension forms, nested and async
comprehensions, assignment expressions, literal privacy, identifier and operator
differences, inspection targets, group/site continuations and source-edit cursor
invalidation. An independent review changed 47 individual identifier fields;
all remained distinct. Its 53 exact-key comparisons against fresh main matched,
including changed literals and excluded scopes. Neither review nor tests execute
the observed corpus code.

### Historical pagination cost

Before the navigation reuse changes, an expanded overlap continuation repeated
the observation of the selected sample. On the frozen corpus, individual requests took
13.57 and 15.62 wall seconds with a two-CPU affinity under shared-host scheduling.
A separate instrumented request confirmed repeated work across 616 files and
6228 body observations; the overlap scan dominated, followed by detailed target
inspection. The instrumented duration is not an ordinary latency measurement.

The [wide preview](NAVIGATION_OVERLAP_PREVIEW_ECONOMICS_20261214.md) and
[source-bound reuse](NAVIGATION_OVERLAP_REUSE_ECONOMICS_20261214.md) work
subsequently changed this path. The earlier timings describe the original
observer only.

### Original resweep validation

The candidate passed 748 tests in the bounded navigation, locality, ownership,
product-boundary and documentation ring; two tests for newer Python syntax were
skipped under Python 3.11.18. Full Ruff checks, `ty`, `pyright`, and source
`compileall` also passed. Extracted-source smoke and final candidate identity
are recorded in the PR. These are Hashmarks observation-contract checks, not
classification accuracy results or a full classification-engine test run.

## Post-review comparison

The [paired replay](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/classification-resweep-20261214/post-review.json)
uses the original frozen corpus. It follows every group and site cursor for
both body families under the same file bound. Within each mode, it compares
the ordered site records, including inspection targets, and all group facts
after removing pagination handles. The public receipt retains only aggregates.

The expanded replay compares the original baseline `c24a94b` and PR head
`250f180` with the integration base `213aaad` and the updated observer.
Both baselines produced the same groups. Both candidates also agreed. The
256-file comparison uses the integration base and the updated observer.

| File bound | Admitted files observed | Exact groups retained | Ordinary shape groups retained | Additional literal-only groups |
| --- | ---: | ---: | ---: | ---: |
| 256 | 256 | 9 of 9 | 11 of 11 | 1 |
| 1024 | 616 | 38 of 38 | 51 of 51 | 3 |

At the expanded bound the exact groups retained 111 sites and the ordinary
shape groups retained 166. The three literal-only groups added ten sites.
Every site carried an inspection target. On the integrated observer the
default and wide previews returned identical groups, ordering, site records
and variation fields in 27 and 6 requests respectively. These counts cover
both body families together and do not measure elapsed time.

The integration keeps the single traversal of bounded body nodes and the
existing group collector. A regression test edits a cached response's bounds,
scanned paths, exclusions, skip reasons and sites. Repeating the request and
continuing with the original cursor now preserve the source observation in
both preview modes. The four original parse failures and the limits on
absence and semantic equivalence still apply.
