from pathlib import Path

import hashmarks_build

ROOT = Path(__file__).resolve().parents[1]


def test_repository_carries_agent_boundary_instructions_without_shipping_them_in_sdist() -> (
    None
):
    assert (hashmarks_build.ROOT / "AGENTS.md").is_file()
    members = hashmarks_build._sdist_members()
    assert Path("AGENTS.md") not in members
    assert Path("uv.lock") not in members


def test_modern_repository_contracts_do_not_import_consumer_runtime() -> None:
    """Hashmarks evidence contracts stay consumable without Oh-Goon/runtime packages."""
    import ast

    modern_paths = [
        ROOT / "hashmarks" / "consumer_conformance.py",
        ROOT / "hashmarks" / "repository_cli.py",
        *sorted((ROOT / "hashmarks" / "codemap").rglob("*.py")),
    ]
    forbidden_roots = {"oh_goon", "ohgoon", "goon"}
    violations: list[str] = []
    for path in modern_paths:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                names = [node.module or ""]
            else:
                continue
            for name in names:
                if name.split(".", 1)[0] in forbidden_roots:
                    violations.append(f"{path.relative_to(ROOT)}: {name}")
    assert violations == []


def test_documentation_entry_points_exist() -> None:
    assert (ROOT / "docs" / "README.md").is_file()
    assert (ROOT / "docs" / "reference" / "INVARIANTS.md").is_file()
    assert (ROOT / "docs" / "integration" / "OH_GOON_INTEGRATION.md").is_file()
    assert (ROOT / "docs" / "maintainers" / "RELEASING.md").is_file()
    assert (ROOT / "docs" / "qualification" / "REPOSITORY_QUALITY.md").is_file()
