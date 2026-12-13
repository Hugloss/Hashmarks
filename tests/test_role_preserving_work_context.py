from copy import deepcopy
from pathlib import Path

from contract_assertions import (
    assert_number,
    assert_object,
    assert_records,
    assert_text,
)

from hashmarks import CodeMap
from hashmarks.codemap.python_ast import estimate_tokens
from hashmarks.codemap.work_context import WorkContextProjection


def _row(path: str, rank: int, role: str) -> dict[str, object]:
    return {
        "path": path,
        "canonical_rank": rank,
        "roles": [role],
        "name": "target",
        "qualname": "pkg.target",
        "signature": "def target(value: int) -> int",
    }


def _action() -> dict[str, object]:
    return {
        "edit": _row("pkg/engine.py", 1, "edit"),
        "verify": _row("tests/test_engine.py", 2, "verify"),
        "contract": _row("pkg/contracts.py", 3, "contract"),
        "related": [
            _row("pkg/helper.py", 4, "related"),
            _row("pkg/adapter.py", 5, "related"),
        ],
        "inspect": [_row("README.md", 6, "inspect")],
    }


def test_observed_python_action_keeps_edit_and_verifier_with_a_large_default(
    tmp_path: Path,
) -> None:
    head = "def encode_record(value='"
    default = "a" * (511 - len(head)) + "界" * 400
    (tmp_path / "codec.py").write_text(
        f"{head}{default}'):\n    return value\n", encoding="utf-8"
    )
    (tmp_path / "test_codec.py").write_text(
        "from codec import encode_record\ndef test_encode_record(): assert encode_record('x') == 'x'\n"
    )
    with CodeMap(tmp_path) as repository:
        repository.index.sync()
        action = repository.tasks.action_map("Fix encode_record in codec.py")
        original = deepcopy(action)
        packet = repository.context.work(action, token_budget=256)
    assert action == original
    anchors = {row["role"]: row for row in assert_records(packet["items"])}
    edit, verify = anchors["edit"], anchors["verify"]
    selected = assert_object(action["edit"])
    exact = assert_text(selected["signature"])
    shown = assert_text(edit["content"]).split("\nsignature preview: ", 1)[1]
    assert shown == exact.encode()[:512].decode("utf-8", errors="ignore")
    assert edit["signature_truncated"] is True
    assert (edit["path"], edit["symbol"], edit["canonical_rank"]) == (
        selected["path"],
        selected["qualname"],
        selected["canonical_rank"],
    )
    assert "\nsignature: def test_encode_record()" in assert_text(verify["content"])
    assert "signature_truncated" not in verify
    assert packet["role_coverage"] == {"edit": True, "verify": True, "contract": False}
    assert packet["estimated_tokens"] == sum(
        estimate_tokens(assert_text(row["content"])) for row in anchors.values()
    )


def test_supplied_short_preview_stays_explicitly_partial() -> None:
    edit = _row("pkg/engine.py", 1, "edit")
    edit.update(
        signature=None, signature_preview="def target( ", signature_truncated=True
    )
    result = WorkContextProjection().work({"edit": edit})
    (anchor,) = assert_records(result["items"])
    assert anchor["signature_truncated"] is True
    assert assert_text(anchor["content"]).endswith("\nsignature preview: def target( ")


def test_work_context_preserves_mandatory_roles_monotonically() -> None:
    codemap = WorkContextProjection()
    previous_mandatory: set[tuple[str, str]] = set()
    for budget in (128, 192, 256, 384, 512, 640, 768, 1024, 1280, 1536, 1800):
        packet = codemap.work(_action(), token_budget=budget)
        assert packet["safe"] is True
        assert packet["role_coverage"] == {
            "edit": True,
            "verify": True,
            "contract": True,
        }
        mandatory = {
            (str(item["role"]), str(item["path"]))
            for item in assert_records(packet["items"])
            if item["mandatory"]
        }
        assert previous_mandatory <= mandatory
        previous_mandatory = mandatory


def test_optional_evidence_never_evicts_mandatory_skeleton() -> None:
    codemap = WorkContextProjection()
    action = _action()
    baseline = codemap.work(action, token_budget=128)
    expanded = codemap.work(action, token_budget=1800)
    baseline_mandatory = [
        item for item in assert_records(baseline["items"]) if item["mandatory"]
    ]
    expanded_mandatory = [
        item for item in assert_records(expanded["items"]) if item["mandatory"]
    ]
    assert baseline_mandatory == expanded_mandatory[: len(baseline_mandatory)]
    assert assert_number(expanded["estimated_tokens"]) >= assert_number(
        baseline["estimated_tokens"]
    )


def test_tiny_budget_reports_missing_roles_instead_of_claiming_safety() -> None:
    codemap = WorkContextProjection()
    packet = codemap.work(_action(), token_budget=1)
    assert packet["safe"] is False
    assert packet["items"] == []
    assert packet["missing_roles"] == ["edit", "verify", "contract"]


def test_budget_sweep_finds_smallest_safe_budget_and_density() -> None:
    codemap = WorkContextProjection()
    sweep = codemap.budget_sweep(_action(), budgets=(64, 128, 192, 256, 384, 512))
    assert sweep["mandatory_monotonic"] is True
    assert sweep["smallest_safe_budget"] is not None
    rows = assert_records(sweep["rows"])
    assert [row["budget"] for row in rows] == [64, 128, 192, 256, 384, 512]
    assert all(row["duplicate_evidence_bytes"] == 0 for row in rows)
    assert all(0.0 <= assert_number(row["useful_bytes_ratio"]) <= 1.0 for row in rows)
    safe_rows = [row for row in rows if row["safe"]]
    assert safe_rows
    assert all(
        row["tokens_per_safe_packet"] == row["estimated_tokens"] for row in safe_rows
    )


def test_same_path_can_cover_multiple_mandatory_roles_without_false_unsafe() -> None:
    codemap = WorkContextProjection()
    shared = _row("pkg/policy.py", 1, "edit")
    action = {
        "edit": shared,
        "verify": _row("tests/test_policy.py", 2, "verify"),
        "contract": dict(shared),
        "related": [],
        "inspect": [],
    }
    packet = codemap.work(action, token_budget=512)
    assert packet["safe"] is True
    assert packet["missing_roles"] == []
    assert packet["role_coverage"] == {"edit": True, "verify": True, "contract": True}
    shared_items = [
        item
        for item in assert_records(packet["items"])
        if item["path"] == "pkg/policy.py"
    ]
    assert len(shared_items) == 1
    assert shared_items[0]["covered_roles"] == ["edit", "contract"]
    assert assert_object(packet["evidence_metrics"])["duplicate_evidence_bytes"] == 0


def test_optional_duplicate_of_mandatory_path_cannot_change_role_authority() -> None:
    codemap = WorkContextProjection()
    action = _action()
    action["related"] = [
        _row("pkg/engine.py", 99, "related"),
        _row("pkg/new_helper.py", 7, "related"),
    ]
    packet = codemap.work(action, token_budget=1800)
    engine = [
        item
        for item in assert_records(packet["items"])
        if item["path"] == "pkg/engine.py"
    ]
    assert len(engine) == 1
    assert engine[0]["role"] == "edit"
    assert engine[0]["mandatory"] is True
    assert engine[0]["covered_roles"] == ["edit"]


def test_shared_mandatory_path_reports_all_uncovered_roles_when_budget_is_tiny() -> (
    None
):
    codemap = WorkContextProjection()
    shared = _row("pkg/policy.py", 1, "edit")
    action = {
        "edit": shared,
        "verify": _row("tests/test_policy.py", 2, "verify"),
        "contract": dict(shared),
        "related": [],
        "inspect": [],
    }
    packet = codemap.work(action, token_budget=1)
    assert packet["safe"] is False
    assert packet["items"] == []
    assert packet["missing_roles"] == ["edit", "verify", "contract"]
    assert packet["role_coverage"] == {
        "edit": False,
        "verify": False,
        "contract": False,
    }


def test_mandatory_roles_do_not_swap_when_longer_edit_starts_fitting() -> None:
    context = WorkContextProjection()
    action = {
        "edit": {
            "path": "owner.py",
            "signature": "def longer_editor(source: str) -> str",
        },
        "verify": {"path": "test.py"},
    }
    sweep = context.budget_sweep(action, budgets=range(1, 32))
    assert sweep["mandatory_monotonic"] is True
    assert context.work(action, token_budget=8)["missing_roles"] == ["edit", "verify"]
    assert context.work(action, token_budget=20)["missing_roles"] == ["verify"]
    assert context.work(action, token_budget=26)["safe"] is True


def test_same_path_different_mandatory_symbols_do_not_share_coverage() -> None:
    context = WorkContextProjection()
    edit = _row("pkg/policy.py", 1, "edit")
    contract = {**edit, "qualname": "other.target", "canonical_rank": 2}
    action = {"edit": edit, "verify": dict(edit), "contract": contract}
    items = assert_records(context.work(action)["items"])
    assert [row["symbol"] for row in items] == ["pkg.target", "other.target"]
    assert items[0]["covered_roles"] == ["edit", "verify"]
    assert items[1]["covered_roles"] == ["contract"]
    narrow = context.work(
        action, token_budget=estimate_tokens(assert_text(items[0]["content"]))
    )
    assert narrow["safe"] is False
    assert narrow["missing_roles"] == ["contract"]


def test_action_budget_includes_contract_symbol_beside_file_edit(
    tmp_path: Path,
) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src/policy.py").write_text(
        "class PolicySpec: pass\ndef change_policy(): return 42\n"
    )
    (tmp_path / "tests/test_policy.py").write_text(
        "from src.policy import change_policy\ndef test_policy(): assert change_policy() == 42\n"
    )
    task = "fix change_policy in src/policy.py"
    with CodeMap(tmp_path) as cm:
        action = cm.tasks.action_map(task)
        items = assert_records(cm.context.work(action)["items"])
        assert [(row["role"], row["symbol"]) for row in items if row["mandatory"]] == [
            ("edit", None),
            ("verify", "test_policy"),
            ("contract", "change_policy"),
        ]
        minimum = sum(
            estimate_tokens(assert_text(row["content"]))
            for row in items
            if row["mandatory"]
        )
        partial = cm.tasks.action_brief(task, token_budget=minimum - 1)
        assert partial["status"] == "unsafe" and partial["missing"] == ["contract"]
        auto = cm.tasks.action_brief(task, candidate_budgets=[minimum - 1, minimum])
        assert auto["status"] == "safe-unknown"
        assert auto["contract"] == auto["edit"] == "src/policy.py"
        assert auto["contract_symbol"] == "change_policy"
        brief = cm.tasks.decision_brief(task, token_budget=minimum)
        assert brief["contract"] == {"path": "src/policy.py", "symbol": "change_policy"}

        same = cm.tasks.action_map("Fix change_policy")
        assert assert_object(same["edit"])["qualname"] == "change_policy"
        assert assert_object(same["contract"])["qualname"] == "change_policy"
        shared = cm.tasks.action_brief("Fix change_policy")
        assert "contract" not in shared and "contract_symbol" not in shared
