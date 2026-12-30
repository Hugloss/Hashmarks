import ast
import re
import subprocess
import tomllib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def _text(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def test_codemap_direct_mixins_are_named_in_maintainer_responsibility_map() -> None:
    tree = ast.parse(_text("hashmarks/codemap/engine.py"))
    imports: dict[str, str] = {}
    codemap: ast.ClassDef | None = None
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.level == 1 and node.module:
            for alias in node.names:
                imports[alias.asname or alias.name] = node.module
        elif isinstance(node, ast.ClassDef) and node.name == "CodeMap":
            codemap = node
    assert codemap is not None

    guide = _text("docs/maintainers/CODEMAP.md")
    owner_modules = sorted(
        {
            imports[base.id]
            for base in codemap.bases
            if isinstance(base, ast.Name) and base.id in imports
        }
    )
    missing = [module for module in owner_modules if f"{module}.py" not in guide]
    assert missing == [], (
        "every direct CodeMap mixin is a responsibility boundary and must be "
        "named in docs/maintainers/CODEMAP.md: " + ", ".join(missing)
    )


def test_github_entry_points_exist() -> None:
    for path in (
        ".github/CONTRIBUTING.md",
        ".github/SECURITY.md",
        ".github/PULL_REQUEST_TEMPLATE.md",
        ".github/ISSUE_TEMPLATE/bug_report.yml",
        ".github/ISSUE_TEMPLATE/proposal.yml",
        ".github/workflows/ci.yml",
    ):
        assert (ROOT / path).is_file()


def test_readme_advertises_the_current_package_version() -> None:
    readme = _text("README.md")
    project_version = tomllib.loads(_text("pyproject.toml"))["project"]["version"]

    assert re.search(rf"(?<![\d.]){re.escape(project_version)}(?!\d|\.\d)", readme)


def test_generated_agent_evaluation_state_is_not_committed() -> None:
    generated_roots = (
        "baseline",
        "challenge",
        "failure-packets",
        "outputs",
        "packets",
        "worker-outputs",
        "benchmarks/agent_evaluation/retained",
    )
    tracked = subprocess.run(
        ["git", "ls-files", "-z", "--", *generated_roots],
        cwd=ROOT,
        capture_output=True,
        check=True,
    ).stdout
    assert not tracked, tracked.decode("utf-8")


def test_installation_guides_link_to_the_release_installer() -> None:
    readme = _text("README.md")
    getting_started = _text("docs/GETTING_STARTED.md")
    installer = "github.com/Hugloss/Hashmarks/releases/latest/download/install.sh"
    assert installer in readme
    assert installer in getting_started


def test_agent_evaluation_executables_are_isolated_from_product_script_root() -> None:
    root_scripts = {path.name for path in (ROOT / "scripts").glob("*.py")}
    forbidden_fragments = (
        "agent",
        "codex",
        "worker",
        "swarm",
        "scout",
        "full_edit",
        "harness_run",
    )
    leaked = sorted(
        name
        for name in root_scripts
        if any(fragment in name for fragment in forbidden_fragments)
    )
    assert leaked == []
    evaluation_root = ROOT / "scripts" / "agent_evaluation"
    assert (evaluation_root / "metrics_agent.py").is_file()


def test_mcp_host_entry_points_exist() -> None:
    assert (ROOT / "scripts/host_qualification/opencode_mcp_host_gate.py").is_file()
    assert (ROOT / "scripts/mcp_host_status.py").is_file()
    assert (ROOT / "opencode.json").is_file()
    assert (ROOT / ".mcp.json").is_file()
    assert (ROOT / ".codex" / "config.toml").is_file()


def test_ci_and_dev_check_enforce_current_ruff_gate() -> None:
    jobs = yaml.safe_load(_text(".github/workflows/ci.yml"))["jobs"]
    nightly = yaml.safe_load(_text(".github/workflows/full-qualification.yml"))["jobs"]
    for job, commands in (
        (jobs["static-gate"], {"make lint", "make typecheck"}),
        (nightly["ruff-debt"], {"make lint"}),
    ):
        assert not job.get("continue-on-error")
        required = {
            line.strip()
            for step in job["steps"]
            if not step.get("continue-on-error")
            for line in step.get("run", "").splitlines()
        }
        assert commands <= required

    for workflow, gates in (
        (jobs, {"static-gate", "fast-gate", "full-shards"}),
        (nightly, {"ruff-debt"}),
    ):
        convergence = workflow["qualification-convergence"]
        assert gates <= set(convergence["needs"])
        for gate in gates:
            variable = gate.replace("-", "_").upper()
            assert any(
                step.get("env", {}).get(variable) == f"${{{{ needs.{gate}.result }}}}"
                and variable in step.get("run", "")
                and not step.get("continue-on-error")
                for step in convergence["steps"]
            )

    makefile = _text("Makefile")
    dev_check = makefile.split("dev-check: setup", 1)[1].split("\ndev-check-batch:", 1)[
        0
    ]
    assert "--no-print-directory lint" in dev_check
    assert dev_check.index("--no-print-directory dev-check-tests") < dev_check.index(
        "--no-print-directory lint"
    )
    assert "lint-debt-summary || true" not in dev_check
