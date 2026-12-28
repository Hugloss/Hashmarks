# Which evidence can be compared now?

An identity selects previous evidence. It cannot certify current files.
Use the same workspace, task and compatible generation when comparing a
task packet. A reported-path comparison cannot cover the unreported remainder.

| Input | Receiver and binding | What it can establish | Lifetime and gaps |
| --- | --- | --- | --- |
| Full v5 task packet | Library `task_delta`, CLI `post-change` and MCP `post_change` validate the previous task, repository, generation, context and packet identity | Differences in the caller's reported paths relative to the bounded baseline | Can cross processes if still valid. An intervening generation can invalidate the baseline. |
| Retained initial envelope or one-field reference | `HashmarksMcpSurface._comparison_packet` looks up the full packet by `source_evidence_identity` and checks exact bytes for an initial envelope | Same reported-path comparison as a full packet | Same surface only, up to four distinct baselines. Encoded v5 and optional initial bytes are each limited to 262,144 bytes. Eviction or closing the surface ends reuse. |
| Decision evidence receipt | `task_receipts.py` binds task, repository, role anchors, generation and verification evidence | Selected evidence and its reported freshness | No content body or guarantee of later continuity. A receipt alone is not a v5 input. |
| Source member observation | `RepositorySource` reads one admitted path and revision subject to byte bounds | Current evidence for that member | Another observation is needed after a change. A bounded read does not prove a global negative. |
| Reacquisition descriptor | `compare_reacquisition_observation` compares supplied descriptions | Descriptor differences | Equality leaves current producer evidence unverified. |

Use [the retained-reference example](../integration/MCP.md#comparing-against-a-pre-edit-observation).
The default MCP `task_evidence` request supplies an initial envelope. Take
its `source_evidence_identity`, not the initial packet's own identity.
A later `post_change` call supplies the same task and changed paths.
An unrecognized or evicted reference fails as `stale-or-foreign-evidence`.
Malformed requests can fail as `invalid-request`. A mismatched generation
is a continuity failure. The CLI needs the full saved v5 packet.

## Same-session controls

In an isolated two-file Python fixture the owner returned 1 and a second
module returned 2. The task was “change owner behavior”. The equal-size
rewrite changed 1 to 9, and the rename reported both paths. Each comparison
ran through the Python MCP surface in a fresh session with no watcher.
Three trials per case measured medians. Time includes the surface call.
Counts are Python audit events for opening the two original source paths,
not total I/O. The full request came immediately after each comparison on
the warmed surface. This ordering is not a paired latency experiment.

| Reported case | Path result | Delta / full opens | Delta / full ms | Delta / full compact JSON bytes |
| --- | --- | ---: | ---: | ---: |
| Same content | unchanged | 9 / 11 | 11.27 / 7.88 | 376 / 4,217 |
| Equal-size rewrite | changed | 10 / 11 | 12.94 / 7.54 | 544 / 4,217 |
| Delete | removed | 0 / 0 | 8.98 / 4.36 | 2,449 / 3,243 |
| Rename | removed and added | 0 / 0 | 13.26 / 8.09 | 1,627 / 4,221 |
| Edit outside reported scope | reported member unchanged | 9 / 11 | 11.26 / 7.68 | 376 / 4,217 |

Every delta reported `freshness=unknown`. The new name falls outside the
two original paths counted by the audit hook. Zero opens here cannot
prove zero work. The exact changed-path result and the unobserved remainder
must stay distinct. The controls in [the receipt tests](../../tests/test_receipt_current_evidence.py)
also exercise stale references, eviction and outside-scope edits.

## What remains open

Require one supported call with complete, fresh evidence for the declared
scope before treating unchanged as a current-evidence conclusion. Compare
total reads and elapsed time with independently warmed full reacquisition,
and measure actual delivered tokens including follow-ups. A dictionary
lookup is only one part of the call. The trials above observed smaller
responses but higher median latency in that order. Host tokens, matched
budgets, cross-interface races and an eligible complete scope remain
unproven. Keep #696 unestimated pending #714.
