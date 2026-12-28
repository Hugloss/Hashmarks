# Receipt scopes for current-evidence comparison (#714)

A receipt is not one thing. Each scope below has its own producer,
binding, and expiry; a comparison is eligible only when the receiver
can revalidate the producer's claim for the exact scope.

| Scope | Producer | Binding | Generation | Coverage / truncation | Expiry |
| --- | --- | --- | --- | --- | --- |
| Retained task baseline | `HashmarksMcpSurface._retain_baseline` | `evidence_packet_identity` of the full default packet | Packet's generation at emission | Full packet, bounded by `limit`/`per_role`/`token_budget` | Same server process only; at most 4 retained (oldest evicted) |
| Decision-evidence receipt | `TaskReceiptsMixin._decision_evidence_receipt` | `repository_identity` + `task_identity` + role anchors + verification-plan digest | `codemap_generation` + `identity_generation`, `stale` flag travels with it | Role anchors only; no source bodies | Portable across sessions, but identity equality is not freshness |
| `source_observation` member | `RepositorySource` | Member path + revision (file digest) | Current generation at read | One member, byte-bounded | Immediate; re-read to revalidate |
| `post_change` delta | `RepositoryChanges.task_delta` | Previous v5 packet (validated) or retained reference | Previous packet's generation vs current | Changed paths only; remainder unobserved | Previous packet must be the exact prior default packet |
| Reacquisition descriptor | `compare_reacquisition_observation` | Supplied claim descriptor | None (claim only) | Supplied scope only | Never proof of freshness; native packet must be revalidated via its producer |

## Malformed/misbound vs valid-but-unprovable

- **Malformed or misbound**: wrong schema, foreign repository identity,
  or a `source_evidence_identity` this server never retained →
  `stale-or-foreign-evidence`. The receiver rejects; it does not guess.
- **Valid but unprovable**: a well-formed receipt whose generation is
  stale, whose freshness is `unknown`, or whose scope was truncated.
  The comparison reports the gap; it never promotes the receipt to
  "unchanged".

## "Unchanged" is defined narrowly

`unchanged` may be reported only for a complete, current observation
of the exact scope (proven freshness, complete coverage, no
truncation). Equal descriptors, equal identities, or a retained
baseline alone never prove it.

## One end-to-end eligible scope

Same-session `post_change` against a retained default packet: the
smallest supported request is `task_evidence` (default mode) followed
by `post_change` with `{"source_evidence_identity": <identity>}` and
the changed paths. Everything else requires the full previous packet
or a fresh producer observation.

## Cost note

Retained-reference resolution is O(1) (one dict lookup); full
reacquisition re-runs the producer. Sizing any extension (#696) waits
on measured costs from the paired study, not on this inventory.
