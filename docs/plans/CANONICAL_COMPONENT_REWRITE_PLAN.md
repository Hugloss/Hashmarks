# Canonical components and deferred backend evaluation

Use the [CodeMap guide](../maintainers/CODEMAP.md) to locate a component and
the [API policy](../reference/API_STABILITY.md) for public interfaces.
The [stabilization report](../qualification/STABILIZATION_REPORT.md) records
the tested revision and scope. The broader evaluation below is independent
of day-to-day fixes.

## Component boundaries
A component must meet all of these conditions:

- Its constructor accepts the specific lower capabilities or immutable inputs
  it uses, never a `CodeMap`, `Any` context, service dictionary or universal bag.
- It has no production import of `engine.CodeMap`, including type-only casts.
- Its owned state is initialized and changed by that component only.
- Its meaningful operations perform the responsibility; they do not merely
  forward through the old root implementation.
- It can be constructed with its actual narrow dependencies in a direct test.
  Such a test must not need an identity daemon or a full repository packet
  unless that behavior is the thing being tested.
- Its dependency direction is explicit and one-way. Receiving an immutable
  qualified fact from another domain does not transfer that fact's authority.

`CodeMap` owns construction, paths/configuration for construction, resource
cleanup, and read-only component properties. Domain caches and algorithmic
state leave `engine.py`. Use an `ExitStack` or equivalent explicit ownership to
close partially constructed resources and close each acquired resource once.
Components receiving a borrowed store or provider do not close it independently.

Do not introduce instance `__getattr__`, `__getattribute__`, root back-pointers,
automatic registration, root-bound callbacks, or component lookup by string.
The existing package-level lazy export map may remain: importing a named class
is different from redirecting a repository operation to an invisible owner.

## Contract changes

Keep the public `CodeMap` import and context manager. Call operations through
their owning components. Update first-party callers together and remove
retired root methods. Keep IPC clients typed and explicit. A Python ownership
change alone leaves CLI, MCP, service operations and serialized evidence
unchanged.

When wire semantics change, update the affected operation contract, domain
validator and consumers together. Reject obsolete input explicitly. Rebuild
invalid derived caches from the original source. Leave canonical bytes intact.

## Evidence authority

Retain the existing owners for canonical content identity, file digests,
freshness vocabulary, completeness, producer claims, repository generations,
import identity, ownership proof and dependency semantic authority. Component
boundaries do not create stronger evidence or a universal confidence score.

Source completeness, semantic coverage, freshness, ambiguity and display bounds
stay independent. Missing or truncated results stay unknown/incomplete unless
the relevant owner proves absence for the required scope before projection.

## Deferred evaluation of twenty capabilities

Run this campaign only for the corresponding research or release claim.
Keep the population minima, independent review, metrics and failure criteria
specific to that claim. Evaluate historical results under their original
policy and revision.

The authoritative development evaluator remains
`scripts/repository_evaluation/backend_matrix.py` and the active campaign
manifest. They are development measurement, never production policy. The
existing research detail remains in
[BACKEND_E2E_REMAINING_PLAN.md](../qualification/BACKEND_E2E_REMAINING_PLAN.md).

The retained population is 89 entries / 59 distinct genuine problems / eight
suites. Independent capability review remains outstanding; no capability is
established at 5/5. Recompute these facts at Q-00 rather than treating the counts
as permanent constants.

### Q-00 — Rebind campaign and evaluators to the rewritten observer

Freeze the architecture candidate, evaluator, manifests and exact source maps.
Update evaluator **API calls** to components while preserving task inputs,
source oracles, required witness identities, gates, review flags, thresholds and
distinct-problem accounting. Pure regrading and negative controls must prove
the evaluator still detects wrong, missing, stale and truncated evidence.

### Q-01 — Complete genuine corpus membership

Seven catalogs still lack qualified populations: **8 handlers, 9 producer/consumer data, 11 DI/config,
15 dependency/build, 16 cross-service, 18 additional native evidence, and
20 economics**. Debugging has four problems from one repository and still needs
eight genuine problems across two additional repositories. Existing catalogs
also need their remaining qualification, not just source intake.

Handler source intake now contains twelve pinned problems over three repositories
in `backend-handler-v1/source-catalog.json`, outside active campaign membership.
Its semantic/capability review flags remain false. One genuine seven-expression
interface case has bounded source/transport proof; it does not qualify the full
handler population. Configuration source intake now also pins twelve changes
over the three admitted repositories in
`backend-configuration-v1/source-catalog.json`, with all twenty-four tree/file
identities independently rechecked. Its executable suite now covers twelve
source-authored declaration/call/exact-line slices. Corpus intake is executable;
complete semantic and capability qualification remain outstanding.
Semantic, capability and problem-distinctness reviews remain false, and it is
outside active campaign membership. Data-correspondence intake now pins twelve
nominations and twenty-four trees in `backend-data-v1/source-catalog.json`;
exact lexical source review and twelve executable source workflows are present,
while semantic pair/test/adversary review and public qualification remain
incomplete. The other four populations
remain to be built; all seven still need qualification. Current configured full typing is green; Q-04 still requires those
same gates on the eventual final candidate.

Use the admitted repository pools in the research plan. Pin actual before/after
revisions and archives, preserve problem identity and write answer-blind tasks.
Each capability needs at least twelve distinct genuine problems across at least
three repositories under the current matrix. Reused problems/formats/variants
add no distinct breadth. A new tag needs its own supported semantic oracle.
Reserve unseen heldouts before product tuning; do not inspect reserved sources
while developing the generic repair.

### Q-02 — Review independent oracles and close witnesses

Independently review exact owner/symbol/range/revision facts, existing relevant
tests, metric eligibility, missing-edge/unknown expectations, display facts and
capability-specific adversaries. Freeze their identities before acquisition.
Do not set `reviewed: true` because the candidate passes its evaluator.

Close required witness membership with artifact-bound source facts and exact
capture/revision identities. Required missing, excluded, malformed or truncated
members remain explicit. A zero-error average cannot compensate for any hard
authority or freshness violation.

### Q-03 — Run the full genuine public/native population and repair generic defects

Acquire both revisions through Python/CLI/official MCP/default/initial/required
formats, plus actual fresh native producers where required. Include edit,
stale/rebuild/reopen, tampering and wrong-source adversaries. Retain all failures.
Run the existing pure graders over retained artifacts independently of observer
execution. Missing actual native captures cannot be replaced by replay claims.

Repair only reproduced observer defects at the canonical owner and preserve a
minimal neutral regression. Do not chase imported dependency implementations,
hard-code repository names, leak oracle hints, remove rare/ambiguous cases or
weaken a bound. Qualified absence and missing links must stay visible.

### Q-04 — Close typing, economics, heldouts and exact artifacts

Finish both unchanged full type gates, all deterministic test membership,
comparable cold/warm/incremental/rename/delete/recovery economics with same-version
noise controls, exact four-repository owner heldouts and reserved unseen backend
heldouts. Exposed-and-repaired heldouts need unseen replacements before claiming
independence. Produce current exact-source and independent wheel/sdist proof.
Do not compare artifacts across different observer/evaluator/source/bounds without
an explicit comparability basis.

### Q-05 — Admit the twenty-capability result honestly

Every capability must meet its own reviewed population and required gates on
the same qualified candidate. Preserve current targets: owner top-three recall
at least 95%, debugging correspondence and initial-evidence recall at least 90%
on eligible reviewed populations, no false exact/unique authority, complete
adversarial freshness detection, required presentation parity and the 6,000-token
initial ceiling. Required native/language/economics gates must have actual proof.

The evaluator must report twenty qualified rows with no required failure or
incomplete member. Full configured project checks and exact-artifact proof must
also be clean before the overall clean-pass claim. If any requirement remains,
publish the exact remaining gap and keep the overall result INCOMPLETE or FAIL.
No architecture result, test count or selected workflow pass substitutes for it.
