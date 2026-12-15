# Combined navigation review

[PR #551](https://github.com/Hugloss/Hashmarks/pull/551) consolidates the following
reviewed inputs. Their reports, unsuccessful controls and receipts remain in the
source history; this review qualifies their combination separately.

| Input | Exact head | Responsibility |
| --- | --- | --- |
| [#549](https://github.com/Hugloss/Hashmarks/pull/549) | `7e676edfe6b8c0e39be65ac3a4585cd94367c094` | CommonJS binding projection, dependency visibility, exact module spelling and mixed-language reverse traversal |
| [#550](https://github.com/Hugloss/Hashmarks/pull/550) | `2450cef5e192fbca42a485a7b5d71d67077de68c` | Overlap byte accounting, declaration/source bounds, cached coordinate preservation, import boundaries and native capability validation |
| [#551](https://github.com/Hugloss/Hashmarks/pull/551) | `52566e2772e845e15859ffb36561aad428387f72` | Parser provenance, continuation binding, selected-source artifact qualification and actual native MCP observations |
| Current main | `f1c9d9bd2c4bbd3514c196eb53166b5501f87d64` | Includes the merged EvalShot ownership cleanup from #547 |

The three PR inputs share base `38c8a6bc5f5d7bee17caa8d4680e892b313f38c0`.
All input snapshots were materialized through GitHub and checked against their
Git tree identities before integration. The current-main cleanup remains in the
combined source. PR #548's separate Python mutation work is outside this review.

## Shared ideas and reconciliation

The shared rule is that a repository observation must retain its scope,
qualification and provenance as it moves through source, dependency, navigation
and artifact surfaces. None of these repairs creates execution authority or a
second parser, resolver, graph, cache or identity owner.

| Combined behavior | Existing owner and reconciliation |
| --- | --- |
| CommonJS requests participate in dependency and verification-file associations | The existing binding interpreter supplies qualified value-syntax requests to the existing native provider and import index. Unqualified bindings remain unknown. |
| Module strings retain their authored identity | The import owner preserves whitespace, rejects dot-prefixed bare requests as local paths, and retains repository-root directory indexes for valid relative requests. A file association still has no qualified ECMAScript symbol identity. |
| Mixed-language consumers remain visible to reverse traversal | The indexed existence query selects the established full graph when script references can participate. The Python-only shortcut remains available in its supported scope. |
| Navigation measures only qualified declarations | Source admission and raw positive ordered integer spans apply to roots and callees. Consumed overlap bytes remain charged even when a read buffer is subsequently excluded. |
| Measurement and continuation bind their parser environment | The canonical signatures include Python runtime and native/binding-interpreter identity. The provider-signature changes from #549 flow into #551's existing measurement and cursor qualification. |
| Native checks retain capability and source identity together | The shared declaration/scope validators keep #550's per-target language, unavailable call analysis and admitted-file checks, plus #551's implementation identity, selected-source comparison and C#/Java range proof. |

The initial combination required manual content reconciliation in
`scripts/release_contract.py` and `tests/test_standalone_syntax_smoke.py`. During
validation, #550 advanced from `56c59905a395cee1f5d8e44ba5dde00539b0e554` to the
head pinned above. That update is included too. Its source bounds and coordinate
helpers were reconciled with parser provenance in `navigation_profile.py`,
`structural_locality_model.py` and the shared reference document.

The declaration, target-capability and scope checks remain stages of the same
release owner; no new module or registry was introduced. The responsibility
decision is **KEEP COHESIVE**.

The latest #550 update rejects spans beyond available revision-matched source,
filters malformed symbol inspection sites without erasing independently valid
overlap observations, and withholds URL-bearing imports from filesystem fallback.
It also preserves cached provider coordinates and advances the existing artifact
key version, requiring a fresh index pass so older rounded coordinates cannot
survive an upgrade. Unknown source length supplies no EOF proof.

## Interaction controls

`tests/test_navigation_combined_relationships.py` exercises seven CommonJS cases
across the public dependency, impact, related-test and navigation surfaces:

- A relative `..` request retains the repository-root index candidate.
- A leading-space ` ..` request is not normalized into that relative request.
- A bare `.owner` request does not nominate a local `.owner.ts` file.
- An explicit `./.owner.ts` request retains the supported file association.
- Query, fragment and percent markers keep the authored CommonJS request visible
  while withholding an unqualified filesystem association.

Each case preserves unresolved module-symbol identity and the limits on exact
call analysis. These controls test the interaction between #549 and #550 rather
than duplicating their separate source cases.

The release tests apply the stronger target-language and admitted-inventory
checks to both the ECMAScript profile and the separate C#/Java profile. The MCP
smoke consumes that same release validator. Existing parser drift, cursor drift,
raw-span and consumed-byte regressions are retained without duplicate versions.

## Qualification and history

[Combined validation evidence](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-combined-review.json) records
the source test rings, exact native artifact observations and remaining limits.
The PR records the final source tree and deterministic archive after the evidence
file is frozen, avoiding a self-referential archive identity.

Earlier consumer replays and native receipts qualify their named input
revisions. They are retained as history and are not relabeled as proof of this
combination. In particular, the combined production source requires a fresh
native implementation identity and a freshly qualified executable.

Build-environment preflight loads all 14 advertised grammars. Exact executable
fixtures exercise JavaScript, TypeScript, TSX, C# and Java; native MCP fixtures
exercise JavaScript, TypeScript and TSX. These bounded observations do not prove
that every advertised grammar survives packaging, nor do they establish complete
semantic coverage or runtime module identity.

The combined review leaves the version unchanged and does not publish a release.

## Continued review

The [next repair batch](NAVIGATION_REVIEW_FOLLOWUP.md) starts from integration
commit `75bba2ce79af84e3659413a998dc9fb99e6a7dd7`. It preserves this report as the
record of the combination and addresses subsequent workspace-coordinate and
native MCP qualification findings on the same PR.
