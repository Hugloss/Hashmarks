# Paired agent study design and model-free pilot

**Status for #709** — the public Hashmarks diagnostic cases are pinned. The
two-repository agent study still needs independent cases, a blind grader
and a frozen host configuration. These observations cannot establish agent
improvement.

## Reproduce the pilot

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

## Remaining study controls

EvalShot owns agent execution, scoring and reporting. The second proposed
public corpus is [EvalShot at 048b87f](https://github.com/Hugloss/EvalShot/commit/048b87f8f3f01dea2efde55bf00c6597fdca6e69).
Before scheduling, supply its independently graded tasks and freeze actual edits,
expected locators, caller sets, moves, cycles, dynamic calls, incomplete inputs
and changes since a previous read. Keep held-out prompts, grader paths and
answers outside both observed trees. Exercise correct, wrong, incomplete and
unsupported-certain submissions before running a model.

For each repository and interface separately, pair native search and read
with the same tools plus optional Hashmarks. Do not prescribe first choice.
Match guidance, prompts, model, budgets and source state. Record exact host,
model version, instruction and catalog visibility, working directory and
channels delivered. Counterbalance order with at least two repeats per arm
and cache state. Reset sessions and separate cold index, first question and
warm work.

Use all scheduled attempts as the denominator. Report missing runs,
failures, unavailable tools and non-use separately. A missing pair cannot
win. Record correctness, unsupported certainty, elapsed time, calls and
host-reported input and output tokens including definitions and follow-ups.
Response sizes cannot establish token savings. Version changed prompts and
answers, then repeat the affected comparisons before deciding targets in #720.
