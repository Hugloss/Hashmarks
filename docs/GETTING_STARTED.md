# Getting started with Hashmarks repository intelligence

Hashmarks provides local repository intelligence, codebase search for coding agents, repository context, change-impact evidence, and an optional read-only MCP server for coding agents. This guide covers the current repository-intelligence workflow from installation through CLI, Python, and MCP usage. If you are a coding agent, start with the short [Agent quick-start](AGENT_QUICK_START.md).

## Requirements

For the standalone CLI and MCP server:

- Linux x86_64, including WSL2
- `curl`
- `sha256sum` or `shasum`

Python 3.11 or newer is required only for the Python API and source development. Python, Git, and `uv` are development/qualification tools, not requirements for the standalone CLI or MCP server.

## Install and try Hashmarks

```bash
curl -fsSL https://github.com/Hugloss/Hashmarks/releases/latest/download/install.sh | sh
hashmarks --version
```

The installer downloads the current standalone release executable and its SHA-256 asset from GitHub Releases, verifies the executable, smoke-tests the downloaded candidate, and only then atomically replaces `~/.local/bin/hashmarks`. A broken candidate therefore does not destroy an existing working installation.

## Update awareness and explicit upgrades

Hashmarks keeps repository analysis local. Separately, an interactive CLI invocation may perform a bounded product-release check against GitHub's public latest-release metadata at most once every 24 hours. This request carries no repository path, repository identity, source, hash, observation, MCP payload, or ambient GitHub credential. Its disposable cache stores only the last-check timestamp used to throttle automatic checks; latest-release identity is not persisted there. The cache lives in the user cache directory, never under `.hashmarks/` and never in repository evidence.

Automatic release checks are skipped for MCP, daemon, CI, and non-interactive invocations. Set:

```bash
export HASHMARKS_NO_UPDATE_CHECK=1
```

to disable automatic checks completely. This variable does not block `hashmarks upgrade`: that command is an explicit user request to contact release infrastructure.

For the canonical standalone installation shown above, a newer stable release offers exactly two actions:

```text
A newer Hashmarks version is available.

Hashmarks 0.24.0
Latest: 0.25.0

This installation uses the Hashmarks standalone installer.

Native upgrade command:

    <exact standalone installer handoff>

[1] Upgrade now
[2] Skip for now
```

Choosing **Skip for now** leaves the installation unchanged and does not preflight installer prerequisites. Choosing **Upgrade now** resolves the standalone installer requirements once, then replaces the running Hashmarks process with the existing checksum-verifying standalone installer; Hashmarks does not continue repository work with old in-memory code after that handoff.

Python-package and source installations are intentionally different. Hashmarks reports that an update exists but does **not** decide whether uv, pip, pipx, Git, or another native mechanism owns the installation. Use the same native mechanism that already owns it. The CLI prints the exact GitHub Release page containing the wheel and source distribution. For a pip-managed installation, an exact release wheel can be installed with:

```bash
python -m pip install --upgrade https://github.com/Hugloss/Hashmarks/releases/download/vX.Y.Z/hashmarks-X.Y.Z-py3-none-any.whl
```

Replace `X.Y.Z` with the version shown by `hashmarks upgrade`. A source checkout should be updated through its existing Git workflow, then use `make init` to materialize the committed lock. Hashmarks does not reconstruct package-manager paths, parse package-manager receipts, or preflight whether those tools consider the installation upgradeable. New versions are published to GitHub Releases, not PyPI.

You can request a fresh release check at any time:

```bash
hashmarks upgrade
```

Without an interactive terminal, `hashmarks upgrade` never mutates the installation.

> **Hashmarks may discover update availability. It never owns updating itself.**

Check the installed CLI against a repository:

```bash
hashmarks --workspace . doctor --mode local
```

Build the repository map:

```bash
hashmarks --workspace . map sync
hashmarks --workspace . map status
```

The CodeMap is derived state. It can be rebuilt from repository bytes and supported repository metadata. Default repository-local state lives under `.hashmarks/`; Hashmarks makes that directory self-ignored by Git and owner-private where the platform exposes POSIX permissions. A pre-existing default-state symlink is rejected rather than followed.

## Orient before reading source

```bash
hashmarks --workspace . orient
```

Use orientation and outlines before loading implementation bodies when possible:

```bash
hashmarks --workspace . find "repository ownership"
hashmarks --workspace . outline hashmarks/codemap/engine.py
hashmarks --workspace . refs CodeMap
hashmarks --workspace . affected hashmarks/codemap/engine.py
```

This progressive pattern is useful for agents, IDE integrations, and humans because it keeps repository evidence bounded.

## Python API

The Python API is an in-process integration surface. When working from the Hashmarks source checkout, materialize the repository-owned environment before using it:

```bash
uv sync --frozen --group test
```

```python
from pathlib import Path

from hashmarks import CodeMap

with CodeMap(Path(".")) as codemap:
    codemap.index.sync()
    capsule = codemap.context.orient()
    hits = codemap.search.find_task("where is cache invalidation owned?", limit=10)

print(capsule)
for hit in hits:
    print(hit.path, hit.kind, hit.score)
```

To compare declarations and related tests in the current repository, try
`hashmarks navigation-profile --overlap --table`. From a checkout or unpacked
source archive, run the [Python navigation example](../examples/navigation_profile.py)
with Hashmarks installed. Pass a repository directory as the argument.

```bash
python examples/navigation_profile.py .
```

The example shows the number of groups observed in each family and the first
page of repeated defaults. When available, it requests a second page with the
same scope. See [group and site cursors](reference/STRUCTURAL_LOCALITY.md#continue-a-bounded-overlap-preview)
for the corresponding CLI and MCP requests.

For canonical content identity:

```python
from hashmarks import File, RepositoryIdentity

with RepositoryIdentity(".", mode="local") as identity:
    snapshot = identity.snapshot(File("pyproject.toml"))
    print(snapshot.hash)
```

## Long-lived local map maintenance

On Linux/WSL:

```bash
hashmarks --workspace . map watch
```

A watcher is an accelerator. If Hashmarks cannot prove observation continuity, evidence becomes unknown/stale and must be reconciled before stronger authority is issued.

## Cleaning state

Inspect before cleaning:

```bash
hashmarks --workspace . map status
```

Clean workspace CodeMap state:

```bash
hashmarks --workspace . map clean
```

Shared content-addressed artifacts can be useful across Git worktrees. Do not assume a developer's shared cache is empty when writing tests; isolate cache/state roots explicitly when isolation is part of the test contract.

## Develop and qualify from source

A source checkout uses `uv` and Git for the repository-owned development/qualification workflow:

```bash
make init
uv run hashmarks --workspace . doctor --mode local
make dev-check
```

Run the local test suite with timing information using `make test-profile`.
The [full qualification workflow](maintainers/RELEASING.md#full-qualification)
also checks native packages and installers on Linux and Windows.

For bounded/resumable testing:

```bash
make test-shard-plan
make test-shard TEST_SHARD=0
```

## Next reading

- [`reference/ARCHITECTURE.md`](reference/ARCHITECTURE.md) — system layers and authority model
- [`maintainers/CODEMAP.md`](maintainers/CODEMAP.md) — where CodeMap behavior is implemented and how common requests flow through the code
- [`reference/PRODUCT_BOUNDARY.md`](reference/PRODUCT_BOUNDARY.md) — what belongs in Hashmarks
- [`reference/INVARIANTS.md`](reference/INVARIANTS.md) — fail-closed semantic guarantees
- [`integration/OH_GOON_INTEGRATION.md`](integration/OH_GOON_INTEGRATION.md) — evidence handoff to execution/certification systems

## Local MCP server for coding agents

The standalone Hashmarks executable already includes the local, read-only Model Context Protocol (MCP) runtime; no second package install is required.

For OpenCode, run this from the **target repository**:

```bash
hashmarks install --opencode
opencode mcp list
```

The registration launches the exact installed Hashmarks executable as `hashmarks --workspace . mcp`. You do not need to keep a separate Hashmarks server running.

Claude Code and Pi with `pi-mcp-adapter` can use a project-local `.mcp.json`; Codex uses `.codex/config.toml`. See [`integration/MCP.md`](integration/MCP.md) for the complete read-only tool contract and host configuration. MCP is a repository-intelligence transport; the external agent retains editing, execution, git, reasoning, and orchestration.

For ChatGPT, use the [private custom MCP handoff](integration/MCP.md#chatgpt-through-secure-mcp-tunnel)
only in an authorized workspace. An exact installed-catalog check distinguishes
source-checkout features from the current published binary. Known-path reading
remains native; Hashmarks supplies bounded structural and verification evidence
when that evidence helps. Local readiness does not establish model-visible use.

To inspect the server manually, run:

```bash
hashmarks --workspace . mcp
```

The process waits for MCP JSON-RPC on stdin. Stop it with `Ctrl+C`; normal host integrations launch it automatically.
