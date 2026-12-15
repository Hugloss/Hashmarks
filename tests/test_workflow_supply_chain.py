from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest

_SHA_PIN = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+@[0-9a-f]{40}(?:\s+#.*)?$")


def _root() -> Path:
    return Path(__file__).resolve().parents[1]


def test_external_github_actions_are_immutable_sha_pinned() -> None:
    workflows = sorted((_root() / ".github" / "workflows").glob("*.yml"))
    assert workflows
    offenders: list[str] = []
    for path in workflows:
        for line_no, line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), 1
        ):
            stripped = line.strip()
            if not stripped.startswith("- uses:"):
                continue
            value = stripped.removeprefix("- uses:").strip()
            if value.startswith("./"):
                continue
            if not _SHA_PIN.fullmatch(value):
                offenders.append(f"{path.relative_to(_root())}:{line_no}: {value}")
    assert not offenders, "mutable/unpinned workflow actions:\n" + "\n".join(offenders)


def _full_workflow_text() -> str:
    return (_root() / ".github" / "workflows" / "full-qualification.yml").read_text(
        encoding="utf-8"
    )


def _publish_workflow_text() -> str:
    return (_root() / ".github" / "workflows" / "publish.yml").read_text(
        encoding="utf-8"
    )


def _post_publish_workflow_text() -> str:
    return (_root() / ".github" / "workflows" / "post-publish-smoke.yml").read_text(
        encoding="utf-8"
    )


def test_publish_workflow_binds_reviewed_request_to_exact_source() -> None:
    text = _publish_workflow_text()
    assert "branches: [main]" in text
    assert '".github/release-request.toml"' in text
    assert "workflow_dispatch:" in text
    assert "source_sha:" in text
    assert "Optional exact reviewed source SHA" in text
    assert "Checkout reviewed release request" in text
    assert "Resolve reviewed release request" in text
    assert 'set(request) - {"version", "source_sha", "publication_attempt"}' in text
    assert 'request.get("source_sha", "")' in text
    assert 'request.get("publication_attempt", 1)' in text
    assert "publication_attempt must be a positive integer" in text
    assert (
        "publication_attempt: ${{ steps.request.outputs.publication_attempt }}" in text
    )
    assert "DISPATCH_SOURCE_SHA:" in text
    assert "TRIGGER_SOURCE_SHA:" in text
    assert "dispatch_source or request_source or trigger_source" in text
    assert "Checkout exact release source" in text
    assert "source_sha: ${{ steps.release.outputs.source_sha }}" in text
    assert "ref: ${{ steps.request.outputs.source_sha }}" in text
    assert "ref: ${{ needs.prepare.outputs.source_sha }}" in text
    assert "git merge-base --is-ancestor" in text
    assert "Materialize locked lint toolchain" in text
    assert (
        "UV_PROJECT_ENVIRONMENT=.ruff-venv uv sync --frozen --only-group lint" in text
    )
    assert "release:\n    types: [published]" not in text
    assert "release publication is authorized only from main" in text


def test_publish_job_separates_release_machinery_from_source_bytes() -> None:
    text = _publish_workflow_text()
    publish = text.split("  publish:\n", 1)[1]

    assert "Checkout release machinery" in publish
    assert "ref: ${{ github.sha }}" in publish
    assert "path: workflow" in publish
    assert "Checkout exact release source" in publish
    assert "ref: ${{ needs.prepare.outputs.source_sha }}" in publish
    assert "path: source" in publish
    assert "python3 workflow/scripts/release_contract.py verify" in publish
    assert "--root source" in publish
    assert (
        "python3 workflow/scripts/release_contract.py validate-release-notes" in publish
    )
    assert '--root source --version "$RELEASE_VERSION"' in publish
    assert "--output release/release-notes.md" in publish
    assert 'git -C source rev-list -n 1 "$RELEASE_TAG"' in publish
    assert "GH_REPO: ${{ github.repository }}" in publish


def test_publish_workflow_binds_reviewed_release_authority() -> None:
    text = _publish_workflow_text()
    assert "Publish exact qualified bytes to GitHub Release" in text
    assert "gh release create" in text
    assert '--target "${{ needs.prepare.outputs.source_sha }}"' in text
    assert "--notes-file release/release-notes.md" in text
    assert "--generate-notes" not in text
    assert 'git -C source rev-list -n 1 "$RELEASE_TAG"' in text
    assert 'if [ "$tag_commit" != "${{ needs.prepare.outputs.source_sha }}" ]' in text
    assert "Materialize reviewed changelog section as release notes" in text
    prepare = text.split("  build:\n", 1)[0]
    assert "path: workflow" in prepare and "working-directory: workflow" in prepare
    assert "path: source" in prepare and "working-directory: source" in prepare
    assert (
        "python3 workflow/scripts/release_contract.py validate-release-notes" in prepare
    )
    assert '--root source --version "$REQUESTED_VERSION"' in prepare
    assert "--draft" in text
    assert 'gh release edit "$RELEASE_TAG" --draft=false' in text


def test_publish_workflow_reconciles_and_reads_back_exact_draft() -> None:
    text = _publish_workflow_text()
    assert "Prepare exact reviewed draft release" in text
    assert "Remove stale assets from reviewed draft" in text
    assert 'gh release delete-asset "$RELEASE_TAG" "$asset" --yes' in text
    assert "materialize-publication" in text
    assert "release/public/*" in text
    assert "Verify exact reviewed draft asset set" in text
    assert "publication-assets" in text
    assert "cat > release/expected-assets.txt" not in text
    assert "diff -u release/expected-assets.txt release/actual-assets.txt" in text
    assert "Read back exact draft release bytes" in text
    assert 'gh release download "$RELEASE_TAG" --dir release/readback' in text
    assert 'cmp -s "release/public/$asset" "release/readback/$asset"' in text
    assert text.index("Remove stale assets from reviewed draft") < text.index(
        "Upload qualified assets to reviewed draft"
    )
    assert text.index("Verify exact reviewed draft asset set") < text.index(
        "Read back exact draft release bytes"
    )
    assert text.index("Read back exact draft release bytes") < text.index(
        "Publish reviewed release"
    )


def test_publish_workflow_uses_only_qualified_cross_platform_assets() -> None:
    text = _publish_workflow_text()
    assert "gh release upload" in text
    assert "qualified-python-release-bundle" in text
    assert "qualified-standalone-linux-release-bundle" in text
    assert "qualified-standalone-windows-release-bundle" in text
    assert "--standalone-bundle release/standalone/linux" in text
    assert "--standalone-bundle release/standalone/windows" in text
    assert "materialize-publication" in text
    assert "release/public/*" in text
    assert text.count("verify-standalone-qualification") >= 4
    assert "environment: pypi" not in text
    assert "id-token: write" not in text
    assert "PYPI_TOKEN" not in text
    assert "pypa/gh-action-pypi-publish@" not in text


def test_release_request_is_a_minimal_auditable_version_trigger() -> None:
    request = tomllib.loads(
        (_root() / ".github" / "release-request.toml").read_text(encoding="utf-8")
    )

    assert "version" in request
    assert set(request) <= {"version", "source_sha", "publication_attempt"}
    version = request["version"]
    assert isinstance(version, str)
    assert re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version)

    source_sha = request.get("source_sha")
    if source_sha is not None:
        assert isinstance(source_sha, str)
        assert re.fullmatch(r"[0-9a-f]{40}", source_sha)

    publication_attempt = request.get("publication_attempt")
    if publication_attempt is not None:
        assert isinstance(publication_attempt, int)
        assert not isinstance(publication_attempt, bool)
        assert publication_attempt >= 1


def test_changed_release_request_is_checked_before_merge() -> None:
    text = (_root() / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    static_gate = text.split("  static-gate:\n", 1)[1].split("  fast-gate:\n", 1)[0]
    assert (
        'git diff --quiet "$PR_BASE_SHA" HEAD -- .github/release-request.toml'
        in static_gate
    )
    assert 'validate-release-candidate --base-ref "$PR_BASE_SHA"' in static_gate


def test_standalone_workflows_consume_one_build_owner() -> None:
    workflows = (
        _root() / ".github" / "workflows" / "full-qualification.yml",
        _root() / ".github" / "workflows" / "publish.yml",
    )

    for path in workflows:
        text = path.read_text(encoding="utf-8")
        normalized = text.replace("\\", "/")
        assert normalized.count("scripts/standalone_build.py") == 2
        assert (
            text.count("uv sync --frozen --extra mcp --extra syntax --python 3.14") == 2
        )
        assert "pyinstaller" not in text.casefold()
        assert "scripts/hashmarks_entrypoint.py" not in normalized

    windows = (_root() / ".github/workflows/windows-installer.yml").read_text(
        encoding="utf-8"
    )
    assert "uv sync --frozen --extra mcp --extra syntax --python 3.14" in windows
    assert "-SyntaxPython" in windows
    script = (_root() / "scripts/windows_installer_smoke.ps1").read_text(
        encoding="utf-8"
    )
    assert "standalone-syntax-smoke --artifact $target" in script
    native_mcp = script.split("mcp_installed_artifact_smoke.py", 1)[1]
    assert "--hashmarks $target" in native_mcp
    assert "--boundary-only" in native_mcp
    assert "--native-syntax" in native_mcp
    assert "Installed Windows standalone native MCP syntax smoke failed" in native_mcp
    assert "scripts/mcp_installed_artifact_smoke.py" in windows


def test_ci_qualifies_native_linux_wsl_and_windows_install_paths() -> None:
    text = _full_workflow_text()
    linux = text.split("  standalone-artifact:\n", 1)[1].split(
        "\n  standalone-windows-artifact:\n",
        1,
    )[0]
    windows = text.split("  standalone-windows-artifact:\n", 1)[1].split(
        "\n  publication-rehearsal:\n",
        1,
    )[0]

    assert "Install exact standalone through Linux/WSL installer" in linux
    assert 'HASHMARKS_DOWNLOAD_BASE_URL="file://$bundle"' in linux
    assert 'HASHMARKS_INSTALL_DIR="$target"' in linux
    assert 'cmp dist/hashmarks "$target/hashmarks"' in linux
    assert 'HASHMARKS_VERSION="$version"' in linux
    assert "hashmarks-linux-x86_64.sha256" in linux
    assert "standalone-qualification" in linux
    assert "--platform linux" in linux
    assert "mcp_installed_artifact_smoke.py" in linux
    assert "--boundary-only" not in linux
    assert "--native-syntax" in linux

    assert "windows-latest" in windows
    assert "windows_installer_smoke.ps1" in windows
    assert "hashmarks-windows-x86_64.exe" in windows
    assert '$checksum = "$asset.sha256"' in windows
    assert "standalone-qualification" in windows
    assert "--platform windows" in windows
    assert "mcp_installed_artifact_smoke.py" in windows
    assert "--boundary-only" in windows
    assert "--native-syntax" in windows
    native_mcp = windows.split("mcp_installed_artifact_smoke.py", 1)[1].split(
        "windows_installer_smoke.ps1", 1
    )[0]
    assert 'throw "Windows standalone native MCP syntax smoke failed"' in native_mcp


def test_publish_requires_native_linux_wsl_and_windows_release_identity() -> None:
    text = _publish_workflow_text()
    linux = text.split("  standalone-linux:\n", 1)[1].split(
        "\n  standalone-windows:\n",
        1,
    )[0]
    windows = text.split("  standalone-windows:\n", 1)[1].split(
        "\n  publish:\n",
        1,
    )[0]
    publish = text.split("  publish:\n", 1)[1]

    assert "Build verified standalone Linux/WSL CLI/MCP" in linux
    assert 'HASHMARKS_VERSION="$RELEASE_VERSION"' in linux
    assert 'cmp dist/hashmarks "$target/hashmarks"' in linux
    assert "hashmarks-linux-x86_64.sha256" in linux
    assert "--platform linux" in linux
    assert "mcp_installed_artifact_smoke.py" in linux
    assert "--boundary-only" not in linux

    assert "Build verified standalone Windows CLI/MCP" in windows
    assert "windows-latest" in windows
    assert "windows_installer_smoke.ps1" in windows
    assert "RELEASE_VERSION: ${{ needs.prepare.outputs.version }}" in windows
    assert "hashmarks-windows-x86_64.exe" in windows
    assert '$checksum = "$asset.sha256"' in windows
    assert "--platform windows" in windows
    assert "mcp_installed_artifact_smoke.py" in windows
    assert "--boundary-only" in windows

    assert "needs: [prepare, build, standalone-linux, standalone-windows]" in publish
    assert "--standalone-bundle release/standalone/linux" in publish
    assert "--standalone-bundle release/standalone/windows" in publish
    assert (
        'test "$(release/standalone/linux/hashmarks-linux-x86_64 --version)" ='
        in publish
    )
    assert '"hashmarks version $RELEASE_VERSION"' in publish


@pytest.mark.parametrize(
    ("job", "following_job", "last_smoke"),
    [
        (
            "standalone-linux",
            "standalone-windows",
            'test "$("$target/hashmarks" --version)"',
        ),
        ("standalone-windows", "publish", "scripts/windows_handoff_smoke.py"),
    ],
)
def test_native_publish_qualifies_pinned_source_with_current_machinery(
    job: str, following_job: str, last_smoke: str
) -> None:
    text = _publish_workflow_text()
    native = text.split(f"  {job}:\n", 1)[1].split(f"\n  {following_job}:\n", 1)[0]
    build, qualification = native.split(
        "      - name: Checkout qualification machinery\n", 1
    )
    machinery, proof = qualification.split("      - name: Bind native", 1)

    assert native.count("actions/checkout@") == 2
    assert "ref: ${{ needs.prepare.outputs.source_sha }}" in build
    assert "ref: ${{ github.sha }}" not in build
    normalized_build = build.replace("\\", "/")
    assert normalized_build.index(
        "scripts/standalone_build.py"
    ) < normalized_build.index(last_smoke)
    assert "path: workflow" not in build
    assert "ref: ${{ github.sha }}" in machinery
    assert "path: workflow" in machinery
    assert "persist-credentials: false" in machinery
    assert "standalone_build.py" not in qualification
    assert "working-directory:" not in native
    assert "mcp_installed_artifact_smoke.py" not in build
    native_mcp = machinery.replace("\\", "/")
    assert "workflow/scripts/mcp_installed_artifact_smoke.py" in native_mcp
    assert "--native-syntax" in native_mcp
    assert native.count("mcp_installed_artifact_smoke.py") == 1

    commands = proof.replace("\\\n", " ").replace("`\n", " ").replace("\\", "/")
    assert commands.count("scripts/release_contract.py") == 2
    for operation in ("standalone-qualification", "verify-standalone-qualification"):
        assert re.search(
            rf"workflow/scripts/release_contract\.py {operation}\s+--root \.(?:\s|$)",
            commands,
        )


def test_ci_rehearses_cross_job_publication_aggregation() -> None:
    text = _full_workflow_text()
    rehearsal = text.split("  publication-rehearsal:\n", 1)[1].split(
        "\n  precommit:\n",
        1,
    )[0]

    assert (
        "needs: [release-environment, standalone-artifact, "
        "standalone-windows-artifact]" in rehearsal
    )
    assert "hashmarks-qualified-python-${{ github.sha }}" in rehearsal
    assert "hashmarks-standalone-linux-${{ github.sha }}" in rehearsal
    assert "hashmarks-standalone-windows-${{ github.sha }}" in rehearsal
    assert "verify-standalone-qualification" in rehearsal
    assert "publication-manifest" in rehearsal
    assert "verify-publication" in rehearsal
    assert "materialize-publication" in rehearsal
    assert "publication-assets" in rehearsal
    assert (
        "diff -u rehearsal/expected-assets.txt rehearsal/actual-assets.txt" in rehearsal
    )
    assert "PUBLICATION_REHEARSAL: ${{ needs.publication-rehearsal.result }}" in text
    assert "- publication-rehearsal" in text
    assert "path: publication-rehearsal/" in text
    assert "path: .publication-rehearsal/" not in text


def test_release_profile_installs_mcp_before_full_native_qualification() -> None:
    text = _full_workflow_text()
    release_job = text.split("  release-environment:\n", 1)[1].split(
        "\n  python-support:\n",
        1,
    )[0]

    assert "uv sync --frozen --group test --extra mcp --python 3.14" in release_job
    assert release_job.index("--extra mcp") < release_job.index("make test-profile")
    assert "Prove MCP concurrency stress before publication" in release_job
    assert "for attempt in 1 2 3; do" in release_job
    assert release_job.count("make mcp-concurrency-stress") == 1
    assert (
        'MCP_STRESS_RECEIPT="dist/mcp-concurrency-stress-attempt-$attempt.json"'
        in release_job
    )
    assert release_job.index("make test-profile") < release_job.index(
        "make mcp-concurrency-stress"
    )
    assert "Preserve MCP concurrency stress receipt" in release_job
    assert "if: always()" in release_job
    assert "path: dist/mcp-concurrency-stress-attempt-*.json" in release_job
    assert release_job.index("make mcp-concurrency-stress") < release_job.index(
        "Preserve MCP concurrency stress receipt"
    )


def test_publish_preserves_mcp_concurrency_receipt_before_rebuilding_dist() -> None:
    text = _publish_workflow_text()
    build_job = text.split("  build:\n", 1)[1].split("\n  standalone-linux:\n", 1)[0]
    makefile = (_root() / "Makefile").read_text(encoding="utf-8")

    assert "Run MCP concurrency stress" in build_job
    assert "run: make mcp-concurrency-stress" in build_job
    assert "MCP_STRESS_RECEIPT=" not in build_job
    assert "MCP_STRESS_RECEIPT ?=" not in makefile
    assert (
        '$(if $(strip $(MCP_STRESS_RECEIPT)),--receipt "$(MCP_STRESS_RECEIPT)",)'
        in makefile
    )
    assert "Preserve MCP concurrency stress receipt" in build_job
    assert "if: always()" in build_job
    assert "path: dist/mcp-concurrency-stress.json" in build_job
    assert build_job.index("Run MCP concurrency stress") < build_job.index(
        "Preserve MCP concurrency stress receipt"
    )
    assert build_job.index("Preserve MCP concurrency stress receipt") < build_job.index(
        "Build exact release artifacts once"
    )


def test_post_publish_smoke_uses_exact_public_release_assets() -> None:
    text = _post_publish_workflow_text()

    assert "release:\n    types: [published]" in text
    assert "Published Linux/WSL install smoke" in text
    assert "Published Windows install smoke" in text
    assert "runs-on: ubuntu-latest" in text
    assert "runs-on: windows-latest" in text
    assert 'event["release"]["tag_name"]' in text
    assert "workflow_run:" in text
    assert "workflows: [Publish]" in text
    assert "github.event.workflow_run.conclusion == 'success'" in text
    assert "run-id: ${{ github.event.workflow_run.id }}" in text
    assert "workflow_dispatch:" in text
    assert "required: true" in text
    assert '".github/workflows/post-publish-smoke.yml"' in text
    assert "needs: resolve" in text
    assert "RELEASE_TAG: ${{ needs.resolve.outputs.release_tag }}" in text
    assert r"grep -Eq '^v[0-9]+\.[0-9]+\.[0-9]+$'" in text
    assert "Set-StrictMode -Version Latest" in text
    assert "$version = $env:RELEASE_TAG -replace '^v', ''" in text
    assert (
        'base="https://github.com/${GITHUB_REPOSITORY}/releases/download/${RELEASE_TAG}"'
        in text
    )
    assert 'curl -fsSL "$base/install.sh"' in text
    assert (
        '$base = "https://github.com/$env:GITHUB_REPOSITORY/releases/download/'
        '$env:RELEASE_TAG"' in text
    )
    assert 'Invoke-WebRequest -Uri "$base/install.ps1"' in text
    assert "SHA256SUMS.txt" in text
    assert 'HASHMARKS_VERSION="$version"' in text
    assert "$env:HASHMARKS_VERSION = $version" in text
    assert "map sync" in text
    assert "map status" in text
    assert "raw.githubusercontent.com" not in text
    assert "/releases/latest/" not in text
    assert "Checkout exact published source for interactive upgrade smoke" in text
    assert "ref: ${{ needs.resolve.outputs.source_sha }}" in text
    assert "windows_published_upgrade_smoke.py" in text


def test_post_publish_smoke_qualifies_public_python_wheel_consumer_path() -> None:
    text = _post_publish_workflow_text()
    python_wheel = text.split("  python-wheel:\n", 1)[1].split(
        "\n  windows:\n",
        1,
    )[0]

    assert "Published Python wheel consumer smoke" in python_wheel
    assert "uv python install 3.14" in python_wheel
    assert 'wheel="hashmarks-${version}-py3-none-any.whl"' in python_wheel
    assert 'curl -fsSL "$base/$wheel" -o "$root/$wheel"' in python_wheel
    assert 'curl -fsSL "$base/SHA256SUMS.txt"' in python_wheel
    assert 'awk -v file="$wheel"' in python_wheel
    assert 'sha256sum "$root/$wheel"' in python_wheel
    assert 'uv venv --python 3.14 "$root/venv"' in python_wheel
    assert (
        'uv pip install --python "$root/venv/bin/python" "$root/$wheel"' in python_wheel
    )
    assert '"$root/venv/bin/python" -I -' in python_wheel
    assert "native_producer_implementation_identity" in python_wheel
    assert "validate_repository_intelligence_evidence" in python_wheel
    assert '"schema": "hashmarks.task-context-plan.v1"' in python_wheel
    assert 'checked["execution_authority"] != "external"' in python_wheel
    assert 'checked["result_authority"] != "external"' in python_wheel
    assert 'checked["certification_authority"] != "external"' in python_wheel
    assert "actions/checkout@" not in python_wheel
    assert "/releases/latest/" not in python_wheel


def test_every_release_workflow_job_has_a_bounded_timeout() -> None:
    job_heading = re.compile(r"(?m)^  ([A-Za-z0-9_-]+):\n")
    for name in (
        "ci.yml",
        "full-qualification.yml",
        "publish.yml",
        "post-publish-smoke.yml",
    ):
        text = (_root() / ".github" / "workflows" / name).read_text(encoding="utf-8")
        jobs = text.split("jobs:\n", 1)[1]
        matches = list(job_heading.finditer(jobs))
        assert matches
        for index, match in enumerate(matches):
            end = matches[index + 1].start() if index + 1 < len(matches) else len(jobs)
            block = jobs[match.end() : end]
            assert "    runs-on:" in block, f"{name}:{match.group(1)} has no runner"
            assert "    timeout-minutes:" in block, (
                f"{name}:{match.group(1)} has no bounded timeout"
            )


def test_ci_checkout_does_not_persist_git_credentials() -> None:
    for name in ("ci.yml", "full-qualification.yml"):
        lines = (
            (_root() / ".github" / "workflows" / name)
            .read_text(encoding="utf-8")
            .splitlines()
        )
        checkout_indexes = [
            index for index, line in enumerate(lines) if "actions/checkout@" in line
        ]
        assert checkout_indexes
        for index in checkout_indexes:
            assert any(
                "persist-credentials: false" in line
                for line in lines[index + 1 : index + 5]
            )


def test_ci_static_gate_retains_required_quality_and_artifact_proofs() -> None:
    workflow = (_root() / ".github" / "workflows" / "ci.yml").read_text(
        encoding="utf-8"
    )
    static_gate = workflow.split("  static-gate:\n", 1)[1].split("  fast-gate:\n", 1)[0]
    native_gate = workflow.split("  fast-gate:\n", 1)[1].split("  full-shards:\n", 1)[0]
    assert "make lint" in static_gate and "make typecheck" in static_gate
    assert "make artifact-check" in static_gate
    assert "mcp_installed_artifact_smoke.py" in static_gate
    assert "make lint" not in native_gate and "make typecheck" not in native_gate
    assert "uv sync --frozen --group test --extra mcp" in native_gate


def test_fast_ci_remains_a_native_pytest_gate() -> None:
    fast = (_root() / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "  pull_request:" in fast
    assert "  merge_group:" in fast
    assert "name: Qualification convergence" in fast
    assert "scripts/ci_verification.py" in fast
    assert "python -m pytest -q" in fast
    assert "Prove selector behavior against actual CodeMap before broad pytest" in fast
    early = fast.index(
        "Prove selector behavior against actual CodeMap before broad pytest"
    )
    full = fast.index("Execute selected tests through native pytest")
    assert early < full
    critical = fast.index(
        "Prove critical changed-verifier regressions before full pytest"
    )
    assert early < critical < full
    assert "--early-output" in fast
    fast_gate = fast.split("  full-shards:", 1)[0]
    assert fast_gate.count("--maxfail=1") == 2
    assert "python -m pytest -q --maxfail=1" in fast
    assert "make artifact-check" in fast
    assert "mcp_installed_artifact_smoke.py" in fast
    assert 'if [ "$GITHUB_EVENT_NAME" != "push" ]; then' in fast
    assert "needs: [static-gate, fast-gate, full-shards]" in fast
    assert "STATIC_GATE:" in fast
    assert 'test "$STATIC_GATE" = success' in fast
    assert 'test "$FAST_GATE" = success' in fast
    assert 'test "$FULL_SHARDS" = success' in fast
    assert "scripts/ci_full_shards.py" in fast
    assert "Native full pytest shard" in fast
    assert "--expected-output" in fast
    assert "HASHMARKS_CI_EXPECTED_NUL" in fast
    assert 'HASHMARKS_CI_EXPECTED_NODEID="$nodeid"' in fast
    assert fast.count("-p scripts.ci_full_shards") == 2
    assert "HASHMARKS_CI_DURATION_REPORT" in fast
    assert "Preserve non-authoritative pytest duration diagnostics" in fast
    assert "Recheck all native collected tests" in fast
    assert "Run process-sensitive tests in singleton native pytest processes" in fast
    full_shards = fast.split("  full-shards:\n", 1)[1].split(
        "  qualification-convergence:\n", 1
    )[0]
    assert "fail-fast: false" in full_shards
    ordinary = full_shards.split("Execute native ordinary pytest membership", 1)[
        1
    ].split("Run process-sensitive tests in singleton native pytest processes", 1)[0]
    assert "--maxfail" not in ordinary
    assert '--maxfail=1 "$nodeid"' in full_shards


def test_full_regression_remains_daily_and_manual_without_pr_cancellation() -> None:
    full = _full_workflow_text()
    assert "cron: '23 2 * * *'" in full
    assert "  workflow_dispatch:" in full
    assert "cancel-in-progress: false" in full
    assert "  pull_request:" not in full
    assert "name: Nightly qualification convergence" in full
    assert "  python-support:" in full
    assert "  mcp-interop:" in full
    assert "  standalone-windows-artifact:" in full
    assert "  publication-rehearsal:" in full
