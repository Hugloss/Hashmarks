# Hashmarks — Repository intelligence and a local MCP server for coding agents

[![CI](https://github.com/Hugloss/Hashmarks/actions/workflows/ci.yml/badge.svg)](https://github.com/Hugloss/Hashmarks/actions/workflows/ci.yml)

**Give AI coding agents a fast, local map of a codebase before they start reading everything.**

Hashmarks is **local repository intelligence** and a read-only **Model Context Protocol (MCP) server for coding agents**. It provides **codebase search for agents**, repository context, code navigation, symbols and references, code ownership, dependency relationships, **change impact analysis**, freshness, and verification evidence from the repository itself.

Use Hashmarks with **Claude Code, Codex, OpenCode, Pi**, other stdio MCP clients, developer tools, CI, or directly from the CLI and Python API. Repository analysis runs locally, does not call models, and does not edit repository files or execute repository/task commands. The interactive CLI may periodically check public GitHub release metadata; MCP, CI, and non-interactive runs never perform that automatic check.

> **Hashmarks understands the repository. Your agent still decides what to do.**

**Works with:** Claude Code · Codex · OpenCode · Pi · stdio MCP clients
**Use it as:** CLI · Python library · local MCP server

For authorized ChatGPT workspaces, see the [private Secure MCP Tunnel setup](docs/integration/MCP.md#chatgpt-through-secure-mcp-tunnel). The local handoff is qualified; actual ChatGPT host use and preference are not yet established.

Install the standalone CLI + MCP server on Linux x86_64 (including WSL2):

```bash
curl -fsSL https://github.com/Hugloss/Hashmarks/releases/latest/download/install.sh | sh
```

The installer downloads checksum-verified, self-contained release bytes from GitHub Releases. The target machine does not need Python, uv, pip, or PyPI access.

For source-development bootstrap only, the repository-maintained script remains available at `https://raw.githubusercontent.com/Hugloss/Hashmarks/main/install.sh`; end-user installs should use the published release installer above.


## Engineering properties

Hashmarks is designed as repository-evidence infrastructure rather than an
agent runtime:

- **Local and read-only.** Analysis runs against repository bytes and supported metadata; Hashmarks does not choose edits or execute repository commands.
- **Freshness-aware.** Evidence is bound to repository generations and reports current, stale, unknown and incomplete states explicitly.
- **Bounded retrieval.** Tools return task-local paths, symbols, relationships, source ranges and verification evidence instead of requiring a whole-repository context load.
- **Explicit authority.** Canonical identity, derived CodeMap intelligence and consumer decisions remain separate owners.
- **Rebuildable state.** The CodeMap is derived local state; caches and watchers can accelerate observation but cannot manufacture freshness.
- **Multiple integration surfaces.** The same repository-intelligence model is available through the CLI, Python API and local stdio MCP server.

## Qualification evidence

Qualification records are scoped to exact source, workloads and checks. They
do not turn a stress result into a universal performance or correctness
guarantee.

- MCP concurrency hardening completed 11,520/11,520 calls with zero exceptions across 16 reader processes and 240 live repository writes. The retry remained limited to already-classified recomputable races and did not return stale fallbacks ([PR #271](https://github.com/Hugloss/Hashmarks/pull/271)).
- A qualification and test optimization retained the complete selected corpus—5,418 passed with zero skips or warnings—while one comparable serial run changed from 457.08 to 374.60 seconds and setup from 131.12 to 44.11 seconds. An 8,192-file SQLite benchmark changed from 311.30 to 23.71 ms with identical result and counter checksums ([PR #441](https://github.com/Hugloss/Hashmarks/pull/441)).
- External agent campaigns, scoring and experimental reports remain owned by [EvalShot](https://github.com/Hugloss/EvalShot); Hashmarks supplies the subject and repository evidence, not its own evaluation verdict.


## Related projects and ownership

Hashmarks is the repository-intelligence owner in a deliberately separated
toolchain. It can be used on its own; the neighboring projects consume or
evaluate its evidence without moving their responsibilities into Hashmarks.

| Project | Owns | Does not own |
| --- | --- | --- |
| **Hashmarks** | Local repository facts, identity, relationships, freshness, impact and verification evidence | Reasoning, edits, command execution, retries or final policy decisions |
| [OH-Goon](https://github.com/oh-goon/oh-goon) | Declared workflow admission, supervised execution, durable Run/Game Tape evidence and recovery | A second repository-identity or repository-intelligence implementation |
| [Agents Cookbook](https://github.com/Hugloss/agentsCookbook) | Portable review and investigation methods, thin agent roles and optional flows | Repository indexing, execution or persistent runtime state |
| [EvalShot](https://github.com/Hugloss/EvalShot) | Frozen evaluation suites, adapters, independent oracles, scoring and reports | Product-owned repository facts or execution authority |

OH-Goon is one first-party consumer, not a required host for public
Hashmarks use. EvalShot owns comparative campaigns, while Agents Cookbook
can teach an agent how to investigate evidence; neither changes the
read-only product boundary.

### Update awareness and explicit upgrades

Interactive CLI commands may check GitHub's public latest-release metadata at most once every 24 hours. The check sends no repository-derived data and stores only disposable product-update metadata outside repository state. Set `HASHMARKS_NO_UPDATE_CHECK=1` to disable automatic update checks completely. Automatic checks never run in MCP, CI, daemon, or non-interactive use.

For the canonical standalone installation, a newer stable release offers two explicit choices:

```text
A newer Hashmarks version is available.

Hashmarks 0.26.1
Latest: 0.30.0

This installation uses the Hashmarks standalone installer.

[1] Upgrade now
[2] Skip for now
```

`hashmarks upgrade` performs an explicit fresh release check. For the standalone distribution, **Upgrade now** hands control to the existing checksum-verifying installer and the running Hashmarks process exits. For Python-package or source installations, Hashmarks reports the available version and tells you to use the native mechanism that already owns that installation. It does not detect or certify uv/pip/pipx ownership, parse their metadata, or implement its own package-manager semantics.

Python wheel and source-distribution updates are available from the exact GitHub Release linked by `hashmarks upgrade`. This workflow does not publish new versions to PyPI, so a bare package-name upgrade may not obtain the GitHub release. Use the same tool and source that own your installation.

> **Hashmarks may discover update availability. It never owns updating itself.**

## Why Hashmarks

Coding agents repeatedly spend context and tool calls rediscovering the same codebase. Hashmarks keeps useful repository knowledge available as bounded, freshness-aware evidence.

- **Codebase search for coding agents.** Find relevant paths, symbols, references, imports, tests, and task-local evidence without scanning the whole repository.
- **Repository context before source reads.** Start with languages, projects, repository areas, ownership, and structural outlines before opening implementation bodies.
- **Change impact analysis.** See reverse dependencies, affected files/projects, and structurally related tests before or after a change.
- **Code navigation and ownership.** Trace symbols, references, imports, callers, project boundaries, and likely implementation owners.
- **Freshness-aware evidence.** Distinguish current, stale, and unknown repository evidence instead of silently serving an old index as truth.
- **Observer-aware deltas.** Keep repository change separate from observer-capability change, and compare stable evidence identities instead of treating every newly visible fact as a repository edit.
- **Repository evidence bindings.** Bind opaque consumer IDs to exact line ranges or whole repository members, then compare direct/member/dependency/relationship evidence without transferring consumer policy into Hashmarks.
- **Evidence correlation.** Map bounded runtime/derived observations such as tracebacks, CI failures, resolver output, or dependency-tree evidence back to canonical repository truth while preserving ambiguity, completeness, and source equivalence.
- **Cross-artifact declarations.** Represent explicitly correlated declarations of the same conceptual repository fact across files and formats, preserving exact evidence, freshness, ambiguity, qualified absence, and disagreement without choosing which declaration should win.
- **Local and read-only for agent consumers.** Hashmarks maintains disposable derived state, while editing, execution, git, planning, and model decisions stay with the caller.

## Quick start

Run it inside any repository:

```bash
hashmarks --workspace . map sync
hashmarks --workspace . orient
hashmarks --workspace . find "where is cache invalidation implemented?"
hashmarks --workspace . affected path/to/file.py
```

Useful repository-intelligence commands:

```bash
hashmarks --workspace . outline path/to/file.py
hashmarks --workspace . refs SymbolName
hashmarks --workspace . tests SymbolName
hashmarks --workspace . navigation-profile --overlap --table
hashmarks --workspace . structural-locality path/to/file.py::qualified_symbol
hashmarks --workspace . map status
hashmarks --workspace . map findings
```

The standalone executable bundles its runtime. For the Python API, install the
wheel or source distribution with Python 3.11 or newer. The installer resolves
the runtime dependencies declared in `pyproject.toml`. The `mcp` and `syntax`
extras add the MCP server and native parsers. You can rebuild the local CodeMap
from repository files and metadata.

### How much code surrounds a function?

Start at the root, narrow the sample to a source tree and then a subsystem,
and keep the exact targets fixed when comparing revisions.

```bash
hashmarks navigation-profile --table
hashmarks navigation-profile --path src --table
hashmarks navigation-profile --path src --overlap --diagnostics --table
hashmarks navigation-profile --path src/billing --overlap --overlap-preview wide --table
hashmarks navigation-profile src/orders.py::total src/tax.py::estimate --table
hashmarks structural-locality src/orders.py::total --max-depth 1 --call-limit 128
```

With `--overlap`, compare names, exact Python bodies, bodies with similar
syntax and repeated defaults. The `wide` preview shows more matches from the
same files. To scan more files, set `--overlap-file-limit`. For the same wide
preview over MCP, call `navigation_profile` with
`{"path":"src/billing","overlap":true,"overlap_preview":"wide"}`.
[Continue a preview](docs/reference/STRUCTURAL_LOCALITY.md#continue-a-bounded-overlap-preview)
to inspect additional groups or sites.

**FileLen** counts physical lines in the file. **Span** counts lines in the declaration. **Context** adds the code in its
resolved direct calls and counts overlapping lines once. Check the unresolved
calls and limit flags before drawing conclusions. A short function can still
lead to several files. Omit `--table` for JSON with source identities and
related test paths. Check the scope and language capabilities before interpreting
zero counts. A direct test caller and a file-level dependency give different
reasons to inspect a test. Neither proves assertion coverage.
See [navigation profiles](docs/reference/STRUCTURAL_LOCALITY.md#navigation-profiles)
for selection limits and examples in Python.

### Where did a navigation request spend time?

Add `--diagnostics` for the costs of that request, including its own
index sync. Combine it with `--table` to see milliseconds. In JSON, the
ordinary packet is under `profile` and the timings and counters are under
`diagnostics`. Python and MCP accept `result_mode="diagnostics"`.
The [navigation diagnostics reference](docs/reference/STRUCTURAL_LOCALITY.md#navigation-diagnostics)
explains how to distinguish initial analysis from source revalidation.

## MCP server for coding agents

Install the standalone Hashmarks CLI + MCP runtime:

```bash
curl -fsSL https://github.com/Hugloss/Hashmarks/releases/latest/download/install.sh | sh
hashmarks --version
```

This is the end-user MCP path. Source contributors keep using the repository's locked uv environment described below.

Hashmarks exposes one local, read-only **stdio MCP server** with a focused repository-intelligence tool catalog:

| MCP tool | What it gives the coding agent |
| --- | --- |
| `repository_context` | compact repository orientation, languages, projects, generation and freshness |
| `find` | bounded exact path and symbol lookup with completeness qualifications |
| `task_evidence` | role-separated behavior localization, owner/source, ambiguity, verification and next-read evidence |
| `change_impact` | structural impact for caller-reported changed paths |
| `correlate_evidence` | bounded external/derived observations correlated to canonical repository evidence |
| `dependency_codemap` | producer-neutral dependency observations and factual dependency queries |
| `repository_declarations` | cross-file/format declarations with exact evidence, ambiguity, qualified absence, and disagreement |
| `post_change` | refreshed evidence and deltas after the caller changes files |
| `repository_intelligence_query` | existing snapshot, profile, verification explanation, freshness and delta facets |
| `source_observation` | exact revision-bound single or bounded multi-literal occurrences in explicit members |
| `repository_evidence` | exact evidence bindings and caller-supplied changed-path coverage |
| `repository_findings` | bounded repository import, cache and concurrency findings |
| `structural_locality` | static calls, callers and related verifier paths for an exact symbol |
| `navigation_profile` | one-hop context, files, unresolved calls and related tests for a folder or selected symbols |
| `evidence_comparison` | caller-supplied structural, binding or diagnostic endpoint comparison |

You normally **do not start Hashmarks MCP by hand**. Put the MCP configuration in the **target project** you want the agent to analyze. The agent host starts `hashmarks --workspace . mcp` as a stdio child process.

### From exploratory grep to qualified evidence

When the task names behavior but not its implementation path, call MCP
`task_evidence` before broad `rg`/`grep` searches. Its native packet separates
retrieval candidates from admitted ownership, source ranges or non-authoritative
next-reads, verification relevance, and freshness. The optional `compact`,
`structured`, and `text` presentations now expose those source, owner, and
verifier records separately with exact JSON-pointer references to the native
packet; the producer's evidence and authority do not change.

Once the agent knows the paths, `source_observation` supports one exact literal
(`member`/`scope` modes) or up to eight distinct literals together (`literals`
mode) over up to 32 explicitly named members. The new mode reuses one stable,
revision-checked source read per admitted member and returns separate literal counts
and per-literal scoped negative-evidence qualifications. For example, after
localizing archive generation, observe `ZipInfo` and `ZIP_DEFLATED` in the
returned source and test paths rather than re-scanning those known files.
These are case-sensitive literal searches, never regex or repository-wide absence.

Use direct source reads when an exact file is already known or the actual code
body matters. Source declarations such as Makefile targets can still require
native inspection; Hashmarks never executes `make`, tests, or another command.

**OBSERVER:** verification ownership can also describe a test's literal read of
an admitted repository file. A current Python AST must establish an unshadowed
`pathlib.Path` import, an exact repository ancestor rooted at `__file__`, and an
unconditional `read_text`/`read_bytes` call in the test. The relationship preserves
both source revisions and the readsite; lexical matches only locate bounded
candidates. Dynamic roots, unsupported control flow and ambiguous bindings remain
unqualified. Reader/path bounds are reported and cannot establish absence. This
does not prove that a test ran, that the read's result was asserted, or that the
test supplies sufficient coverage; those remain consumer responsibilities.
The agent retains responsibility for all next-tool, edit and verification
decisions. See [MCP repository-discovery examples](docs/integration/MCP.md).

For controlled harness experiments, Hashmarks can expose an explicit MCP tool
projection with repeated `--tool`. When the selected tool includes
`repository_intelligence_query`, repeated `--query-surface` can further restrict
that one facade to named canonical surfaces:

```bash
hashmarks --workspace . mcp \
  --tool repository_intelligence_query \
  --query-surface verification-explanation
```

The restriction is server-enforced and projection-identity-bound. The projected
server instructions, tool description, and `surface_name` input schema all
name the permitted surfaces (`const` for one allowed surface, `enum` for more);
calls to other `repository_intelligence_query` surfaces fail instead of silently
falling back. The readiness receipt checks the advertised choices against the
requested projection.
`hashmarks doctor --mcp --mcp-tool repository_intelligence_query
--mcp-query-surface verification-explanation` emits the model-free readiness
receipt used by external harnesses. Omitting `--query-surface` preserves the
complete canonical query facade and the existing tool-only projection behavior.

### Claude Code MCP server

Create `.mcp.json` in the target project:

```json
{
  "mcpServers": {
    "hashmarks": {
      "command": "hashmarks",
      "args": ["--workspace", ".", "mcp"]
    }
  }
}
```

Then start Claude Code from that project directory.

### Codex MCP server

Create `.codex/config.toml` in the target project:

```toml
[mcp_servers.hashmarks]
command = "hashmarks"
args = ["--workspace", ".", "mcp"]
cwd = "."
enabled = true
```

Then start Codex from that project directory.

### OpenCode MCP server

From the target project, let Hashmarks register its exact installed executable through OpenCode's own CLI:

```bash
hashmarks install --opencode
opencode mcp list
```

The registration runs Hashmarks as `hashmarks --workspace . mcp`, so each OpenCode project binds the server to that project instead of to the Hashmarks source checkout. Then start OpenCode from that project directory.

### Pi MCP server

Pi uses MCP through `pi-mcp-adapter`:

```bash
pi install npm:pi-mcp-adapter
```

Copy the same `.mcp.json` shown for Claude Code into the **target project**, then start Pi there:

```bash
cd /path/to/your/project
pi
```

Pi starts Hashmarks automatically through the adapter. Do not leave a separate Hashmarks MCP process running in another repository.

For the complete tool schemas, freshness behavior, concurrency guarantees, and host qualification details, see [Hashmarks MCP server for coding agents](docs/integration/MCP.md).

## What Hashmarks provides

| Area | Capability |
| --- | --- |
| Repository map | Incremental CodeMap over paths, symbols, imports, references, calls, projects, and tests |
| Codebase search | Task-oriented retrieval, lexical search, structural outlines, exact symbol/source views |
| Repository context | Languages, projects, areas, ownership, generation, freshness, and bounded orientation |
| Code navigation | Symbols, references, imports, callers, projects, repository areas and bounded source views |
| Code ownership | Repository ownership, import ownership, cache ownership, verification ownership, qualified identity |
| Change impact analysis | Reverse impact, affected files/projects, structurally related tests, post-change evidence |
| Freshness | Generation-bound observations, invalidation, stale/unknown/current evidence semantics |
| Verification evidence | Bounded verification relevance and repository-bound verification descriptions |
| Structural locality | Exact-symbol call/caller closure, forwarding shape, context/file fan-out, verifier paths, ambiguity and pre/post structural deltas without refactor policy |
| Content identity | Canonical file, directory, manifest, and repository identities |
| Interchange | Strict producer/consumer contracts, provenance, validation, and conformance surfaces |
| Evidence bindings | Opaque consumer bindings to exact line/member evidence, declared dependencies, relationship evidence, deltas, and change coverage |
| Evidence correlation | Request-scoped external/derived anchors correlated to repository paths, symbols, source equivalence, relationships, and before/after deltas |
| Repository declarations | Explicitly correlated conceptual declarations distributed across files/formats, with exact evidence, normalized equality/difference, ambiguity, coverage-qualified absence, identity, and factual deltas |

Built-in lightweight structural parsing covers Python, JavaScript/TypeScript, Go, and Rust. Optional Tree-sitter range enrichment can add precise symbol ranges for additional languages when available. Native/project evidence can also be imported from supported adapters and SCIP.

If you provide `--state-dir`, durable CodeMap state is bound to the canonical workspace that first claims it. Hashmarks rejects reuse of the same explicit state directory by another repository before serving repository evidence.

## Common workflows

### Reclaim space used by old caches

Start with a preview. The first command checks this checkout. The second
checks the shared cache for **all repositories** under the current cache root.

```bash
hashmarks --workspace . prune --dry-run
hashmarks prune --shared --dry-run
```

Remove `--dry-run` to apply the selected cleanup. The default retention
window is 14 days. Use `--max-age-days 30` to keep a month of data.
For several checkouts, `hashmarks prune --all-under . --dry-run` searches
up to three levels for distinct `.hashmarks` directories.

- Local cleanup removes stale context payloads, temporary Vitest helpers
  and old scratch runs in `scratch`, `backend-e2e`, `benchmarks`,
  `repository-evaluation` and `metrics`. Keep any results you want to
  archive outside those directories. A custom `--state-dir` outside
  `.hashmarks` only gets context-cache cleanup.
- Shared cleanup expires Git base snapshots by modification time and
  parsed artifacts by creation time. The next sync can rebuild missing
  data. Only explicit `prune --shared` can remove an entire inactive
  cache directory, including its empty or fully expired artifact database.
  The directory and all recognized contents must be old enough. A live
  reader, SQLite sidecar, link, unknown entry or lack of directory locking
  prevents whole-directory removal. Busy or unrecognized artifact stores
  appear in `skipped_databases` and produce a nonzero exit status.
- `reclaimed_bytes` counts file lengths and the observed reduction in
  SQLite file sizes. A preview counts eligible files and reports expired
  database payloads separately in `artifact_payload_bytes`. For shared
  cleanup, use `removable_disk_bytes` for the allocated space in whole
  files and directories selected for removal. Do not add payload bytes
  to this number. `retained_payload_bytes` covers expired rows in stores
  that stay in place. SQLite may reuse those pages internally.

Linked Git worktrees share a parsed artifact database under the Git
common-directory key. When Git cannot identify that directory, artifacts
stay in the bound CodeMap state directory, normally
`.hashmarks/codemap-artifacts.sqlite3`. Removing a disposable workspace
then removes its default cache too. Opening a new map for status alone
creates no artifact database. For disposable Git checkouts, use
`with CodeMap.ephemeral(workspace) as cm:` to keep parsed artifacts and
Git base snapshots out of the shared cache.

Opening CodeMap automatically checks only that repository’s caches at
most once a day, including expiry of local parsed artifacts. Older
workspace keys remain subject to the shared retention window. Use the explicit
`--shared` command for abandoned checkouts. It inspects every repository
key and may take several minutes. A key records cache activity but cannot
prove that a checkout has been deleted. Set
`HASHMARKS_DISABLE_AUTO_PRUNE=1` to disable those checks. Explicit
`prune` commands still work.

#### Retire a known set of disposable caches

For older test runs, use a private file containing one verified 24-character
lowercase hexadecimal cache key per line. Obtain the keys from the specific
run's artifact database directories. Cache addresses alone do not identify
test fixtures. Never select keys just because their databases are small,
empty or contain the same artifacts.

```bash
hashmarks prune --shared --keys-from retired-keys.txt --dry-run
```

The usual retention window applies. If you have independently verified
that every listed workspace is disposable, add `--max-age-days 0` to the
preview. Keep `--keys-from` in the command when removing `--dry-run`.
Omitting the selection would apply that age to **all repositories**.

The command validates the entire file first and ignores duplicate keys
and already removed directories. It only retires whole caches. An active
reader, a SQLite sidecar, recent activity inside the retention window or
an unrecognized file leaves the selected cache intact and reports a skip.
Other keys receive no maintenance from this command.

### Codebase search for coding agents

Use task-oriented search when an agent needs to locate implementation before opening source files:

```bash
hashmarks --workspace . find "where is cache invalidation implemented?"
hashmarks --workspace . refs CacheOwner
```

Hashmarks combines repository paths, symbols, references, and structural evidence so the caller can narrow the next read instead of scanning the entire codebase.

### Repository context for a large codebase

Start with a compact repository map before loading implementation bodies into context:

```bash
hashmarks --workspace . orient
hashmarks --workspace . map status
```

This is useful for large repositories where a coding agent needs to understand projects, languages, areas, and freshness before deciding what source to inspect.

### Where did index synchronization spend time?

Run a navigation profile and inspect the latest completed sync in the same workspace and state directory.

```bash
hashmarks --workspace . navigation-profile --overlap
hashmarks --workspace . map status
```

In `last_index_economics`, inspect `phase_seconds` for discovery, digest batches,
compact row loading and file reconciliation. The four durations cover separate
parts of synchronization. Other work, including publication, also takes time.
`digest_batches` reports attempted batches, failed batches and how many files
needed individual digest lookups. A fallback can succeed and can reuse a digest.

`map sync` and Python's `cm.index.sync()` return the same fields under `economics`
for that specific sync. Status can show a later sync from another caller.
Older indexes may lack the breakdown until the next sync. These measurements
do not establish freshness or change navigation evidence.

### Change impact analysis before editing

Ask what depends on a file and which tests are structurally relevant:

```bash
hashmarks --workspace . affected path/to/file.py
hashmarks --workspace . tests SymbolName
```

Hashmarks reports repository-derived impact and verification evidence. The external agent or developer still decides what to edit and what to execute.

### Fresh repository evidence after changes

After files change, sync the derived CodeMap and query the new generation:

```bash
hashmarks --workspace . map sync
hashmarks --workspace . find "what changed around this behavior?"
```

MCP clients can use `post_change` for the same repository-intelligence refresh without giving Hashmarks file-editing or execution authority.

## Python API

Embedding consumers can use coherent input observations, native verification
membership handoff, first-party declaration providers, and exact source byte
receipts through the documented Python package. See
[Standalone consumer integration](docs/integration/STANDALONE_CONSUMERS.md) for
ownership, supported imports, installation, examples, and transport scope. These
additions are Unreleased until included in a published package.

### Repository intelligence with `CodeMap`

```python
from pathlib import Path

from hashmarks import CodeMap

workspace = Path(".").resolve()

with CodeMap(workspace) as codemap:
    codemap.index.sync()

    print(codemap.context.orient())

    for hit in codemap.search.find_task(
        "where is repository freshness decided?",
        limit=5,
    ):
        print(hit.path, hit.score)

    print(codemap.relationships.affected("hashmarks/codemap/engine.py"))
```

### Repository evidence bindings

```python
from hashmarks import CodeMap

with CodeMap(".") as codemap:
    codemap.index.sync()
    before = codemap.bindings.observe(
        [
            {
                "binding_id": "consumer:contract-a",
                "evidence": [
                    {"path": "src/owner.py", "start_line": 10, "end_line": 14},
                    {"scope": "member", "path": "uv.lock"},
                ],
            }
        ],
        dependency_paths={"consumer:contract-a": ["pyproject.toml"]},
    )
```

Bindings are read-only repository intelligence: the ID is opaque, exact line/member evidence remains separate from containing-member/dependency/relationship change, and Hashmarks does not decide what the consumer should execute. See [Repository evidence bindings](docs/reference/REPOSITORY_EVIDENCE_BINDINGS.md).

### Cross-artifact repository declarations

`CodeMap.declarations.observe(...)` binds provider-normalized declaration claims to exact current repository evidence and reports equivalence, difference, ambiguity, and coverage-qualified absence. Semantic extraction/correspondence remain provider claims; Hashmarks does not choose a winning declaration. See [Repository declarations](docs/reference/REPOSITORY_DECLARATIONS.md).

For in-process integrations, `RepositoryDeclarationProvider` plus `RepositoryDeclarationProviderContext` and `CodeMap.declarations.discover(...)` provides an explicit, revision-bound provider-discovery seam. The context exposes bounded admitted `paths(prefix)`, `exists`, and revision-bound `read_*` operations rather than a raw workspace filesystem handle. Providers are caller-selected and producer-specific; Hashmarks does not auto-load plugins or run arbitrary providers inside MCP. The existing MCP `repository_declarations` tool accepts already normalized groups.

### Canonical repository identity with `RepositoryIdentity`

```python
from hashmarks import File, RepositoryIdentity

with RepositoryIdentity(".", mode="local") as identity:
    snapshot = identity.snapshot(File("pyproject.toml"))
    print(snapshot.hash)
```

See [`examples/`](examples/) and the [getting-started guide](docs/GETTING_STARTED.md) for more installed-package examples.

## How Hashmarks works

Hashmarks separates canonical repository identity from derived repository intelligence:

```text
repository bytes / manifests / declared relationships
                    │
                    ▼
          canonical identity + observation
                    │
                    ▼
          derived CodeMap / evidence graph
                    │
                    ▼
       bounded consumer-facing projections
                    │
                    ▼
         agent / IDE / human / CI
```

The canonical identity path does not depend on CodeMap parsing. CodeMap can use richer structural evidence without becoming identity authority. Caches and watchers accelerate work but cannot manufacture freshness.

For the detailed design, see [Architecture](docs/reference/ARCHITECTURE.md) and [Normative invariants](docs/reference/INVARIANTS.md).

## Core architecture

Hashmarks is a repository observer that exposes repository intelligence, not an autonomous coding agent, policy engine, or execution engine. It can tell a consumer what the repository contains, what appears to own a behavior, what may be affected, what evidence is stale or ambiguous, and what verification surfaces are relevant. The consumer remains responsible for reasoning, edits, execution, retries, git/worktrees, and final decisions.

## Non-negotiable agent boundary

The normative contract is [`docs/reference/PRODUCT_BOUNDARY.md`](docs/reference/PRODUCT_BOUNDARY.md).

**Usefulness is not ownership.** A capability does not belong in Hashmarks merely because it would help a coding agent or execution system.

> **Hashmarks owns repository facts, relationships, observations, provenance, completeness, freshness, and deltas. Consumers own reasoning, edits, execution, retries, and final decisions. Hashmarks does not choose the consumer's next action.**

`AGENTS.md` is the contributor/agent-facing guardrail for this boundary. Public consumers do not need Oh-Goon; the important product rule is that Hashmarks transfers repository evidence, never execution authority.

## CLI map

Run `hashmarks --help` for the complete command surface.

| Command | Purpose |
| --- | --- |
| `map sync` | Build/update derived repository intelligence |
| `map status` | Inspect CodeMap generation and freshness |
| `map findings` | Project high-signal actionable repository findings |
| `observe-inputs --input PATH` | Return coherent selected-input identity, manifest, member inventory, and counts through local/auto/daemon mode |
| `orient` | Compact repository context/orientation capsule |
| `find QUERY` | Search maintained path/symbol evidence |
| `outline PATH` | Show code structure without loading full bodies |
| `source SYMBOL` | Return exact symbol source under an explicit budget |
| `source-observation PATH --result-mode range --start-byte N --end-byte M` | Return original source bytes with a full-member revision and exact range identity |
| `source-observation PATH --result-mode ecmascript` | Observe bounded JavaScript/TypeScript alias, binding, property, and call syntax |
| `verification-membership --input-json FILE` | Bind a supplied native membership report to repository source observations |
| `repository-declarations --make-path Makefile` | Observe explicitly selected first-party declarations; shell and Python/uv manifest selectors are also available |
| `deps QUERY` / `refs QUERY` | Inspect static dependency/reference evidence |
| `affected PATH` | Reverse change impact from repository relationships |
| `tests QUERY` | Bounded ordered test-navigation evidence; `--result-mode default` retains the full v1 path list |
| `structural-locality PATH::QUALNAME` | Fresh bounded structural-locality facts for one exact symbol |
| `navigation-profile [PATH::QUALNAME ...]` | Compare selected symbols or use `--path src --limit 5` for the longest indexed functions. Add `--diagnostics` for costs and `--table` for a terminal summary. |
| `structural-locality-delta --before A --after B` | Compare two locality packets without deciding whether the tradeoff is good |
| `task-evidence TASK` | Project bounded retrieval, explicit-target, ownership, verification, freshness, and related repository evidence |
| `task-evidence TASK --plain` | Direct bounded initial text with identity and qualification; navigation only, not a saved packet |
| `task-evidence TASK --result-mode initial --presentation text` | Read bounded exploratory evidence in `presentation.text`; native initial packet remains in `result` |
| `change-impact TASK --changed PATH` | Recompute impact and verification relevance from changed paths |
| `post-change TASK --changed PATH --previous-evidence FILE` | Reconcile changed paths and return evidence deltas |
| `doctor` | Show runtime/observer configuration |
| `upgrade` | Explicitly check the latest stable release; standalone installs can hand off to the existing installer, while externally managed installs stay native-tool owned |

## FAQ

### Is Hashmarks an MCP server?

Yes. The standalone Hashmarks executable from GitHub Releases includes the local read-only stdio MCP server and runtime. Install it with the checksum-verifying `install.sh`; no separate Python or MCP package installation is required for the end-user CLI/MCP path.

### Does Hashmarks work with Claude Code, Codex, OpenCode, and Pi?

Yes. Hashmarks provides project-local configuration examples for Claude Code, Codex, OpenCode, and Pi through `pi-mcp-adapter`. Any compatible stdio MCP client can launch `hashmarks --workspace . mcp`.

### Can I develop with Hashmarks in ChatGPT?

Yes, where the workspace authorizes private custom MCP connections, using the
[existing Secure MCP Tunnel handoff](docs/integration/MCP.md#chatgpt-through-secure-mcp-tunnel).
This is a read-only evidence tool alongside the coding agent's own reads,
edits and tests. Verify the exact installed tool catalog before connecting:
source-checkout features may not yet be included in the published binary even
when their version strings match. Local SDK qualification is not proof of
ChatGPT model-visible delivery or improved coding outcomes.

### Does Hashmarks send my source code to a cloud service?

Hashmarks repository analysis runs locally and does not call a model or remote repository-analysis service. The interactive CLI may make the bounded public GitHub release check described above; it sends no repository-derived data and can be disabled with `HASHMARKS_NO_UPDATE_CHECK=1`. An external coding-agent host may have its own network/model behavior; that is outside Hashmarks.

### Does Hashmarks edit code or run tests?

No. Hashmarks provides repository intelligence and verification relevance. The coding agent, developer, CI system, or execution system owns edits and command execution.

### What is the difference between repository intelligence and ordinary code search?

Search is one part of the product. Hashmarks also tracks structural relationships, ownership, reverse impact, repository freshness, generation-bound evidence, verification relevance, and canonical content identity so consumers can reason about *why* a result matters and whether it is current.

### Can I use one Hashmarks installation with many repositories?

Yes. Install Hashmarks once, then launch it with `--workspace .` from each target repository. Each MCP process binds one canonical workspace, and explicit durable state directories cannot be reused across different repositories.

## Development

For contributors working from a source checkout:

```bash
make init
make dev-check
make mcp-host-status
make mcp-opencode-check
```

`make init` materializes the locked source-development environment, including the optional MCP runtime required by the repository's local `.venv/bin/hashmarks`. The equivalent direct uv command is:

```bash
uv sync --frozen --extra mcp --group test
```

Use that direct command when repairing or materializing the project environment without Make. The same MCP-capable `.venv` is required when this checkout is used as the Hashmarks subject by an external benchmark harness.

The `test` group includes the MCP SDK and native parsers. Standalone builds
bundle CodeMap's native grammars. For a Python installation, download the
wheel from [GitHub Releases](https://github.com/Hugloss/Hashmarks/releases)
and replace `X.Y.Z` with its version.

```bash
python -m pip install './hashmarks-X.Y.Z-py3-none-any.whl[syntax]'
```

The syntax provider parses JavaScript/JSX, TypeScript and TSX locally.
When the provider is unavailable or parsing fails, those structural facts
remain unknown. Lexical search and source disclosure remain available.

External benchmark execution, scoring, and campaign reports are owned by
[EvalShot](https://github.com/Hugloss/EvalShot). Configure the sibling EvalShot
checkout's explicit `.env` so `HASHMARKS_BENCH_SOURCE` names this clean committed
Hashmarks checkout, then use `make benchmark-check`, `make benchmark`, or
`make benchmark-report` here as thin aliases. Set `EVALSHOT=/path/to/EvalShot`
when it is elsewhere. Hashmarks does not mirror EvalShot suite, agent, campaign,
run/resume, interpreter, or reporting defaults. See the
[evaluation handoff](https://github.com/Hugloss/Hashmarks/blob/main/benchmarks/agent_evaluation/README.md).

The normal OSS test surface does not require an external coding-agent host. `make mcp-host-status` inspects project-local MCP registration/readiness; `make mcp-opencode-check` is the real OpenCode release host gate. Native release qualification and the other real-host MCP gates are documented separately.

See [Contributing](.github/CONTRIBUTING.md) and the [MCP integration guide](docs/integration/MCP.md).

## Documentation

- [Getting started with Hashmarks repository intelligence](docs/GETTING_STARTED.md)
- [CodeMap maintainer guide](docs/maintainers/CODEMAP.md)
- [Hashmarks MCP server for coding agents](docs/integration/MCP.md)
- [Architecture](docs/reference/ARCHITECTURE.md)
- [Observer and delta model](docs/reference/OBSERVER_DELTA.md)
- [Repository evidence bindings](docs/reference/REPOSITORY_EVIDENCE_BINDINGS.md)
- [Repository declarations](docs/reference/REPOSITORY_DECLARATIONS.md)
- [Evidence correlation](docs/reference/EVIDENCE_CORRELATION.md)
- [Structural locality evidence](docs/reference/STRUCTURAL_LOCALITY.md)
- [Product boundary](docs/reference/PRODUCT_BOUNDARY.md)
- [Normative invariants](docs/reference/INVARIANTS.md)
- [Public API and stability policy](docs/reference/API_STABILITY.md)
- [Changelog](CHANGELOG.md)

## Project status

Current package version: **0.39.1**.

Hashmarks is under active development. Current repository-intelligence contracts are documented explicitly; new integrations should use the supported CLI, Python API, and MCP surfaces rather than historical development experiments.

The repository-owned release workflow qualifies the exact reviewed source, builds wheel/sdist plus native Linux/WSL and Windows standalone CLI/MCP artifacts, binds the candidate bytes and bootstrap installers with manifests and SHA-256 checksums, and publishes only the qualified assets through GitHub Releases. End-user platform availability remains defined by the latest published release. Hashmarks does not publish to PyPI.

## Security

Please do not publish sensitive vulnerability details in a public issue. See [`.github/SECURITY.md`](.github/SECURITY.md) for reporting guidance and scope.

## License

Hashmarks is licensed under the [Apache License 2.0](LICENSE).
