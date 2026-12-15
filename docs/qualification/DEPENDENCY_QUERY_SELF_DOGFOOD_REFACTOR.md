# Dependency-query self-dogfood refactor

## Result and review scope

**Classification: REFACTOR INTERNALLY.** The self-dogfood follow-up identified
`dependency_resolution_query.py::dependency_query` as a maintenance risk because
one function coordinated eight operations, four coverage domains, request
validation, traversal dispatch and two negative-evidence result shapes.

This change keeps the existing module owner and public contracts. It separates
request qualification, lookup evidence, graph evidence and result projection.
The focused and broader behavior rings pass, and per-function complexity falls.
The [latest bounded recheck](#call-classification-recheck) has no unresolved
repository calls on the reconstructed targets. The deeper navigation
measurement grows. The original whole-repository fingerprint remains
unconfirmed, and the native relationship sets remain incomparable.

The parent and frozen analyzer are
`4fe24182661cb5e97d2ddaec3a7d3692236d9f10`. The implementation/test snapshot is Git
tree `731bb13cf3a1cb32252969cfce49242131d676a3`, before adding this report and its
evidence. The analyzer implementation identity is
`sha256:c38388b1151199af12ec0a4597dc3aad00512e4f1b3eb9b8166a7865850aee80`.
Publication adds documentation, the replay script and separate tests of that
script. The frozen production file and test rings retain their measured bytes.
The PR records the final archive identity and extraction checks separately.

## Responsibility boundaries

| Internal stage | Responsibility and retained authority |
| --- | --- |
| `_query_request` | Validate operation, accepted fields, bounds, identifiers and declared context, in the existing error order. |
| `_require_selected_query_node` | Preserve distinct missing-node and unknown-node failures for query endpoints. |
| `_lookup_query` | Select component, inventory, context or ownership rows; qualify absence using all matching rows before bounding the preview. |
| `_traverse_query` | Route graph requests to the existing bounded walkers and retain their result, visit and omission shapes. |
| `_graph_query` | Qualify endpoints/context and graph coverage, then combine traversal uncertainty with the existing negative-evidence rules. |
| `dependency_query` | Prepare the existing observation views, select lookup or graph evidence and construct the public result envelope. |

`_QueryRequest` and `_QueryEvidence` are private frozen value carriers for a single
query. They add no persistent state or cache. The existing `_coverage_complete`,
`_adjacency`, `_walk`, `_reachability` and `_paths` implementations are unchanged.
Batch request ordering and preparation remain with `dependency_queries`.

The four coverage domains remain independent. Missing components and selected
contexts use `selection`; inventory uses `resolved-inventory`; ownership uses
`module-ownership`; traversal uses `resolution-graph`. In particular:

- Module-owner absence considers matching rows omitted from the returned preview.
- Empty inventory enumeration does not become an explicit absent-node claim.
- Reachability keeps its negative evidence inside `result`; the top-level field
  remains `not-applicable`.
- Unknown, incomplete, conditional or bounded observations retain their existing
  uncertainty and omission ordering.

No public API, serialized field, identity, producer authority, dependency
resolution responsibility or freshness owner changes. Candidate-verifier work,
mutation qualification and the proposed batch-preparation experiment remain
separate work items.

## Measured complexity and navigation tradeoff

Ruff 0.16.8 measurements ignore existing `noqa` comments when counting the selected
functions. The configured repository gate still runs normally. AST proxies and
Ruff counts remain separate in the retained measurements.

| Measurement | Before | After |
| --- | ---: | ---: |
| Entry function authored lines | 218 | 43 |
| Entry function Ruff cyclomatic complexity | 29 | 2 |
| Maximum Ruff complexity in the replacement function family | 29 | 7 |
| Sum of decision counts, `sum(C901 - 1)` | 28 | 21 |
| Sum of Ruff branch counts across the replacement family | 30 | 23 |
| Sum of Ruff statement counts across the replacement family | 84 | 85 |
| Production module lines | 887 | 960 |
| Depth-1 observed context lines | 438 | 214 |
| Depth-4 observed context lines | 446 | 486 |
| Depth-4 observed symbols | 11 | 16 |
| Maximum reached navigation depth | 2 | 4 |
| Depth-4 unresolved call sites | 25 | 31 |

The largest introduced function has 73 authored lines. Every replacement function
passes the configured complexity limits without adding a suppression. The whole
family loses branch decisions, while total statements stay approximately flat.
The module grows by 73 lines to make the interfaces and responsibilities explicit.

The shallower entry context is useful for locating the appropriate responsibility,
but it does not establish a lower total reading cost. The deeper observation
increases by 40 lines and two call steps. All observed production context remains
in one file. The same 174 verifier-file associations and six exact entry callers
are retained; these counts do not claim sufficient behavioral coverage.

### Original structural qualification

The same frozen analyzer, target and explicit call/reference limits of 1,024 were
used before and after, at matched depths 1, 3 and 4. Bounds are complete; the
earlier 64-call view was insufficient. Depth 4 also observes the extra helper hops
introduced by this change. Every new stage and both value declarations were
measured separately.

The native dimension comparisons are comparable. The native relationship-set
comparison remains unavailable with
`producer-bindings-differ-or-unobserved`; it is not evidence that relationship
sets are unchanged.

The unresolved depth-4 calls are retained without rewriting the native result:

| Unresolved category | Before | After |
| --- | ---: | ---: |
| `typing.cast` calls | 8 | 11 |
| Dynamic mapping `row.get` calls | 15 | 15 |
| Decorated dataclass constructor calls | 2 | 5 |

The existing two constructor sites target `_TopologyEdges`. The additional sites
construct `_QueryRequest` once and `_QueryEvidence` twice. Declared same-name
candidates do not prove exact runtime callable identity. The refactoring policy's
complete-locality gate therefore remains **OPEN**, even though bounded search
and behavior preservation pass. An independent analyzer repair can qualify these
constructors separately.

### Constructor recheck after the refactor

The [constructor recheck](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/dependency-query-refactor-20261214/locality-constructor-recheck.json)
keeps the original measurements above. It compares the same two target trees
using the analyzer from `55ed2be` as a control and the updated analyzer in a
separate run. Each run uses one fixed analyzer across both targets, with the
same bounds at depths 1, 3 and 4 and seven stage measurements at depth 1.

The updated analyzer resolves both original calls to `_TopologyEdges` and all
three new calls to `_QueryRequest` and `_QueryEvidence`. At depth 4 the class
declarations now contribute to the observed context, which grows from 450
to 507 lines across the refactor. That analyzer still classified 23 and 26
calls to `row.get` and `cast` as unresolved.

The reconstructed trees and measured source identities match the frozen
inputs. All 179 frozen focused tests passed on both trees, and all 294 broader
tests passed on the refactored tree. The 13 locality packets and three deltas
were byte-identical across repeat measurements before and after the tests.
The after-state repository fingerprint differs from the original
receipt, including when rerun with the original analyzer from `4fe2418`.
The recheck records both identities and leaves the original whole-repository
comparison unconfirmed.

### Call classification recheck

The [call recheck](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/dependency-query-refactor-20261214/locality-call-recheck.json)
uses the same reconstructed targets, depths and bounds. Each measurement
holds the analyzer fixed across the two targets. The control is `f213577`.

| Depth 4 | Before refactor | After refactor |
| --- | ---: | ---: |
| Control unresolved repository calls | 23 | 26 |
| Rechecked unresolved repository calls | 0 | 0 |
| Rechecked external or unindexed calls | 180 | 178 |
| Context lines | 450 | 507 |

Both targets have 15 calls on comprehension receivers. The remaining eight
and eleven calls respectively use a directly imported name with no indexed
Python package root. The observer retains all of them in
`external_or_unindexed_calls`. It infers neither an implementation for
`row.get` nor the runtime origin of `cast`. The two analyzers returned
identical nodes, edges, candidate IDs and verification paths across all 13
packets. No new exact caller was inferred.

The 179 focused tests passed on both trees and the 294 broader cases passed
on the refactored tree. Repeating the measurement reproduced all 13 packets
and three deltas byte for byte. This resolves the call classification issue
for these inputs. The historical fingerprint and native relationship
comparison limits above still apply.

## Behavior preservation and validation

BP1 froze the parent source, the 160-case existing dependency-evidence integration
file, the new 19-case direct-owner contract file and the declared 13-file broader
ring before the production edit. Both focused files pass the unchanged baseline.
The new tests exercise all eight operations, full result envelopes, batch order,
input non-mutation, request-error precedence and the tricky absence boundaries.

BP2 replays the same test bytes against the complete changed production scope,
which contains one file. The retained preservation receipt binds the measured
implementation/test snapshot, its native repository identity and source hashes.
The following results describe that original qualification. Replay controls
added after review are counted separately below.

| Check | Result |
| --- | --- |
| Frozen focused tests on baseline | 179 passed: 160 existing + 19 new |
| Same focused tests on candidate | 179 passed |
| Declared broader integration/architecture ring | 294 passed in 13 files |
| Documentation links and complete catalog | 2 passed |
| Distinct candidate pytest membership | 475 passed; no failures or skips |
| Independent full-v3 differential | 120 qualified observations; 7,680 equal outcomes; zero mismatches or input mutations |
| Full configured Ruff, canonical format and repository debt/size gate | Passed; zero current debt and oversized production files |
| Full `make typecheck` | ty passed; Pyright reported zero errors and warnings |
| Source `compileall` | Passed |

The independent differential comprises 4,858 full response comparisons and 2,822
exact error comparisons, using seed 1729 on two CPUs. These are supplementary
observations, not additional pytest cases. The earlier 5,760-outcome fragment-only
comparison is retained separately and is not labeled full-v3 qualification.

Unsuccessful authoring evidence is retained too: pytest initially rejected the
reserved parameter name `request`, fixed before freezing the direct tests; the
first full-v3 generator correctly failed observation admission because it paired
complete coverage with truncated input. Only the test/generator was corrected.
Neither event is hidden or counted as a product regression.

A final typing check on the newly retained replay script found an inferred
`object` counter at `+= 1`. An explicit `dict[str, int]` annotation corrected the
qualification harness. Its full-v3 replay still produces the same outcome digest;
production and frozen test bytes are unchanged. The initial artifact and failed
typing observation are retained in the validation receipt.

The original checks used the frozen `uv.lock`, Python 3.11.18, pytest 9.1.1 and CPU affinity
`0,1`. Timings are diagnostic only. This is bounded source qualification, not a
full-suite or release claim. The persistent candidate is also archived
deterministically and its focused tests are replayed from an independent
extraction; the PR records the exact final archive/tree and smoke result.

## Replay controls added after review

Python equality treated `True`, `1` and `1.0` as equal inside both results and
supplied inputs. The replay now compares compact JSON bytes with sorted object
keys for both checks. This preserves array order and distinguishes the three
values. The outcome digest uses the same encoding.

On Python 3.11.17 the stricter replay reproduced all 7,680 original outcomes
and their digest with zero input mutations. A temporary candidate converted
`bounds.visited` and supplied `max_results` values to floats. The old replay
accepted it. The corrected replay exited with status 1 and reported 4,858
mismatches and 5,820 input mutations. The validation receipt records this
negative control separately from the real candidate.

Six of the ten replay controls failed on the old script. All ten now pass,
including mutation checks on successful and rejected requests. Run them
from a repository checkout with
`.venv/bin/python -m pytest -q tests/test_dependency_query_replay.py`.

## Retained evidence and reproduction

- [Preservation manifest](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/dependency-query-refactor-20261214/manifest.json)
  binds source/test bytes, the declared rings, tool environment and candidate scope.
- [Validation receipt](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/dependency-query-refactor-20261214/validation.json)
  retains bounded test and static-check outcomes.
- [Complexity observations](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/dependency-query-refactor-20261214/complexity.json)
  include every function in the module, not only the shortened entry point.
- [Before locality](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/dependency-query-refactor-20261214/locality-before.json),
  [after locality](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/dependency-query-refactor-20261214/locality-after.json),
  [new stages](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/dependency-query-refactor-20261214/locality-stages.json) and
  [locality review](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/dependency-query-refactor-20261214/locality-review.json)
  retain native packets, comparison limits and unresolved call sites.
- [Independent behavior review](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/dependency-query-refactor-20261214/independent-review.json)
  preserves positive and unsuccessful differential observations.
- [Differential replay](https://github.com/Hugloss/Hashmarks/blob/4bf11091637e13511382bea2ed0a9eeb2b875f5b/docs/qualification/evidence/dependency-query-refactor-20261214/replay_queries.py)
  regenerates the bounded full-v3 comparison from explicit source worktrees.

Materialize the environment from the committed lock with
`uv sync --frozen --python 3.11 --extra mcp --extra syntax --group test --group typing`.
Run the focused ring with:

```bash
taskset -c 0,1 .venv/bin/python -m pytest -q \
  tests/test_dependency_resolution_evidence.py \
  tests/test_dependency_query_contract_preservation.py
```

The manifest lists the broader ring verbatim. Freeze the analyzer at the parent
commit, import `CodeMap` from that checkout, and call `structure.locality` on each
target workspace with `max_depth=1` and `max_depth=4`,
`call_limit_per_symbol=1024`, `ref_limit_per_symbol=1024`. Copy the frozen direct
test into the baseline target before measuring so both targets have identical
test membership. Keep analyzer identity fixed while changing target source, and
retain the complete native outputs and unresolved calls.

Run the independent differential with explicit worktrees:

```bash
taskset -c 0,1 .venv/bin/python \
  docs/qualification/evidence/dependency-query-refactor-20261214/replay_queries.py \
  --baseline ../Hashmarks-query-baseline \
  --candidate . \
  --output /tmp/dependency-query-replay.json
```

The baseline query owner comes from the explicit baseline tree. Supporting
imports and observation qualification come from the explicit candidate; only the
selected query owner varies. The durable replay reproduced the original
full-v3 outcome digest
`bbff274f264c168ccf2808c2669f6eef6e47fe82541135aa83c5eab1fc83af69`.
