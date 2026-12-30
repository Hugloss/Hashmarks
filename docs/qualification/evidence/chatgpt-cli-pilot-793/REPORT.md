# Actual ChatGPT Dot CLI evidence-discovery pilot (#793)

## Outcome

**Keep the factual negative result; do not promote the shorter guidance alone as a speed improvement.**

Eight actual fresh independent agents (four uncoached shell/CLI-available arms, followed by four matched guidance-visible arms) each answered the same read-only public repository question at 4/4 on the frozen source-grounded rubric. Merely putting Hashmarks on PATH did not result in any native invocation. When an explicitly visible short guidance block named the native evidence route, both low and high agents chose native `task-evidence` first, but the query took 24–26 sec on preindexed maps, returned ambiguous ownership and unknown freshness, and required direct source follow-up. Both agents correctly preserved that uncertainty. Both short-guidance arms consumed fewer stdout bytes, but took longer measured command spans; high also used two more shell invocations. There is no demonstrated agent correctness or speed uplift on this single task.

This is a bounded **ChatGPT Dot agent CLI discovery** pilot on real independent agents, not an actual registered Hashmarks MCP connection to ChatGPT, not Claude model-visible delivery, and not the frozen external agent qualification. No provider token or full agent-wall claim.

## Frozen public task and evaluation

Target corpus: public Hashmarks source commit `0239889785812513193929f41091bcf65a8352ca`. Native CLI version 0.39.1, installed noneditable using frozen locked dependencies on Python 3.12.16 including the syntax extra. The eight isolated checkouts were read-only during agent tasks, apart from ignored native index/state; no source changes or tests executed. One fresh agent per arm, same inherited model requested low/high, same 8-shell-invocation/180-sec protocol, no answer coaching, no benchmark agent calls through external model services. Shell-only arms do not receive the separately installed Hashmarks executable on PATH. The CLI-available unguided arms receive it but do not see explicit repository guidance automatically on attachment. In guided arms both variants receive that executable and the exact visible guidance excerpt; warm native maps separately built before each arm. The control is the existing `AGENTS.md` Start here block, not a new improved control. See [guided-protocol.json](guided-protocol.json). The shorter variant has 445 UTF-8 bytes versus 1,475 existing bytes, including terminal LF; wording and prioritization differ, not solely length. Ordering reversed at high (short then existing), to reduce a fixed order effect; trials still have only one sample per cell.

Task: investigate a repository watcher that missed an edit and a deletion when the event batch may be incomplete, continuity expired, or index generation changed; identify code owners, explain partial/full scan choice and ownership replacement during publication, and cite two or more precise tests. Answer score is four equal binary criteria: exact source owners and locations; incremental condition/fallback; correct lease/fence vs generation-race behavior in publication; at least two correct focused tests with actual assertions. Directly examined code/tests at frozen revision; never implied test execution.

Reference owners: `hashmarks/codemap/index_watch.py` `_owned_record` (88+), `_covers_generation` (106+), `reconcile` (171–196), `refresh_state` (199+), and `hashmarks/codemap/indexing_lifecycle.py` `sync` (1102+). Exact complete path set and count, live lease and consistent generation permit incremental sync. Other gaps fall back to complete discovery; dirty/untrusted status is published before scan. The transaction rechecks expected watch record/fence before discovery; replaced ownership aborts while same-owner generation mismatch selects full scan. Relevant tests in `tests/test_codemap_watcher.py`: `test_watcher_reconciles_missed_edit_and_deletion` (390–430), `test_restart_after_lost_fence_requires_full_scan` (451–493), `test_failed_full_sync_never_renews_clean_continuity` (496–524), `test_watcher_admission_rechecks_lease_inside_publication` (607–660). Real silent unreported changes without an observable gap are not proven by these gap tests.

## Measured commands and results

Recorded command invocations include compound shell pipelines; a command may read multiple files. Exact recorded start/stop span is from first command start to last command finish, including intervening time; it does not measure total response/model wall time. Command runtime is sum of recorded subprocess durations. Bytes are actual recorder stdout/stderr, not provider tokens or a guarantee of tool-output truncation as seen by an agent. Every recorded command and output hash is retained; denied attempts never executed by the recorder are not assigned invented metrics. The coordinator independently checked all source answers against the above rubric.

### Uncoached, cold/unbuilt map

| Arm | Score | Invocations | Native CLI | Command runtime (s) | Command span (s) | Stdout bytes | Stderr bytes |
|---|---:|---:|---:|---:|---:|---:|---:|
| shell low | 4/4 | 6 | 0 | 0.148 | 27.739 | 88,049 | 70 |
| CLI available low | 4/4 | 6 | 0 | 0.109 | 21.865 | 93,817 | 0 |
| shell high | 4/4 | 5 | 0 | 0.129 | 17.771 | 101,009 | 0 |
| CLI available high | 4/4 | 7 | 0 | 0.159 | 25.831 | 109,085 | 0 |

All 24 recorded invocations exited zero, with one compound command emitting stderr. CLI-available high self-reported six successful calls plus one denied attempt; the authoritative recorder shows seven actual exit-zero invocations. A denied/unrecorded attempt cannot be reconstructed. Neither CLI-available agent invoked Hashmarks; a reference to the source directory named `hashmarks` in a shell search is not a native call. Therefore no CLI elapsed comparison can be inferred from unguided results. [Exact command receipts](unguided-calls.json).

### Explicitly visible guidance, independently preindexed maps

Each actual cold sync indexed 1,924 files (generation 1) before agent timing. Setup took 56.104, 61.155, 56.190, 59.451 s respectively, kept separate. This does not imply all per-query caches are warm. [Setup receipts](warm-setup.json).

| Guidance | Effort | Score | Invocations | Native CLI | Command runtime (s) | Command span (s) | Stdout bytes |
|---|---|---:|---:|---:|---:|---:|---:|
| Existing | Low | 4/4 | 6 | 0 | 0.083 | 20.996 | 132,161 |
| Short | Low | 4/4 | 6 | 1 | 26.154 | 46.313 | 79,640 |
| Existing | High | 4/4 | 6 | 0 | 0.091 | 27.120 | 214,114 |
| Short | High | 4/4 | 8 | 1 | 24.400 | 53.728 | 112,651 |

No recorded guided stderr. Existing-low reported initial denial and a further attempt rejected by the cap; the recorder only records the six executed commands. Short-high had one actual compound search exit 1, with 1,295 stdout bytes; retained in [high receipts](guided-high-calls.json). See [low receipts](guided-low-calls.json).

Low short guidance: 39.7% fewer output bytes, same six invocations, command span +25.317 s. Native `task-evidence` 26.070 s, 18,434 stdout bytes. High short guidance: 47.4% fewer output bytes, two additional shell invocations, command span +26.608 s. Native call 24.279 s, 17,503 stdout bytes. The two questions were independently phrased by agents; they are not byte-identical native query performance trials. Native call outputs were interpreted as unresolved/ambiguous ownership and unknown freshness with useful repository/index/test locators; the agents then independently read source and tests to validate precise owners and assertions. No output authority was silently strengthened. No observed test execution.

## What this says and what it does not

* Native tool discovery is a real friction point: the two available-but-uncoached agents and the two existing-guidance agents never chose the native CLI. Both short-guidance agents chose it first. One task and one trial per cell do not establish population effects or causal speed improvements. Explicitly visible guidance is distinct from ordinary ChatGPT tool registration.
* Existing guidance can cause broad source/architecture reads (existing-high opened both maintainer/state-owner guides in one command, emitting 126,097 bytes). The shorter variant reduced task output volume on both matched efforts, but broad native retrieval was expensive and neither answer score nor speed improved.
* Native CLI smoke independently confirmed `task-evidence --result-mode initial --presentation text` returns 6,221 B combined JSON for a tiny synthetic task, with 1,562 UTF-8 B readable text nested in `presentation.text`; bounded `tests ... --result-mode navigation` is an actual supported operation. Direct text emission would reduce transport friction without new observation machinery. See [protocol and smoke](guided-protocol.json). Track direct CLI presentation separately (issue #794 / candidate PR #795), not as a win already observed here.
* Prefer testing a faster route that starts with existing `find` for known/distinctive terms, source reads for known paths, bounded `tests` navigation, and only escalates to deeper task evidence when needed. A separate candidate binary/guidance experiment has different treatments and cannot be attributed to this guide wording alone. Do not change defaults to make uncertain evidence look more complete. Do not promote the shorter guidance independently of elapsed/quality requalification.

## Reproduction boundaries

The retained [recorder](recorder.py.txt) is only experimental instrumentation, not a product wrapper or test evaluator. Place it beside independent public corpus clones named as in the receipts, with the frozen native CLI installation in `venv`. The two-CPU affinity, subprocess timeout, private isolated home/cache, and complete byte counters are identical across arms. The eight-invocation cap and overall task budget were applied in the actual agent protocol, not enforced in this recorder. Agent answers are independently evaluated by reading the pinned source; these are actual agent outputs as adjudicated, not replayed deterministic outputs or simulated agents. Repeating a model trial can choose different commands. Preserve negative results and avoid claiming improvement on a single read-only task.
