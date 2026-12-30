# Existing native locator cost and coverage (#796)

## Scope and protocol

This observation-only qualification asks whether existing inexpensive native
surfaces can locate code and relevant verification paths before constructing
a complete task-evidence packet. It follows the latency attribution in #775
and complements #782 (measured internal owner), #695 (first-response disclosure)
and #720 (agent targets before tuning). It is not the #793 agent comparison,
#794 plain CLI output work, a new ownership primitive, a ranking/default
change, a sufficiency claim or a token-saving claim.

The corpus and installed product source are the public Hashmarks commit
`0239889785812513193929f41091bcf65a8352ca`, Git tree
`a34fc4bb2bd09c8c2297da94c75dec2917c304c4`, version 0.39.1. The source
checkout was clean and pinned across calls. Python 3.12.16; two reserved CPU
cores (affinity 0,1); same host; ordinary concurrent host load, no low-load
performance target. Native CLI used a copy of the preindexed public corpus
state from a prior pilot, and native SDK arms separately copied that same
state. All CLI requests used actual installed CLI subprocesses. SDK requests
used a retained native `build_server` and `call_tool` (not stdio or ChatGPT
host timings); server construction is explicitly separate. Two sequential
trials per request with caches retained between calls; not a confidence interval.
Optional syntax extra present in the CLI and matched SDK; a separate negative
control used MCP without syntax. The latter triggered a real incompatible
analysis-scope rebuild and is not directly comparable to preindexed latency.
Both matched and mismatched stores contained 1,924 file-map rows and exact
ordered path/digest inventory SHA-256
`03d68371ce1621eb459c06fa95cb83a31e07f053a384a4499a8b9c87a7d2b9f3`.
The backend is WorkspaceMapStore / SQLite 3.55.0. Matched analysis scope
`13bbb037…` uses parser configuration `6df62db5…`; mismatched scope
`51007965…` uses parser configuration `9dd93ba8…`. Full identities and the
unchanged policy fingerprint are retained in scope provenance; the rebuild
changes the parser/scope qualification, not target source inventory.

The exact task across surfaces was:

> background repository watcher missed an edit and deletion; incomplete event
> batch, expired continuity or changed index generation; what happens if
> watcher ownership replaced during publication?

A known path or keyword is additional input, not a result of a blind agent
trial. The tested keyword is `watcher continuity`; the exact symbol search
term is `watch_continuity`; the hypothesized member is
`hashmarks/codemap/watch_continuity.py`. Source readback independently checks
whether returned locators help answer the question.

## Native CLI (preindexed, syntax available)

| Request | Wall seconds, trials 1 / 2 | Bytes, trials 1 / 2 | Result boundary |
| --- | ---: | ---: | --- |
| `rg --files` filtered for watch/continuity | .0273 / .0181 | 328 / 328 | Paths only |
| `find` full task, limit 8 | 1.9621 / 1.0963 | 3,989 / 3,989 | Bounded candidate retrieval |
| `find` keywords, limit 8 | 1.1517 / 1.0145 | 3,598 / 3,598 | Bounded candidate retrieval |
| `find` exact identifier, limit 8 | 1.0850 / .9636 | 3,673 / 3,667 | Exact candidates, uniqueness not admissible |
| `tests` known path, depth 2, limit 8 | 1.3048 / 1.1179 | 4,976 / 4,976 | Bounded import/relationship witness |
| `task-evidence` initial, explicit limit 8 / per-role 3 / budget 1200, no presentation | 4.4694 / 3.8047 | 6,632 / 6,632 | Encoded initial packet, not directly readable |
| `task-evidence` initial with text, default bounds | 10.0516 / 9.6989 | 18,439 / 18,484 | Encoded packet plus readable projection |
| `repository-intelligence-query` verification explanation, known test member | 2.6580 / 3.8561 | 1,146 / 1,146 | No edit-owner, empty facts |
| `repository-intelligence-query` freshness, known member | 4.5886 / 4.8862 | 1,840 / 1,840 | All reported authorities unknown |
| `change-impact` known member | 3.2124 / 2.8039 | 4,097 / 4,097 | Bounded reverse impact, external owner |

CLI bytes are measured stdout, including formatting. Native SDK bytes are
serialized SDK result, text content and structured content measured separately
in the receipts; none represent actual host charging or total agent context.
Exact response hashes sometimes vary (candidate scores/format or identity),
so exact byte parity is not claimed where hashes differ.

## Independent evidence findings

- General `find` locates `tests/test_codemap_watcher.py::test_watcher_reconciles_missed_edit_and_deletion`
  and the broad `RepositoryIndex` class but omits `index_watch.py` and
  `watch_continuity.py` at this bound. Keyword `find` surfaces the latter via
  constants/file and relevant test symbols but misses `index_watch.py` and
  the partial/full publication owner. Exact identifier lookup reveals
  `RepositoryIndex.watch_continuity` (1315–1318) and
  `WatchContinuityRecord.continuity_for` (211–223); no `find` result proves
  owner, absence or freshness. Freshness remained unknown, bounded retrieval
  incomplete and query omissions explicit; exact uniqueness not admissible.
- The known-member `tests` control identifies four direct import relationships,
  including `tests/test_codemap_watcher.py` and
  `tests/test_index_watch_lifecycle.py`, with 61 observed test paths at depth
  two, eight displayed and 53 omitted. Static imports are not executed test
  selection, coverage or sufficiency. No standalone tests tool is registered
  in the 15-tool MCP catalog.
- The known-member `change_impact` names both actual direct implementation
  paths `hashmarks/codemap/index_watch.py` and
  `hashmarks/codemap/indexing_lifecycle.py`, and both behavioral test files;
  the native result is advisory, owner external, completeness not claimed.
  Independent pinned source readback confirms `_IndexWatchSession.reconcile`
  at 171–197 decides bounded or full sync, `publish` at 116–145 fences
  continuity, `WatchContinuityRecord.continuity_for` at 211–223 qualifies
  coverage, and `RepositoryIndex.sync` at 1102 onward rechecks watcher
  authority inside publication. Test readback confirms missed edit/deletion
  cases at 390–430 and admission race at 607 onward, and unknown/incremental
  watcher cases at 119 and 188 in `test_index_watch_lifecycle.py`. These are
  observed implementation and behavior-test locators, not an execution claim.
- Initial task evidence leaves owner null/ambiguous, candidate
  `NativeLinuxBatchWatcher`, selected test `test_codemap_watcher.py` without
  a qualified test symbol, and unknown freshness (`filesystem-continuity-unproven`).
  Default readable text additionally exposes exact `RepositoryIndex.watch_continuity`
  as a source candidate; that is not unique authority. The faster bound keeps
  ambiguity instead of improving it. The verification-explanation facet says
  `no-edit-owner` and has empty facts; the freshness facet reports unknown
  ownership, impact and verification membership. These are legitimate negative
  observations, not missing-output bugs.

A conditional sequence `find 'watcher continuity' --limit 8`, then known-path
`change-impact`, then read the pinned source yields the needed implementation
and test *locators* in 3.82–4.36 seconds of observed CLI tool time (excluding
reasoning and source read). Ordinary filename search in the same environment
is much faster and also identifies the relevant files, but without native
relationship/qualification evidence. Neither sequence is an independently
scored agent-answer or general unknown-owner replacement. The evidence supports
using exact-symbol and conditional structural queries when the caller can name
an input, not changing the default for an unknown behavior task. The next
optimization should remain owned by the measured task-evidence work in #782;
no new query/graph/ownership engine is justified by this case.

## Native SDK repeats and optional-syntax negative control

Matched install includes `mcp==2.2.0`, `tree-sitter==0.26.0`,
`tree-sitter-language-pack==0.13.0` and the same bundled grammar versions as
CLI. Native server construction took 2.317 s. Generation remained 2. Both
matched trials' structured `find` (all three inputs) and `change_impact`
packets exactly equal the corresponding CLI JSON, including qualification.

| Matched native request | Wall seconds, trials 1 / 2 | Text bytes, trial 1 / 2 | Structured bytes, trial 1 / 2 |
| --- | ---: | ---: | ---: |
| General find | .7568 / .0355 | 3,091 / 3,091 | 3,091 / 3,091 |
| Keyword find | .0158 / .0181 | 2,730 / 2,730 | 2,730 / 2,730 |
| Exact find | .0134 / .0449 | 2,810 / 2,804 | 2,810 / 2,804 |
| Known-member impact | 2.6948 / 2.3216 | 2,719 / 2,719 | 2,719 / 2,719 |
| Initial `view=first_look`, default bounds | 10.0625 / 8.2098 | 1,603 / 1,603 | 7,340 / 7,340 |
| Initial bounded `view=agent` | 4.3966 / 2.7560 | 1,832 / 1,832 | 8,476 / 8,476 |
| Verification explanation | 2.1784 / 2.2900 | 4,587 / 4,587 | 4,587 / 4,587 |
| Freshness | 4.0730 / 4.6393 | 5,683 / 5,683 | 5,683 / 5,683 |

Same-server repeated `find` is inexpensive after readiness. The first-look
projection saves text, not the underlying structured packet or construction
work. Its text omits the exact continuity/reconcile source locator; it shows
unrelated structural owner paths such as `cache_retention.py` and
`dependency_version_predicates.py`, and the ambiguous broad watcher candidate.
Agent-bound view has the same owner null/ambiguity, unknown freshness, and
no-edit-owner selected test, plus a native `next_reference`. A matched CLI
readable bounded initial follow-up (same explicit 8/3/1200 bounds) took 4.2729
and 4.0299 seconds with 16,108 bytes each; it retains full native result plus
text, not a pure locator response. No new evidence authority is established.

The MCP-only optional-syntax mismatch is a retained negative control. Server
construction 1.842 s, first general find 53.6008 s with index generation 2→3
(rebuild), not a ready-state latency. Following same-server finds: keyword
.0167/.0200 s, exact .0180/.0212 s, second general .0403 s. Other timings:
impact 4.9449/6.9089 s, first-look 7.5059/16.3340 s, agent-bound
3.1395/4.9949 s, verification 2.1965/4.6601 s, freshness 5.2604/10.4974 s.
Native outputs retain the same locator qualifications but a changed generation
and packet identities. The environment had the same Python and Hashmarks
version but no syntax extra; this is a genuine setup/scope cost, not a reason
to disable qualified syntax or claim all MCP startups cost 54 seconds.
A CLI follow-up after the mismatched run was interrupted before another
configuration-changing rebuild; no partial timings or results are promoted.

## Official SDK stdio end-to-end control

To measure the installed native transport rather than only direct SDK calls,
use official SDK `stdio_client` and `ClientSession` with the installed
`hashmarks mcp` executable. The two independent stdio server states were
copies of the matched generation-2 state after the preceding SDK controls;
therefore they are preindexed and cache-warm, not a cold repository build.
The original pilot state copy was removed before this phase; a setup attempt
without the copy was stopped, not recorded as a timed trial. Official SDK
initialize→list-tools readiness took 1.8498 s and 1.4084 s across separately
opened servers (initialize alone 1.8405 and 1.4024 s); both scopes remained
unchanged at generation 2 and no stderr was emitted. First general find on
the reopened server took .0618 s. The retained server's two complete rounds:

| Request | Wall seconds, trials 1 / 2 | Serialized SDK result bytes, trial 1 / 2 |
| --- | ---: | ---: |
| General find | .2147 / .0482 | 6,623 / 6,623 |
| Keyword find | .0280 / .0241 | 5,889 / 5,889 |
| Exact find | .0228 / .0299 | 6,035 / 6,035 |
| Known-member impact | 2.0071 / 1.7447 | 5,915 / 5,915 |
| Initial first-look | 8.0651 / 8.0093 | 9,242 / 9,242 |
| Bounded initial agent | 2.6946 / 2.4368 | 10,627 / 10,627 |
| Verification explanation | 1.8333 / 1.3997 | 9,683 / 9,683 |
| Freshness | 3.2351 / 2.9686 | 12,023 / 12,023 |

Ready-server conditional keyword→known-member impact totals 1.77–2.04 s,
excluding initialization, reasoning and source reads. Full task first-look
costs 8.01–8.07 s and still carries qualified ambiguity rather than a unique
implementation owner; bounded agent view costs 2.44–2.69 s with the same
unresolved outcome. SDK results match the corresponding matched in-process
packets apart from the observed find scoring variance on repeated keyword
and exact calls. This is native stdio call wall time and serialized result
size, not a ChatGPT host/model measurement or wire-byte capture. The retained
raw text/structured sizes preserve the actual two disclosure channels.

## Reproduction and retained observations

Use one clean public checkout at the stated commit for target and a separate
checkout at the same commit for product installation. Preindex the pinned
target with installed Hashmarks and the syntax extra (`hashmarks --workspace
"$TARGET" --state-dir "$BASE_STATE" map sync`). After the sync completes and
no writer is active, copy the state directory for each arm; keep workspace
binding constant. Replay with `taskset -c 0,1` on a host where those two cores
are available. CLI installation with `uv sync --frozen --extra syntax`,
matched SDK with `uv sync --frozen --extra syntax --extra mcp`, and mismatch
control with `uv sync --frozen --extra mcp`. Build the matched and mismatched
SDK servers separately; do not copy cache databases across different workspace
bindings. A fresh replay may start at a different index generation; compare
qualifications instead of assuming exact historic packet identity.

Copy the retained `.py.txt` drivers outside the indexed checkout with `.py`
extensions. Run `replay-cli.py TARGET COPIED_STATE INSTALLED_CLI OUTPUT_DIR`;
run `replay-sdk.py TARGET COPIED_STATE INSTALLED_CLI OUTPUT_DIR` using the
matched or mismatched SDK Python (set `SKIP_CLI_FOLLOWUP=1` for the mismatch).
For the official stdio control run `replay-stdio.py TARGET COPIED_STATE
SECOND_COPIED_STATE INSTALLED_MCP_CLI OUTPUT_DIR` with the matched SDK Python
and fresh independent state copies. All drivers use actual installed tools,
not synthetic evidence producers.

The [retained evidence directory](https://github.com/Hugloss/Hashmarks/tree/main/docs/qualification/evidence/locator-cost-qualification)
contains original UTF-8 CLI stdout and SDK serialized result strings, preserved
losslessly inside JSON with original byte counts and SHA-256 values; timing
records and exact input parameters; the optional-syntax negative; and replay
scripts parameterized by target, state and installed CLI. Each receipt's raw
payload can be extracted and hashed without decoding the native compressed
packet. This is #796's bounded existing-route qualification; it does not
close #695, #720, #782 or #793 and contains no production change.
