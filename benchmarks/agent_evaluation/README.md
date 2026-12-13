# Agent-evaluation fixtures

This directory contains **development measurement infrastructure**, not installed Hashmarks product state.

Hashmarks is repository intelligence. Synthetic repositories, corpora, packets, and worker outputs are used to measure how external consumers behave with and without Hashmarks evidence. They do not define runtime APIs, agent workflow authority, execution policy, or compatibility obligations.

Canonical synthetic fixture inputs are owned by the evaluation code that materializes them into a caller-supplied run directory. Generated blind inputs, packets, worker outputs, and result files are not committed as parallel repository state. Real-world retained qualification evidence, when exact external provenance matters, belongs in the repository-quality evidence surface rather than in a generated fixture mirror.

New product behavior must still pass the product-admission contract in `docs/reference/PRODUCT_BOUNDARY.md`; benchmark wins do not authorize moving consumer workflow into Hashmarks.

## Frozen model-free retrieval corpus

The current bounded corpus contains eight source-inspected owner-localization
tasks per repository. Labels were frozen before retrieval and independently
checked against these source pins:

| Corpus | Repository source commit | Full source tree |
| --- | --- | --- |
| [`hashmarks_342d510_retrieval_tasks.json`](hashmarks_342d510_retrieval_tasks.json) | `342d5105f6b99ad04d61e2d9b39cf7c1ac0b07e2` | `e6b76f49d1104e085def94b79c47b4094fa0462a` |
| [`oh_goon_dafbe930_retrieval_tasks.json`](../external/oh_goon_dafbe930_retrieval_tasks.json) | `dafbe9309f62d9a59b1b2db82bd3a6a965e8e274` | `a041de5dff6fc9a990522d798bfd8b20ad335228` |

Admit only the corpus's explicit `source_pin.admitted_paths` into external,
disjoint source snapshots. For Hashmarks these are `hashmarks/`, `docs/`,
`README.md`, `pyproject.toml`, `Makefile`, and `uv.lock`. For Oh-Goon they are
`backend/src/`, `frontend/src/`, `templates/`, `docs/`, `backend/pyproject.toml`,
`backend/uv.lock`, `frontend/package.json`, `frontend/package-lock.json`,
`Makefile`, `README.md`, and `AGENTS.md`. This is a bounded admitted component
comparison, not a measurement over both complete repositories. Keep the corpus
labels outside those targets. Do not include development environments, native
authentication/configuration stores, generated metric output or oracle files.

Use the existing retrieval collector with a native locked interpreter that can
parse the selected source; this Oh-Goon pin requires Python 3.14 syntax support:

```sh
uv run --frozen --offline --no-sync --group test python -m scripts.agent_evaluation.metrics_agent_suite \
  --repo "hashmarks=/external/hashmarks-target::benchmarks/agent_evaluation/hashmarks_342d510_retrieval_tasks.json" \
  --repo "oh-goon=/external/oh-goon-target::benchmarks/external/oh_goon_dafbe930_retrieval_tasks.json" \
  --budget 1200 --limit 20 --output /external/retrieval-metrics.json
```

The standalone corpus CLI requires an explicit `--workspace`; the Make corpus
and suite aliases require `HASHMARKS_TARGET` to select an external source
snapshot. The suite also requires `OH_GOON`. The collector rejects an oracle
corpus located inside any selected target before indexing, including an
external symlink resolving into the target. It does not silently measure the
source checkout that contains its own query/answer labels.

This collector invokes `CodeMap.search.find` and `CodeMap.context.build`; it
does not run a coding agent, provider adapter, authentication preflight or
EvalShot campaign. It rejects nonexistent/outside target expected files before
indexing and rejects malformed task rows rather than silently dropping them.
The `source_pin` records how labels were authored; the collector does not
authenticate Git commits or enforce those pins. Independently materialize the
selected source and retain its Git/archive identity. The report binds the
actual indexed `workspace_fingerprint`, exact corpus digest, retrieval method,
budget and limit through `benchmark_protocol_identity`.
Tasks and their digest come from one initial corpus byte capture. The suite
transports that captured digest rather than reopening the corpus after scoring.

File recall is coverage in the union of search hits and context items. Symbol
recall similarly compares observed symbol names/qualified names. The reported
fallback rate means that expected files were not all returned, not an observed
agent action. Context tokens and avoided full-file tokens are estimator-based
approximations, not model usage or measured cost savings. Latency describes
this collector's calls and cache/environment conditions; record cold/warm
conditions separately. None of these metrics establishes coding correctness,
agent productivity, sufficient verification, or an improvement over another
version without a source-equivalent paired comparison. Coding outcomes and
model-visible delivery remain unmeasured here and EvalShot-owned.

The ordinary corpus and Make suite defaults name these current files.
`benchmarks/agent_tasks.json` and
`benchmarks/external/oh_goon_1267_0_49_agent_tasks.json` retain their historical
bytes and retired-owner labels; use them only with their historical source.
Their old results must not be reinterpreted as scores for the current corpus.

## Frozen backend navigation source-evidence ablation (B35–B39)

A **Hashmarks-side, evaluation-only** exporter produces two canonical
`discover_repository_declarations` observations on **one synced repository
snapshot**: selected backend source syntax without navigation and the
same source syntax with `include_evidence_navigation=True`. This freezes
inputs for an externally owned experimental A/B. It does **not** invoke
an agent, call MCP, supply a host-visible receipt, grade patches, or estimate
whether navigation helps.

Input JSON (caller supplies real, source-admitted Python files):

```json
{
  "schema": "hashmarks.backend-navigation-cases.v1",
  "cases": [
    {
      "id": "backend-config-navigation",
      "prompt": "Locate the configuration declaration and explain what evidence is missing.",
      "paths": ["src/backend/settings.py"],
      "model_fields": true,
      "environment_reads": true
    }
  ]
}
```

From an initialized checkout:

```sh
uv run -m scripts.agent_evaluation.backend_navigation_ablation \
  --repo /path/to/snapshot \
  --manifest /path/to/cases.json \
  --output /tmp/backend-navigation-frozen.json
```

**B35:** bounded, explicit 1–16 case manifests reject invalid flags, duplicate
IDs, noncanonical paths, extra fields, and absent source before producing an
authoritative comparison. There is no automatic task selection or grader oracle.

**B36:** both arms use the **same CodeMap instance and sync** and the
existing source-bound backend provider. Paired input/member revision and
repository identity equality are required. No source files are rewritten.

**B37:** the exporter strips *only* the optional `evidence_navigation`
value and compares all other source facts, ranges, concepts, roles, and
qualifiers. Any divergent source fact rejects the pair. A
`source_facts_identity` digest binds the two arms to one fact set.
The arms are named **`syntax-only`** and **`navigation`**;
`syntax-only` is **not** an agent-without-Hashmarks baseline.

**B38:** per-arm canonical UTF-8 byte sizes and SHA-256 observation IDs
permit self-consistency validation. A final `export_identity` protects
against accidental field changes. These are **not signed receipts**,
independent repository attestations, or proof a tool response reached a
model. The validator cannot rule out a malicious producer that rewrites all
content and recomputes hashes.

**B39:** the exporter records
`exposure=exported-not-host-attested`,
`host_visible=not-established`, `agent_used=not-established`,
`agent_result=not-measured`; the overall report states
`paired_correctness=not-measured`. An EvalShot trial must establish
its own current-source/host capture, model-visible delivery, usage,
behavioral outcome, independent grading and paired identity before claiming
any benefit, and must never project the Hashmarks packet as native MCP
delivery by default.

The export is bounded to 4 MiB and may contain source member paths, key
**names**, and prompt text. Review and protect it as repository information.
The hash is not secrecy or authentication. This evaluation module is **not
installed in the Hashmarks product**, and Hashmarks does not acquire agent
routing, execution, comparison grading, or any new MCP operation.

## EvalShot-owned native-agent benchmarks

Hashmarks is the repository-evidence subject under test. [EvalShot](https://github.com/Hugloss/EvalShot)
owns frozen experiments, native-agent adapters, execution, independent oracles,
scoring, receipts, and reports. agentsCookbook owns reusable Skills and guidance.
The coding agent owns tool choice and code decisions; Oh-Goon owns its execution
and certification workflows.

### Setup and thin aliases

Initialize this Hashmarks checkout with `make init`, including its locked MCP
extra. In the sibling EvalShot checkout, copy `.env.example` to `.env` and select
`HASHMARKS_BENCH_SOURCE` as this clean committed Hashmarks checkout. Select the
native agent, suite, and provider environment there. See
[EvalShot's benchmark guide](https://github.com/Hugloss/EvalShot/blob/main/benchmarks/README.md)
for the current commands, admission requirements, and native-host setup.

From Hashmarks:

```sh
make benchmark-check
make benchmark
make benchmark-report
```

These three targets delegate unchanged to EvalShot. `benchmark-check` checks
runtime wiring without inference; `benchmark` may invoke the configured model
provider. The aliases do not select a suite, bind a subject source, choose an
agent/model, or reinterpret campaign state. EvalShot's explicit `.env` owns
those selections. Set `EVALSHOT=/path/to/EvalShot` when the checkout is elsewhere.
Use EvalShot directly for new/resume, status, scoring, and other campaign commands;
Hashmarks does not duplicate those defaults or add another runner.

Native Codex/OpenCode trials receive the selected subject through EvalShot's
trial-scoped MCP exposure. User/project MCP registrations do not select the
benchmark subject. The host owns model/provider/authentication and normal
configuration. EvalShot observes and binds the actual executable, source,
workspace, configuration, and exposure before measured work.

### Retired native Codex experiments

The separate `codex_agent_economics`, `codex_selective_scout_economics`,
`codex_economics_matrix` and `codex_context_bridge` modules and their Make
entry points have been retired. Native-agent launch, preflight, model/strategy
selection, scout delegation, run directories and scoring belong to EvalShot.
Use the three thin aliases above; configure the experiment in EvalShot instead
of introducing replacement launch defaults in Hashmarks.

The retired `current`/`selective` bridge, ambiguity-only real-scout protocol and
model matrix remain recoverable from
[their pinned source](https://github.com/Hugloss/Hashmarks/tree/7c4778049d34c082aa0bfcdb203511910e181eeb/scripts/agent_evaluation).
Current EvalShot campaigns have their own protocol identities. This retirement
establishes no experiment parity, measured agent improvement or behavioral
verification result. The old runner graded selected edit/test paths; it did not
execute a candidate patch, and one hardcoded verifier path per fixture was not
proof of task-specific assertion coverage.

The shared model-free fixture owners remain unchanged:
`metrics_fresh_multi_repo` retains six localization tasks in each of
`python-orders`, `typescript-dashboard` and `release-contracts`;
`metrics_blind_worker_ab` retains their public questions and historical-note
decoys. All 18 scenarios remain available to the retrieval and simulated-worker
checks. They are localization fixtures, not a new behavioral benchmark. Reusing
them in an EvalShot experiment requires an independently reviewed task/oracle
contract and a new protocol identity.

#### Legacy work traces and repair execution

The following additional implementations have been retired. Their last callable
source is pinned at
[Hashmarks `de6f132b7f4b577ae4454608d25145bed94b4091`](https://github.com/Hugloss/Hashmarks/tree/de6f132b7f4b577ae4454608d25145bed94b4091/scripts/agent_evaluation).
Use EvalShot's existing runtime adapters, bounded process execution, task
admission, independent oracles and reporting for new agent experiments. No
replacement executor or compatibility scorer is maintained in Hashmarks.

| Retired family | Modules | Historical schemas |
| --- | --- | --- |
| Synthetic work traces and aggregate scoring | `emit_process_work_traces`, `score_agent_work` | `hashmarks.agent-work-trace.v1`, `hashmarks.agent-work-score.v1` |
| Full-edit execution and category batches | `full_edit_verify_benchmark`, `run_full_edit_batch` | `hashmarks.full-edit-verify-comparison.v1`, `hashmarks.full-edit-verify-category.v1` |
| Internal-agent execution and grading | `internal_agent_ledger`, `grade_internal_agent_runs` | `hashmarks.internal-agent-ledger.v1`, `hashmarks.internal-agent-evidence-efficiency.v1` |

Review reproduced two false verification claims in the work scorer: a passing
verification followed by another unverified edit to the same file, and a passing
verification followed by a failed verification, both produced
`verified_solution=true` and `work_score=100`. The scorer retained passed paths
without binding them to the final source state or invalidating them after later
events. An empty trace received a work score of 30. Those aggregate scores must
not be interpreted as measured agent competence. The paired emitter also wrote
an `edit_attempt` event for a selected packet path without modifying the file;
its output therefore did not establish that an edit occurred.

The full-edit executor launched source-selected Python and pytest without time
or output bounds, mutated fixtures and used the secret expected owner for
recovery after a failed verification. Its protocol disclosed that gold-driven
recovery. A resulting green test was evidence about the controlled intervention,
not an observed agent repair. The internal ledger likewise owned editing and
pytest execution, while its grader trusted the caller's final `verified` flag
without requiring a corresponding successful verification event or rechecking
the sealed identity. That flag did not establish independent verification.

Preserve old receipt bytes and the schemas above. These findings do not authorize
silently regrading historical runs, converting a path selection into an executed
edit, or treating self-reported verification as a qualified EvalShot result.
Current localization and behavioral experiments need their own declared task,
oracle and execution identities; the retired protocols have no automatic parity
with them.

The independent fixture owners remain available: `generate_full_edit_corpus`
retains vocabulary mismatch, duplicate-symbol and dead-code decoys, cross-layer
and configuration ownership, and non-obvious verification cases.
`generate_hard_agent_corpus`, `score_hard_agent_decisions`,
`sanitized_agent_swarm` and `process_swarm_real_repo_v2` retain their model-free
repository-evidence qualification. Removing the legacy execution/scoring path
does not discard these observer fixtures or introduce another fixture generator
in EvalShot.

#### Retired agent reports and eligibility checks

Use EvalShot's configured benchmark for new agent trials and reports. Hashmarks
has retired the Make targets `metrics-agent-trace`, `metrics-agent-experiment`,
`metrics-agent-experiment-set`, `metrics-agent-regret` and
`metrics-agent-regret-suite`, along with the format study's `summarize`
operation. Their last callable source is
[Hashmarks `661fa55077a9870ee0ca97cea30d2dbd074afc02`](https://github.com/Hugloss/Hashmarks/tree/661fa55077a9870ee0ca97cea30d2dbd074afc02/scripts/agent_evaluation).
Keep original receipts, source revisions, producer names, denominators and
failed or missing attempts together. These formats have no automatic conversion
to EvalShot results or direct replacement for their eligibility decisions.

Two different producers at that revision emitted
`hashmarks.agent-experiment-report.v1`. Identify the producer before reading
a historical report. The schema string alone cannot distinguish the layouts.

| Historical producer and consumer | Report shape and denominator | Limitation |
| --- | --- | --- |
| [`experiment.assemble_experiment_report`](https://github.com/Hugloss/Hashmarks/blob/661fa55077a9870ee0ca97cea30d2dbd074afc02/scripts/agent_evaluation/experiment.py#L180-L235), consumed by the certificate functions and tests | `manifest_identity`, `coverage`, `lanes`, `rows` and `pareto_dominance`. Coverage counted lane × task entries. Each lane divided verified solutions by its run count and total cost by verified solutions. | One task grade applied to every lane. A failure-only trace could inherit a passing grade and rank first on cost. Certificate verification trusted supplied trace identities and accepted an empty bundle set. |
| [`metrics_agent_experiment.run_experiment`](https://github.com/Hugloss/Hashmarks/blob/661fa55077a9870ee0ca97cea30d2dbd074afc02/scripts/agent_evaluation/metrics_agent_experiment.py#L306-L355), consumed by the experiment CLI and `metrics_agent_experiment_set` | `manifest_sha256`, `experiment_id`, `tasks` and `comparison`. The trace report paired one baseline and one Hashmarks run per task. The token comparison divided summed assisted input by summed baseline input and subtracted that fraction from one. | External verdicts and usage were matched by task, mode and run. Checking raw evidence hashes did not bind the token count in the separate usage record. |

The historical `hashmarks.agent-trace-report.v3` required complete, eligible
pairs for aggregate token savings. The `hashmarks.agent-experiment-set-report.v2`
aggregated eligible experiments. Its public breadth check counted experiments,
repositories and distinct repository/task/revision tuples separately from
replication groups. In the three-experiment, 30-task fixture, changing only
usage records from 6,000 to one assisted input token per run changed the
reported reduction from 40% to 99.99% with the same manifests and raw bytes.
The old public check passed both. New measurements need per-attempt grades and
usage backed by the exact evidence for that attempt.

Other retired calculations at the same pin include the following.

- `economics` lane and complementarity summaries derived verified rates and
  cost per verified solution from supplied flags. They had no independent
  verification authority.
- `metrics_agent_regret` and `metrics_agent_regret_suite` used required paths
  per task. Comparisons required discovery in both modes. Opportunity totals
  included complete runs only and could overlap. The old discovery list treated
  equivalent `grep` and `hashmarks_grep` results differently. Repeated path
  fields in a single 80-token read could yield 160 duplicate tokens.
- [Evidence-format summaries](../../docs/qualification/AGENT_EVIDENCE_FORMATS.md#external-execution-and-grades)
  counted complete case/model groups across all variants. An older prompt's
  grades could attach to new trials with the same labels.

#### Retained evidence consumers

| Consumer | Scope |
| --- | --- |
| `import_harness_run` | `experiment.ExperimentLane` and `import_native_run` read native JSONL and emit ungraded `hashmarks.agent-experiment-bundle.v1` records. The native digest and decoded events use the same bytes. |
| `agent_runner_journal`, `normalize_agent_trace`, `metrics_agent_trace.load_trace` | Preserve explicit tool mappings and historical v2 navigation events. `make metrics-agent-trace-normalize RUNNER_LOG=…` normalizes supplied logs without comparing outcomes. |
| `score_agent_start` and `score_agent_post_edit_delta` | `economics.verification_surface` projects verification commands in model-free repository fixtures. |
| `agent_evidence_format_study emit` and `audit_captures` | Freeze evidence variants and compare supplied response content, byte lengths and MCP projections in transport checks. |
| `context_economics_csv`, `codex_rollout_usage` | Project historical Codex economics v1 reports and rollout logs. Old path scores and descriptive CSV reductions retain their original scope. They provide no new repair verdict or qualified performance claim. |

### Evidence and historical identity

New trace projections decode and hash one capture of the raw runner log.
A later file replacement cannot supply the digest for earlier events.

For historical Codex logs, recovery requires one thread ID and a unique
matching rollout. A native `session_meta` header identifies its own session
through `payload.id`. A parent reference or a recent modification time carries
no identity. For older logs without a session header, the exact
`rollout-<thread_id>.jsonl` basename can identify a candidate. Missing or
conflicting identities leave the counters unknown. In CSV projections, an
omitted or null elapsed time stays blank and excludes that pair from time
reductions only. A recorded zero remains a measurement. These rules apply to
new projections and leave original reports and historical grades unchanged.

Current backend-navigation exports name `external-EvalShot` as the experiment
owner. That metadata participates in `export_identity`, so new exports receive
new identities. Retain historical exports and receipts with their original
bytes, owner metadata, and identities; the internal-consistency validator can
still inspect them. The metadata change neither regrades old results nor proves
host delivery, agent use, or correctness.

For external harnesses, `hashmarks --workspace . doctor --mcp` exposes the local
stdio launch projection and canonical MCP contract identity as
`hashmarks.mcp-readiness.v1`. This is diagnostic evidence. EvalShot or another
evaluator independently verifies executable/workspace/catalog binding and owns
experiment admission. Repository-only exports and readiness checks do not prove
that a model received the evidence or benefited from it.

The earlier evaluation tools in `scripts/agent_evaluation/` remain development
measurements, separate from the installed product and EvalShot's native-agent
campaign authority. Historical benchmark sources, receipts, and versioned schema
names retain their original provenance.
