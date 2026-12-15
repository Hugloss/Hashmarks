# Contributing to Hashmarks

Thank you for improving Hashmarks. The most important contributor rule is that **product ownership is decided before implementation**.

## Before proposing a feature

Read [`docs/reference/PRODUCT_BOUNDARY.md`](../docs/reference/PRODUCT_BOUNDARY.md).

Every new capability must be classified before coding as one of:

- an in-profile repository-intelligence defect;
- an in-profile optimization;
- a missing repository-intelligence primitive;
- consumer/runtime behavior that belongs outside Hashmarks;
- a boundary violation to reject, split, narrow, or remove;
- measurement-only infrastructure.

A useful idea is not automatically a Hashmarks feature. Hashmarks must not become the coding agent's solution loop or an Oh-Goon-style execution/certification engine.

### Evidence authority precedence

New providers and projections must preserve the non-strengthening rule: a derived/cached/presentation layer cannot make its source evidence fresher, more proven, or less ambiguous than the qualified repository evidence supports. There is no universal confidence score; use the existing evidence-kind authority and preserve unknown/ambiguity when it does not uniquely resolve the claim.

### External-library scope

**Do not chase remaining findings in external libraries.** The default analysis boundary is the admitted repository-owned material. Imports and dependency metadata may be represented as repository evidence, but they do not authorize recursive inspection of dependency implementations. Do not investigate `site-packages`, `node_modules`, virtual environments, package-manager caches, SDK/runtime trees, or unrelated dependency checkouts merely because the repository references them.

An external library may be used as a bounded development/qualification corpus to expose a generic Hashmarks defect. If that happens, reduce the issue to neutral repository semantics and regression coverage. Do not add library-name suppressions, do not keep studying the named package to make counts smaller, and do not turn historical external-library findings into backlog items. If no generic repository-intelligence defect is demonstrated, record **NO_CHANGE**.

For a genuinely new product capability, document:

```text
Product purpose:
Repository source of authority:
Neutral inputs:
New persistent/cached state:
Semantic cold/reconciled oracle:
Why Hashmarks is the correct owner:
What remains owned by the consumer/execution layer:
Why existing repository-intelligence primitives are insufficient:
Repository analysis scope (repository-owned only; explain any explicit exception):
Boundary decision: ADMIT / SPLIT / REJECT
```

## Development setup

Prepare the local development environment:

```bash
make init
```

Install the lightweight Git pre-commit hook once per clone:

```bash
make hooks-install
```

The commit hook performs fast file hygiene: whitespace/end-of-file checks, YAML/TOML/merge-conflict checks, large-file protection, Ruff fixes, and Ruff formatting. It uses the same project Ruff dependency and `pyproject.toml` configuration as CI. Type checking, tests, and qualification remain explicit checks.

Run the normal bounded development check:

```bash
make dev-check
```

Useful targeted checks:

```bash
make compile
make test
make test-shard-plan
make test-shard TEST_SHARD=0
make ruff
make lint-debt
make typecheck
make precommit
```

For native full-suite qualification:

```bash
make test-profile
```

The locked `test` dependency group includes the MCP SDK and native syntax parser.
Normal qualification requires the SDK for selected `host_mcp_sdk` cases and
reports a setup error if it is missing. Run `make init` to repair the environment.
CLI-only selections remain runnable without the SDK; capability skips belong to
the explicit constrained-host mode below.

Restricted CI/container hosts may run capability-aware diagnostics without weakening native qualification:

```bash
HASHMARKS_CONSTRAINED_HOST=1 make test
make test-diagnostic-batch DIAGNOSTIC_BATCH=0 DIAGNOSTIC_BATCH_LIMIT=8
```

Hosted diagnostics never mutate the native release contract. They exclude external-DNS, certification, slow, and scale markers; skip only explicitly unavailable capabilities such as the optional MCP SDK, installed console script, or Git executable; disable unrelated host pytest-plugin autoload; and fail on every runnable test failure. `HOSTED-DIAGNOSTIC-PASSED` is diagnostic evidence only, never promotion authority.

## Testing principles

- Prefer production-shaped tests over mocks when authority/freshness semantics are under test.
- Keep tests isolated from the developer's persistent cache unless shared-cache behavior is the contract being tested.
- Incremental/cached behavior should be compared against a fresh reconciled/cold oracle for semantic authority.
- Unknown or incomplete evidence should fail closed rather than being coerced into stronger authority.
- Benchmarks measure behavior; they do not automatically authorize product expansion.
- Avoid tests that only prove duplicated tool-policy plumbing. Prefer one project-owned configuration plus tests of real Hashmarks behavior.

## Documentation

Current documentation lives under `docs/reference/`, `docs/integration/`, `docs/qualification/`, and `docs/maintainers/`. Superseded plans, handoffs, phase receipts, and status ledgers belong to Git/PR history rather than a permanent documentation archive.

If a change alters a public contract, update the relevant normative documentation and its invariant tests in the same change.

## Pull requests

A focused pull request should explain:

1. the problem and why it belongs in Hashmarks;
2. the authority/invariant affected;
3. the smallest implementation that fixes it;
4. the tests or measurements that prove the change;
5. any compatibility or migration impact.

Avoid unrelated refactors in the same change unless they are required to make ownership clearer.

## Releases

Hashmarks keeps one long-lived source authority: `main`. Do not introduce a permanent `production` or release mirror branch merely to promote the same bytes.

A public release is an explicit reviewed promotion from `main`:

1. Collect public notes under the first `## Unreleased` heading in `CHANGELOG.md`. Run `make release-prepare VERSION=X.Y.Z` on a release branch to date those notes and update the package, runtime, README, lock and release request.
2. Review the [exact release notes](../docs/maintainers/RELEASING.md#normal-release). If preparation created a `Development` placeholder, replace it with a dated section and public notes. Run `make release-check`.
3. Review and merge the release pull request after CI passes. The merge commit identifies the exact release source.
4. Publish validates the request against that commit, qualifies the packages and creates a draft GitHub Release for `v<version>`. It verifies uploaded artifacts before publishing.

The release request is an auditable trigger record, not a second version authority. After a release, it may continue to name the last released version while normal development advances `pyproject.toml`; publication happens only when a later reviewed pull request changes the request record again. A manual workflow rerun must still satisfy the exact request/package/changelog checks and must not replace an already published tag.

The workflow must fail closed if the request version does not match the package version at the release merge SHA, if the changelog is not finalized, or if the release/tag already represents different authority.

If publication fails because the workflow implementation itself is defective, repair the workflow through a normal reviewed pull request. Do not promote the repair commit as the release source and do not merely rerun the broken historical workflow definition.

Retry through another focused release pull request by preserving the original reviewed release-source commit and incrementing an auditable publication attempt in `.github/release-request.toml`:

```toml
version = "<release-version>"
source_sha = "<reviewed-release-merge-sha>"
publication_attempt = 2
```

`publication_attempt` is a positive integer used only to make repeated reviewed publication intent explicit and to produce a real request-file change. It does not participate in release identity.

Merging that retry pull request triggers Publish from the repaired workflow on current `main`, but the workflow first reads the reviewed request and then separately checks out, qualifies, tags, and publishes `source_sha`. It must verify that the SHA is exact and reachable from current `main`. The retry pull request is publication intent only; it does not become the release source.

For exceptional operator recovery, the GitHub Actions **Run workflow** UI may supply the same exact `source_sha` manually. The reviewed pull-request path is preferred because the retry intent remains in repository history.

## Development-tool policy

`pyproject.toml` owns development-tool dependency intent, allowed ranges, groups, and configuration. The committed `uv.lock` owns the exact resolved repository development/qualification dependency set. Normal setup and qualification consume that lock with frozen uv operations; they do not resolve a parallel dependency graph or rewrite the lock. Use `make lock-check` to detect `pyproject.toml` ↔ `uv.lock` drift and `make lock` only for an intentional dependency update that will be reviewed and committed with its lock diff.

The lock is contributor/CI qualification authority, not installed-package runtime metadata. Hashmarks does not maintain a second normalized dependency manifest, and the wheel/sdist continue to expose consumer dependencies through standard package metadata. We do not maintain separate CI lanes whose only purpose is proving pytest, Ruff, or uv version envelopes. Python-version tests exercise the supported runtime, and MCP interop tests exercise a real product integration boundary.

`make hooks-install` installs the Git pre-commit hook. The hook owns only fast commit-time hygiene; `make ruff`, `make typecheck`, `make lint-debt`, and test/qualification targets remain separate so commit-time editing does not become qualification authority. Retained benchmark fixture repositories remain excluded from live-repository formatting and linting.
