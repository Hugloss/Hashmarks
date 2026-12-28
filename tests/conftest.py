from __future__ import annotations

import sys
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import TextIO

# Research scripts are intentionally importable modules as well as CLI entrypoints.
# Put the source checkout root on sys.path once for the test process so ordinary
# imports retain one normal sys.modules/cache owner instead of per-test file execs.
ROOT = Path(__file__).parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest  # noqa: E402 - import follows standalone script path setup


@pytest.fixture(scope="session", autouse=True)
def isolated_repository_caches(
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[None]:
    """Disposable test repositories must never accumulate in a developer's cache."""
    with (
        tempfile.TemporaryDirectory(
            dir=tmp_path_factory.getbasetemp(), prefix="repository-caches-"
        ) as cache,
        pytest.MonkeyPatch.context() as environment,
    ):
        environment.setenv("XDG_CACHE_HOME", cache)
        environment.setenv("LOCALAPPDATA", cache)
        yield


@pytest.fixture
def mcp_errlog(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TextIO]:
    # The SDK normally passes HOME to children but filters XDG_CACHE_HOME.
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    # The SDK's default can retain an earlier test's in-memory stderr.
    # A child process needs a live descriptor for its entire session.
    with (tmp_path / "mcp-stderr.log").open("w", encoding="utf-8") as stream:
        yield stream


@pytest.fixture
def fake_maven_wrapper() -> Callable[[Path], Path]:
    """Install a deterministic test Maven boundary that emits the requested effective POM."""

    def install(root: Path) -> Path:
        wrapper = root / "mvnw"
        wrapper.write_text(
            "#!/usr/bin/env python3\n"
            "from pathlib import Path\n"
            "import sys\n"
            "args = sys.argv[1:]\n"
            "manifest = Path(args[args.index('-f') + 1])\n"
            "output = Path(next(value.split('=', 1)[1] for value in args if value.startswith('-Doutput=')))\n"
            "output.write_bytes(manifest.read_bytes())\n",
            encoding="utf-8",
        )
        wrapper.chmod(0o755)
        return wrapper

    return install


@pytest.fixture(scope="session")
def native_dependency_corpus(tmp_path_factory: pytest.TempPathFactory) -> Path:
    import os

    from native_evidence_support import CORPUS

    if os.environ.get("HASHMARKS_NATIVE_EVIDENCE_LIVE") == "1":
        from scripts.native_evidence_capture import capture_dependencies

        destination = tmp_path_factory.mktemp("native-dependencies") / "corpus"
        capture_dependencies(CORPUS, destination)
        return destination
    return CORPUS


@pytest.fixture(scope="session")
def native_scip_corpus(tmp_path_factory: pytest.TempPathFactory) -> Path:
    import os

    from native_evidence_support import SCIP_CORPUS

    if os.environ.get("HASHMARKS_NATIVE_EVIDENCE_LIVE") == "1":
        from scripts.native_evidence_capture import capture_scip

        destination = tmp_path_factory.mktemp("native-scip")
        for language in ("python", "typescript"):
            for source in sorted((SCIP_CORPUS / language).iterdir()):
                capture_scip(source, destination / language / source.name, language)
        return destination
    return SCIP_CORPUS


@pytest.fixture(scope="session")
def native_lsp_corpus(tmp_path_factory: pytest.TempPathFactory) -> Path:
    import os

    from native_evidence_support import LSP_CORPUS

    if os.environ.get("HASHMARKS_NATIVE_EVIDENCE_LIVE") == "1":
        import compileall
        import shutil

        from scripts.native_lsp_capture import capture_lsp

        destination = tmp_path_factory.mktemp("native-lsp")
        for language in ("python", "typescript"):
            for source in sorted((LSP_CORPUS / language).iterdir()):
                if language == "python":
                    # Real interpreter output must never become a source snapshot.
                    prepared = destination / "compiled-inputs" / source.name
                    shutil.copytree(source, prepared)
                    assert compileall.compile_dir(prepared / "src", quiet=1)
                    source = prepared
                capture_lsp(source, destination / language / source.name, language)
        return destination
    return LSP_CORPUS


@pytest.fixture(scope="session")
def repository_qualification_plan() -> dict[str, object]:
    """One immutable repository qualification snapshot for read-only contract tests."""
    from hashmarks.qualification_units import qualification_owner_plan

    return qualification_owner_plan(ROOT)


@pytest.fixture(scope="session")
def repository_qualification_handoff(
    repository_qualification_plan: dict[str, object],
) -> dict[str, object]:
    """Project the shared qualification snapshot without rescanning repository source."""
    from hashmarks.qualification_units import _native_qualification_handoff_from_plan

    return _native_qualification_handoff_from_plan(repository_qualification_plan)


def _host_capabilities() -> dict[str, bool]:
    import importlib.util
    import os

    name = "hashmarks.exe" if os.name == "nt" else "hashmarks"
    return {
        "host_mcp_sdk": importlib.util.find_spec("mcp") is not None,
        "host_console_script": Path(sys.executable).with_name(name).is_file(),
        "host_git": __import__("shutil").which("git") is not None,
    }


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    """Require the native SDK; qualify explicit constrained-host exclusions."""
    import os

    constrained = os.environ.get("HASHMARKS_CONSTRAINED_HOST") == "1"
    capabilities = _host_capabilities()
    if (
        not constrained
        and not config.option.collectonly
        and not capabilities["host_mcp_sdk"]
        and any(item.get_closest_marker("host_mcp_sdk") is not None for item in items)
    ):
        raise pytest.UsageError(
            "MCP SDK is required for the selected tests; run make init to install "
            "the locked test environment. Restricted hosts may explicitly use "
            "HASHMARKS_CONSTRAINED_HOST=1 for diagnostic evidence."
        )
    mandatory_skip = {
        "certification": "native/release authority is excluded from hosted diagnostics",
        "host_dns": "external DNS/network is excluded from hosted diagnostics",
        "slow": "slow tests are excluded from hosted diagnostics",
        "scale": "scale tests are excluded from hosted diagnostics",
    }
    for item in items:
        for marker, reason in mandatory_skip.items():
            if constrained and item.get_closest_marker(marker) is not None:
                item.add_marker(pytest.mark.skip(reason=reason))
        for marker, available in capabilities.items():
            if (
                not available
                and constrained
                and item.get_closest_marker(marker) is not None
            ):
                item.add_marker(
                    pytest.mark.skip(
                        reason=f"constrained host lacks capability: {marker}"
                    )
                )
