# Agent quick-start

Hashmarks answers repository questions from the repository itself: where
behavior is implemented, who calls it, what a change affects, and which
tests are relevant. It never edits code, runs your commands, or decides
what to change. Use the CLI or the MCP tools below; both return the same
evidence, with the same bounds.

## Owner discovery (unknown implementation)

```bash
hashmarks task-evidence "fix the Git status failure in map sync"
```

MCP equivalent: `task_evidence` with the same text. The CLI defaults to
the full packet with bounded source evidence; the MCP default is the
shorter `initial` envelope (`result_mode=default` gives the full packet).
Omitted candidates are bounds, not absence — ambiguity is preserved
rather than resolved by guesswork.

Known exact symbol, unknown path:

```bash
hashmarks find git_base_identity
```

MCP equivalent: `find`. Use it only when you already know the exact name.

## Callers and moves

```bash
hashmarks structural-locality hashmarks/codemap/git_observation.py::git_overlay_paths
```

Add `--result-mode relationships` for facts only (calls, references,
unresolved targets). For a move, first confirm the exact owner with
`task-evidence`, then check callers and direct references here before
touching anything; Hashmarks reports static evidence only and does not
promise a later observation is identical.

## Change checks

After you report changed paths:

```bash
hashmarks change-impact "fix overlay reporting" --changed hashmarks/codemap/model.py
hashmarks post-change "fix overlay reporting" --changed hashmarks/codemap/model.py \
  --previous-evidence prior-packet.json
```

`post-change` requires the exact prior **full default-mode** packet —
an `initial` envelope is not enough. MCP `post_change` also accepts a
retained initial packet or `{source_evidence_identity}` reference on the
same server.

## Cycle and ownership findings

```bash
hashmarks map findings
hashmarks map import-ownership
```

These report bounded static import/ownership findings from existing
analyzers. They nominate evidence; they do not execute code or choose
repairs.

## Limits that matter

- `--limit` / `--per-role` bound candidate rows; `--budget` bounds
  estimated source tokens. Omission is a bound, never proof of absence.
- `--presentation compact|text` changes readability only; the canonical
  JSON evidence is unchanged.
- Unknown freshness stays unknown. A missing watcher or stale
  observation is reported as such, never promoted to "unchanged".
- Defaults differ intentionally between CLI and MCP (see above); modes
  and schemas are otherwise shared.

For setup and host registration see
[`GETTING_STARTED.md`](GETTING_STARTED.md); for contributor routing see
[`maintainers/CODEMAP.md`](maintainers/CODEMAP.md).
