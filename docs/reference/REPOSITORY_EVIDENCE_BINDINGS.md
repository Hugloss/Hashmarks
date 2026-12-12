# Repository evidence bindings

**Status: current public repository-intelligence contract.**

Repository evidence bindings let a consumer give Hashmarks an opaque binding identifier plus explicit repository evidence scopes and receive deterministic, freshness-bound repository facts. Hashmarks does not interpret what the binding means to the consumer and does not decide whether a changed binding requires execution, certification, retry, or any other action.

## Public Python surface

The supported entry point is the exported **CodeMap** class:

~~~python
from hashmarks import CodeMap

bindings = [
    {
        "binding_id": "consumer:contract-a",
        "evidence": [
            {"path": "src/owner.py", "start_line": 10, "end_line": 14},
            {"scope": "member", "path": "uv.lock"},
        ],
    }
]

with CodeMap(".") as codemap:
    codemap.index.sync()
    packet = codemap.bindings.observe(
        bindings,
        dependency_paths={
            "consumer:contract-a": ["pyproject.toml"],
        },
    )
~~~

The binding ID is opaque. Hashmarks never derives policy from its spelling.

## Evidence scopes

Bindings support physical line ranges, indexed Python symbol line ranges and
whole members.

### Exact physical line range

~~~json
{"path": "src/owner.py", "start_line": 10, "end_line": 14}
~~~

Line numbers are one-based and inclusive. Physical lines are split on the LF byte only. CRLF bytes are preserved, a missing final LF is preserved, UTF-8 BOM bytes remain part of the first line, and Unicode separators such as U+2028/U+2029 do not create repository line boundaries.

Text ranges require valid UTF-8 and source-visible repository evidence. A denied or outline-only member cannot be upgraded to raw source evidence through this API.

For a qualified indexed Python member, a present physical span also records
`python_symbol_lines`, the inclusive range of indexed syntax lines covered by
those bytes. One physical line can contain several syntax lines. A consumer
can compare an explicit physical location with a declaration using this
revision-bound mapping.

### Indexed Python symbol line range

~~~json
{"scope": "python-symbol-lines", "path": "src/owner.py", "start_line": 10, "end_line": 14}
~~~

Use this scope for line coordinates supplied by an indexed Python declaration.
The binding records the index's line convention in `line_basis`. Native Python
syntax uses `python-universal` (LF, CRLF or bare CR), and the fallback range
provider uses `physical-lf`. The digest covers complete original lines,
including their original terminators. Both text scopes use the same span hash
for the same bytes. Their binding definitions distinguish their coordinates.
An unavailable source revision or line convention leaves the span unqualified.

### Whole repository member

~~~json
{"scope": "member", "path": "uv.lock"}
~~~

Whole-member evidence does not assume text and therefore works for empty, binary, generated, lock, and other repository members. It reports the canonical member revision without creating a fake line locator.

Evidence scopes are explicit. This contract does not perform hidden glob expansion.

## Canonical member observation

Bindings reuse the same repository member observation and stable-read authority as the rest of Hashmarks. A member observation separates:

- member presence;
- indexing state;
- evidence visibility;
- member revision;
- locator state for line evidence;
- content state for line evidence.

A filesystem change that does not match the indexed member revision fails closed as **unknown** rather than producing a generation-bound range identity over mismatched bytes.

Relevant observation states follow the repository-intelligence vocabulary documented in [STATE_AND_SEMANTIC_OWNERS.md](STATE_AND_SEMANTIC_OWNERS.md).

## Binding definition and observation identities

Each binding carries two different identities:

- **binding_definition_identity** — the consumer declaration: binding ID, explicit evidence scopes, declared dependency paths, and relationship observation settings;
- **binding_observation_identity** — repository evidence observed for that definition.

Changing a declaration or relationship bound is definition/observation-configuration change. It is not silently reported as repository content change.

The complete packet uses schema **hashmarks.repository-evidence-bindings.v1** and carries **bindings_identity**, repository identity, source identity, CodeMap generation, identity generation, canonical observer capability identity, and **current | stale | unknown** freshness.

### Locator/content identity separation

Repository evidence keeps physical locator authority separate from content-derived identity:

- two different repository paths may legitimately expose the same `member_revision` and line `span_identity` when their bytes are equal;
- equal content identities do not collapse those paths into one evidence locator or one binding definition;
- moving otherwise identical evidence to a different path changes `binding_definition_identity` and `binding_observation_identity` because the exact locator is part of the binding definition;
- a pure path relocation does not manufacture direct span-content change or containing-member content change when the observed bytes are identical;
- coverage/impact reports the definition transition through `binding-definition-changed` unless an independent member, locator-state, dependency, or relationship fact also changed.

The invariant is: **content equality may prove equivalence of observed bytes, never equivalence of repository location authority.**

### Repository generation and binding locality

Repository packet authority and binding semantic observation are separate:

- an unrelated repository change may advance `codemap_generation`, `source_identity`, and the enclosing `bindings_identity`;
- that repository-level authority transition does not by itself change a binding's `binding_definition_identity` or `binding_observation_identity`;
- binding delta preserves the unchanged binding while retaining the before/after repository metadata;
- coverage may classify the unrelated changed path outside declared bindings when change-set completeness is proven, without manufacturing any binding impact;
- repository freshness/generation metadata must never be reinterpreted as direct evidence, member, dependency, relationship, or semantic-value change.

The invariant is: **repository authority may advance globally while unchanged binding evidence remains locally preserved.**

## Declared dependencies

The optional **dependency_paths** mapping declares explicit repository members associated with a binding. Hashmarks reports their member observations and revisions.

These are **declared dependencies**, not inferred semantic dependency closure. The delta schema therefore uses the field **declared_dependencies**.

### Declared dependency topology and locality

Declared dependency authority is explicit, path-based repository evidence:

- two dependency paths with identical bytes may share a `member_revision`, but equal content does not collapse their repository path authority;
- moving a binding's declared dependency from one path to another changes the binding definition even when both dependency members have identical bytes;
- dependency-path definition changes remain separate from dependency observation changes;
- when several bindings explicitly declare the same dependency path, a change to that member may affect each of those bindings;
- a binding that did not declare that dependency receives no dependency impact merely because it appears in the same packet or relationship graph.

The invariant is: **declared dependency sharing is explicit by binding and path; Hashmarks does not infer dependency authority from content equality, relationship evidence, or neighboring bindings.**


## Relationship evidence

When **include_relationships=True**, Hashmarks projects bounded indexed repository relationships for the bound evidence paths. Relationship rows reuse canonical relationship evidence identities and provenance.

The relationship projection is explicitly bounded. Changing **relationship_limit_per_path** changes the binding definition/observation configuration; it does not by itself establish a repository relationship change.

Set **include_relationships=False** for the cheaper evidence-only path.

### Relationship scope and binding locality

Relationship evidence is observed for the repository **paths** present in one binding, not for its individual line ranges:

- two bindings over different ranges of the same member intentionally observe the same bounded relationship fact set for that member;
- a relationship fact or locator change on that member may therefore affect both bindings even when only one binding's direct line evidence changed;
- direct range-content reasons remain local to the binding whose exact span changed and must not leak merely because relationship evidence is shared at member scope;
- a binding over a different repository member receives no relationship impact from another member's relationship change;
- relationship fact identity, relationship locator, containing-member evidence, direct evidence, and observation configuration remain separate delta axes and separate impact reasons.

Member-scoped relationship sharing is therefore explicit authority, not cross-binding inference.


### Relationship comparability boundary

Relationship fact comparison requires compatible observation authority:

- changing relationship observation from `not-requested` to `observed`, or back again, is an observation-configuration change; relationship facts and locators become **unknown/non-comparable**, with no fabricated added/removed edges;
- changing relationship bounds or other relationship observation configuration follows the same rule;
- changing observer capability identity likewise makes relationship facts non-comparable and is carried by the packet-level observer axis rather than being rewritten as repository relationship change;
- if containing-member or direct evidence also changed, those independent evidence axes remain reportable even while relationship facts are non-comparable;
- a pure observer-capability change with otherwise identical binding observations may leave the binding preserved while `delta.observer.changed=true`.

The invariant is: **loss of relationship comparability removes authority to claim edge change; it does not remove independent authority already held by member, direct-evidence, definition, or observer axes.**


## Binding delta

Compare two binding packets with:

~~~python
delta = codemap.bindings.delta(before, after)
~~~

Schema: **hashmarks.repository-evidence-binding-delta.v1**

The delta keeps independent dimensions separate:

- direct evidence;
- containing member evidence;
- declared dependencies;
- relationship evidence;
- binding definition.

An edit elsewhere in a containing member may therefore produce:

~~~text
direct_evidence.state = preserved
member_evidence.state = changed
~~~

without falsely claiming the bound line range changed.

Relationship facts are compared by their repository relationship evidence identities. Relationship locator movement, observation bounds/configuration, and observer-capability change are reported separately. When observer capability or relationship observation configuration differs, relationship facts are conservatively non-comparable rather than manufactured as repository additions/removals.

## Change coverage and per-binding impact

Use:

~~~python
coverage = codemap.bindings.coverage(
    current_packet,
    changed_paths=["src/owner.py"],
    change_set_complete=True,
    binding_delta=delta,
)
~~~

or supply a typed **RepositoryObservation** with **repository_observation=** when change-set completeness comes from the atomic repository observer.

Schema: **hashmarks.repository-evidence-coverage.v1**

Coverage preserves the source of change-set completeness. Completeness uses its own `complete | incomplete | unknown` axis rather than presence/freshness words:

- **repository-observer** — completeness comes from an atomic Hashmarks repository observation;
- **caller-asserted** — completeness is an explicit caller assertion.

Incomplete change observations never prove that a changed path is outside all declared bindings.

### Precision/completeness separation

Range/member precision and change-set completeness are independent authorities:

- a supplied, replay-validated binding delta can make bound-range precision **known** for an observed changed member even when the overall changed-path set is incomplete;
- incomplete change-set authority still keeps `outside_declared_bindings` empty and reports only outside candidates, because unobserved repository changes cannot be ruled out;
- when several bindings share one member, direct range change belongs only to the binding whose exact evidence changed; another binding over the same member may receive a containing-member change without inheriting the first binding's range-content reason;
- bindings with no changed evidence/dependency/relationship authority receive no impact merely because another binding shares the same packet;
- caller-asserted and repository-observer completeness sources obey the same split.

Precise evidence about one observed path therefore never upgrades the completeness of the surrounding repository change set or leaks one binding's direct-evidence authority into another binding.

The packet includes **binding_impacts**, keyed by opaque binding ID, with stable repository-evidence reason codes such as:

- **bound-range-content-changed**;
- **bound-member-content-changed**;
- **bound-member-changed**;
- **bound-member-added**;
- **bound-member-removed**;
- **bound-member-observation-state-changed**;
- **bound-locator-changed**;
- **declared-dependency-changed**;
- **declared-dependency-path-changed**;
- **relationship-evidence-changed**;
- **relationship-locator-changed**;
- **relationship-observation-config-changed**;
- **binding-definition-changed**;
- **bound-member-precision-unknown**.

These are evidence classifications. They are not instructions to run, retry, certify, or invalidate consumer work.

## Bounds

The producer rejects requests beyond the current explicit bounds:

- 256 bindings;
- 256 evidence references per binding;
- 512 declared dependency paths per binding;
- 2,048 unique repository paths per request;
- relationship limit per path between 1 and 1,000.

The exact bounds are part of the current pre-1.0 Python contract and may evolve only with the normal public contract/change process.

## Determinism

Where declaration order has no semantic meaning, Hashmarks canonicalizes ordering before identity construction. Duplicate and overlapping evidence declarations remain explicit evidence; they are not silently deduplicated.

### Evidence declaration topology

Canonical ordering does not erase multiplicity or scope:

- adding or removing a duplicate exact evidence declaration changes `binding_definition_identity` even when every duplicate resolves to the same content identity;
- duplicate occurrence count is consumer-declared evidence topology, not repository content change;
- changing the same path from line evidence to whole-member evidence, or back again, changes the binding definition because the declared evidence scope changed;
- when repository bytes are unchanged, multiplicity/scope transitions do not manufacture direct-content, locator-state, or containing-member changes;
- coverage reports such transitions through `binding-definition-changed` unless an independent repository fact also changed.

The invariant is: **canonicalization may normalize order, but it must never collapse declared multiplicity or scope.**

## Authority boundary

Repository evidence bindings are read-only repository intelligence.

They may expose repository facts, identities, relationships, freshness, completeness, uncertainty, provenance, and deltas. They do not acquire consumer reasoning, workflow, admission, execution, result, or certification authority.

## Neutral source reacquisition descriptor

A consumer can derive a small, portable description of the exact binding
scope from an **already obtained** native bindings packet:

```python
from hashmarks.evidence_context import describe_evidence_binding_reacquisition

reference = describe_evidence_binding_reacquisition(
    binding_packet, binding_id="consumer:contract-a"
)
```

The descriptor contains the original packet, binding-definition and binding
observation identities, repository identity/generation/freshness **at capture**,
and the explicit evidence members/spans, declared dependencies, and relationship
observation configuration needed to make a *new* call to the existing
`repository_evidence_bindings` operation.

It is not a get-by-hash endpoint, a retained packet, a session cursor, a
promise of identical bytes, or proof that the old evidence is currently
applicable. `current_freshness_proven: false` is intentional. The consumer
reobserves the explicitly declared scopes and uses the existing binding delta
and coverage contracts to distinguish preserved localized evidence from
changed/unknown or noncomparable evidence. Hashmarks never stores the agent's
history or decides whether to resume work.

## Descriptor integrity and reobservation comparison

A newly produced `describe_evidence_binding_reacquisition` result adds
`descriptor_identity`, a deterministic domain-separated SHA-256 identity
over its canonical, portable JSON description. The helper remains
repository-read-free and does not create a session cursor or an evidence
lookup service.

```python
from hashmarks.evidence_reacquisition_integrity import (
    validate_reacquisition_descriptor,
    compare_reacquisition_observation,
)

validated = validate_reacquisition_descriptor(reference)
comparison = compare_reacquisition_observation(reference, new_binding_packet)
```

Validation rejects modified selectors, noncanonical paths and member/span
scopes, invalid bounds, changed authority flags and descriptor identity
mismatches. Comparison reports equality of explicitly supplied repository,
binding definition and binding observation identity **claims**, independently.
It always sets `current_freshness_proven: false`, even if packet identity
and observation identity match.

A descriptor digest is **not** a signature or producer authentication. This
helper does **not** revalidate a caller-supplied binding packet, prove current
repository bytes, or decide whether work should resume. To qualify actual
producer packets and local preservation/change, callers must obtain a fresh
CodeMap observation and use the existing
`CodeMap.bindings.delta(before, after)` contract with
both original and fresh native packets. When the original native packet has
not been retained, its opaque identity alone cannot reconstruct that proof.
Do not promote a descriptor's old freshness to current evidence.

## Repeated exact spans in one request

Distinct opaque consumer bindings to the same exact member/line span reuse one
qualified stable byte capture within that request. Each binding still receives
independent output data and the original member revision. Repository admission
and indexed revision are checked before reuse; device/inode/size/mtime/ctime are
request-local mutation guards, never content identities. A changed stamp during
reuse or the final request check raises `UnstableFileError` rather than returning
a clean mixed snapshot. No observation cache survives the request. Unknown,
unsupported and denied evidence gains no additional authority through reuse.
