# Hashmarks 0.37.0 navigation-profile self-dogfood

## Review outcome

The released navigation profile is useful on Hashmarks itself. It exposed a
function-local import resolution gap, two plausible shared-projection cleanups,
and presentation improvements. It also exposed several matches that should be
left alone. A separate newline fixture reproduced a physical-line counting defect.

This is a findings and evidence PR. It proposes follow-up work for review; it does
not implement a refactor, change a product contract, or certify the release.
All proposals remain within the repository observer boundary. Priorities below
are reviewer recommendations, not new Hashmarks output semantics.

| ID | Review priority | Finding or proposal | Evidence status |
| --- | --- | --- | --- |
| NP-1 | First | Resolve unshadowed function-local `from` imports in structural locality | Observed on Hashmarks; corroborated by a module/local/rebound control |
| NP-2 | Next | Show overlap group terms and explicit site omissions in the table | Confirmed presentation omission; JSON already contains the facts |
| NP-3 | Next | Keep one impact-role projection in the existing owner | Matching source and 9 controls; maintenance proposal, no current divergence |
| NP-4 | Later | Share the small ownership-summary projection if its contract is intentionally common | Matching source and 4 controls; maintenance proposal |
| NP-5 | Next small correctness fix | Count CR-only physical lines consistently | Reproduced on a separate fixture, not on the checked-in LF source |
| NP-6 | Next documentation change | Teach the root → subsystem → explicit-target workflow | Real scan limits and scope differences; current bounds are documented |

The strongest follow-up is NP-1. Hashmarks uses local imports to keep dependency
loading bounded, and its own public navigation entry point currently loses the
edge to its implementation. NP-2 is a small, independent presentation change.
NP-3 is the strongest maintenance candidate, subject to the existing refactor
qualification requirements.

## Frozen inputs and execution

- Release: [v0.37.0](https://github.com/Hugloss/Hashmarks/releases/tag/v0.37.0),
  published 2026-12-13 at 12:24:25 UTC.
- Source: [`be5e5b7f7444492bec6b0c5d6c38e167aade8e74`](https://github.com/Hugloss/Hashmarks/tree/ef3de4c51306065bf960b319a05a7bbb3bf57854).
  `main` and the release tag pointed to this commit when the runs began.
- Executable: the published `hashmarks-linux-x86_64`, reporting version 0.37.0.
- Verified binary SHA-256:
  `f3496b0e14b5b4b085fdee7b21fc5fa98f2d114661bf912c615421b4ee7d0929`.
- Linux x86_64; executable invocations restricted to CPU cores `0,1`.
- Repository state was stored outside the checkout. The self-profile runs
  preceded the addition of this report and its evidence files.
- All eight retained self-repository JSON packets bind repository identity
  `sha256:8c91d13106ee1be860d26b95e805d380c1522efbb66d2165f7076fcd516cd6d5`.

The [manifest](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-0.37.0/manifest.json) records commands,
raw artifact checksums and diagnostic wall times. The
[reproduction guide](evidence/navigation-profile-0.37.0/REPRODUCE.md) includes the
scoped commands, fixture reconstruction and direct-helper characterization.
These are local observations, with no hosted benchmark campaign.

## What the released profile observed

Each automatic profile selected five longest indexed callables. Target selection
and overlap-file sampling are separate scopes. Context is the union of selected
declarations and resolved direct callees, not a measure of execution or human effort.

| Scope | Eligible callables | Selected context lines | Context files | Overlap files observed | More overlap files | Matching body groups | Repeated-default groups |
| --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| Repository root | 12,581 | 2,672 | 8 | 256 | Yes | 6 | 181 |
| `hashmarks/` | 4,557 | 2,350 | 6 | 256 | Yes | 5 | 187 |
| `hashmarks/codemap/` | 3,379 | 1,030 | 6 | 184 | No | 4 | 121 |

Sources: [root](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-0.37.0/root-cold.json),
[production](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-0.37.0/production.json), and
[CodeMap](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-0.37.0/codemap.json).
The CodeMap file sample did not hit the file bound, but 19 bodies exceeded the
512-node comparison bound and group/site previews were still bounded. This is
not a complete semantic-duplication audit.

The production sample illustrates why span length alone is not a refactor verdict:

| Target | Declaration span | One-hop context | Context files | Observed unresolved calls | Call bound reached |
| --- | ---: | ---: | ---: | ---: | --- |
| `maven_dependency_observation` | 360 | 373 | 1 | 3 | Yes |
| `uv_lock_dependency_observation` | 255 | 272 | 1 | 1 | Yes |
| `dependency_query` | 218 | 275 | 1 | 11 | Yes |
| `build_server` | 203 | 1,425 | 3 | 0 | No |
| `_register_agent_evidence_tools` | 163 | 191 | 2 | 0 | No |

The Maven/uv adapters translate different producer formats. Their sizes and
shared default names do not justify merging their responsibilities. The MCP
server sample has a much larger context than its own span; that is an inspection
signal, not proof that registration should be split.

The root cold run took 26.64 seconds and the repeated root run with persisted
state took 7.23 seconds. Their JSON outputs are byte-for-byte identical. The
production and CodeMap invocations took 8.24 and 6.45 seconds respectively.
These single observations include executable startup and explicit sync. They
are not a controlled optimization benchmark, and no product speedup is claimed.

## NP-1: function-local from-imports lose a known repository edge

**Classification: OBSERVER; confirmed resolution-coverage gap; REFACTOR INTERNALLY.**

The self-profile of
[`RepositoryStructure.navigation_profile`](https://github.com/Hugloss/Hashmarks/blob/ef3de4c51306065bf960b319a05a7bbb3bf57854/hashmarks/codemap/structural_locality.py#L904-L917)
reports 14 context lines, one symbol, one file, and one external-or-unindexed
call. The function contains a direct local import of `navigation_profile` from
`.navigation_profile` and immediately calls it. The imported implementation is
an indexed repository function, yet it contributes no resolved callee context.
See [the public-entry profile](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-0.37.0/navigation-public.json).

A minimal package confirms the scope distinction with the same helper:

| Call form | Context lines | Symbols | Files | External or unindexed calls |
| --- | ---: | ---: | ---: | ---: |
| Module-level `from .callee import helper` | 5 | 2 | 2 | 0 |
| Function-local `from .callee import helper` | 3 | 1 | 1 | 1 |
| Function-local import followed by `helper = replacement` | 4 | 1 | 1 | 1 |

The [control profile](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-0.37.0/local-import-profile.json)
and [local-import detail](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-0.37.0/local-import-local-detail.json)
retain the exact packets. The latter already lists `pkg/callee.py::helper` as a
candidate but leaves `resolved_symbol_id` null. The rebound case is a safety
control: it must remain non-exact.

The relevant branch is
[`_python_plain_call_binding`](https://github.com/Hugloss/Hashmarks/blob/ef3de4c51306065bf960b319a05a7bbb3bf57854/hashmarks/codemap/structural_locality.py#L271-L291):
local bindings are checked for a nested declaration, without qualifying a local
import through the existing import owner.

**Proposed change:** qualify an unshadowed local `from` import in its lexical scope
through the existing import identity machinery. Preserve ambiguity after
rebinding, conditional/conflicting imports, cycles and existing traversal bounds.
Do not resolve calls merely because one short-name candidate exists.

**Acceptance:** the local and module import controls both resolve the exact
helper; the rebound control remains non-exact; the real Hashmarks facade gains
its implementation edge; public profile/detail dimensions remain consistent.
This improves recall. The current packets do not claim that the omitted
repository edge is absent, so this is not a false-absence finding.

Calls such as `structure._locality_graph(...)` in `_measure` are a different case:
the receiver is a parameter. Its annotation alone does not establish a concrete
runtime object. The retained [detail](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-0.37.0/navigation-self-detail.json)
preserves that uncertainty, which should not be removed by this repair.

## NP-2: explain overlap groups in the table

**Classification: OBSERVER; presentation proposal; KEEP COHESIVE.**

The native JSON includes `shared_terms` for name groups, `key` for defaults, and
the observed `site_count`. The
[`_overlap_rows` renderer](https://github.com/Hugloss/Hashmarks/blob/ef3de4c51306065bf960b319a05a7bbb3bf57854/hashmarks/navigation_table.py#L32-L59)
does not display the grouping terms or an explicit count of omitted sites.

For example, the production output says `6 sites` for `_FIELDS` but prints four
locations. The explicit review-pair profile has a `change impact` group with
12 sites and a four-site preview. The table already says “showing 8 of 187”
for default groups, so the same clarity can be used within each group.
See [captured terminal output](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-0.37.0/production-table.txt)
and [review-pair JSON](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-0.37.0/review-pairs.json).

**Proposed change:** display the existing group term/key and “showing 4 of 12
sites.” Keep terminal escaping and continue withholding authored default values
and body hashes. This needs no new analysis, ranking or truth owner.

**Acceptance:** formatter cases for distinct groups with similar previews,
omitted sites, zero groups, and terminal-sensitive identifiers. The native JSON
and its evidence identity remain unchanged.

## NP-3: retain one impact-role projection

**Classification: OBSERVER; maintenance proposal; REFACTOR INTERNALLY.**

The profile found the same 19-line mapping in
[`_ImpactState.roles`](https://github.com/Hugloss/Hashmarks/blob/ef3de4c51306065bf960b319a05a7bbb3bf57854/hashmarks/codemap/change_impact.py#L142-L160)
and
[`_change_impact_roles`](https://github.com/Hugloss/Hashmarks/blob/ef3de4c51306065bf960b319a05a7bbb3bf57854/hashmarks/codemap/change_relationship_projection.py#L34-L52).
They use the same domain classifier and ordered role rules. Nine direct-helper
controls agreed with explicit expectations, including production
`src/test_factory.py`, multi-role `schema.json`, `AGENTS.md`, and an unknown file.
The [characterization receipt](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-0.37.0/overlap-characterization.json)
records every input and output.

**Proposed change:** keep the pure role mapping in the existing
`change_relationship_projection.py` owner and let both consumers use it.
Keep the accumulators separate: changed-path visibility, owner prioritization,
verification attachment and graph provenance are different responsibilities.
The value is reducing two maintenance sites for one domain rule; no current
divergence or runtime benefit has been demonstrated.

**Acceptance:** preserve ordering, multi-role output, fallback `other`, visibility
and bounds. Freeze and rerun the relevant existing tests in
`tests/test_task_change_impact.py` and `tests/test_codemap_derived_graph.py`, and
complete the repository's pre/post locality and behavior-preservation evidence.
The current profile still has one unresolved call for each role function, so
the refactor qualification gate is not closed by this report.

## NP-4: review the repeated ownership summary

**Classification: OBSERVER; lower-priority maintenance proposal; REFACTOR INTERNALLY.**

[`RepositoryCrossRepository._cross_ownership_projection`](https://github.com/Hugloss/Hashmarks/blob/ef3de4c51306065bf960b319a05a7bbb3bf57854/hashmarks/codemap/cross_repository_evidence.py#L153-L163)
and
[`EvidenceFreshnessMapMixin._ownership_projection`](https://github.com/Hugloss/Hashmarks/blob/ef3de4c51306065bf960b319a05a7bbb3bf57854/hashmarks/codemap/freshness_map.py#L61-L69)
copy the same four existing fields: `status`, `selected`, `via`, and `owner_path`.
Four controls for missing, null, ambiguous and resolved input produced the same
expected results. Ambiguity and absent keys are preserved.

**Proposed change:** if reviewers confirm one intended projection contract,
reuse a pure projection within an existing projection owner. Keep cross-repository
composition and freshness authority separate. A new global manager or small
forwarding-only module is not justified by this match.

**Acceptance:** retain missing-versus-null behavior, field order, ambiguity and
packet identities. Use the existing cross-repository evidence-packet and
freshness-map tests for semantic coverage. There is no demonstrated divergence
or measured performance improvement, so leaving this small duplication in place
is also a reasonable review decision.

## NP-5: physical file lines disagree with Python spans for CR-only input

**Classification: OBSERVER; confirmed metric defect in a supplemental fixture; REFACTOR INTERNALLY.**

The released binary observes these 46 bytes:

```python
b"def example():\r    value = 2\r    return value\r"
```

It returns declaration lines `[1, 3]`, `span_lines=3`, and context 3, but
`file.lines=1`. The complete [packet](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-0.37.0/cr-only-profile.json)
is retained. This is not a finding that Hashmarks' checked-in source uses CR-only
newlines; the repository uses LF.

[`_file_metrics`](https://github.com/Hugloss/Hashmarks/blob/ef3de4c51306065bf960b319a05a7bbb3bf57854/hashmarks/codemap/navigation_profile.py#L129-L138)
counts LF bytes, while the existing Python physical-line convention recognizes
LF, CRLF and CR. The documented `FileLen` meaning is physical file lines.

**Proposed change:** align this metric with the existing physical-line convention,
preserving byte length and source bytes. Do not treat arbitrary Unicode separators
or form feeds as Python physical newlines.

**Acceptance:** LF, CRLF, CR-only, mixed newlines, empty input and an unterminated
last line. The three-line control must report `file.lines=3`.

## NP-6: make the narrowing workflow easy to discover

**Classification: OBSERVER; documentation proposal; KEEP COHESIVE.**

The root and production overlap samples both reached 256 files. The CodeMap
sample covered all 184 eligible files but still had body/group/site bounds.
Automatic root selection also included the test fixture `native_packets`, which
is expected because automatic selection includes tests in scope.

**Proposed documentation sequence:** root orientation, a production subtree,
a smaller subsystem, then explicit `path::qualname` targets. Freeze those exact
targets when comparing revisions. Use `structural-locality` for edge details and
supported larger bounds when needed. Do not change the default ranking or hide
tests to make the sample look cleaner.

The `Tests` column needs the same careful interpretation. `_measure` reports 90
related files and shows three alphabetically selected paths; it is not direct
assertion coverage. The complete retained detail omits
`tests/test_navigation_profile.py`. Its file-import route through
`mcp_surface.py`, `mcp_server.py` and `cli.py` needs four reverse hops, while the
profile's verification depth is three. This is a bounded-scope limitation, not
proof of no tests or a reason to run all related files. Keep the existing caveat
prominent and direct reviewers to the actual assertion owners.

## Matches and suspicions deliberately left alone

| Observation | Decision and reason |
| --- | --- |
| Identical `_identity` bodies in `qualification_units.py` and `qualified_identity.py` | KEEP COHESIVE. Their `_canonical_bytes` globals differ: one rejects NaN, the other emits it. Both outcomes were executed and retained. Matching body syntax does not prove equivalent behavior. |
| `_task_action_verification_plan` and `_task_decision_verification_plan` | KEEP COHESIVE. Both already delegate to `VerificationPlanMixin._task_selection_plan`; there is one semantic policy owner. No navigation or maintenance benefit from removing the wrappers was measured. |
| Two constructors assigning `self.changes` and `self.tasks` | KEEP COHESIVE. Different evidence owners do not need a new shared base for two assignments. |
| Different `_ADAPTER_SEMANTICS` and `_MAX_GROUPS` values | KEEP COHESIVE. Producer semantics and observation families differ. Same spelling is not shared authority. |
| `_MAX_CHANGED_PATHS=256` at MCP and verification boundaries | KEEP COHESIVE pending evidence of a shared contract. A transport bound and a domain bound can intentionally match. |
| Type-annotated receiver calls left non-exact | LEAVE ALONE for this review. A type hint does not prove concrete receiver identity. |
| Missing verifier paths beyond depth three | LEAVE ALONE as a correctness claim. Scope and assertion ownership must be inspected separately. |
| Repeated graph/verification work for several targets | INSUFFICIENT EVIDENCE for optimization. Source inspection suggests possible operation-local reuse; no repeated-work count or controlled timing experiment was performed. |

The release correctly preserves `negative_evidence_admissible=false` in all
retained navigation profiles. No observed match authorizes automatic editing.
No external dependency implementation was analyzed.

## Validation and review boundary

- The published executable's checksum and reported version were verified.
- Eight self-repository packets share the frozen repository identity; the cold
  and warm root packets are byte-for-byte equal.
- Existing focused tests: **35 passed** in 0.95 seconds, using the committed
  frozen development lock and Python 3.12.16. See
  [the log](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-0.37.0/focused-tests.txt).
- Direct helper controls: **9 role inputs, 4 ownership inputs, and 2 expected
  serializer outcomes passed**. These characterize the selected helpers, not
  end-to-end equivalence.
- The local-import positive/negative controls and CR-only fixture were executed
  with the same released binary; their identities remain distinct from the
  Hashmarks checkout.
- An initially misspelled explicit target failed with exit 1 and empty stdout.
  Its [stderr](https://github.com/Hugloss/Hashmarks/blob/eda97ae9055d61bf889a608950d8811ee9de1c4a/docs/qualification/evidence/navigation-profile-0.37.0/invalid-target.stderr.txt) is
  retained; the corrected run is `review-pairs.json`.
- All 19 original evidence artifacts passed byte-count/SHA-256 checks, and all
  13 native packet identities recomputed correctly. No raw packet was rewritten.
- `make agent-finish` passed portable hygiene, canonical formatting and the full
  configured Ruff check; all 1,088 source files were left unchanged. The initial
  offline Ruff availability probe failed, but the final check obtained the
  configured locked tool successfully. No alternate formatter was used.
- `make agent-preflight` also passed the zero-debt and file-size gate: zero rule
  findings and no oversized production files. `git diff --cached --check` passed.

The evidence supports reviewing the bounded follow-ups above. Production edits,
complete refactor qualification, broad release validation and any claimed
optimization benefit require their own subsequent work.
