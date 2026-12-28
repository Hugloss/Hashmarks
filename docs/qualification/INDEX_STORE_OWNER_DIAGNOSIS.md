# Where the historical index store becomes hard to find

For #712, observe a clean Hashmarks checkout at `993c2f6` with the
**separate** `4b56cff` implementation, Python 3.14.8 and the MCP SDK.
The historical source has Git probes in
`hashmarks/codemap/repository_index_store.py`, including `git_base_identity`
and `git_overlay_paths`. The current layout moved those functions to
`hashmarks/codemap/git_observation.py`.

## Discriminating checks

Ask “move git subprocess calls out of the index store” with 20 candidates
and three per role. Compare the following stages on the same workspace.

| Stage | Observation |
| --- | --- |
| Admission | 1,712 files indexed. Exact `find git_base_identity` returns the old store first. |
| Query terms | The base, governance and evidence views all produce `subprocess git calls store index`. |
| Ranked candidates | `codemap.search.explain_retrieval(task, limit=20)` returns the store at path rank 5 with a base contribution of 18.461538. The hit names `RepositoryIndexEconomics`. |
| Full selection | Ownership is ambiguous with no qualified owner. The leading candidate is `RepositoryIndex` in `indexing_lifecycle.py`. The old store is outside the three displayed alternatives. |
| Full CLI and MCP | The store retains canonical rank 5 at `/retrieval/results/5/path` after a supplement. The normal full MCP text mirrors the JSON. |
| Decoded initial CLI and MCP | Four retrieval rows remain and 16 are omitted. The path survives at `/ownership/ambiguity/task_local_structural_owners/4` but disappears from the retrieval rows. |
| Default MCP text | The path is not a displayed locator. The structured initial result still contains the ambiguity evidence. |

The full packet already lacks the expected qualified owner. The bounded
initial projection then loses the retrieval locator **before** encoding.
Running `decode_initial_packet` on the structured result distinguishes that
projection from a broken codec. A search for the filename alone would miss
both the ambiguity and the distinction between the two delivery channels.

To reproduce, use the historical case in the [pilot](PAIRED_AGENT_STUDY.md).
Compare CLI `task-evidence` with explicit `--result-mode initial`, then MCP
`task_evidence` with omitted mode and `result_mode=default`. Check the
ownership status, ranked locators and omission counts separately. Exact
search is the admission control. Use the relocated pilot for the new layout.

The result is bounded by caller, seed, lexical-file, semantic-edge, result
and task-view limits. It does not isolate a causal scoring weight or prove
that a particular ranking change would improve owner selection. #694 still
requires a discriminating correction and independent recall and ambiguity checks.
