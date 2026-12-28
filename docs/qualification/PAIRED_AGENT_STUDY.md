# Paired repository study v3

[Issue #709](https://github.com/Hugloss/Hashmarks/issues/709) freezes the
questions and independent evaluation handoff. Its qualification was model-free.
The [live baseline checkpoint](#live-baseline-checkpoint) covers only the
first two Hashmarks cases.

## Source and implementation pins

| Role | Revision | Scope |
| --- | --- | --- |
| Observed Hashmarks | [993c2f6](https://github.com/Hugloss/Hashmarks/commit/993c2f6e407f65dd2567a1aa747f94938a8f2aaa) | Original layout before the Git and storage moves |
| Observed EvalShot | [048b87f](https://github.com/Hugloss/EvalShot/commit/048b87f8f3f01dea2efde55bf00c6597fdca6e69) | Public evaluation code, including receipt publication and trace interpretation |
| Observer implementation | `d9d9cecf2f791faa03e27ad5a664d536b74164a9` | Separate Hashmarks 0.39.1 checkout, Python 3.14.8 and MCP SDK 2.2.0 |
| Evaluation authority | EvalShot at the same public pin, separate clean checkout | Python 3.11, native suite loader and strict `expected-json-v2` oracle |

The public inputs live under `benchmarks/repository_evaluation/manifests/paired_study_v3/`.
The lock binds commit and tree IDs, source fingerprints, repository instructions,
installed MCP catalog and implementation. The source fingerprint is the existing
developer corpus identity. It complements Git and does not establish runtime
freshness. Use clean independent checkouts, never the active development tree.

Run from the review checkout with its installed Python environment. Set the
two variables to the corresponding clean source roots.

```bash
python -m scripts.repository_evaluation.paired_study verify \
  --hashmarks "$HASHMARKS_CORPUS" --evalshot "$EVALSHOT_CORPUS"
python -m scripts.repository_evaluation.paired_study prompt h02
```

The first command verifies both public corpora, source witnesses, case
membership and all four before/after images without applying edits. The
second emits just one prompt. It needs neither answer file nor edit file.
Run the exporter only on the controller. Give the worker its output, never
the exporter, task file, case ID list, patch, report or grader. Exclude the
controller, all other worktrees, implementation source, history, answer keys
and run state from worker-visible files and search. Enforce this boundary at
the host even if the worker has shell access. A working directory alone
cannot enforce it.

## Questions and edits

Each repository has nine public cases. The answers come from manual inspection
of the pinned sources. Each witness names a source line and its byte digest.
The expected answer is independent of retrieval rank and the worker's output.

| Family | Hashmarks | EvalShot |
| --- | --- | --- |
| Exact search | h01, find git_base_identity | e01, locate receipt completeness |
| Plain-language owner | h02, move Git subprocess calls out of the index store | e02, reject conflicting task evidence channels |
| Callers | h03, Git tree probe consumers | e03, trace diagnostic decoder calls |
| Move | h04, extract the status reader | e04, separate decompression and string expansion |
| Import cycle | h05, lifecycle and storage | e05, identity and receipts |
| Changes since the first read | h06, status timeout | e06, completion marker key |
| Ambiguity | h07, same-named sync methods | e07, same-named oracle methods |
| Dynamic use | h08, AST visitor dispatch | e08, command-dependent module load |
| Incomplete evidence | h09, failed status observation | e09, partial trial files |

Apply each cycle edit **before** the first read in its own working copy.
Check both directed edges and the execution scope. A static cycle does
not prove a runtime failure. For change cases the controller waits for a
successful first observation of the requested value, applies only the
specified equal-byte-length replacement, and delivers “The supplied edit
is now present. Compare with your first read.” Keep session and cache state
through this transition. Do not send the patch or values. Verify both file
digests and the exact changed path. Missing first observation or wrong phase
invalidates comparison. All other cases start and finish on the untouched tree.

Two further cases, one per repository, are sealed outside Git. Their
commitment is in the public lock. Reserve both arms for #701. Hold-out
questions and answers do not enter the baseline, examples or digests
delivered to a worker. Version changes to prompts, edits, answers, scope,
exposure, scorer or pins together. Requalify before mixing any results.

## Matched trials

EvalShot owns the private experiment, order, grading, trial receipts and
reports. The controller package contains eight separately validated suites.
Its protocol digest is
`dc7fc0f7d238f74ff1c60271e0071428852d60160328c6650d76cb37b6ad898d`.
The corresponding file inventory digest is
`96f734fb101a3f842e48094e9a8abad1635f2c4f6e596fc4540c396dab1566dc`.

Keep **separate result roots** for CLI cold, CLI warm, MCP cold and MCP
warm within each split. The pinned reporter pairs by task, agent, trial,
replicate and context. It omits the condition ID. Pooling raw receipts
would duplicate bare controls. Pair within each suite first, then combine
only summaries labeled with their split, interface and cache state.

- Use Codex CLI 0.172.0 with the explicit EvalShot Codex profile
  `gpt-5.6-sol`, high reasoning effort. Pin one host build per cohort.
  Confirm the actual resolved model and configuration on each attempt.
  An unavailable model or unobservable configuration leaves the relevant
  comparison unqualified. Never silently substitute the host default.
- Start at the checkout root in a fresh session with no prior conversation,
  skill injection or user configuration. Use the same read-only listing,
  file reading and text search tools. No writes or network from workers.
  Compare bare tools with the same tools plus optional Hashmarks. Run CLI
  and stdio MCP separately with independent bare controls. No prompt tells
  the worker which tool or result mode to select.
- Use only the checkout's root AGENTS.md as repository guidance with a
  65,536-byte project instruction allowance. The source inputs measure
  53,383 and 10,083 bytes respectively. Require identical delivered guidance
  within each pair, including any truncation. Record the observed instruction
  digest, version, relative working directory and tool visibility.
- Keep the CLI executable available only in the CLI treatment. Count help
  actually opened, stdout and subsequent requests. In the MCP treatment
  record initialization, the 15-tool catalog, text, structuredContent and
  exactly which channels the host delivered. Model-free SDK probes observed
  the same catalog and initialization on both repositories. The worker's
  actual attention and model-visible delivery remain unknown until live
  traces exist. Preserve absence, failure, non-use and use as separate states.
- Use distinct home, workspace state, artifact and base roots per attempt.
  Cold starts have no prior index. Warm starts have one unprompted map sync
  on the assigned starting tree, never a warmed task answer. Separate setup,
  first question and subsequent calls. Retain the same native starting files
  for both arms. Never share a prior worker's session or cache.
- Limit each attempt to 600 seconds, 100 tool calls and 50,000,000 output
  bytes. Use two independent replicate IDs, 3101 and 3102. Each case,
  interface and cache state has one bare-first and one assisted-first pair.
  Reverse interface and cache order between repeats. These are replicates,
  not provider random seeds.

The matrix has 320 slots in 160 pairs. Baseline membership is 288 slots in
144 pairs. The remaining 32 slots form 16 sealed pairs. The pinned subject
adapter normally runs a preparation sync and supplies MCP. A condition name
does not switch off these behaviors. Before #691, demonstrate the actual
interface restriction, edit barrier, cache state and host visibility in
the external execution environment. Never count an ordinary warmed MCP run
as a cold start or a CLI observation.

## Scoring and accounting

Grade one bare JSON object with the frozen EvalShot oracle. Compare exact
keys, qualified names, normalized repository-relative paths as specified,
values and requested ordering. Duplicate keys, partial objects, extra
prose and wrong types fail. An uncertainty answer needs the right scope
and evidence. A guessed unique owner, fixed dynamic target or unjustified
completeness counts as unsupported certainty. Record that error separately.
Correctness is binary, with no credit for a plausible different owner.
A missing or invalid attempt is distinct from an observed wrong answer.

For each repository, interface, cache state and question family, report
scheduled, attempted, complete, missing, contaminated and invalid counts.
Report correct over all scheduled attempts and correct over gradeable attempts.
Account for every pair including incomplete ones. Only complete matched
pairs support a paired difference. No missing or invalid pair may contribute
a win or be replaced by a retry. Show both repeat outcomes, discordant counts
and case-level variation. Repeats of one question are not independent cases.

For each attempt record actual input plus output tokens across every turn,
including instructions, definitions, tool returns, follow-ups and edits.
Count cached inputs once within the provider total. Preserve unknown telemetry
as unknown. Do not sum text and structured bytes as tokens or deduplicate
channels without host evidence. Record source bytes, serialized bytes, calls,
time to first useful answer and elapsed time separately. Report per-case
paired differences and totals with coverage. Keep the correctness and
total-token conditions independent. #720 owns target and demand decisions.

| Existing evidence owner | Useful observations | Missing without a live trial |
| --- | --- | --- |
| Hashmarks blind worker A/B | Entry-point ranking, ambiguity, initial recall | Actual tool selection or model correctness |
| Worker inspection, behavior and multistep A/B | Candidate inspection, edit and verifier paths, simulated recovery | Native session behavior or real follow-ups |
| Agent economics and MCP size samples | File reads, bytes, estimated tokens, separate SDK outputs | Billed or model-visible input and output tokens |
| EvalShot tool routing and trace diagnostics | Catalog availability, ordered calls, success, repeated reads and payload observations when captured | Unrecorded delivery, model attention or causal effects |
| EvalShot native oracle and report | Exact answer grading, attempt identity and paired accounting | Eligibility with missing execution, exposure or usage evidence |

## Model-free qualification

The external suite loader validated 20 tasks and 320 distinct assignments.
The independent oracle accepted all 20 correct controls. It rejected 20
plausible wrong answers, 20 partial objects, 20 absent answers, 20 duplicate
fields and six unsupported-certain answers. Dropping one scheduled arm
failed membership validation in all eight suites. Synthetic controls
confirmed that the pinned reporter forms 160 distinct pairs across the
separate suites and excludes missing or incomplete arms from gains. No
agents ran.

Both pinned checkouts were indexed with separate state. The CLI and MCP
located the expected exact symbols and observed both equal-size edits.
Full CLI and initial MCP task identities agreed within each checkout.
Both open-ended owner probes were ambiguous. Import queries against the
two edited copies recovered both edges of each intended cycle. These
checks establish fixture usability, never correctness or cost gains for a model.

## Live baseline checkpoint

[Issue #691](https://github.com/Hugloss/Hashmarks/issues/691) is **incomplete**.
At the requested pause, EvalShot had sealed 32 attempts in 16 complete pairs.
Both arms answered correctly on all 16 attempts across the repeats of two
Hashmarks cases. The assisted arm used 947,027 more tokens in total. Both
repeats used fewer tokens with CLI cold on h02, where neither assisted
attempt got a CLI result. These differences describe availability under this
host and wrapper. They cannot establish a causal effect of using the tool.

| Hashmarks case | Interface | State | Bare tokens | Assisted tokens | Difference 3101 | Difference 3102 | Bare / assisted calls | Bare / assisted seconds | Warm setup seconds |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| h01 exact search | CLI | cold | 79,244 | 204,672 | +40,132 | +85,296 | 2 / 6 | 14.9 / 56.6 | — |
| h01 exact search | CLI | warm | 79,062 | 139,760 | +60,454 | +244 | 2 / 3 | 13.3 / 18.4 | 71.8 |
| h01 exact search | MCP | cold | 79,202 | 215,982 | +69,338 | +67,442 | 2 / 2 | 13.0 / 96.7 | — |
| h01 exact search | MCP | warm | 79,178 | 158,606 | +39,084 | +40,344 | 2 / 2 | 12.5 / 22.2 | 70.5 |
| h02 owner | CLI | cold | 185,830 | 176,599 | −4,528 | −4,703 | 6 / 7 | 27.7 / 27.0 | — |
| h02 owner | CLI | warm | 160,885 | 221,107 | +20,950 | +39,272 | 5 / 10 | 25.6 / 34.4 | 65.9 |
| h02 owner | MCP | cold | 161,031 | 385,138 | +102,782 | +121,325 | 5 / 9 | 25.8 / 236.9 | — |
| h02 owner | MCP | warm | 188,729 | 458,324 | +220,620 | +48,975 | 6 / 10 | 25.3 / 61.4 | 77.1 |

Each row totals two pairs, one per order. Differences subtract bare from
assisted. The bare arm used 1,009,433 input and 3,728 output tokens. The
assisted arm used 1,953,434 input and 6,754 output tokens. Host thread totals
span the prompt, available definitions, tool exchanges and follow-ups.
Cached inputs (764,130 bare and 1,597,442 assisted) are already included.
No estimated or separately added definition tokens enter these totals.
Elapsed time includes host startup, tools and waits through final response.
One h02 cold MCP attempt took 180.7 seconds without an MCP invocation.
No attribution of that wait to indexing is supported. First use includes
any cold sync. Time to a useful answer and isolated in-call sync time are
unknown.

- All 16 assisted sessions had the assigned tool available. Of eight CLI
  sessions, one received successful responses, six made unsuccessful
  attempts only and one used native tools alone. The read-only launcher
  rejected six requests for `search` and one for `query` before CLI
  execution. These are unsupported verbs. One agent opened help and used
  `find`. The launcher returned its own rejection message, so CLI recovery
  cannot be extrapolated to unrestricted shell use.
- Seven of eight MCP sessions received a result and one skipped MCP.
  Ten of thirteen calls succeeded. Three rejected calls exceeded the
  surface bounds on per-role results, literal context or result count.
  The pinned catalog omitted those numeric limits. The subsequent schema
  repair is outside these measurements. Keep using the original pin and
  catalog when continuing this baseline.
- EvalShot verified the campaign and launch records in four separate roots.
  Each root had eight verified attempts, four matched pairs and 64 missing
  attempts. Replaying the strict oracle agreed with all 32 grades. There
  were no observed invalid, contaminated, repeated-in-place or unpaired
  attempts. Each arm has 16 correct out of 144 scheduled and 16 out of 16
  gradeable. The uncertainty cases have no observations. No false-certainty
  rate or claim of improved accuracy follows from this checkpoint.

### Reproduction and continuation

Use the pins, budgets, guidance, mutations and order above with the private
EvalShot controller. The live adapter digest is
`5920365013e7016d39bd4043b68fa45a3d0d948df652383e490aba299f6dce30`.
The Codex app-server sessions reported the specified model and effort,
checkout root and sole instruction source. The controller checked the source
digest and exact connected catalog before submitting the prompt. Common
tools were read-only file listing, bounded reads and ripgrep search.
CLI added an argument-array tool restricted to read-only queries. MCP
added the 15-tool stdio server. The host disabled shell access and
unassigned servers, including checkout-provided MCP configuration.
Fresh per-attempt state and a read-only checkout separated the observer
from the controller. Warm assisted setup ran one map sync. Unscored host,
tool and edit-barrier checks are excluded.

The checkout directory `docs/qualification/evidence/paired-study-v3/` contains
`trials.csv` (observed attempts) and `cases.csv` (all public cells). Slot
numbers are zero-based. Tool counts include unsuccessful requests.
`hm_attempts` counts optional-tool requests, including launcher rejections.
`hm_ok` counts successful returns, including help. Neither proves reliance.
Times use milliseconds. Byte fields count UTF-8 tool text or compact
reserialization of observed structured content, separately. They do not
measure source files, framing, unique model-visible bytes or attention.
Exact model-side channel delivery is unknown. Blank values are unavailable
or inapplicable. A zero numerator with no graded attempts gives no rate.

Continue at slot 32, h03, after verifying the sealed prefix. The remaining
128 baseline pairs cover 112 Hashmarks and 144 EvalShot attempts. Keep all
16 held-out pairs sealed for [#701](https://github.com/Hugloss/Hashmarks/issues/701).
All four baseline campaigns remain unqualified. Defer targets and demand
decisions in [#720](https://github.com/Hugloss/Hashmarks/issues/720) until
the remaining observations are available.

## Historical model-free pilot v2

Keep the implementation checkout, observed checkout and receipts separate.
Use the case and grader file with the same prefix under
`benchmarks/repository_evaluation/manifests/`. The manifests bind the
developer source fingerprint, and the grader checks the case document digest.
That fingerprint covers the evaluator's source universe. It does not replace
Git revision verification. Confirm the full SHA on a clean checkout before use.

| File prefix | Observed public Hashmarks commit | Scope |
| --- | --- | --- |
| `owner_pilot_v2_historical` | `993c2f6e407f65dd2567a1aa747f94938a8f2aaa` | Original Git subprocess question, old index store |
| `owner_pilot_v2_relocated` | `4b56cffd1ca6e8c56af1250caa4c083a359c0d4a` | New Git observation owner and six additional controls |

The draft v1 mixed incompatible layouts and its per-case revision label was
ignored. Version 2 separates them. Never feed an answer key into `run_cases`.
Use `python -m scripts.repository_evaluation.run_cases --help` for the
observer arguments and `python -m scripts.repository_evaluation.grade_cases --help`
for the separate comparison. Use fresh external receipts after changing inputs.

### Review observations

| Case | Model-free classification |
| --- | --- |
| Historical index store | WRONG_AMBIGUOUS |
| Find git_base_identity through task action selection | WRONG_AMBIGUOUS |
| Git status after the move | WRONG_AMBIGUOUS |
| Structural locality of the overlay reader | PASS |
| Move the segment-safe path query | OVER_AMBIGUOUS |
| Reported change impact | PASS |
| Ambiguous sync | AMBIGUOUS_EXPECTED |
| Nonexistent symbol | NO_ANSWER |

All eight controls ran. The action-selection case for `git_base_identity`
differs from running exact `find`, which located the historical definition.
The change-impact fixture checks a supplied path, without simulating an edit.
Neither is a substitute for the corresponding real-agent question.
