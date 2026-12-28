# Repository-intelligence evaluation fixtures

This directory contains small, reviewable **measurement definitions**, not generated experiment history.

Keep here:
- public task/case manifests;
- separate grader expectations;
- small canonical corpora needed for reproducible regressions;
- documentation of experiment semantics.

Do not keep here:
- generated run JSON;
- timing samples from one machine/runtime;
- progress or terminal receipts;
- SQLite/state snapshots;
- large synthetic repositories;
- evidence capsules;
- ChatGPT/runtime continuation state.

Those generated artifacts belong under ignored `.hashmarks/` state or an external durable archive.

Repository-evaluation tooling is evidence infrastructure only. Hashmarks remains repository intelligence; external systems retain execution, retry, resume, timeout, orchestration, and certification authority.

`manifests/second_pass_exact_symbol.*.json` is the answer-blind self-repository
ownership corpus. Public task cases are separate from grader expectations. It
contains wording metamorphs, path-qualified tasks, and a deliberately ambiguous
plain method name. Hard safety gates are `FALSE_SAFE_EDIT == 0` and
`FALSE_UNIQUE == 0`.

For the store relocation, generate both versions outside the repository
being indexed. Indexing the questions or expected answers changes lexical
frequencies and can change which verification file the evaluation observes.

```bash
pairs=$(mktemp -d)
uv run --frozen python -m scripts.repository_evaluation.store_ownership --output "$pairs"
```

Use the `store-ownership-v1` cases and grader with the original layout and
`store-ownership-v2` with the relocated store. Pass only the cases to
`run_cases` and the matching grader to `grade_cases`. Both versions retain
the same 14 affected IDs from `exact_identifier_ownership`,
`second_pass_exact_symbol` and `heldout-v1/hashmarks`. Only the two
path-qualified prompts change. The new grader names
`hashmarks/store/_map_store.py` and uses the direct segment-boundary test
in `tests/test_store_queries.py` for the held-out prefix case. Report
verifier changes separately from edit ownership.

Performance manifests must stay smaller than correctness corpora and must be
run with repeated samples plus a same-version noise control. Generated runs,
profiles, receipts, SQLite state, and timing history stay outside Git.
