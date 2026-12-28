"""Reopen one indexed repository through library, CLI and MCP boundaries."""

from __future__ import annotations

import json
from contextlib import closing
from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks import CodeMap
from hashmarks.adapters import uv_lock_dependency_observation
from hashmarks.cli import main
from hashmarks.codemap.structural_locality_delta import structural_locality_delta
from hashmarks.mcp_surface import HashmarksMcpSurface, McpSurfaceError


@pytest.fixture
def checkout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("HASHMARKS_NO_UPDATE_CHECK", "1")
    root = tmp_path / "checkout"
    root.mkdir()
    (root / "pricing.py").write_text("def discount(total): return total - 2\n")
    (root / "legacy.py").write_text("def discount(total): return total - 1\n")
    (root / "cart.py").write_text(
        "from pricing import discount\ndef due(total): return discount(total)\n"
    )
    (root / "test_cart.py").write_text(
        "from cart import due\ndef test_total(): assert due(5) == 3\n"
    )
    with CodeMap(root, state_dir=tmp_path / "state") as cm:
        cm.index.sync()
    return root


def _cli(
    root: Path, capsys: pytest.CaptureFixture[str], *args: str
) -> dict[str, object]:
    assert (
        main(
            ["--workspace", str(root), "--state-dir", str(root.parent / "state"), *args]
        )
        == 0
    )
    return assert_object(json.loads(capsys.readouterr().out))


def test_limited_find_does_not_turn_two_owners_into_a_unique_result(
    checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    state = checkout.parent / "state"
    with CodeMap(checkout, state_dir=state) as cm:
        expected = cm.search.packet("discount", limit=1)
    assert expected["truncated"] is True
    assert expected["uniqueness_evidence"] == "not-admissible"
    assert len(assert_records(expected["results"])) == 1
    assert _cli(checkout, capsys, "find", "discount", "--limit", "1") == expected
    with closing(HashmarksMcpSurface(str(checkout), state_dir=str(state))) as surface:
        assert surface.find("discount", limit=1) == expected


@pytest.mark.parametrize("mode", ["default", "initial"])
def test_edit_and_test_evidence_survives_each_transport(
    checkout: Path, capsys: pytest.CaptureFixture[str], mode: str
) -> None:
    state = checkout.parent / "state"
    task = "Change the discount in pricing.py and verify the cart total"
    with CodeMap(checkout, state_dir=state) as cm:
        expected = cm.tasks.evidence(task, result_mode=mode)
    cli = _cli(
        checkout,
        capsys,
        "task-evidence",
        task,
        "--result-mode",
        mode,
        "--presentation",
        "compact",
    )
    assert cli["result"] == expected
    with closing(HashmarksMcpSurface(str(checkout), state_dir=str(state))) as surface:
        assert surface.task_evidence(task, result_mode=mode) == expected


def test_retargeted_import_changes_only_the_selected_owner(
    checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    state = checkout.parent / "state"
    target = "cart.py::due"
    with CodeMap(checkout, state_dir=state) as cm:
        before = cm.structure.locality(target)
    (checkout / "cart.py").write_text(
        "from legacy import discount\ndef due(total): return discount(total)\n"
    )
    with closing(HashmarksMcpSurface(str(checkout), state_dir=str(state))) as surface:
        after = surface.structural_locality(target)
        delta = surface.evidence_comparison(before, after, result_mode="structural")
    assert delta == structural_locality_delta(before, after)
    assert delta["comparable"] is True
    assert delta["removed_symbol_ids"] == ["pricing.py::discount"]
    assert delta["introduced_symbol_ids"] == ["legacy.py::discount"]
    args = []
    for side, packet in (("before", before), ("after", after)):
        path = checkout.parent / f"{side}.json"
        path.write_text(json.dumps(packet))
        args.extend([f"--{side}", str(path)])
    assert _cli(checkout, capsys, "structural-locality-delta", *args) == delta


def test_unknown_locality_mode_cannot_return_a_default_packet(
    checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    state = checkout.parent / "state"
    target = "cart.py::due"
    with CodeMap(checkout, state_dir=state) as cm, pytest.raises(ValueError):
        cm.structure.locality(target, result_mode="unavailable")
    with (
        closing(HashmarksMcpSurface(str(checkout), state_dir=str(state))) as surface,
        pytest.raises(McpSurfaceError),
    ):
        surface.structural_locality(target, result_mode="unavailable")
    with pytest.raises(SystemExit) as exc:
        _cli(
            checkout,
            capsys,
            "structural-locality",
            target,
            "--result-mode",
            "unavailable",
        )
    assert exc.value.code == 2
    assert not capsys.readouterr().out


def test_navigation_diagnostics_preserve_the_selected_profile(
    checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = "cart.py::due"
    state = checkout.parent / "state"
    with CodeMap(checkout, state_dir=state) as cm:
        expected = cm.structure.navigation_profile([target])
    cli = _cli(checkout, capsys, "navigation-profile", target, "--diagnostics")
    with closing(HashmarksMcpSurface(str(checkout), state_dir=str(state))) as surface:
        mcp = surface.navigation_profile([target], result_mode="diagnostics")
    for result in (cli, mcp):
        assert result["profile"] == expected
        diagnostics = assert_object(result["diagnostics"])
        assert diagnostics["profile_evidence_identity"] == expected["evidence_identity"]
        assert result["negative_evidence_admissible"] is False


def test_dependency_comparison_replays_the_supplied_observation(
    checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    state = checkout.parent / "state"
    fixture = Path(__file__).parent / "fixtures/dependency_dogfood/uv/v1/uv.lock"
    snapshot = uv_lock_dependency_observation(lock=fixture.read_bytes())
    request = checkout.parent / "request.json"
    previous = None
    for mode in ("observation", "explain", "compare"):
        baseline = previous if mode == "compare" else None
        with CodeMap(checkout, state_dir=state) as cm:
            expected = cm.dependencies.codemap(
                snapshot, result_mode=mode, previous_observation=baseline
            )
        request.write_text(
            json.dumps(
                {
                    "snapshot": snapshot,
                    "result_mode": mode,
                    "previous_observation": baseline,
                }
            )
        )
        cli = _cli(checkout, capsys, "dependency-codemap", "--input-json", str(request))
        with closing(
            HashmarksMcpSurface(str(checkout), state_dir=str(state))
        ) as surface:
            mcp = surface.dependency_codemap(
                snapshot, result_mode=mode, previous_observation=baseline
            )
        assert cli == mcp == expected
        if mode == "observation":
            previous = assert_object(cli["observation"])
            assert previous["schema"] != cli["schema"]


def test_repository_aliases_route_to_the_same_index(
    checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    state = checkout.parent / "state"
    with CodeMap(checkout, state_dir=state) as cm:
        context = cm.context.orient()
        findings = cm.ownership.findings()
        graph = cm.ownership.repository_graph()
    assert _cli(checkout, capsys, "orient") == context
    assert _cli(checkout, capsys, "map", "findings") == findings
    assert _cli(checkout, capsys, "map", "authority-ownership") == graph
    with closing(HashmarksMcpSurface(str(checkout), state_dir=str(state))) as surface:
        assert surface.repository_context() == context
        assert surface.repository_findings() == findings
