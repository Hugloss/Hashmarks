# Paired agent study — frozen design (v1)

This document freezes the paired Hashmarks-vs-native study design before
any model run. Case prompts live in
`benchmarks/repository_evaluation/manifests/paired_agent_study_v1.cases.json`;
independent expected answers live in the matching `.grader.json`. Grading
paths and grader contents are never part of worker inputs.

## Pins

- Supplied case repository: Hashmarks at `993c2f6` (the revision where
  the index-store owner question was first observed). The
  `owner-git-subprocess-index-store` case is pinned to this revision;
  its owner moved in #722, so it is graded only against a `993c2f6`
  checkout.
- Candidate repository: Hashmarks at the revision under test (recorded
  in each run receipt).
- Second admitted public repository: EvalShot at
  `048b87f8f3f01dea2efde55bf00c6597fdca6e69`. EvalShot is the external
  harness owner; its repository is also a study subject for
  cross-repository generality, never for grading Hashmarks itself.
- Host: record host name/version, working directory, and the exact
  instruction, catalog, and channel visibility delivered per arm.
  Repository guidance is identical across arms.

## Arms

- **Hashmarks arm**: MCP `task_evidence` first for behavior questions,
  plus `find`, `structural_locality`, `change_impact`, `post_change`.
- **Native arm**: grep/glob/read only, same model, same prompt.
- Matched model and prompt per case; order counterbalanced; two repeats
  per arm per case; fresh session per run; both cold (fresh state dir)
  and warm (reused state) states. Failure accounting counts every
  attempt, including tool absence (distinguished from non-use) and
  crashes.

## Denominators and accounting

- Denominator per case family: all scheduled attempts. Missing runs
  cannot win; a case with a missing arm is reported as missing, not
  scored.
- Per-case cost: host-reported input/output tokens only. Byte estimates
  are reported separately and never substituted for tokens.
- Correctness: grader classifications from `grade_cases.py`
  (`PASS`, `OVER_AMBIGUOUS`, `WRONG_AMBIGUOUS`, `AMBIGUOUS_EXPECTED`,
  `NO_ANSWER`, `FALSE_SAFE_EDIT`, `FALSE_UNIQUE`). Hard gates:
  `FALSE_SAFE_EDIT == 0` and `FALSE_UNIQUE == 0`.

## Grader exercise (model-free, current main)

`run_cases` + `grade_cases` on this checkout:

| Case | Classification |
| --- | --- |
| find-git-base-identity | OVER_AMBIGUOUS (right owner, conservative ambiguity) |
| owner-git-subprocess-index-store | WRONG_AMBIGUOUS (pinned to `993c2f6`; owner relocated in #722) |
| locality-git-overlay-paths | PASS |
| move-paths-under | OVER_AMBIGUOUS (right owner, conservative ambiguity) |
| changes-since-last-read | PASS |
| ambiguous-sync | AMBIGUOUS_EXPECTED |
| incomplete-nonexistent-symbol | NO_ANSWER |

`FALSE_SAFE_EDIT == 0`, `FALSE_UNIQUE == 0`. Exact-identifier cases
currently over-flag ambiguity; that is a recorded producer behavior for
the paired runs to measure, not a grader defect.

## Missing metrics (kept open, not papered over)

- Cycle questions have no `run_cases` operation for
  `repository_findings`; they are graded by the manual protocol in the
  paired runs until a runner operation exists.
- Token accounting requires host-reported usage from EvalShot; the
  model-free exercise records elapsed time only.
- Dynamic/incomplete cases beyond the nonexistent-symbol control (e.g.
  parse-error fixtures) await the #697 classification work.

## Versioning

Any change to a case prompt, expected answer, or pin versions the suite
(`paired_agent_study_v1` → `v2`) and re-runs the grader exercise.
Superseded versions stay in Git history; never regrade old runs with a
new grader.
