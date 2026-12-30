# Exact-receipt comparison: measured feasibility, no promotion (#696)

**Decision: no production change and no claim that #696 is complete.** The
[scope inventory](RECEIPT_SCOPES.md) established a same-workspace current
exact-byte reobservation. This follow-up looks for a native, cheaper way
to prove the same current scope. It found no existing qualifying call:
member-revision binding saves request-side source captures, but not
elapsed time or total request and result bytes, and does not carry the
same range evidence. Host-delivered tokens remain unmeasured.

## Existing owners and candidate boundary

- RepositorySource.range_receipt observes the exact selected byte range
  from one bounded stable whole-member read, then qualifies its existing
  generation. Its identity binds full-member revision, coordinates, full
  member size and selected digest, not a standalone repository identity.
  Library callers must reconcile the member; CLI and MCP do this at the
  request boundary. A historical receipt alone does not establish current
  bytes.
- RepositorySource.member(include_bytes=False, verify_indexed_revision=True)
  already verifies the indexed digest through FileDigestStore.digest.
  A warm content digest is reused after checking native device, inode,
  size, mtime_ns, ctime_ns and executable metadata; changed metadata can
  cause stable rehashing. The existing member binding producer uses this
  call. It does not disclose range bytes, range bounds or completeness.
- RepositoryBindings.observe returns explicit member revision with
  repository identity, generation and freshness. Library callers use
  it directly; MCP repository_evidence first synchronizes and observes
  requested bindings. There is no matching CLI binding-observation
  receipt receiver. Library bindings.delta / MCP evidence_comparison
  validate two supplied endpoints; they do not freshly reobserve the
  submitted prior receipt. A descriptor comparison is claim-only as
  detailed in the scope inventory.
- DecisionScope and the existing index/identity/watcher continuity
  own the generation cut; freshness is not a measurement of whether
  individual source bytes have been reread. Never combine an unrelated
  freshness flag with an unverified indexed-member row to claim exact
  current evidence.

A native binding member requery followed by consumer comparison is an
existing bounded member-revision observation, not a new portable range
comparison. There is no reason to introduce a second cache, receipt
registry, secondary watcher, or consumer policy into the observer.

## Reproduction and measurements

Pinned producer: [a289b32](https://github.com/Hugloss/Hashmarks/tree/a289b32bcec266b513c337e922beda0b2fccf7d4),
production source tree 96589607b408e3b7574546aa8d99e8c1d2233121. All subsequent
local checkpoint changes are benchmark/report/evidence only. The driver
and raw JSON files are repository-only, intentionally not shipped in the
source distribution:

- [benchmark driver](https://github.com/Hugloss/Hashmarks/blob/main/benchmarks/receipt_cost_feasibility.py)
- [first range/control pass](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/receipt-cost-feasibility/native-first-pass.json)
- [first member/control pass](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/receipt-cost-feasibility/native-member-first-pass.json)
- [qualified range/control pass](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/receipt-cost-feasibility/native-range-qualified.json)
- [qualified member/control pass](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/receipt-cost-feasibility/native-member-qualified.json)

Run on Linux with locked Python 3.11.18/MCP 2.2.0:

    uv sync --frozen --group test --extra mcp --python 3.11
    HASHMARKS_NO_UPDATE_CHECK=1 taskset -c 4,5 .venv/bin/python -m benchmarks.receipt_cost_feasibility
    HASHMARKS_NO_UPDATE_CHECK=1 taskset -c 4,5 .venv/bin/python -m benchmarks.receipt_cost_feasibility --member-only

Choose any two available cores. Three independent trials per case,
rotating arm order, each with disposable repo/map/state, independently
warmed exact requested scope and actual foreground hashmarks map watch.
The synthetic owner.py is 9,242 bytes and other.py 26 bytes.
The exact-range request is [0,12); the native binding request is one
explicit member with relationships disabled. Rewrites change one
same-size byte (return 1→9) outside that range and restore mtime; the
full-member revision is checked independently against the written
fixture bytes with canonical file-domain SHA-256. Unchanged, outside
edit, rename/delete, watcher loss, reopen and stale controls retain their
different outcomes. The final reruns additionally require each saved
prior to be current and observed, and range priors complete/untruncated;
same selected range digest is verified when the full member changes.
The first passes are retained rather than pooled with final runs.

Measurements include native call elapsed wall time, excluding setup,
edits and watcher readiness. CLI uses the actual entrypoint and JSON
printer in process, including its workspace/map opening and path sync,
not subprocess start overhead. The library arm explicitly synchronizes
the range/member path just as CLI/MCP do. MCP uses the registered SDK
call and serializes both text and structured channels (not JSON-RPC
framing or host processing). Library compact JSON, CLI actual stdout
and SDK serialization sizes are comparable within their own transport,
not across transports. Request sizes omit machine-dependent workspace
and state paths for CLI. No model or host calls are made. The byte/4
token proxy is explicitly **not** a model token count.

The original audit hook counts Python read-open attempts on the two
original fixture paths, not all syscalls or subprocess/watcher I/O.
Additionally the benchmark wraps the existing canonical FileDigestStore
stable byte capture and stable hashing methods, calling the real original
method and counting accepted bytes. These counts include the accepted
digest size, not discarded retry bytes; a Python open counter is separate.
No physical I/O, filesystem metadata, SQLite or background watcher cost
is inferred. Zero request-side opens means only zero counted source opens,
not zero total work. Both arms share the same kind of genuine watcher.
The host was shared but CPU affinity was disjoint; load averages recorded
in the receipts are not an exclusive reservation.

## Cost comparison

The exact-range and member-source calls are the existing full
reacquisition arms for their respective scope. A member-revision binding
is not an equivalent exact-byte artifact; compare only the narrower
revision objective, and keep the differences visible.

### Range and member-revision binding (medians of three trials)

Host load (1/5/15 min) start: 1.86, 1.29, 0.60; end: 1.75, 1.36, 0.70.

| Case | Native arm | Source opens | Accepted captures / hashes (bytes) | Wall ms | Request + result bytes |
| --- | --- | ---: | ---: | ---: | ---: |
| unchanged | library-range | 1 | 9242 / 0 | 1.369 | 1022 |
| unchanged | cli-range | 1 | 9242 / 0 | 27.721 | 1188 |
| unchanged | mcp-range | 1 | 9242 / 0 | 1.948 | 2196 |
| unchanged | library-binding | 0 | 0 / 0 | 2.480 | 1690 |
| unchanged | mcp-binding | 0 | 0 / 0 | 6.096 | 3566 |
| rewrite | library-range | 2 | 9242 / 9242 | 2.153 | 1022 |
| rewrite | cli-range | 1 | 9242 / 0 | 23.177 | 1188 |
| rewrite | mcp-range | 2 | 9242 / 9242 | 2.493 | 2196 |
| rewrite | library-binding | 1 | 0 / 9242 | 4.677 | 1690 |
| rewrite | mcp-binding | 1 | 0 / 9242 | 9.103 | 3566 |
| outside | library-range | 1 | 9242 / 0 | 1.568 | 1022 |
| outside | cli-range | 1 | 9242 / 0 | 23.100 | 1188 |
| outside | mcp-range | 1 | 9242 / 0 | 2.246 | 2196 |
| outside | library-binding | 0 | 0 / 0 | 3.209 | 1690 |
| outside | mcp-binding | 1 | 0 / 26 | 6.499 | 3566 |

### Member source and member-revision binding (medians of three trials)

Host load (1/5/15 min) start: 2.02, 1.17, 0.52; end: 1.93, 1.30, 0.60.

| Case | Native arm | Source opens | Accepted captures / hashes (bytes) | Wall ms | Request + result bytes |
| --- | --- | ---: | ---: | ---: | ---: |
| unchanged | library-member | 1 | 9242 / 0 | 2.085 | 1642 |
| unchanged | cli-member | 1 | 9242 / 0 | 29.502 | 1974 |
| unchanged | mcp-member | 1 | 9242 / 0 | 2.164 | 3549 |
| unchanged | library-binding | 0 | 0 / 0 | 3.218 | 1690 |
| unchanged | mcp-binding | 0 | 0 / 0 | 5.936 | 3566 |
| rewrite | library-member | 2 | 9242 / 9242 | 2.336 | 1642 |
| rewrite | cli-member | 1 | 9242 / 0 | 26.333 | 1974 |
| rewrite | mcp-member | 2 | 9242 / 9242 | 3.510 | 3549 |
| rewrite | library-binding | 1 | 0 / 9242 | 6.727 | 1690 |
| rewrite | mcp-binding | 1 | 0 / 9242 | 9.445 | 3566 |
| outside | library-member | 1 | 9242 / 0 | 1.884 | 1642 |
| outside | cli-member | 1 | 9242 / 0 | 26.199 | 1974 |
| outside | mcp-member | 1 | 9242 / 0 | 2.449 | 3549 |
| outside | library-binding | 0 | 0 / 0 | 3.396 | 1690 |
| outside | mcp-binding | 1 | 0 / 26 | 7.162 | 3566 |

Both independently warmed qualified campaigns, and earlier preserved
passes, have the same negative decision. On unchanged range requery,
the library binding uses zero accepted source captures/hashes versus one
9,242-byte range capture, but is slower (2.480 versus 1.369 ms) and larger
(1,690 versus 1,022 bytes). MCP binding is 6.096 versus 1.948 ms and
3,566 versus 2,196 bytes. Even when comparing the narrower common
whole-member revision objective, source-member and binding still differ
in native evidence; MCP member is 2.164 ms / 3,549 bytes versus 5.936 ms /
3,566 bytes for the binding. The library comparison similarly fails.
The rewrite and outside-file cases fail the same time and bytes gates;
in the latter case the MCP generic binding full sync even reads the
26-byte unrequested other member. One fewer accepted source capture
does not satisfy the declared criteria, and cannot establish total
native read or actual host-token savings.

The final range/control run contains 123 measured cases (105 ordinary,
9 paused-watcher, 9 real mixed-generation), plus 42 separate maintained
retention rows. The final member/control run contains 54 timed cases
(45 ordinary, 9 bounded) and 3 foreign-binding controls. All 159 saved
prior ordinary/bounded cases were current and observed; range/member
priors were complete and untruncated. The two first-pass receipts
preserve their own original measurement rows without merging denominators.

### Integration smoke after subsequent main changes

The report branch was merged with main 03ca7b46d31bee852140124f0c04c840ca61de15
using unchanged production source tree 96589607b408e3b7574546aa8d99e8c1d2233121
and byte-identical historical driver and four original receipts. Local
integration commit 193c4eee81e43232a7991494539ebac0fd274679 had tree
e4d4d0401a9778c3e13cfbc3b86949236c597bc6 (same tree as remote merge
object bc9444f3a1d5d739601a89b3681d106430f32c2e). A single native trial
per case on this integrated tree passed
every control: 41 range/control facts and 14 retention outcomes, plus 19
member/control facts, were exactly equal to trial 0 of the corresponding
qualified historical receipts. Only semantic facts and retention outcomes
were compared; timing, read counts and size measurements were not.
The smoke is not a new performance estimate or replacement for the
historical three-trial campaigns.

The repository-only receipts are
[range integration smoke](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/receipt-cost-feasibility/native-range-integrated-smoke.json)
and
[member integration smoke](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/receipt-cost-feasibility/native-member-integrated-smoke.json).
Run the same driver with TRIALS temporarily set to 1 in an importing
Python process to reproduce the smoke. The full campaigns remain pinned
to their original producer and conditions.




## Correctness controls

All observed Source member revisions matched the independent target
oracle. A rewrite outside the selected 12 bytes changes the
full-member-bound identity, even though the selected bytes match.
An outside-file edit cannot certify that file or the unreported remainder.

- **Rename/delete:** the original path is known absent, but the range is
  unavailable and completeness/truncation unknown. No move inference or
  replacement range is made. The native binding row is known absent; its
  outer explicit-declared-evidence completeness does not establish a
  replacement or an unobserved scope.
- **Watcher loss:** the real foreground watcher is stopped; the range or
  member can still be observed and equal the original, but freshness is
  unknown. No unchanged-current conclusion follows. Reopening on the
  same durable state with valid watcher continuity does allow equality;
  source range does not gain a portable repository binding on reopen.
- **Bounds:** all three range entry points reject the 12-byte budget
  against the 9,242-byte member as unavailable/unknown, even when
  generation freshness is current. No bounded prefix becomes a receipt.
- **Foreign:** two different disposable repositories with identical bytes
  yield equal bare source-range identities. Native member binding
  repository identities differ and native bindings.delta rejects
  cross-repository endpoints. A portable receipt must carry an
  validated binding to an independently trusted repository identity rather
  than infer one from content equality. A digest is not authentication.
  Existing native binding identity is the owner, not a new history store.
- **Mixed generation:** in each actual library, CLI and MCP range call, an
  instrumented native capture invokes a real separate CodeMap writer
  publishing an outside-path edit between stable byte capture and
  freshness read. Only scheduling is controlled; the original stable read,
  source result and actual publication are native. The member identity
  may remain equal and the range observed, but all returned freshness
  states are stale. A current-unchanged claim is inadmissible.
- **Retention:** reuse the maintained #714 native SDK task-error controls
  with their own tiny fixtures. Full v5 can compare on a reopened server
  with same valid repository/task/generation cut (still unknown freshness
  without watcher); same-session one-field references are not portable.
  Eviction after four newer baselines, tampered envelope, malformed
  receipt-only input, wrong task, stale generation and foreign full
  packet retain their observed error classifications. Do not mix task
  baseline cache cost with Source receipt cost.

### Negative control: clean index continuity is not selected-byte proof

Pause the benchmark's own real foreground watcher (SIGSTOP) immediately
after a qualified clean observation. Make the same-size, restored-mtime
rewrite before the still-live heartbeat expires; do not reconcile first.
Resume the watcher in a finally block and stop it normally afterward.

The default metadata-only member row can still report the old indexed
revision while the generation continuity flag is current: this is a
counterexample to a **hypothetical** zero-read shortcut that combines
those two facts as proof of freshly observed exact bytes. It is not a
defect in the existing documented indexed-row observation; that row
does not claim source bytes. The existing verify_indexed_revision=True
member path instead reads/re-hashes and returns unknown with
member-revision-mismatch. The unrefreshed actual Source range similarly
returns unavailable/no observation identity, despite the separate
freshness flag being current. This is correct fail-closed behavior:
current index continuity is neither selected-byte availability nor
complete scoped evidence.

## Delivery gate and exact next prerequisite

The #714 cost gate requires strictly fewer total observed reads, no
median wall-time increase and strictly smaller complete request+response
cost at the **same qualified scope**, plus actual delivered host tokens
including follow-ups. The observed generic binding route has an
independent use as repository-bound member-revision evidence and can
reuse native digest observations; on the tested narrow scope it is not
a qualifying replacement. Its SDK call has more overhead and bytes;
the range receipt requery is already one native stable source capture.
Adding a supposed receipt comparator to the CLI/MCP solely to compress
a response would not establish a cheaper equal-authority observation.

Next prerequisite, before estimating any extension: demonstrate a
compact existing-owner projection that validates a prior
repository-bound complete exact member (or range-bound observation),
reobserves the same admitted member revision with existing
FileDigestStore and DecisionScope authority, and reports qualified
changed/unchanged/unknown without broad full-sync overhead or reducing
evidence. Measure it under the frozen scope and same transport against
independently warmed full reacquisition, with producer/background read
cost accounted for; preserve all fail-closed controls. A portable range
prior still lacks standalone repository binding in the current Source
contract. Only after a candidate meets the native cost gate should the
external paired host trial test actual model tokens and follow-ups at
equal correctness. No model-token evidence exists in these runs.

This is a bounded negative feasibility result, not a proposal for a
speculative API, a new freshness authority, or a decision to waive any
gate. Leave #696 **open and unestimated**. No production schema,
receipt receiver, watcher behavior, or agent-study changes.
