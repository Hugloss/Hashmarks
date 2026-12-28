# Diagnosis: "move git subprocess calls out of the index store" (#712)

Pinned case from `paired_agent_study_v1`, traced on `993c2f6` with
`scripts.repository_evaluation.run_cases` (shard 1 of 7).

## Observed behavior

- Retrieval admits `hashmarks/codemap/repository_index_store.py`
  (rank 5, `RepositoryIndexEconomics`).
- Owner projection selects `hashmarks/codemap/indexing_lifecycle.py`
  (`RepositoryIndex`) with ambiguity preserved; alternatives are
  `FileDigestStore`, a structural-locality test, and
  `VerificationReferenceIndex`.
- The grader classifies this as `WRONG_AMBIGUOUS` against the pinned
  expectation (`repository_index_store.py`).

## First loss point

Scoring and role assignment in retrieval, not admission, encoding, or
display. The store module is indexed and returned, but its symbols
carry none of the task terms: "git" and "subprocess" appear only in a
`subprocess.run` call site inside the module, not in symbol names or
signatures, while `RepositoryIndex` matches "index" directly. The
store therefore reaches retrieval only by lexical proximity and never
becomes an edit candidate above the ambiguity threshold.

## Classification

Retrieval term-generation gap: call-site evidence (`subprocess.run`
inside the store) is not weighted when scoring owner candidates for
plain-language tasks. This is a bounded-correction candidate for
#694; no product change is made here. The case stays pinned to
`993c2f6` because the store was relocated in #722 (current main
returns `RepositoryIndex` as well, but `git` subprocess calls now live
in `hashmarks/codemap/git_observation.py`).

## Discriminating check

Run the pinned shard and inspect the retrieval list: if
`repository_index_store.py` is present but ranked below the edit
candidate, the loss is scoring; if absent, it is admission. On
`993c2f6` it is present at rank 5, confirming scoring.
