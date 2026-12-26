# Releasing Hashmarks

Hashmarks uses one reviewed release pull request and one automatic Publish workflow. CI owns qualification; `main` remains the single long-lived source authority.

## Normal release

Prepare the mechanical release edits with one command:

```bash
make release-prepare VERSION=X.Y.Z
```

The command updates `pyproject.toml`, `hashmarks/_version.py` and the README
package version. It resets `.github/release-request.toml` to a version-only
request, removing any retry fields. It dates the leading `## Unreleased`
section with the UTC day of preparation and refreshes and checks `uv.lock`.

Keep pending notes together under one leading `## Unreleased` heading. If
that section is absent or empty, preparation creates a `Development`
placeholder. Replace it with a dated heading and public notes before review.

Preview the exact Markdown that Publish will use. The validator rejects
stranded Unreleased notes, duplicate release headings and placeholders.

```bash
notes=$(mktemp)
python3 scripts/release_contract.py validate-release-notes --version X.Y.Z \
  --output "$notes"
cat "$notes"
```

Review the notes and the release diff, then run

```bash
make release-check
```

Open the release pull request. Merge only after qualification convergence is green. The release-request merge SHA becomes the default release source authority.
PR CI checks a changed normal release request against the package, runtime, README, finalized notes, and base-branch version before merge. `make release-prepare` rejects a version that does not increase from the current package version.

## What pull-request CI proves

`.github/workflows/ci.yml` runs on Linux for every pull request and checks:

- locked dependencies, formatting, static analysis, and configured typing;
- a changed normal release request against the candidate and base-branch versions;
- installed wheel and sdist behavior on Python 3.11, including an installed-wheel MCP SDK smoke;
- candidate-relevant native pytest membership, with full-suite admission when required.

`.github/workflows/windows-installer.yml` adds the `Native Windows installer` check
for pull requests changing the Windows installer or its smoke, the native
qualification contract, the standalone builder or entrypoint, package metadata
or lockfile, or that workflow. It checks native syntax through CLI and MCP on the
installed executable and exercises
fresh installation, changed-byte replacement, identical reinstallation while a
read handle denies deletion, and preservation of installed bytes when a candidate
has an incompatible version or checksum. This scoped check does not run the full
daemon-backed standalone MCP qualification or publication aggregation rehearsal.

Every standalone build materializes the locked `mcp` and `syntax` extras.
Before starting the packager, `scripts/standalone_build.py` loads and parses an
empty source with every language advertised by CodeMap's native provider. This
checks the actual build environment, including grammars supplied outside the
language pack. It then collects grammar extensions and parser version metadata.
This preflight does not prove that every parser reached the executable.

To check the bounded native fixtures through a local executable's CLI, use

```bash
python3 scripts/release_contract.py standalone-syntax-smoke --artifact dist/hashmarks
```

To exercise the exact executable through MCP as well, use the locked environment
containing the MCP SDK:

```bash
.venv/bin/python -I scripts/mcp_installed_artifact_smoke.py \
  --hashmarks "$PWD/dist/hashmarks" --native-syntax
```

`--native-syntax` calls `navigation_profile` and `source_observation` on the same
JavaScript, TypeScript and TSX fixtures used by CLI qualification. It also checks
the C#/Java method-range fixtures through `navigation_profile` on the same MCP
session, reusing the release owner's exact source, range and capability checks.
Both profiles must report the same implementation identity. Declaration
endpoints and observed file counts require integer JSON values. A boolean
or floating-point value fails the check even if it compares equal in Python.
Qualification receipts preserve the same distinction. Combining the flag
with `--boundary-only` skips daemon-backed checks while retaining these direct
CodeMap calls, as used on Windows. The base installed-wheel smoke leaves this
flag off so the optional syntax extra remains optional. CLI and MCP fixtures each
exercise five grammars; neither attests that all advertised parsers are packaged.

Wheel and sdist users can still opt into native parsing with the `syntax` extra.

## Python distribution contents

`make artifact-check` installs the wheel and source distribution separately.
Both installs must expose the public navigation helpers and return the next
group and site pages from a small Python repository. The source distribution
ships public reports and Markdown reproduction guides. The checkout-only
documentation index and selected historical reports stay out of both source
distributions and Git exports. List each such document in `docs/.gitattributes`
using its exact path relative to `docs/` followed by `export-ignore`. Use a
full checkout for the navigation benchmarks and their tests. Links to the raw evidence
point to the Git revision containing the recorded files. Keep logs, captured
packets and replay scripts under `docs/qualification/evidence/` in the checkout.

## Full qualification

`.github/workflows/full-qualification.yml` runs daily and on demand. It qualifies
the wider release surfaces:

- supported Python and package artifacts;
- the standalone Linux x86_64 executable and the public shell installer used by Linux and WSL2;
- the standalone Windows x86_64 executable and the public PowerShell installer;
- CLI and MCP startup and bounded native syntax observations from each standalone;
- install/upgrade behavior and version identity;
- native standalone qualification receipts binding executable bytes, checksum sidecars, platform, architecture, reported version, native syntax evidence and the selected source implementation identity;
- a publication aggregation rehearsal that downloads the independently qualified Python, Linux/WSL, and Windows workflow artifacts, reconstructs the final publication manifest, materializes the exact public bundle, and verifies its manifest-derived asset membership.

WSL intentionally uses the Linux executable and installer. It is not a third mirrored build.

The installers must preserve the executable bytes. During native qualification,
`scripts/release_contract.py` runs each candidate on a fresh fixture. It checks
exact JavaScript, TypeScript and TSX declaration ranges, including a class method,
and observes a JavaScript import and call site through Source. Separate C# and
Java fixtures require native method ranges and matching source identities. These
two languages retain their optional native range capability. The v3 receipt
records the declaration basis by language in
`native_range_smoke.declaration_basis`. Java uses advisory outlines and
C# uses path-only indexing when native ranges are unavailable. Syntax
qualification is unknown, call analysis is unavailable and relationships
remain not-established. Navigation must retain the relationship limits and keep negative
evidence inadmissible. An empty or partial profile fails even when the executable
exits successfully. These fixtures qualify five native grammars; they do not
claim full executable coverage of every advertised parser.
Qualification also compares the executable's reported implementation identity
with the canonical identity of the selected `--root` package source. Matching
version strings and passing syntax examples are insufficient: a different
implementation with the same package version fails qualification. The comparison
uses the existing producer-identity owner; release tooling does not maintain a
second source hash algorithm. A newer release script can qualify an explicitly
selected older source root without substituting its own package identity.

Publication requires the resulting v3 receipt and rechecks its implementation
binding against the selected source before accepting the bundle. Earlier v1/v2
receipts lack this required proof and cannot qualify a new release. The receipt
binds observed implementation and artifact bytes; it does not authenticate an
untrusted executable or turn successful syntax checks into complete semantic
analysis.

## Automatic publication

Changing `.github/release-request.toml` on `main` triggers `.github/workflows/publish.yml`.

For a normal release, the reviewed release-request merge SHA becomes the release-source authority. Publish then:

1. verifies that exact source is reachable from current `main`;
2. re-runs locked release qualification;
3. builds and smoke-tests the exact wheel and sdist;
4. builds and natively smoke-tests the Linux/WSL standalone;
5. builds and natively smoke-tests the Windows standalone;
6. produces a native qualification receipt for each standalone;
7. downloads the qualified bundles into the publication job and revalidates their bytes and receipts;
8. creates one final publication manifest binding the exact source SHA, wheel, sdist, both standalone executables, both installer checksum sidecars, and both native qualification identities;
9. materializes the exact public bundle from that manifest and verifies its filename set;
10. verifies any existing release tag still resolves to the exact release-source SHA;
11. creates or reconciles a draft GitHub Release, uploads only the materialized qualified bundle, and verifies the draft asset names;
12. downloads every draft asset back from GitHub and compares it byte-for-byte with the qualified local public bundle;
13. publishes the draft only after the readback is identical.

Hashmarks publishes these qualified artifacts through GitHub Releases. The release workflow does not publish to PyPI. A failed or cancelled Publish run is not a completed release.

The public GitHub Release contains:

- `hashmarks-X.Y.Z-py3-none-any.whl`;
- `hashmarks-X.Y.Z.tar.gz`;
- `hashmarks-linux-x86_64`;
- `hashmarks-linux-x86_64.sha256`;
- `hashmarks-windows-x86_64.exe`;
- `hashmarks-windows-x86_64.exe.sha256`;
- `install.sh`;
- `install.ps1`;
- `release-manifest.json`;
- `SHA256SUMS.txt`.

## Post-publish end-user smoke

Successful `Publish` completion triggers `.github/workflows/post-publish-smoke.yml`
through `workflow_run`; publication with `GITHUB_TOKEN` does not emit another
workflow run through the release event. The smoke consumes the exact Publish run's
qualified package manifest, while human-published releases retain their
`release: published` entry point. An explicit `workflow_dispatch` accepts only an
exact published `vX.Y.Z` tag. A main-branch change to the smoke workflow also
checks the published version selected by the committed release request, so
workflow repairs can qualify an existing release without republishing it.

The qualified Python workflow artifact retains a nonpublic source receipt after
native Git HEAD matches the resolved release source. Automatic smoke compares
that source and the artifact's wheel/sdist qualification against the public
publication manifest; it validates those package bytes using the exact released
source, even when smoke machinery has advanced on main.

All entry points bind the published release's manifest and exact asset membership
to its native Git tag commit before the three smoke jobs begin. The workflow uses
that resolved tag and source rather than mutable `main` or `releases/latest`,
verifies each bootstrap installer against the published `SHA256SUMS.txt`, installs
that exact version from public GitHub Release assets, and exercises repository
map sync/status on:

- `ubuntu-latest`, covering the Linux executable/installer path also consumed by WSL2;
- `windows-latest`, covering the native Windows executable/PowerShell installer path.

For the first Windows-capable release, also perform one clean-shell smoke inside an actual WSL2 environment before changing public onboarding. GitHub's Ubuntu runner proves the shared Linux release bytes but does not prove WSL-specific host/filesystem behavior.

Linux or WSL2:

```bash
curl -fsSL https://github.com/Hugloss/Hashmarks/releases/latest/download/install.sh | sh
hashmarks --version
```

Native Windows PowerShell:

```powershell
irm https://github.com/Hugloss/Hashmarks/releases/latest/download/install.ps1 | iex
hashmarks --version
```

Both installer scripts are themselves manifest-bound release assets. They download the matching release executable and checksum sidecar, verify the candidate, run the candidate version smoke, and only then replace an existing installation.

Do not advertise a platform in public onboarding until a published release actually contains that platform's qualified assets and the corresponding post-publish smoke has passed.

## Publication retry

If publication infrastructure fails after the release source was approved, repair the publication machinery through a normal pull request. Keep the original release content immutable by changing the reviewed release request to:

```toml
version = "X.Y.Z"
source_sha = "<exact-reviewed-release-source-sha>"
publication_attempt = 2
```

Increment `publication_attempt` for each subsequent retry.

`source_sha` owns release content identity. `publication_attempt` only creates an auditable new publication attempt. Newer workflow machinery may perform the retry, but it must qualify, tag, and publish the explicitly requested source bytes.

The native jobs build and install from the pinned release source. They then
check out the triggering workflow commit separately and use its qualification
tool with an explicit source root. The exact executable's MCP smoke also comes
from this current machinery, so a pinned source need not understand newer smoke
options. The same machinery therefore checks CLI and MCP capabilities and creates
and validates the native receipts, including across receipt-schema upgrades.
Retries produce fresh receipts from the exact executable; an older source must
still pass the current capability and source-binding checks. A historical
receipt is never relabeled as a newer proof.

A retry does not trust partial draft state from the failed attempt. Publish reconciles the draft title and notes, removes any existing draft assets, uploads the newly qualified asset set, verifies that the draft contains exactly the expected public filenames, downloads every draft asset back from GitHub, compares those bytes with the qualified local bundle, and only then publishes it.

The next normal release should always start with `make release-prepare VERSION=...`, which removes retry-only fields.

## History policy

The changelog contains public release history, not internal phase chronology. Development handoffs, investigation notes, qualification receipts, and superseded plans remain in Git and pull requests rather than the maintained product documentation.
