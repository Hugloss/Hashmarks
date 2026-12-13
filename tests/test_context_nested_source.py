from pathlib import Path

import pytest

from hashmarks import CodeMap
from hashmarks.codemap.python_ast import estimate_tokens


@pytest.mark.parametrize("query", ["Engine", "Engine.run"])
def test_nested_python_context_keeps_each_locator_and_one_copy_of_body(
    tmp_path: Path, query: str
) -> None:
    source = (
        "class Engine:\n    def run(self, value):\n"
        + "        value = value.strip()\n" * 30
        + "        return value\n"
    )
    (tmp_path / "engine.py").write_text(source)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        packet = cm.context.build(query)
        outline = cm.context.build(query, disclosure="outline")
    by_symbol = {i.symbol: i for i in packet.items}
    assert [i.symbol for i in packet.items] == [i.symbol for i in outline.items]
    assert by_symbol["Engine"].content == source.rstrip()
    method = by_symbol["Engine.run"]
    assert method.representation == "signature"
    assert method.content == next(
        i.content for i in outline.items if i.symbol == "Engine.run"
    )
    assert sum(i.content.count("value.strip()") for i in packet.items) == 30
    assert packet.estimated_tokens == sum(
        estimate_tokens(i.content) for i in packet.items
    )


def test_tight_context_keeps_method_when_parent_did_not_fit(tmp_path: Path) -> None:
    source = (
        "class Engine:\n    def run(self, value):\n        return value.strip()\n"
        + "    # comment\n" * 90
        + "    size = 8\n"
    )
    (tmp_path / "engine.py").write_text(source)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        packet = cm.context.build("Engine.run", token_budget=128)
    by_symbol = {i.symbol: i for i in packet.items}
    assert by_symbol["Engine"].representation == "signature"
    assert by_symbol["Engine.run"].representation == "source-range"
    assert "value.strip()" in by_symbol["Engine.run"].content
    assert packet.estimated_tokens <= 128


def test_identical_source_in_other_python_files_keeps_distinct_ranges(
    tmp_path: Path,
) -> None:
    for name in ("left", "right"):
        (tmp_path / f"{name}.py").write_text(
            "def normalize_text(value):\n    return value.strip()\n"
        )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        packet = cm.context.build("normalize_text")
    assert {i.path for i in packet.items if i.representation == "source-range"} == {
        "left.py",
        "right.py",
    }


@pytest.mark.parametrize("level", ["outline", "source"])
def test_context_prices_a_shared_assignment_once_before_budget_admission(
    tmp_path: Path, level: str
) -> None:
    assignment = "PRIMARY = SECONDARY = TERTIARY = '" + "X" * 300 + "'"
    (tmp_path / "settings.py").write_text(assignment + "\ndef routine(): pass\n")
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        outline = cm.source.outline("settings.py")
        packet = cm.context.build("settings.py", disclosure=level, token_budget=128)
    (item,) = packet.items
    assert item.content == outline["outline"]
    assert item.content.count(assignment) == 1
    assert "routine" in item.content
    assert packet.estimated_tokens == outline["outline_tokens"]


def test_context_preserves_chained_assignments_with_distinct_source_coordinates(
    tmp_path: Path,
) -> None:
    (tmp_path / "settings.py").write_text("X = Y = 1; X = Y = 1\nX = Y = 1\n")
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        outline = cm.source.outline("settings.py")
        packet = cm.context.build("settings.py", disclosure="outline")
    (item,) = packet.items
    assert item.content == outline["outline"]
    assert item.content.count("X = Y = 1  [1-1]") >= 2
    assert item.content.count("X = Y = 1  [2-2]") == 1


def test_savings_recover_a_budget_blocked_body_without_losing_the_class(
    tmp_path: Path,
) -> None:
    (tmp_path / "engine.py").write_text(
        "class Engine:\n    def run(self, value):\n"
        + "        value = value.strip()\n" * 8
        + "        return value\n\ndef run_job(value):\n"
        + "    value = value.strip()\n" * 4
        + "    return value\n"
    )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        packet = cm.context.build("Engine run", token_budget=170)
    method, owner, job = packet.items
    assert (method.symbol, owner.symbol, job.symbol) == (
        "Engine.run",
        "Engine",
        "run_job",
    )
    assert method.representation == "signature"
    assert method.reason and "items[1]" in method.reason
    assert owner.representation == job.representation == "source-range"
    assert owner.content.count("value.strip()") == 8
    assert job.content.count("value.strip()") == 4
    assert (
        packet.estimated_tokens
        == sum(estimate_tokens(i.content) for i in packet.items)
        <= 170
    )


def test_repeated_python_calls_do_not_buy_unrelated_signatures(tmp_path: Path) -> None:
    for index in range(3):
        (tmp_path / f"decoy{index}.py").write_text(
            f"def dispatch(unrelated='{str(index) * 444}'): pass\n"
        )
    (tmp_path / "service.py").write_text("def dispatch(): pass\n")
    (tmp_path / "worker.py").write_text(
        "from service import dispatch\ndef process_order():\n"
        "    dispatch()\n    dispatch()\n    return dispatch()\n"
    )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        for budget in (128, 512):
            packet = cm.context.build("process_order", limit=1, token_budget=budget)
            caller, dependency = packet.items
            assert caller.representation == "source-range"
            assert caller.content.count("dispatch()") == 3
            assert (dependency.path, dependency.symbol) == ("service.py", "dispatch")
            assert (
                packet.estimated_tokens
                == sum(estimate_tokens(i.content) for i in packet.items)
                <= budget
            )
