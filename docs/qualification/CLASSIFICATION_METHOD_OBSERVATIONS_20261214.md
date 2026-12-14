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
repository fixtures. The private corpus counts have not been remeasured.
The sample is ordered
by eligible file path. Group counts describe bounded syntax observations, not
accepted refactorings or a count of all duplication in the repository.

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
free-name spelling. It consistently renames parameters and supported local
bindings, and normalizes selected scalar literal values by type. Unsupported
binding scopes withhold shape evidence while retaining eligible exact evidence.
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
