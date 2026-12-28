# Agent quick-start

Use a direct read when you know the file. To locate a known symbol, try
`hashmarks find git_base_identity` or MCP `find` with that query. The examples
below use a Hashmarks checkout. Substitute paths and symbols from your own workspace.

## Who owns this behavior?

```bash
hashmarks task-evidence "fix the Git status failure in map sync" --result-mode initial
```

MCP `task_evidence` starts in `initial` mode. It sends a readable summary in
text and the encoded initial projection in `structuredContent`. MCP
`view=first_look` shortens text only. The CLI starts with the full v5 packet.
Request `--result-mode default` or MCP `result_mode=default` for that detail.
An initial result drops source bodies and can omit retrieval candidates.
A later observation can differ. Check the ownership status, alternatives
and freshness before interpreting a locator.

## Who calls it, and what would a move affect?

```bash
hashmarks structural-locality hashmarks/codemap/git_observation.py::git_overlay_paths
hashmarks deps hashmarks/codemap/git_observation.py
```

MCP `structural_locality` takes the same target. Use `view=calls` for direct
calls in text. The default packet includes bounded static relationships.
Dynamic callers can be unresolved. The `relationships` result mode is for
explicit semantic relationship claims. It does not enumerate every caller.

## What changed?

Save the full CLI packet **before** editing, outside the indexed checkout.
Use the same task and workspace for the comparison.

```bash
hashmarks task-evidence "fix overlay reporting" > ../prior-packet.json
# After editing the reported file, before another index refresh
hashmarks post-change "fix overlay reporting" --changed hashmarks/codemap/model.py --previous-evidence ../prior-packet.json
```

An initial envelope or presentation wrapper cannot replace the saved v5
packet on the CLI. On the same MCP server, `post_change` can accept a retained
initial envelope or a reference containing only its `source_evidence_identity`.
See [retention and expiry](integration/MCP.md#comparing-against-a-pre-edit-observation).
For impact without a previous packet use
`hashmarks change-impact "fix overlay reporting" --changed hashmarks/codemap/model.py`
or MCP `change_impact`. Reported paths limit the comparison.

## Could these imports form a cycle?

Inspect `hashmarks deps hashmarks/codemap/git_observation.py` and follow each
relevant import into the other file. A single dependency list cannot establish
acyclicity. `map import-ownership` reports Python loader hazards. It is not a
cycle detector. Static imports alone cannot establish runtime failure.

## How large is the answer?

`--budget` bounds estimated source tokens for task evidence. The entire
response can be larger. `--limit` and `--per-role` bound candidate counts.
Omissions cannot prove absence. `--presentation text` or `compact` adds a
projection alongside native CLI JSON and can increase total bytes.

See [Getting Started](GETTING_STARTED.md) for setup and the
[CodeMap guide](maintainers/CODEMAP.md) for contributor routes.
