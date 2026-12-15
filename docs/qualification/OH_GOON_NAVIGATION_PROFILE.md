# Oh-Goon dogfood of navigation-profile

> The original report below describes the frozen v0.37.0 observations.
> [Integration PR #546](https://github.com/Hugloss/Hashmarks/pull/546) implemented
> H1–H6, and [Oh-Goon #286](https://github.com/oh-goon/oh-goon/pull/286) implemented
> O1–O3. [PR #543](https://github.com/Hugloss/Hashmarks/pull/543) retains the
> current findings record. The source candidate below continues that record;
> it does not change the already published v0.37.0 artifacts.

## Renewed sweep after the consolidated fixes

This continuation starts from merged [PR #551](https://github.com/Hugloss/Hashmarks/pull/551),
Hashmarks source `c54e29338ea195a531f407b51d72753c3f72cf00`. It keeps the original
Oh-Goon corpus `9dd7f9a1de0ee29f3f9f324cc4eb3ef5c704f025` for comparison and also
admits current Oh-Goon `3594bda5f7c60ba2f4f357c217efd9dfb5dbf9dd`, the merged
consumer fix from PR #286. The latest published Hashmarks release checked for
this sweep remains v0.37.0; the improved source and these further repairs are
source candidates, not replacements for the published wheel or standalone.

### Two further observer defects

| Finding | Reproduction on merged main | Repair |
| --- | --- | --- |
| H16 — forwarding evidence can mix source revisions | After canonical source admission, change `def owner(): return 1` into `def owner(): return helper()`. Both locality and navigation-profile retained the old identity and zero indexed calls but reported forwarding from the changed file. Unavailable canonical bytes could likewise acquire a known forwarding fact from a live-path reread. | Classify forwarding from the Python AST of the bytes already admitted for measurement. Retain the tree in existing per-read reuse; missing or unparseable admitted source remains unknown. |
| H17 — computed method keys use the wrong lexical scope | Object/class method parameters incorrectly shadowed loader calls in the computed key. Conversely, a key assignment or direct `eval` could fail to qualify the enclosing loader, manufacturing a CommonJS dependency/test association. | Assign the computed key to its enclosing scope in the existing native binding interpreter. Parameters and method bodies retain their function scope. Advance the interpreter signature from v7 to v8 so old indexed relationships are requalified. |

These are generic fixtures exposed while extending the dogfood controls; they
are not claims that these exact patterns occur in Oh-Goon. Both repairs are
**OBSERVER / KEEP COHESIVE** changes in the existing measurement and binding
owners. No new graph, persistent cache, execution authority or syntax fallback
is introduced.

For H16, the raced observation now consistently describes the admitted older
source. A subsequent normal observation advances the generation and reports
the new source and helper call. The repair adds no source read; multiple profile
targets in the same file share its measurement read and parsed tree. Other
locality subsystems keep their existing read contracts; this does not establish
an additional atomic-snapshot guarantee for every relationship observation.

For H17, these two valid CommonJS specimens require different evidence:

```javascript
const other = () => 'owner';
const object = { [require = other] (require) {} };
require('../src/owner.cjs'); // enclosing loader was written: unknown
```

```javascript
const object = { [require('../src/owner.cjs')] (require) {} };
// the method parameter does not shadow its computed key
```

Thirteen public before/after specimens withdrew four false associations,
restored two valid associations and preserved seven controls. Six independent
Node specimens corroborated their module-load behavior. Nine additional review
probes preserved nested-function/class scopes, getters, static generators and
parameter-default boundaries. The production result remains bounded lexical
evidence: it does not prove execution, successful evaluation or complete loader
semantics, and JavaScript exact call analysis stays unavailable.

The [validation manifest](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/oh-goon-resweep-20261213/validation.json)
links the retained native packets, failed and successful regression output,
fixture drivers, independent review controls and source-archive proof.

| Qualification | Observed result |
| --- | --- |
| Earlier source boundaries before these repairs | 301 checks passed across span/cache/parser, selection/continuation/interface and frontend relationship rings |
| New final regression cases on merged main | 31 failed, 15 passed across the two defects |
| Same new cases after repair | 46 passed |
| Combined candidate source ring | 294 passed, including all 46 new cases |
| Source-installed CLI/native-range validator ring | 88 passed |
| Independent source-ZIP extraction | 126 passed; 1,549 tracked blobs verified and all 1,020 Python source/test blobs match the candidate |
| Integration with subsequently merged PRs #553/#554 | 182 passed, including the 46 new cases and 136 checks for the merged boundaries |
| Canonical hygiene | Configured Ruff formatting/lint, zero complexity debt and no oversized production files |
| Static checks | One source compileall; Pyright and ty passed on the six changed production/test modules |

All executed test and corpus processes were restricted to CPUs 0 and 1. The
source tests used locked Python 3.11.18. Corpus qualification uses Python 3.12,
matching Oh-Goon's declared minimum. The initial Python 3.11 corpus attempt is
retained as diagnostic evidence; its parser coverage must not be attributed
solely to a Hashmarks implementation change. Historical comparison evidence
used Python 3.14.10. Timings across these environments or cache states are not
speed comparisons.

An initial installed-console check correctly rejected a mixed environment:
the test process loaded the candidate while the console script still loaded
the baseline. Materializing the same committed dependency lock against the
candidate produced the passing 88-case run without a production change. A
preliminary native fixture collection also contained three strict-class
`eval`-parameter examples rejected by JavaScript; they were removed before
the final 39-case ECMAScript comparison. Both intermediate results remain in
the evidence rather than contributing to the final pass counts.

This is the persistent source-candidate validation tier. The ZIP is one
deterministic implementation snapshot; later report/receipt additions do not
change its verified production or test blobs. No standalone rebuild or release
publication is claimed. Read-only patch checks against concurrent PR #553 at
`09600cc030741e7ed097e5171cf33fcc0aefdad1` and PR #554 at
`662cfce130d2f203cbeb74fa59dc9eb48ffb5c05` both passed. Their production owners
are disjoint from this repair; that check does not claim combined execution.

Both PRs subsequently merged. A separate local integration at main
`2d02c355576f02002729721fa90f7aac681c66e4`, plus exactly the eight-file source
repair, produced tree `c7d12b8b4b58a03065384fe3b0b55476c1f560f5` and passed all
182 focused tests. The [integration receipt](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/oh-goon-resweep-20261213/main-integration-receipt.json)
records the imported source paths, unchanged combined tree and per-file test
counts. The frozen source-archive and corpus proofs keep their original pins.

An actual unchanged three-file index was reopened from interpreter v7 under v8:
generation 1 advanced to 2, all three native artifacts were reparsed, and the
incorrect `tests/write.test.cjs` relationship was replaced by the valid
`tests/key.test.cjs` relationship. A further warm reopen retained generation 2
with zero parses and three reused artifacts. Repository identity stayed equal.

### Repeated corpus observations

On the frozen Oh-Goon revision, the two earlier request sets retain identical
selected-source hashes and no changed fields across schema/version, repository
identity, bounds, coverage, selection, summary, full targets, negative-evidence
and execution fields. The historical producer used Python 3.14.10; this replay
uses 3.12.16, so this is observed retention without a timing comparison.

The [historical comparison](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/oh-goon-resweep-20261213/historical-comparison-312.json)
retains that earlier request evidence. The completed
[matched comparison](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/oh-goon-resweep-20261213/replay-comparison.json)
contains six main/candidate pairs: three requests on each of the two Oh-Goon
revisions, producing twelve raw profile packets. All six pairs have identical
selected-source hashes and zero semantic differences across full targets,
coverage, summary and overlap observations. Expected producer, parser,
measurement/evidence identities, index generation and overlap cursor binding
are enumerated separately from semantic changes; source identities are compared.
The candidate is source commit `5f03c6544c962c06d034354c46422426988652a9`,
tree `882038b7b800fb3b915e262e49ed44c2b5891f86`.

Both producers reported the following values for each request. Differences
between the frozen and current rows describe the changed consumer source.

| Oh-Goon revision | Request | Eligible / selected | Symbols | Files | Context lines | Related verifier files |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Frozen `9dd7f9a` | Frontend, limit 8 | 932 / 8 | 8 | 8 | 2,151 | 0 |
| Frozen `9dd7f9a` | Six exact backend targets | 6 / 6 | 25 | 11 | 1,303 | 442 |
| Frozen `9dd7f9a` | Hashmarks integration, limit 8 with overlap | 101 / 8 | 32 | 8 | 1,176 | 184 |
| Current `3594bda` | Frontend, limit 8 | 934 / 8 | 8 | 8 | 2,151 | 0 |
| Current `3594bda` | Six exact backend targets | 6 / 6 | 28 | 11 | 1,339 | 442 |
| Current `3594bda` | Hashmarks integration, limit 8 with overlap | 110 / 8 | 37 | 7 | 1,203 | 184 |

The actual v7-to-v8 upgrade of that frozen repository advanced generation 1 to 2,
reparsed 474 ECMAScript artifacts and reused 2,920 unaffected artifacts across
3,394 admitted members. It reported zero parse errors and preserved the
workspace fingerprint. Zero verifier paths in the frontend row is a bounded
observation with unavailable exact call analysis, not proof of absent tests.

After both frozen observations completed, the external harness used ordinary
Git to switch the same clean consumer worktree to `3594bda`. Each producer then
observed that source transition through normal CodeMap synchronization: both
parsed 106 artifacts, reused 3,288 and reported zero parse errors over 3,394
admitted members. Baseline generation advanced from 1 to 2; candidate generation
advanced from 2 to 3. The receipts retain clean source status before and after,
unchanged producer Python bytes and the native Git transition. No database
source identity or parser signature was rewritten by the harness.

The final corpus environment was Python 3.12.16 with the committed dependency
lock and CPU affinity `[0, 1]`. An initial candidate preparation stopped before
opening CodeMap because the copy helper rejected an empty `context-cas`
directory. Its failed preparation and successful ordinary directory-copy retry
are retained separately. Periodic `faulthandler` stack dumps in the logs are
diagnostics, not deadlines or failed profile observations.

The index economics are retained as a further measurement to investigate:
33,247,265 source bytes produced 826,632,688 workspace-map bytes in the baseline
build, with 3,862,975 lexical occurrences. After the parser upgrade the observed
map footprint was 935,183,320 bytes. These include different index/cache states;
they do not establish an implementation regression or a speed comparison.
Any representation change requires the existing frozen-corpus evidence-value
calibration before reducing persisted repository evidence.

### Retained consumer fixes and deliberate limitations

The current Oh-Goon source retains O1's live terminal Run owner, O2's exact
selected-symbol/source checks, and O3's shared prompt provenance validation.
Their source and test declarations are pinned in the evidence ledger; the
Oh-Goon test suite was not executed in this producer-focused sweep.

Automatic profiling still excludes unaddressable `::` and surrounding-whitespace
filenames before applying the selection bound, preserving valid siblings.
Interior spaces remain supported. Explicit unavailable profile locators fail;
these controls are **NO_CHANGE**, not a new locator redesign. Source-visible
search hits and addressable locality targets remain distinct capabilities.

Oh-Goon still pins the released v0.37.0 syntax-enabled wheel. Its inspected
consumer entry points use search/locality and do not yet explicitly expose the
new navigation-profile operation. Source-candidate dogfood therefore does not
prove consumer dependency adoption. Alias/compiler-resolution availability and
bounded relationship coverage remain disclosed limits; zero observed paths do
not establish absence.

## Continued implementation: source extents and import spellings

Further controls against PR #550 at
`56c59905a395cee1f5d8e44ba5dde00539b0e554` found four remaining observer gaps.
That baseline had passed both normal CI and Windows qualification. The controls
below extend the same PR; they are supplemental fixtures discovered during the
repair, not additional failures attributed to the frozen Oh-Goon checkout.

| Finding | Baseline observation | Candidate repair |
| --- | --- | --- |
| H12 — spans beyond observed source | A one-line helper with a configured-provider span `[1, 100]` yielded 100 context lines. A valid caller included it and yielded 101. A `[5, 8]` span yielded four lines although its source slice was empty. | Check raw root and callee spans against available revision-matched source bytes, using the existing source-coordinate convention and request-local file reuse. Reject impossible spans before accepting their measurements. |
| H13 — invalid overlap inspection sites | Six declarations with line-zero spans were excluded from automatic target selection but appeared as symbol-name overlap sites, including on a continuation page. | Qualify symbol inspection spans before projecting names. Count rejected symbol spans while retaining independently observed file names, Python bodies and defaults. |
| H14 — URL components treated as filesystem paths | An import of `../src/owner.mjs?variant/../decoy.mjs` associated its test with `decoy.mjs`; native Node loaded `owner.mjs`. Fragment and percent-encoded specimens also nominated incorrect files. | Withhold query, fragment and percent-bearing specifiers from the filesystem candidate fallback before normalization. Preserve the authored syntax fact and unresolved association instead of inventing URL resolution. |
| H15 — cached coordinates strengthened by decoding | Two identical source files received different qualification: the first retained provider coordinates `[3.5, 5.5]`, while cache reuse rounded the second to `[3, 5]`. Reopening retained the difference; a fresh index using that cache accepted both rounded spans. | Preserve serialized symbol coordinates when reading an artifact. Retire the earlier artifact identity so existing indexes cannot retain measurements derived through the rounding decoder. |

H12 closes a gap beyond the earlier positive-integer/order check. The configured
provider supplies the malformed coordinates in the counterexamples; this does
not establish that native parsers emit them. Python coordinates use universal
newlines, while native non-Python coordinates use physical LF rows. The displayed
FileLen keeps its existing physical-line convention. When the canonical source
read is unavailable, its length remains unknown; indexed spans do not acquire an
EOF proof from that unavailable observation.

H13 keeps symbol rejection separate from file-read failure. A malformed indexed
symbol does not erase valid syntax observations from the same source. Overlap
continuations remain bound to the same observation, provider and scope, and do
not increase file, byte or body limits. Omitted symbols do not establish absence.

The H14 controls include a native Node execution witness for the five incorrect
positive associations. Node's [ESM URL contract](https://nodejs.org/api/esm.html#urls)
also distinguishes URL components and percent encoding from filesystem paths.
Node is one runtime control, not a new authority for Hashmarks' advisory
directory-index candidates: a directory import rejected by Node remains a
preserved advisory control. Ordinary relative imports, escaped specifiers already
withheld by the syntax owner, and unresolved simple query suffixes are also
retained. The exact problematic spellings were not found in the frozen consumer's
searched frontend source.

H15 emerged from the combined H12–H14 regression run: 512 cases passed and one
fractional-overlap case failed because only one of two invalid symbols was
counted. The stored artifact still contained fractional coordinates; its decoder
changed them before the navigation qualification owner could inspect them.
The repair keeps cache transport separate from span qualification. The existing
artifact-key version is advanced, so an upgrade requires one fresh index pass;
the SQLite schema and cache ownership remain unchanged.

The [continuation validation record](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/navigation-profile-boundaries/round4/validation.json)
binds the changed source and regression files, baseline failures, controls and
validation scope. Its 49 new regression cases yield 27 failures and 22 passes on
the unchanged previous head; two failures additionally exercise the new callee
source-observation contract. These are case counts, not a count of defects.
The final combined source ring passes 617 cases, including parser/cache, locality,
profile, overlap, visibility, interface, standalone-contract and documentation
checks. Canonical Ruff, zero-debt checks, compilation, Ty and Pyright pass.

Final native replay removes the five false frontend associations and retains
four relationship controls. All six malformed-span root/callee/automatic probes
fail safely. The six-file overlap replay excludes and counts its six invalid
symbols on both pages while retaining every valid site and the cursor controls.
An actual old-source-to-candidate same-state upgrade repairs both cached
fractional spans, followed by a warm reopen with zero parses and two reuses.

This continuation uses the source-candidate validation tier. Source archive and
cross-PR integration receipts are recorded on PR #550 after export, keeping the
archive hash outside the content it hashes. Earlier H7–H11 observations and
standalone artifact receipts below remain historical evidence for their recorded
source hashes. The broad Oh-Goon measurements are not presented as a fresh replay
of this continuation.

## Implementation follow-up: source and qualification boundaries

Adversarial controls against integrated baseline
`38c8a6bc5f5d7bee17caa8d4680e892b313f38c0` exposed five additional gaps.
These are supplemental generic controls discovered while qualifying the
Oh-Goon workflow, not five newly observed failures in the frozen consumer.

| Finding | Baseline observation | Candidate repair |
| --- | --- | --- |
| H7 — overlap byte accounting | Two failed Python parses followed by a settings file returned 136 source bytes under a 62-byte bound. A skipped file lost its consumed-byte count. | Keep consumed bytes separate from skip reasons and charge every returned source buffer, including post-read exclusions. Rejections that return no bytes preserve the remaining allowance. |
| H8 — invalid measurement evidence | An explicitly selected custom-provider span `[3, 1]` produced negative context lines. A valid root with a `[5, 1]` callee produced `summary.context_lines=-2`. Partial declarations with a parse error could also contribute metrics. | Require current parsed source and positive ordered indexed coordinates for the root and every measured callee. Root permission checks precede qualification. Invalid measurements fail with a safe error instead of being dropped or clamped. |
| H9 — dot-prefixed bare imports | An import of `.owner` incorrectly nominated a repository file named `.owner.ts`, creating a related-test association. | Require a relative path spelling before generating local candidates. `./.owner.ts` retains its existing positive association. |
| H10 — repository-root directory imports | Relative `./` or `../` imports lost directory-index candidates when normalization reached the repository root. Nested directories worked. | Preserve root `index.*` candidates while retaining the existing suffix order, repository boundary, ambiguity and visibility qualifications. |
| H11 — standalone qualification mismatch | The release check accepted a real navigation packet after per-target capability fields were removed or overstated, or after the admitted inventory contradicted its observed declarations. | Check language and unavailable call analysis on every fixture target, plus all three admitted files and no exclusions. Existing aggregate language checks and additive observations remain intact. |

The [validation manifest](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/navigation-profile-boundaries/validation.json)
records exact source hashes, fixture observations, commands, failed baseline
controls, repaired controls and validation scope. Its adjacent transcripts retain
the unsuccessful stages. This is a bounded regression study, not a new benchmark
or repository-wide proof.

The target repair uses the existing generation-scoped metadata reads. Valid
custom-provider classes, methods and functions retain unknown capabilities.
Independent review also reproduced a fractional-callee bypass in the initial
repair: graph construction converted `[1.5, 2.5]` into integer coordinates
before validation. The final candidate qualifies each callee's raw indexed
coordinates. The failed intermediate control and its repair are retained.
The overlap repair retains the original byte limit, file limit and continuation
contract. Directory imports remain advisory file associations; they do not prove
the runtime module or exact JavaScript/TypeScript calls. The standalone check
qualifies its exact JS/TS/TSX fixture, without claiming general language coverage.

Frozen Oh-Goon uses bundler resolution, mixed type/value imports and multi-parent
relative imports. The exact H9/H10 defective spellings were not found in that
corpus. The controls retain the known CommonJS limitation, unavailable indexed
frontend call analysis and inadmissible negative evidence.

The historical unavailable-root byte probe is now rejected by H8 before overlap;
it must not be reported as a successful zero-byte profile. General structural
locality outside navigation-profile measurement remains outside this repair.
The separate Python mutation work in
[PR #548](https://github.com/Hugloss/Hashmarks/pull/548) retains its own review.

## Review outcome

Hashmarks **v0.37.0** is useful for locating concrete review candidates in
Oh-Goon. The overlap scan led to duplicated Run-terminal projection functions
and a negative test that exercises the inactive copies. Focused profiles also
made the distinction between large lifecycle owners and small, independently
reviewable responsibilities clearer.

The first improvement should be **coverage and capability disclosure in the
profile itself**. The published Linux executable returned zero frontend targets,
although 315 admitted TypeScript/TSX files lacked the optional syntax provider.
The same release wheel with the syntax extra found 932 eligible frontend
callables. Even that configuration has bounded relationship capabilities;
zero observed calls or related tests must not be read as their absence.

This is a findings and review proposal, with frozen observations. It changes no
production behavior, dependency pin, execution policy or certification claim.
Hashmarks proposals concern repository evidence. Oh-Goon proposals concern its
existing consumer and projection owners. Priorities below are human review
recommendations, not scores emitted by Hashmarks.

## Exact inputs and method

| Input | Observed value |
| --- | --- |
| Latest stable release checked | [Hashmarks v0.37.0](https://github.com/Hugloss/Hashmarks/releases/tag/v0.37.0), published 2026-12-13 at 12:24:25 UTC |
| Hashmarks source | [`be5e5b7f7444492bec6b0c5d6c38e167aade8e74`](https://github.com/Hugloss/Hashmarks/commit/be5e5b7f7444492bec6b0c5d6c38e167aade8e74) |
| Subject | [`oh-goon/oh-goon` at `9dd7f9a1de0ee29f3f9f324cc4eb3ef5c704f025`](https://github.com/oh-goon/oh-goon/tree/9dd7f9a1de0ee29f3f9f324cc4eb3ef5c704f025) |
| Linux standalone SHA-256 | `f3496b0e14b5b4b085fdee7b21fc5fa98f2d114661bf912c615421b4ee7d0929` |
| Released wheel SHA-256 | `f5d8e9fe1a764c7a7f454cf7457d5de6527bff842f5bf66d1cb5b34298a6a96b` |
| Reported producer version / implementation | `0.37.0` / `sha256:779090cc16481142145fd588a88023f710fe84e98c2a1543b67d0e8352b9dafb` |
| Observed repository identity | `sha256:de376e89659acf2674d4bd213300411bccc285e968df7741110481a4a8ecc4b5` |
| Execution host | Linux x86-64; measured repository commands restricted to CPU affinity `[0, 1]` |
| Wheel control | Python 3.12.16; `tree-sitter-language-pack==0.13.0`, `tree-sitter==0.27.0`; full package inventory retained |
| Oh-Goon dependency at the measured revision | `9dd7f9a1` pinned v0.36.6. The study ran v0.37.0 externally. |

Oh-Goon subsequently adopted the published v0.37.0 wheel in
[PR #285](https://github.com/oh-goon/oh-goon/pull/285). The observations below
describe the earlier checkout. Use that revision to reproduce the measurements.

The release assets' checksums matched the published metadata, and both installed
commands reported `hashmarks version 0.37.0`. Oh-Goon source remained unchanged.
Update checks were disabled. Standalone and wheel runs used separate derived
state directories outside the checkout; the workspace artifact cache was shared.
Each profile reported generation 1, current evidence from explicit synchronization,
`execution_effect=none`, and `negative_evidence_admissible=false`.

The [retained evidence](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/oh-goon-navigation-profile-v0.37.0.json) contains
complete native profile/outline JSON objects, the actual terminal table, command
receipts, stdout digests, selected CodeMap diagnostics, read-only inventory
queries, the wheel environment, and newline probe bytes. Only command host-path
prefixes are normalized to `${DOGFOOD_ROOT}`. Diagnostic excerpts are explicitly
labelled. This is a bounded observation set, not an added benchmark framework.

### Executed observations

Times are single wall-clock samples including startup and synchronization where
the command performs it. Different scopes and installation/cache states are
**not a speed comparison**.

| Evidence name | Selection | Eligible / selected | Call-limited rows | Wall time |
| --- | --- | ---: | ---: | ---: |
| `root-default` | Standalone, default whole-repository sample | 22,028 / 5 | 5 / 5 | 43.93 s |
| `backend-production` | `backend/src/oh_goon`, limit 8, overlap | 8,003 / 8 | 8 / 8 | 30.98 s |
| `integration-profile` | `backend/src/oh_goon/integrations/hashmarks`, limit 8, overlap | 101 / 8 | 0 / 8 | 13.61 s |
| `frontend-profile` | Standalone, `frontend/src`, limit 8, overlap | 0 / 0 | Not applicable | 4.59 s |
| `backend-selected` | Six exact integration/runtime/admission symbols | 6 / 6 | 0 / 6 | 15.28 s |
| `root-table` | Same default selection, terminal table | 22,028 / 5 | 5 / 5 | 11.60 s |
| `ledger-overlap` | Four exact terminal-projection symbols, overlap | 4 / 4 | 0 / 4 | 5.04 s |
| `wheel-frontend-profile` | Wheel with syntax, `frontend/src`, limit 8, overlap | 932 / 8 | 0 / 8 | 38.68 s |
| `wheel-frontend-selected` | Exact `SharedPlanPanel` and `CatalogFeature` | 2 / 2 | 0 / 2 | 4.05 s |

All nine profile invocations exited 0 with empty stderr. Two CodeMap status reads
and one frontend outline read also succeeded. Separate LF/CRLF/CR-only probes
were repeated against the published standalone. Successful commands establish
observed behavior, not completeness or product certification.

## Hashmarks improvements for review

### H1 — expose excluded source and relationship capabilities (priority 1)

**Observed capability and disclosure gap; no claim of an earlier-release regression.**

The standalone frontend packet reports `eligible_count=0`, `files_observed=0`,
`files_skipped=0`, and `more_files=false`. The corresponding CodeMap inventory
contains 342 frontend files, including **315 source-visible TypeScript/TSX files**
with `native-syntax-unavailable`. The other 27 are CSS/text. The status identifies
the cause as `tree-sitter-language-pack unavailable: ModuleNotFoundError`.
The outline of `SharedPlanPanel.tsx` independently returns source visibility,
an empty outline, and that parse-error reason.

The wheel control with the syntax extra produces **932 eligible callables**, and
the full repository's 474 unavailable-syntax records fall to zero. This confirms
that the standalone's empty frontend result was a capability limitation, not an
empty or denied source scope. Filtering unavailable members before computing
profile counters is consistent with the current indexed-callable contract, but
the resulting packet does not explain the missing scope.

There is a second capability distinction after parsing works. All eight automatic
frontend rows report one symbol, context equal to the selected declaration span,
and zero unresolved/external calls or related tests. The exact
`SharedPlanPanel` row spans **466 lines** and likewise reports zero related tests.
Its source contains hook/helper calls and a colocated test imports it through `@/`.
The current ECMAScript index intentionally admits module-import edges, while
Source call-site syntax remains unresolved. Native TypeScript resolution was
unavailable in this environment, so alias-based test relationships were not
established. `caller_reference_bound_complete=true` describes a bounded reference
query; it does not establish language-level call coverage.

**Proposal:** include scoped admitted/excluded counts with reasons, and separate
declaration, call, reference and verifier capability states in the profile and
table. Preserve unknown/unavailable and the existing negative-evidence restriction.
Do not invent edges or treat zero counts as absence. A table should explain why a
scope is empty without requiring a second status query.

**Acceptance:** the standalone frontend case names the 315 unavailable files;
the syntax-enabled case exposes declarations without claiming complete call/test
coverage; a genuinely empty scope remains distinguishable from unavailable,
denied, failed and truncated scope. Preserve exact identities and native
provider provenance.

Sources: [selection and overlap queries](https://github.com/Hugloss/Hashmarks/blob/be5e5b7f7444492bec6b0c5d6c38e167aade8e74/hashmarks/codemap/store_queries.py),
[native syntax provider](https://github.com/Hugloss/Hashmarks/blob/be5e5b7f7444492bec6b0c5d6c38e167aade8e74/hashmarks/codemap/providers.py),
[existing ECMAScript contract test](https://github.com/Hugloss/Hashmarks/blob/be5e5b7f7444492bec6b0c5d6c38e167aade8e74/tests/test_ecmascript_index_ssot.py),
[SharedPlanPanel test](https://github.com/oh-goon/oh-goon/blob/9dd7f9a1de0ee29f3f9f324cc4eb3ef5c704f025/frontend/src/features/league/components/SharedPlanPanel.agent.test.tsx).

### H2 — decide standalone syntax support and qualify the exact artifact (priority 2)

**Observed distribution capability gap; packaging support is a product decision.**

The Linux publish job materializes `--extra mcp`, while native syntax is a separate
optional dependency. Its standalone smoke uses Python/text, and the general
installed-artifact smoke accepts unavailable ECMAScript syntax. This explains why
the published executable can pass its existing smoke while this frontend
navigation use case is unavailable. The wheel with syntax is a working
declaration-discovery control.

**Proposal:** decide whether the standalone includes native parsing. If yes,
materialize and package its grammar/runtime data through the existing build owner,
then run a tiny TS/TSX declaration/profile smoke against the exact built binary.
If optional absence remains intentional, state that capability clearly in the
installed experience. H1 is useful under either decision.

**Acceptance:** exact-built-artifact TS/TSX smoke requires observed declarations
when syntax is advertised; it cannot pass solely on schema validity or an
unavailable result. Linux was executed here. The similar Windows recipe is source
evidence only; Windows behavior remains untested.

Sources: [publish workflow](https://github.com/Hugloss/Hashmarks/blob/be5e5b7f7444492bec6b0c5d6c38e167aade8e74/.github/workflows/publish.yml#L233-L263),
[standalone build owner](https://github.com/Hugloss/Hashmarks/blob/be5e5b7f7444492bec6b0c5d6c38e167aade8e74/scripts/standalone_build.py),
[installed smoke](https://github.com/Hugloss/Hashmarks/blob/be5e5b7f7444492bec6b0c5d6c38e167aade8e74/scripts/installed_artifact_smoke.py#L211-L222).

### H3 — make bounded samples easier to continue (priority 2)

**Observed usability limitation, already disclosed by native bounds.**

The default selected three integration tests, one architecture checker and
`CausalRunJournal.verify`. All five reached the fixed **64-call** bound; all eight
production-scope rows did too. The table correctly prints limit markers. These
are partial one-hop measurements and must not rank architectural quality.

The backend overlap scan observed the first **256 files**, reported `more_files`,
and skipped 25 over-size Python bodies. It observed 69 filename, 617 symbol-name,
four Python-body and 417 default groups, while previewing only eight groups per
family. The 13-file integration scope revealed a different, bounded subset.
The target limit does not expand the overlap scan.

**Proposal:** show an actionable drill-down using the exact selected targets and
existing `structural-locality` bounds; document source-scope examples prominently.
For overlap, expose the scanned path range and reasons for omissions, and consider
bounded group/site continuation. Keep deterministic scope and limits; do not
silently substitute a different sample or raise the caps without cost evidence.

**Acceptance:** a limited row gives a reproducible way to inspect the same target
more fully; omitted overlap groups/sites can be recovered within an explicit bound,
or the limitation and narrower supported scope are clear. A missing match still
does not establish absence.

### H4 — preserve why verification files are related (priority 2)

**Observed evidence-presentation opportunity, not a coverage claim.**

`CausalRunJournal.verify` reports **473 related files**, previews three alphabetical
paths and omits 470. Many small integration targets all report **182** related
files. The dormant ledger helpers report 78, while their live counterparts report
10. These totals combine file-level reverse impact at depth three with qualified
test callers. They do not measure branch coverage or test sufficiency.

**Proposal:** retain the union count and add per-path provenance such as file
impact versus exact symbol caller, with a bounded way to inspect the more direct
witnesses. Keep the two reasons when both apply. Do not select or execute tests
on the consumer's behalf.

**Acceptance:** callers and broader impact remain distinguishable; omitted paths,
reference bounds and unresolved callers survive presentation. No new field claims
that a related test covers the symbol.

Source: [verification-path composition](https://github.com/Hugloss/Hashmarks/blob/be5e5b7f7444492bec6b0c5d6c38e167aade8e74/hashmarks/codemap/structural_locality.py#L1516-L1528).

### H5 — make overlap candidates easier to disambiguate (priority 3)

**Observed false-positive control; the syntactic grouping itself is accurate.**

The integration scan groups `context: str | None = None` in
`dependencies.project_dependency_package` with the enum member
`HashmarksEvidenceKind.CONTEXT = "context"`, labelling different literals. It also
groups different `limit` parameters belonging to different operations. Neither
observation proves configuration drift.

**Proposal:** include syntactic declaration kind and enclosing qualified name
with each site, preserving the existing values-withheld policy. Parameter,
enum/class member and module assignment context would reduce unnecessary source
reads without pretending to infer semantic equivalence.

**Acceptance:** these examples remain inspectable candidates, with their
different roles visible; no automatic consolidation or conflict verdict appears.

### H6 — correct CR-only physical file line counts (priority 2)

**Reproduced generic correctness defect; not observed in the Oh-Goon corpus.**

Three equivalent Python fixtures produce a three-line declaration span. LF and
CRLF correctly report three file lines; CR-only reports **one file line**. The
standalone reproduced this twice, including an independent rerun.

`_file_metrics` counts LF bytes only, while Python declaration spans use universal
newlines. Thus `FileLen < Span` is possible for valid source. None of the 2,245
tracked Oh-Goon Python files contained a CR byte; this is a supplemental boundary
probe, not evidence of corrupted Oh-Goon metrics.

**Proposal and acceptance:** count physical lines using consistent newline
semantics, retaining byte identity. A focused regression should cover LF, CRLF,
CR-only, mixed newline conventions, empty source and a final unterminated line.
Reuse the existing source/newline owner where appropriate.

Source: [`_file_metrics`](https://github.com/Hugloss/Hashmarks/blob/be5e5b7f7444492bec6b0c5d6c38e167aade8e74/hashmarks/codemap/navigation_profile.py#L129-L138).

### Cost follow-up: measure repeated work before optimizing

The per-target loop computes locality and verifier evidence before deduplicating
nodes for its summary. Shared callees and multiple targets in one file can revisit
the same reverse-reference and file-impact work. This is a source-backed
optimization hypothesis, **not a measured speedup or demonstrated bottleneck**.
Profile a frozen set of shared-callee targets, count repeated work, and require
identical evidence and bounds before considering observation-local reuse. No
global cache or additional authority owner is proposed.

## Oh-Goon follow-ups identified by the dogfood

These are separate consumer review proposals. The named existing tests were
inspected, not executed. No automatic refactor follows from the profile.

### O1 — remove inactive terminal mappings and test the live owner

**Priority 1 follow-up; REFACTOR INTERNALLY in the existing owners.**

The body overlap identified `_run_terminal_type` and `_run_terminal_message` in
both `core/execution_ledger.py` and `core/execution_lifecycle_ledger.py`. The exact
four-symbol profile confirms both matching-body groups.

Source inspection shows `project_execution_ledger` delegates to
`lifecycle_events`, and the active lifecycle `_run_event` calls its own mappings.
The copies in `execution_ledger.py` have no production references in the inspected
source. However, the two Run assertions in
`test_execution_ledger_rejects_non_terminal_status_at_terminal_boundary` import
those inactive copies. Those assertions would not detect a change to the live
mapping. This is a concrete test-targeting gap, not a reproduced incorrect Run
result and not proof that all other lifecycle tests are inadequate.

**Proposal:** remove the dormant Run mappings, keep the existing lifecycle owner,
and retarget the negative Run-status proof to that active boundary. Preserve the
repository and Step assertions in the same test. No new helper module is needed.

**Acceptance:** unchanged terminal type/message mappings, rejection of nonterminal
Run status in the active projection, unchanged sequence/provenance and repository/
Step behavior. Replay the focused Game Tape projection proof after the change.

Sources: [delegation and dormant copies](https://github.com/oh-goon/oh-goon/blob/9dd7f9a1de0ee29f3f9f324cc4eb3ef5c704f025/backend/src/oh_goon/core/execution_ledger.py),
[live mappings](https://github.com/oh-goon/oh-goon/blob/9dd7f9a1de0ee29f3f9f324cc4eb3ef5c704f025/backend/src/oh_goon/core/execution_lifecycle_ledger.py#L345-L357),
[negative test](https://github.com/oh-goon/oh-goon/blob/9dd7f9a1de0ee29f3f9f324cc4eb3ef5c704f025/backend/tests/unit/core/test_game_tape_projection.py#L779-L797).

### O2 — let guided exploration select an exact symbol

**Priority 2 behavior proposal in the current consumer.**

`observe_repository_exploration` accepts a path and chooses the first search hit
in that file that has a qualified name and lines. A user cannot explicitly select
the second matching symbol in the same file. The frontend displays hit locators,
but relationship selection currently uses a manually supplied path.

**Proposal:** transport an exact producer-provided symbol locator from the hit
selection through the existing request and integration. Hashmarks keeps identity,
visibility, freshness and relationship authority; Oh-Goon owns user selection.

**Acceptance:** two same-file symbols with different calls can be selected
independently; denied/stale/unsupported source still fails or remains qualified.
Preserve separate search and relationship bounds. This would require normal
backend-to-generated-contract-to-frontend changes, plus the focused catalog proof.

Sources: [anchor selection](https://github.com/oh-goon/oh-goon/blob/9dd7f9a1de0ee29f3f9f324cc4eb3ef5c704f025/backend/src/oh_goon/integrations/hashmarks/repository_exploration.py#L47-L73),
[catalog interface](https://github.com/oh-goon/oh-goon/blob/9dd7f9a1de0ee29f3f9f324cc4eb3ef5c704f025/frontend/src/features/catalog/CatalogFeature.tsx),
[existing catalog proof](https://github.com/oh-goon/oh-goon/blob/9dd7f9a1de0ee29f3f9f324cc4eb3ef5c704f025/backend/tests/integration/api/test_catalog_showcase.py#L232-L254).

### O3 — consolidate shared prompt provenance validation

**Priority 2 maintenance proposal; REFACTOR INTERNALLY.**

The focused targets `task_evidence_prompt` and `prompt_observation` contain the
same loaded-producer identity check, admitted-capture identity check, and six-field
transport projection. A private helper in `integrations/hashmarks/agent_tools.py`
could own that small common responsibility. Keep task presentation validation,
exact source-locator matching, omission handling and budget rules distinct.

**Acceptance:** both public paths still reject wrong producer/capture identities;
their distinct source/presentation and budget failures remain unchanged. Preserve
`test_task_evidence_cannot_replace_native_text_or_loaded_producer` and
`test_followup_evidence_cannot_change_capture_or_loaded_producer` and their budget
controls. This proposal arose from inspecting the selected bodies; the overlap
scan does not detect arbitrary shared sub-blocks within one file.

Sources: [prompt boundaries](https://github.com/oh-goon/oh-goon/blob/9dd7f9a1de0ee29f3f9f324cc4eb3ef5c704f025/backend/src/oh_goon/integrations/hashmarks/agent_tools.py#L178-L332),
[existing negative tests](https://github.com/oh-goon/oh-goon/blob/9dd7f9a1de0ee29f3f9f324cc4eb3ef5c704f025/backend/tests/unit/integrations/test_hashmarks_agent_tools.py).

## Inspected candidates to leave cohesive

| Candidate | Disposition and evidence |
| --- | --- |
| `game_tape_projection._plan_result` and `game_tape_run_facts._fleet_plan_result` | **KEEP COHESIVE.** Matching two-statement syntax serves different view owners; no divergent behavior or demonstrated maintenance cost was established. |
| `duration_ms` on `GameTapeRepositoryExecution`, `GameTapeReceipt` and `GameTapeTeamComposition` | **KEEP COHESIVE.** Separate serialized models own their timestamps; existing receipt/team tests distinguish computed fields from source facts. A utility or mixin has no established benefit. |
| `ScheduleScheduler.stop` / `tick` | **KEEP COHESIVE.** Locking, admitted tick leases and failure generations protect one shutdown invariant. Existing tests preserve newer stop failures against older successful or failing ticks. |
| `RunExecutionSupervisor._run` | **KEEP COHESIVE.** Process observation, original callback, pending finalization and capacity retirement share one lifetime owner. A long span alone does not justify moving custody. |

Sources: [Game Tape projection](https://github.com/oh-goon/oh-goon/blob/9dd7f9a1de0ee29f3f9f324cc4eb3ef5c704f025/backend/src/oh_goon/core/game_tape_projection.py),
[Run facts](https://github.com/oh-goon/oh-goon/blob/9dd7f9a1de0ee29f3f9f324cc4eb3ef5c704f025/backend/src/oh_goon/core/game_tape_run_facts.py),
[receipt tests](https://github.com/oh-goon/oh-goon/blob/9dd7f9a1de0ee29f3f9f324cc4eb3ef5c704f025/backend/tests/unit/core/test_game_tape_receipt.py),
[team tests](https://github.com/oh-goon/oh-goon/blob/9dd7f9a1de0ee29f3f9f324cc4eb3ef5c704f025/backend/tests/unit/core/test_game_tape_team.py),
[scheduler tests](https://github.com/oh-goon/oh-goon/blob/9dd7f9a1de0ee29f3f9f324cc4eb3ef5c704f025/backend/tests/unit/runtime/test_schedule_scheduler_diagnostics.py),
[worker finalization proof](https://github.com/oh-goon/oh-goon/blob/9dd7f9a1de0ee29f3f9f324cc4eb3ef5c704f025/backend/tests/unit/runtime/test_run_supervisor.py#L542-L579).

## Reproduce the principal observations

Start in a scratch directory with a clean Oh-Goon checkout at the measured
revision. Keep the executable, wheel and derived state outside that checkout.
The command receipts list the exact symbols selected in each run.

```bash
export HASHMARKS_NO_UPDATE_CHECK=1
OH_GOON_CHECKOUT=/absolute/path/oh-goon
test "$(git -C "$OH_GOON_CHECKOUT" rev-parse HEAD)" = 9dd7f9a1de0ee29f3f9f324cc4eb3ef5c704f025 || exit 1
RELEASE_URL=https://github.com/Hugloss/Hashmarks/releases/download/v0.37.0
HASHMARKS_BIN="$PWD/hashmarks-linux-x86_64"
curl --fail --location --output "$HASHMARKS_BIN" "$RELEASE_URL/hashmarks-linux-x86_64"
echo 'f3496b0e14b5b4b085fdee7b21fc5fa98f2d114661bf912c615421b4ee7d0929  hashmarks-linux-x86_64' | sha256sum --check || exit 1
chmod +x "$HASHMARKS_BIN"
NAVIGATION_STATE="$(mktemp -d "$PWD/navigation-state.XXXXXX")"

"$HASHMARKS_BIN" --workspace "$OH_GOON_CHECKOUT" --state-dir "$NAVIGATION_STATE" navigation-profile
"$HASHMARKS_BIN" --workspace "$OH_GOON_CHECKOUT" --state-dir "$NAVIGATION_STATE" navigation-profile --path backend/src/oh_goon --limit 8 --overlap
"$HASHMARKS_BIN" --workspace "$OH_GOON_CHECKOUT" --state-dir "$NAVIGATION_STATE" navigation-profile --path backend/src/oh_goon/integrations/hashmarks --limit 8 --overlap
"$HASHMARKS_BIN" --workspace "$OH_GOON_CHECKOUT" --state-dir "$NAVIGATION_STATE" navigation-profile --path frontend/src --limit 8 --overlap
"$HASHMARKS_BIN" --workspace "$OH_GOON_CHECKOUT" --state-dir "$NAVIGATION_STATE" map status
"$HASHMARKS_BIN" --workspace "$OH_GOON_CHECKOUT" --state-dir "$NAVIGATION_STATE" outline frontend/src/features/league/components/SharedPlanPanel.tsx
```

In the same shell, repeat the frontend query with the released wheel and
its syntax extra. Use an isolated environment and a fresh state directory.
If your version of `uv` cannot find Python 3.12.16, replace the `uv venv` line
with `uvx --from uv==0.13.15 uv venv --python 3.12.16 hashmarks-release-env`.

```bash
WHEEL=hashmarks-0.37.0-py3-none-any.whl
curl --fail --location --output "$WHEEL" "$RELEASE_URL/$WHEEL"
echo 'f5d8e9fe1a764c7a7f454cf7457d5de6527bff842f5bf66d1cb5b34298a6a96b  hashmarks-0.37.0-py3-none-any.whl' | sha256sum --check || exit 1
uv venv --python 3.12.16 hashmarks-release-env
uv pip install --python hashmarks-release-env/bin/python './hashmarks-0.37.0-py3-none-any.whl[syntax]' \
  node-semver==0.9.2 packaging==26.4 tree-sitter==0.27.0 \
  tree-sitter-language-pack==0.13.0 tree-sitter-c-sharp==0.24.0 \
  tree-sitter-embedded-template==0.25.0 tree-sitter-yaml==0.7.2
WHEEL_STATE="$(mktemp -d "$PWD/wheel-state.XXXXXX")"
hashmarks-release-env/bin/hashmarks --workspace "$OH_GOON_CHECKOUT" \
  --state-dir "$WHEEL_STATE" navigation-profile --path frontend/src --limit 8 --overlap
```

These versions reproduce the recorded control. Resolving the wheel's optional
dependencies without the pins may select a different environment. This does not
change Oh-Goon's dependency declaration or lock. For repeatable timing, pin the
same two available CPUs and distinguish initial state from warm invocations.

For H6, profile a separate directory containing the three newline variants
using the published standalone.

```bash
NEWLINE_FIXTURE="$(mktemp -d "$PWD/newline-fixture.XXXXXX")"
python3 - "$NEWLINE_FIXTURE" <<'PY'
import sys
from pathlib import Path

fixture = Path(sys.argv[1])
for name, newline in (("lf", b"\n"), ("crlf", b"\r\n"), ("cr", b"\r")):
    (fixture / f"{name}.py").write_bytes(
        newline.join((b"def sample():", b"    value = 1", b"    return value", b""))
    )
PY
"$HASHMARKS_BIN" --workspace "$NEWLINE_FIXTURE" \
  --state-dir "$(mktemp -d "$PWD/newline-state.XXXXXX")" navigation-profile --limit 3
```

The retained evidence includes exact fixture bytes and hashes. Expected physical
line count is three for each. Version 0.37.0 reports one for `cr.py`.

## Validation and limits

The existing focused profile/selection/overlap baseline was executed at the
release source: **35 tests passed**. This verifies the current baseline and does
not close the newly described gaps. The two documentation link/catalog tests also
passed. `make agent-preflight` passed portable hygiene, canonical Ruff formatting
and checks, and the zero-debt/file-size gate. Independent review recomputed all
eight retained native profile identities successfully and checked the pinned
source locators. No Python source files were changed by normalization.

No Oh-Goon application suite, native TypeScript resolver, Windows binary, browser
journey or MCP client session was executed in this study. The
[upgrade checks](https://github.com/oh-goon/oh-goon/actions/runs/49109480107)
cover the later adoption separately. Source-read proposals are labelled
separately from command reproductions. No speedup, whole-repository
completeness, coverage sufficiency or release qualification is claimed.

The proposed implementation order is H1 capability disclosure, O1 live-owner test
cleanup in its own repository, then the H2 distribution decision and H6 line-count
repair. H3-H5 and O2-O3 are bounded follow-up proposals for review. Each production
change should preserve the existing evidence/execution boundary and carry its
own focused regression proof.
