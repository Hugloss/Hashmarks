"""Dense import spellings should leave room for uses in other contexts."""

from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks import CodeMap
from hashmarks.codemap.scoped_source_anchors import validated_scoped_anchors

_TARGET = "core.py::render"
_IMPORT = "from core import render as draw\n"
_PREFIX = "".join(f"item{i} = draw\n" for i in range(300))
_USE = "def demo(registry): registry.add(draw)\n"


def _write(root: Path, source: str) -> None:
    (root / "core.py").write_text("def render(x): return x\n", encoding="utf-8")
    (root / "use.py").write_text(_IMPORT + _PREFIX + source, encoding="utf-8")


@pytest.mark.parametrize("mode", ["dependents", "dependents-context"])
@pytest.mark.parametrize("suffix_count", [0, 100])
def test_alias_use_survives_dense_assignments_and_a_later_edit(
    tmp_path: Path, mode: str, suffix_count: int
) -> None:
    suffix = "".join(f"later{i} = draw\n" for i in range(suffix_count))
    _write(tmp_path, _USE + suffix)
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality(_TARGET, result_mode=mode)
        _write(tmp_path, _USE.replace("draw", "noop") + suffix)
        after = cm.structure.locality(_TARGET, result_mode=mode)

    group = assert_object(packet["possible_references"])
    shown = assert_records(group["shown"])
    assert group["candidate_bound_reached"] is False
    assert group["omitted"] == 60
    assert group["source_occurrences_not_examined"] == 240 + suffix_count
    assert len(shown) == 4
    assert {1, 2, 302} <= {row["line"] for row in shown}
    (use,) = [row for row in shown if row["line"] == 302]
    assert use["path"] == "use.py" and use["import_spelling"] == "draw"
    assert use["kind"] == "identifier"
    assert "location_relation" not in use
    if mode == "dependents-context":
        lines = assert_records(assert_object(use["line_context"])["lines"])
        assert [row["text"] for row in lines] == [_USE.rstrip()]
    else:
        assert "line_context" not in use
    assert packet["negative_evidence_admissible"] is False
    assert assert_object(packet["exact_callers"])["shown"] == []
    changed = assert_object(after["possible_references"])
    assert (
        changed["source_observation_identity"] != group["source_observation_identity"]
    )
    assert changed["source_occurrences_not_examined"] == 239 + suffix_count
    assert all(row["line"] != 302 for row in assert_records(changed["shown"]))
    assert after["negative_evidence_admissible"] is False


def test_alias_sample_uses_tokens_across_lines_without_promoting_shadowed_names(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        'caption = "call(draw)"\n# example(draw)\n'
        + "ping()\n" * 40
        + "def subscribe(bus):\n    bus.on(event,  # value follows\n        draw\n    )\n"
        "def local(draw): return consume(draw)\n"
        "def other(): return wrap(drawer)\n"
        'note = "consume(draw)"\n',
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality(_TARGET, result_mode="dependents-context")
    group = assert_object(packet["possible_references"])
    shown = assert_records(group["shown"])
    assert {346, 348} <= {row["line"] for row in shown}
    assert all(row["kind"] == "identifier" for row in shown)
    assert assert_object(packet["exact_callers"])["shown"] == []
    assert packet["negative_evidence_admissible"] is False


def test_dense_alias_sampling_is_local_to_the_qualified_path_and_observation(
    tmp_path: Path,
) -> None:
    _write(tmp_path, _USE)
    (tmp_path / "decoy.py").write_text(
        "# render\n" + _PREFIX + "sink(draw)\n", encoding="utf-8"
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality(_TARGET, result_mode="dependents")
        plain = cm.source.scoped_literals(["use.py"], ["draw"], limit=64)
    group = assert_object(packet["possible_references"])
    shown = assert_records(group["shown"])
    assert [(r["path"], r["line"]) for r in shown if r["line"] == 302] == [
        ("use.py", 302)
    ]
    assert plain["selection_order"] == "round-robin-by-literal"
    assert [r["line"] for r in assert_records(plain["occurrences"])] == list(
        range(1, 65)
    )


@pytest.mark.parametrize("visibility", ["outline", "deny"])
def test_dense_alias_context_respects_source_policy(
    tmp_path: Path, visibility: str
) -> None:
    _write(tmp_path, _USE)
    (tmp_path / ".hashmarks-context.toml").write_text(
        f'[[rule]]\npattern="use.py"\nvisibility="{visibility}"\n', encoding="utf-8"
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality(_TARGET, result_mode="dependents-context")
    group = assert_object(packet["possible_references"])
    assert all(r["path"] != "use.py" for r in assert_records(group["shown"]))
    assert "registry" not in str(packet)
    assert packet["negative_evidence_admissible"] is False


def test_module_level_alias_sample_survives_binding_previews(tmp_path: Path) -> None:
    _write(tmp_path, "registry.add(draw)\n")
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality(_TARGET, result_mode="dependents-context")
    group = assert_object(packet["possible_references"])
    (use,) = [row for row in assert_records(group["shown"]) if row["line"] == 302]
    assert use["enclosing_symbol"] is None
    assert use["kind"] == "identifier"
    assert assert_object(packet["exact_callers"])["shown"] == []


def test_repeated_delimiters_keep_earlier_and_later_examples(tmp_path: Path) -> None:
    _write(tmp_path, "first(draw)\n" + "other(draw)\n" * 80 + "last(draw)\n")
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality(_TARGET, result_mode="dependents")
    group = assert_object(packet["possible_references"])
    assert {302, 303, 383} <= {r["line"] for r in assert_records(group["shown"])}
    assert group["omitted"] == 60
    assert group["source_occurrences_not_examined"] == 321
    assert packet["negative_evidence_admissible"] is False


@pytest.mark.parametrize("mode", ["dependents", "dependents-context"])
@pytest.mark.parametrize(
    "arguments",
    ["factory=draw", "event, handler = draw", "factory=  # callback\n    draw"],
)
def test_keyword_alias_survives_assignments_without_binding(
    tmp_path: Path, mode: str, arguments: str
) -> None:
    _write(tmp_path, f"def demo(provider): return provider({arguments})\n" + _PREFIX)
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality(_TARGET, result_mode=mode)
    group = assert_object(packet["possible_references"])
    shown = assert_records(group["shown"])
    assert 302 + arguments.count("\n") in {row["line"] for row in shown}
    assert group["source_occurrences_not_examined"] == 540
    assert assert_object(packet["exact_callers"])["shown"] == []
    assert packet["negative_evidence_admissible"] is False


@pytest.mark.parametrize(
    ("head", "argument"),
    [
        ("registry.add(", "draw"),
        ("registry.bind(event,  # callback follows", "draw"),
        ("registry.bind(", "handler=draw"),
        ("registry.bind(handler=", "draw"),
    ],
)
def test_split_alias_context_includes_the_previous_line_from_the_same_read(
    tmp_path: Path, head: str, argument: str
) -> None:
    _write(tmp_path, f"def demo(registry):\n    {head}\n        {argument}\n    )\n")
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality(_TARGET, result_mode="dependents-context")
    group = assert_object(packet["possible_references"])
    (use,) = [row for row in assert_records(group["shown"]) if row["line"] == 304]
    context = assert_object(use["line_context"])
    assert context["member_revision"]
    assert [(r["line"], r["text"]) for r in assert_records(context["lines"])] == [
        (303, f"    {head}"),
        (304, f"        {argument}"),
    ]
    assert packet["negative_evidence_admissible"] is False


@pytest.mark.parametrize("mode", ["dependents", "dependents-context"])
def test_four_distinct_arguments_share_the_preview(tmp_path: Path, mode: str) -> None:
    _write(tmp_path, "x(draw)\ny(draw)\n" + _USE + "z(draw)\n")
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality(_TARGET, result_mode=mode)
    group = assert_object(packet["possible_references"])
    assert [r["line"] for r in assert_records(group["shown"])] == [302, 303, 304, 305]
    assert "unshown_alias_locations" not in group
    assert group["omitted"] == 60
    assert group["source_occurrences_not_examined"] == 243
    assert packet["negative_evidence_admissible"] is False


def test_omitted_sampled_alias_lines_continue_with_bounded_anchors(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "log(draw, draw)\n" * 5 + _USE + "log(draw)\n" * 2)
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality(_TARGET, result_mode="dependents")
        group = assert_object(packet["possible_references"])
        shown = assert_records(group["shown"])
        assert [r["line"] for r in shown] == [302, 303, 307, 309]
        locators = assert_object(group["unshown_alias_locations"])
        assert locators == {"use.py": [304, 305, 306, 308]}
        anchors = cm.source.scoped_anchors(validated_scoped_anchors(locators))
    assert "log(draw, draw)" in str(anchors)
    assert anchors["negative_evidence"] == "not-admissible"
    assert group["omitted"] == 60
    assert group["source_occurrences_not_examined"] == 252


def test_alias_continuation_caps_multiple_paths_and_excludes_withheld_members(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "x(draw)\n" * 10)
    for name in ("other", "private"):
        (tmp_path / f"{name}.py").write_text(_IMPORT + "y(draw)\n" * 10)
    (tmp_path / ".hashmarks-context.toml").write_text(
        '[[rule]]\npattern="private.py"\nvisibility="deny"\n'
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality(_TARGET, result_mode="dependents")
    group = assert_object(packet["possible_references"])
    shown = assert_records(group["shown"])
    assert {row["path"] for row in shown} >= {"use.py", "other.py"}
    locators = validated_scoped_anchors(group["unshown_alias_locations"])
    assert sum(map(len, locators.values())) == 8
    assert "private.py" not in str(packet)
    assert all(r["line"] not in locators.get(str(r["path"]), []) for r in shown)


@pytest.mark.parametrize("mode", ["dependents", "dependents-context"])
@pytest.mark.parametrize(
    ("before", "after", "use", "surrounding"),
    [
        (5, 2, "queue.put(draw)", "log(draw)"),
        (10, 10, "publish(draw)", "log(draw)"),
        (18, 5, "queue.put(draw)", "sink{}(draw)"),
        (7, 23, "log(event, callback=draw)", "log(event, draw)"),
        (
            13,
            9,
            "queue.put(event,  # callback\n    handler=draw)",
            "queue.put(event, draw)",
        ),
        (12, 12, "second.put(\n    draw)", "first.put(draw)"),
        (16, 10, "second.put(key(), draw)", "first.put(key(), draw)"),
    ],
)
def test_interior_alias_syntax_survives_dense_arguments(
    tmp_path: Path, mode: str, before: int, after: int, use: str, surrounding: str
) -> None:
    lines = [surrounding.format(i) for i in range(before + after)]
    lines.insert(before, use)
    _write(tmp_path, "\n".join(lines) + "\n")
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality(_TARGET, result_mode=mode)
    group = assert_object(packet["possible_references"])
    shown = assert_records(group["shown"])
    target = 302 + before + use.count("\n")
    assert [row["line"] for row in shown] == [302, 303, target, target + after]
    assert all(
        row["kind"] == "identifier" and row["import_spelling"] == "draw"
        for row in shown
    )
    if mode == "dependents-context":
        context = assert_object(shown[2]["line_context"])
        assert [
            row["text"] for row in assert_records(context["lines"])
        ] == use.splitlines()
    else:
        assert all("line_context" not in row for row in shown)
    assert group["omitted"] == 60
    assert group["source_occurrences_not_examined"] == 240 + before + after
    assert assert_object(packet["exact_callers"])["shown"] == []
    assert packet["negative_evidence_admissible"] is False


def test_interior_anchors_for_identical_shapes_refresh_after_an_edit(
    tmp_path: Path,
) -> None:
    lines = [f"sink{i:02}(draw)" for i in range(40)]
    _write(tmp_path, "\n".join(lines) + "\n")
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality(_TARGET, result_mode="dependents")
        group = assert_object(packet["possible_references"])
        locators = validated_scoped_anchors(group["unshown_alias_locations"])
        anchors = cm.source.scoped_anchors(locators)
        hidden = locators["use.py"]
        assert len(hidden) == 4
        assert min(hidden) < 322 < max(hidden)
        assert all(lines[line - 302] in str(anchors) for line in hidden)
        index = hidden[-1] - 302
        lines[index] = lines[index].replace("draw", "noop")
        _write(tmp_path, "\n".join(lines) + "\n")
        after = cm.structure.locality(_TARGET, result_mode="dependents")
    changed = assert_object(after["possible_references"])
    assert (
        changed["source_observation_identity"] != group["source_observation_identity"]
    )
    assert (
        hidden[-1]
        not in validated_scoped_anchors(changed["unshown_alias_locations"])["use.py"]
    )
    assert all(row["line"] != hidden[-1] for row in assert_records(changed["shown"]))
    assert after["negative_evidence_admissible"] is False


@pytest.mark.parametrize("mode", ["dependents", "dependents-context"])
@pytest.mark.parametrize("prefix", ["", "'draw' + " * 64], ids=["wide", "prefix"])
def test_one_argument_line_cannot_exhaust_the_alias_sample(
    tmp_path: Path, mode: str, prefix: str
) -> None:
    wide = "many(" + ", ".join(["draw"] * 64) + ")\n"
    _write(tmp_path, "log(draw)\n" * 7 + prefix + wide + _USE)
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality(_TARGET, result_mode=mode)
    group = assert_object(packet["possible_references"])
    shown = assert_records(group["shown"])
    assert [row["line"] for row in shown] == [302, 303, 309, 310]
    assert shown[2]["column"] == len(prefix) + 6
    assert group["omitted"] == 60
    assert group["source_occurrences_not_examined"] == 311 + prefix.count("draw")
    assert (
        len(validated_scoped_anchors(group["unshown_alias_locations"])["use.py"]) == 4
    )
    assert packet["negative_evidence_admissible"] is False
