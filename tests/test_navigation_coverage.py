"""Navigation counters qualify the indexed scope before any bounded preview."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_array, assert_object, assert_records
from test_structural_locality import _codemap, _write

from hashmarks import CodeMap
from hashmarks.cli import main
from hashmarks.codemap import navigation_overlap
from hashmarks.codemap.providers import TreeSitterRangeProvider
from hashmarks.codemap.structural_locality_model import locality_identity
from hashmarks.evidence_presentation import present_repository_evidence
from hashmarks.navigation_table import navigation_table


def test_unavailable_syntax_is_distinct_from_empty_denied_and_failed(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "ui/view.tsx", "export function View() { return <div/>; }")
    _write(tmp_path, "ui/load.ts", "export function load() { return 1; }")
    _write(tmp_path, "ui_extra/load.ts", "export function load() { return 2; }")
    _write(tmp_path, "broken.py", "def secret_syntax_error(\n")
    _write(tmp_path, "hidden.py", "def hidden(): pass\n")
    _write(tmp_path, "private.py", "def private(): pass\n")
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern="hidden.py"\nvisibility="deny"\n'
        '[[rule]]\npattern="private.py"\nindex=false\n',
    )
    with CodeMap(tmp_path, range_provider=TreeSitterRangeProvider()) as cm:

        def scope(path: str) -> dict[str, object]:
            return assert_object(cm.structure.navigation_profile(path=path)["coverage"])

        unavailable = cm.structure.navigation_profile(path="ui", limit=1, overlap=True)
        assert (
            scope("unknown")["selection_state"]
            == "no-source-visible-indexed-files-observed"
        )
        assert scope("private.py")["selection_state"] == "policy-denied"
        assert scope("hidden.py")["selection_state"] == "policy-denied"
        assert scope("broken.py")["excluded_files"] == {"parse-failed": 1}
        whole = cm.structure.navigation_profile()
    assert unavailable["targets"] == []
    assert unavailable["negative_evidence_admissible"] is False
    facts = assert_object(unavailable["coverage"])
    assert facts["indexed_files"] == 2 and facts["admitted_files"] == 0
    assert facts["excluded_files"] == {"native-syntax-unavailable": 2}
    assert "2 native-syntax-unavailable" in navigation_table(unavailable)
    assert "Native syntax unavailable" in navigation_table(unavailable)
    assert "secret_syntax_error" not in json.dumps(whole)
    assert "hidden.py" not in json.dumps(whole)
    assert "native-syntax-unavailable" in json.dumps(
        present_repository_evidence(unavailable, format="compact")
    )


def test_coverage_counts_nested_checkouts_without_enumerating_them(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "src/ok.py", "def ok():\n    return 1\n")
    _write(tmp_path, "vendor/sub/.git/HEAD", "ref: refs/heads/main\n")
    _write(tmp_path, "vendor/sub/hidden.py", "def hidden():\n    return 2\n")
    with _codemap(tmp_path) as cm:
        coverage = assert_object(cm.structure.navigation_profile()["coverage"])
    assert coverage["nested_checkout_count"] == 1
    assert coverage["nested_checkout_bound_hit"] is False
    assert "hidden.py" not in json.dumps(coverage)
    assert coverage["indexed_files"] == 1


def test_coverage_reports_no_nested_checkouts_for_flat_tree(tmp_path: Path) -> None:
    _write(tmp_path, "src/ok.py", "def ok():\n    return 1\n")
    with _codemap(tmp_path) as cm:
        coverage = assert_object(cm.structure.navigation_profile()["coverage"])
    assert coverage["nested_checkout_count"] == 0


def test_coverage_reports_native_syntax_provider_availability(tmp_path: Path) -> None:
    _write(tmp_path, "ui/view.tsx", "export function View() { return <div/>; }")
    with CodeMap(tmp_path, range_provider=TreeSitterRangeProvider(None)) as cm:
        coverage = assert_object(cm.structure.navigation_profile()["coverage"])
    provider = assert_object(coverage["native_syntax_provider"])
    assert provider["name"] == "tree-sitter-ranges"
    assert provider["available"] is False
    # The unavailable provider explains the file-level exclusions.
    assert coverage["excluded_files"] == {"native-syntax-unavailable": 1}


def test_native_declarations_do_not_authorize_call_or_test_coverage(
    tmp_path: Path,
) -> None:
    pytest.importorskip("tree_sitter_language_pack")
    for name in ("left", "right"):
        _write(tmp_path, f"{name}.tsx", "export function View() { return <section/>; }")
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile(limit=1)
        selected = cm.structure.navigation_profile(["right.tsx::View"])
    scope = assert_object(profile["coverage"])
    assert scope["admitted_files"] == 2
    assert assert_object(selected["coverage"])["admitted_files"] == 1
    assert assert_object(profile["selection"])["omitted_count"] == 1
    assert profile["negative_evidence_admissible"] is False
    table = navigation_table(profile)
    assert (
        "declarations native-syntax" in table and "call analysis: unavailable" in table
    )
    assert "refs module-imports" in table and "tests bounded-file-impact" in table


def test_profile_reuses_shared_reads_but_keeps_witnesses_per_symbol(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "cost.py", "def cents(n): return n * 100\n")
    _write(
        tmp_path,
        "billing.py",
        "from cost import cents\ndef bill(n): return cents(n)\ndef tax(n): return cents(n)\n",
    )
    for name in "abcd":
        _write(
            tmp_path,
            f"tests/test_{name}.py",
            "from billing import tax\ndef test_tax(): assert tax(1)\n",
        )
    witness = "tests/test_z.py"
    _write(
        tmp_path, witness, "from billing import bill\ndef test_bill(): assert bill(1)\n"
    )
    targets = ["billing.py::bill", "billing.py::tax"]
    with _codemap(tmp_path) as cm:
        with (
            patch.object(
                cm.relationships, "tests", wraps=cm.relationships.tests
            ) as impacts,
            patch.object(
                cm.structure, "_locality_callers", wraps=cm.structure._locality_callers
            ) as callers,
        ):
            result = cm.structure.navigation_profile(targets)
        assert impacts.call_count == 1
        # Caller scans run for the two roots only; the shared depth-1 callee
        # is measured for dimensions but its discarded callers are not scanned.
        assert callers.call_count == 2
        bill, tax = assert_records(result["targets"])
        for row, target in zip((bill, tax), targets, strict=True):
            detail = cm.structure.locality(target, max_depth=1, refresh=False)
            assert row["dimensions"] == detail["dimensions"]
            reasons = dict(
                zip(
                    assert_array(detail["verification_paths"]),
                    assert_array(detail["verification_path_reasons"]),
                    strict=True,
                )
            )
            assert row["verification_path_reasons"] == [
                reasons[path] for path in assert_array(row["verification_paths"])
            ]
        assert bill["exact_test_caller_files"] == 1
        assert tax["exact_test_caller_files"] == 4
        assert assert_array(bill["verification_paths"])[0] == witness
        assert bill["verification_paths_omitted"] == 2
        assert bill["verification_path_reasons"] == [
            ["file-impact", "exact-caller"],
            ["file-impact"],
            ["file-impact"],
        ]
        _write(
            tmp_path,
            witness,
            "from billing import tax\ndef test_tax(): assert tax(1)\n",
        )
        changed = cm.structure.navigation_profile(targets)
    assert assert_records(changed["targets"])[0]["exact_test_caller_files"] == 0
    assert result["evidence_identity"] != changed["evidence_identity"]


def test_direct_only_witness_retains_its_reason(tmp_path: Path) -> None:
    _write(tmp_path, "billing.py", "def bill(): return 1\n")
    _write(
        tmp_path,
        "tests/test_it.py",
        "from billing import bill\ndef test_it(): assert bill()\n",
    )
    with (
        _codemap(tmp_path) as cm,
        patch.object(cm.relationships, "tests", return_value={"tests": []}),
    ):
        profile = cm.structure.navigation_profile(["billing.py::bill"])
    row = assert_records(profile["targets"])[0]
    assert row["verification_paths"] == ["tests/test_it.py"]
    assert row["verification_path_reasons"] == [["exact-caller"]]


def test_default_roles_omissions_and_scope_are_terminal_safe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write(
        tmp_path,
        "src/a.py",
        'class Options:\n    CONTEXT = "private value"\n    def run(self, context=None): pass\n',
    )
    for name in "bcde":
        _write(tmp_path, f"src/{name}.py", "def load_item(context=None): pass\n")
    _write(tmp_path, "src/f.py", "CONTEXT = None\n")
    monkeypatch.setattr(navigation_overlap, "_MAX_FILES", 5)
    with _codemap(tmp_path) as cm:
        result = cm.structure.navigation_profile(path="src", overlap=True)
        monkeypatch.setattr(navigation_overlap, "_MAX_BYTES", 1)
        tiny = cm.structure.navigation_profile(path="src", overlap=True)
    overlap = assert_object(result["overlap"])
    assert overlap["scanned_path_range"] == ["src/a.py", "src/e.py"]
    assert overlap["more_files"] is True
    assert assert_object(tiny["overlap"])["skip_reasons"] == {"source-size-bound": 5}
    assert "source-size-bound" in navigation_table(tiny)
    group = assert_records(assert_object(overlap["python_defaults"])["groups"])[0]
    assert group["site_count"] == 6
    table = navigation_table(result)
    assert 'key: "context" showing 4 of 6 sites' in table
    assert "class-member in Options" in table and "parameter in load_item" in table
    assert "item load" in table
    assert "private value" not in json.dumps(result)
    assert result["evidence_identity"] == locality_identity(
        {k: v for k, v in result.items() if k != "evidence_identity"}
    )
    group["key"] = "unsafe\x1b[2J\nkey"
    assert_records(group["sites"])[0]["owner"] = "trick\rname"
    table = navigation_table(result)
    assert "\x1b" not in table and "\r" not in table and "\nkey" not in table


def test_limited_table_names_same_target_and_detail_bounds(tmp_path: Path) -> None:
    _write(tmp_path, "run.py", "def run():\n" + "    print(1)\n" * 70)
    with _codemap(tmp_path) as cm:
        table = navigation_table(cm.structure.navigation_profile())
    assert "run.py::run" in table and "limited: calls" in table
    assert (
        "structural-locality TARGET --max-depth 1 --call-limit 1024 --ref-limit 1024"
        in table
    )


@pytest.mark.parametrize("operation", ["structural-locality", "navigation-profile"])
def test_cli_native_output_preserves_identity_without_pretty_printing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], operation: str
) -> None:
    _write(tmp_path, "api.py", "def price(): return 0\n")
    assert main(["--workspace", str(tmp_path), operation, "api.py::price"]) == 0
    output = capsys.readouterr().out
    assert len(output.splitlines()) == 1
    packet = json.loads(output)
    assert packet["evidence_identity"] == locality_identity(
        {k: v for k, v in packet.items() if k != "evidence_identity"}
    )


def test_syntax_bound_is_reported_without_recovering_call_edges(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from hashmarks.codemap.ecmascript_syntax import SyntaxObservationBound

    def stop(*_: object) -> None:
        raise SyntaxObservationBound("bounded")

    provider = TreeSitterRangeProvider.auto()
    monkeypatch.setattr(provider, "syntax_tree", stop)
    _write(tmp_path, "ui.ts", "export function render() {return 1;}")
    with CodeMap(tmp_path, range_provider=provider) as cm:
        profile = cm.structure.navigation_profile()
    assert assert_object(profile["coverage"])["excluded_files"] == {
        "native-syntax-node-bound": 1
    }
    assert profile["targets"] == []
    assert profile["negative_evidence_admissible"] is False


@pytest.mark.skipif(
    sys.version_info >= (3, 12), reason="PEP 695 syntax parses on Python 3.12+"
)
def test_parse_failures_report_interpreter_ceiling_below_declared_floor(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "pkg/pyproject.toml",
        '[project]\nname = "demo"\nversion = "0.1.0"\nrequires-python = ">=3.12,<3.15"\n',
    )
    _write(tmp_path, "pkg/src/ok.py", "def ok():\n    return 1\n")
    _write(tmp_path, "pkg/src/new_syntax.py", "type Alias = int\n")
    with _codemap(tmp_path) as cm:
        coverage = assert_object(
            cm.structure.navigation_profile(path="pkg/src")["coverage"]
        )
    assert coverage["excluded_files"] == {"parse-failed": 1}
    assert coverage["python_interpreter_ceiling"] == {
        "interpreter": ".".join(str(part) for part in sys.version_info[:3]),
        "declared_requires_python": ">=3.12,<3.15",
        "declared_minimum": "3.12",
        "manifest_path": "pkg/pyproject.toml",
        "parse_failed_files": 1,
    }


@pytest.mark.skipif(
    sys.version_info >= (3, 12), reason="PEP 695 syntax parses on Python 3.12+"
)
def test_parse_failures_without_ceiling_when_floor_satisfied(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "pkg/pyproject.toml",
        '[project]\nname = "demo"\nversion = "0.1.0"\nrequires-python = ">=3.11"\n',
    )
    _write(tmp_path, "pkg/src/ok.py", "def ok():\n    return 1\n")
    _write(tmp_path, "pkg/src/new_syntax.py", "type Alias = int\n")
    with _codemap(tmp_path) as cm:
        coverage = assert_object(
            cm.structure.navigation_profile(path="pkg/src")["coverage"]
        )
    assert coverage["excluded_files"] == {"parse-failed": 1}
    assert "python_interpreter_ceiling" not in coverage


def test_nested_default_owners_and_empty_group_previews(tmp_path: Path) -> None:
    _write(tmp_path, "settings.py", "TIMEOUT = 4\n")
    _write(
        tmp_path, "job.py", "class Work:\n    async def submit(self, timeout=5): pass\n"
    )
    with _codemap(tmp_path) as cm:
        observed = cm.structure.navigation_profile(overlap=True)
    table = navigation_table(observed)
    assert "Matching Python bodies (showing 0 of 0)" in table
    assert 'key: "timeout" 2 sites' in table
    assert "parameter in Work.submit" in table
    assert "module-assignment" in table


def test_syntactic_call_does_not_authorize_an_indexed_typescript_call(
    tmp_path: Path,
) -> None:
    pytest.importorskip("tree_sitter_language_pack")
    _write(
        tmp_path,
        "owner.ts",
        "function helper() { return 1; }\nexport function owner() { return helper(); }\n",
    )
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile(["owner.ts::owner"])
        syntax = cm.source.ecmascript("owner.ts")
    assert any(row["kind"] == "call-site" for row in assert_records(syntax["facts"]))
    target = assert_records(profile["targets"])[0]
    assert target["language"] == "typescript"
    assert assert_object(target["coverage"])["call_analysis"] == "unavailable"
    rendered = next(
        line
        for line in navigation_table(profile).splitlines()
        if "owner.ts::owner" in line
    )
    assert rendered.split()[5:7] == ["?", "?"]
    assert profile["negative_evidence_admissible"] is False


def test_interpreter_floor_requires_qualified_nearest_manifest(tmp_path: Path) -> None:
    _write(tmp_path, "pyproject.toml", '[project]\nrequires-python = ">=99"\n')
    _write(tmp_path, "pkg/src/broken.py", "def broken(:\n")
    with _codemap(tmp_path) as cm:

        def coverage() -> dict[str, object]:
            return assert_object(
                cm.structure.navigation_profile(path="pkg/src")["coverage"]
            )

        assert "python_interpreter_ceiling" in coverage()
        _write(tmp_path, "pkg/pyproject.toml", "#" * (256 * 1024 + 1))
        assert "python_interpreter_ceiling" not in coverage()
        _write(
            tmp_path, "pkg/pyproject.toml", '[project]\nrequires-python = ">=99,<3"\n'
        )
        assert "python_interpreter_ceiling" not in coverage()


def test_checkout_counts_follow_discovery_and_stay_workspace_scoped(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "src/ok.py", "def ok(): pass\n")
    _write(tmp_path, "included/.git", "gitdir: elsewhere\n")
    _write(tmp_path, "included/inside/.git/HEAD", "")
    _write(tmp_path, "env/pyvenv.cfg", "")
    _write(tmp_path, "env/bin/inside/.git/HEAD", "")
    _write(tmp_path, "ignored/.git/HEAD", "")
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern="ignored/**"\nvisibility="deny"\n',
    )
    with _codemap(tmp_path) as cm:
        assert (
            assert_object(cm.index.preflight()["observation_coverage"])[
                "nested_checkout_count"
            ]
            == 1
        )
        cm.index.sync()
        assert (
            "nested_checkout_count"
            not in cm.index.sync(["src/ok.py"]).preflight["observation_coverage"]
        )
        assert (
            assert_object(cm.structure.navigation_profile()["coverage"])[
                "nested_checkout_count"
            ]
            == 1
        )
        for request in (
            cm.structure.navigation_profile(path="src"),
            cm.structure.navigation_profile(["src/ok.py::ok"]),
        ):
            assert "nested_checkout_count" not in assert_object(request["coverage"])
        (tmp_path / "included/.git").unlink()
        (tmp_path / "included/inside/.git/HEAD").unlink()
        (tmp_path / "included/inside/.git").rmdir()
        assert (
            assert_object(cm.structure.navigation_profile()["coverage"])[
                "nested_checkout_count"
            ]
            == 0
        )


def test_provider_detail_does_not_enter_navigation_evidence(tmp_path: Path) -> None:
    _write(tmp_path, "src/ok.py", "def ok(): pass\n")
    provider = TreeSitterRangeProvider(None, detail="UNPUBLISHED_DETAIL")
    with CodeMap.ephemeral(tmp_path, range_provider=provider) as cm:
        profile = cm.structure.navigation_profile()
    assert "UNPUBLISHED_DETAIL" not in json.dumps(profile)


def test_nested_checkout_count_bound_keeps_discovery_intact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from hashmarks.codemap import repository_file_discovery

    monkeypatch.setattr(repository_file_discovery, "_MAX_NESTED_CHECKOUTS", 1)
    _write(tmp_path, "one/.git/HEAD", "")
    _write(tmp_path, "two/.git/HEAD", "")
    _write(tmp_path, "visible.py", "def survivor(): pass\n")
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile()
    coverage = assert_object(profile["coverage"])
    assert coverage["nested_checkout_count"] == 1
    assert coverage["nested_checkout_bound_hit"] is True
    assert coverage["indexed_files"] == 1
    assert coverage["negative_evidence_admissible"] is False
