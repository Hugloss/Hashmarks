"""Possible Python lookup keys stay separate from calls and literal counts."""

from pathlib import Path
from unittest.mock import patch

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks import CodeMap

_TARGET = "core.py::render"
_LOOKUP = 'getattr(core, "ren" + "der")'


def _write(root: Path, source: str) -> None:
    (root / "core.py").write_text("def render(x): return x\n", encoding="utf-8")
    (root / "use.py").write_text(source, encoding="utf-8")


@pytest.mark.parametrize("mode", ["dependents", "dependents-context"])
def test_composed_key_is_independent_of_literal_and_call_evidence(
    tmp_path: Path, mode: str
) -> None:
    line = f"def demo(x): return {_LOOKUP}(x)"
    source = f"import core\n{line}\n"
    _write(tmp_path, source)
    with CodeMap(tmp_path) as cm:
        with patch.object(cm.source, "member", wraps=cm.source.member) as reads:
            result = cm.structure.locality(_TARGET, result_mode=mode)
        assert (
            sum(
                call.args == ("use.py",) and bool(call.kwargs.get("include_bytes"))
                for call in reads.call_args_list
            )
            == 1
        )
        literal = cm.source.scoped_literals(["use.py"], ["render"])
        (tmp_path / "use.py").write_text(source.replace('"der"', '"dex"'))
        after = cm.structure.locality(_TARGET, result_mode=mode)
    assert literal["observed_match_count"] == 0
    mentions = assert_object(result["possible_references"])
    assert mentions["omitted"] == mentions["source_occurrences_not_examined"] == 0
    assert [row["path"] for row in assert_records(mentions["shown"])] == ["core.py"]
    (row,) = assert_records(assert_object(result["possible_attribute_keys"])["shown"])
    assert row["kind"] == "composed-attribute-key"
    assert (row["path"], row["line"], row["column"]) == ("use.py", 2, 21)
    if mode == "dependents-context":
        context = assert_object(row["line_context"])
        assert context["member_revision"]
        assert assert_records(context["lines"]) == [{"line": 2, "text": line}]
    else:
        assert "line_context" not in row
    assert "possible_attribute_keys" not in after
    assert result["evidence_identity"] != after["evidence_identity"]
    for packet in (result, after):
        assert assert_object(packet["exact_callers"])["shown"] == []
        assert packet["negative_evidence_admissible"] is False


@pytest.mark.parametrize(
    "key",
    [
        '"r" + ("en" + "der")',
        "'re' 'nd' 'er'",
        '("ren"  # part\n "der")',
        '"ren" +\n "der"',
    ],
)
def test_literal_compositions_retain_the_authored_source(
    tmp_path: Path, key: str
) -> None:
    source = f"import core as c\nlabel = 'ø'; lookup = getattr(c, {key})\n"
    _write(tmp_path, source)
    with CodeMap(tmp_path) as cm:
        result = cm.structure.locality(_TARGET, result_mode="dependents-context")
    (row,) = assert_records(assert_object(result["possible_attribute_keys"])["shown"])
    assert row["column"] == source.splitlines()[1].index("getattr") + 1
    lines = assert_records(assert_object(row["line_context"])["lines"])
    assert [item["text"] for item in lines] == source.splitlines()[1:]


@pytest.mark.parametrize(
    "body",
    [
        'getattr(core, "render")',
        'getattr(core, "re\\x6eder")',
        'getattr(core, "ren" + "ders")',
        'getattr(core, "ren" + suffix)',
        'suffix = "der"\ngetattr(core, "ren" + suffix)',
        'getattr(core, "".join(["ren", "der"]))',
        'other = "ren" + "der"',
        f"def read(core): return {_LOOKUP}",
        f"def read(getattr): return {_LOOKUP}",
        f"core = object()\n{_LOOKUP}",
        "import unrelated\n" + _LOOKUP.replace("core", "unrelated"),
    ],
)
def test_direct_literals_dynamic_keys_and_competing_bindings_do_not_compose(
    tmp_path: Path, body: str
) -> None:
    _write(tmp_path, "import core\n" + body + "\n")
    with CodeMap(tmp_path) as cm:
        result = cm.structure.locality(_TARGET, result_mode="dependents-context")
    assert "possible_attribute_keys" not in result
    assert result["negative_evidence_admissible"] is False
    if '"render"' in body:
        mentions = assert_object(result["possible_references"])
        assert any(
            row["kind"] == "string-literal" for row in assert_records(mentions["shown"])
        )


@pytest.mark.parametrize("visibility", ["outline", "deny"])
def test_restricted_attribute_lookups_stay_private(
    tmp_path: Path, visibility: str
) -> None:
    _write(tmp_path, f"import core\nprivate_lookup = {_LOOKUP}\n")
    (tmp_path / ".hashmarks-context.toml").write_text(
        f'[[rule]]\npattern="use.py"\nvisibility="{visibility}"\n'
    )
    with CodeMap(tmp_path) as cm:
        result = cm.structure.locality(_TARGET, result_mode="dependents-context")
    assert "possible_attribute_keys" not in result
    assert "private_lookup" not in str(result)
    assert result["negative_evidence_admissible"] is False


def test_key_nominations_use_the_qualified_module_and_skip_decoy_reads(
    tmp_path: Path,
) -> None:
    for folder in ("app", "decoy"):
        package = tmp_path / folder
        package.mkdir()
        (package / "__init__.py").write_text("")
        (package / "core.py").write_text("def render(x): return x\n")
    (tmp_path / "use.py").write_text(f"from app import core\n{_LOOKUP}\n")
    (tmp_path / "unrelated.py").write_text(f"from decoy import core\n{_LOOKUP}\n")
    (tmp_path / "unused.py").write_text("import app.core\n")
    with (
        CodeMap(tmp_path) as cm,
        patch.object(cm.source, "member", wraps=cm.source.member) as reads,
    ):
        result = cm.structure.locality("app/core.py::render", result_mode="dependents")
    shown = assert_records(assert_object(result["possible_attribute_keys"])["shown"])
    assert [row["path"] for row in shown] == ["use.py"]
    assert all(
        call.args[0] not in {"unrelated.py", "unused.py"}
        for call in reads.call_args_list
    )


def test_reference_and_display_bounds_leave_unobserved_keys_unknown(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "import core\n" + (_LOOKUP + "\n") * 7)
    with CodeMap(tmp_path) as cm:
        result = cm.structure.locality(
            _TARGET, result_mode="dependents", ref_limit_per_symbol=5
        )
    keys = assert_object(result["possible_attribute_keys"])
    assert [row["line"] for row in assert_records(keys["shown"])] == [2, 3, 4, 5]
    assert keys["omitted"] == 1
    assert keys["candidate_bound_reached"] is True
    assert keys["unobserved_match_count"] == "unknown"
    assert result["negative_evidence_admissible"] is False


def test_key_nominations_share_the_path_and_byte_budgets(tmp_path: Path) -> None:
    _write(tmp_path, f"import core\n{_LOOKUP}\n")
    for number in range(12):
        (tmp_path / f"item{number}.py").write_text("# render\n")
    with CodeMap(tmp_path) as cm:
        crowded = cm.structure.locality(_TARGET, result_mode="dependents-context")
        for number in range(12):
            (tmp_path / f"item{number}.py").unlink()
        (tmp_path / "use.py").write_text(f"import core\n{_LOOKUP}\n#" + "x" * 131072)
        oversized = cm.structure.locality(_TARGET, result_mode="dependents-context")
    group = assert_object(crowded["possible_references"])
    assert group["candidate_path_count"] == 12
    assert group["candidate_bound_reached"] is True
    assert assert_object(oversized["possible_references"])[
        "source_coverage_reasons"
    ] == ["source-size-bound"]
    for result in (crowded, oversized):
        assert "possible_attribute_keys" not in result
        assert result["negative_evidence_admissible"] is False


def test_lookup_uses_only_the_key_even_with_a_default(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        'import core\ngetattr(core, "ren" + "der", None)\n'
        'getattr(core, "other", "ren" + "der")\n',
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality(_TARGET, result_mode="dependents")
    keys = assert_records(assert_object(packet["possible_attribute_keys"])["shown"])
    assert [row["line"] for row in keys] == [2]
    assert assert_object(packet["exact_callers"])["shown"] == []


def test_composed_key_requires_current_bytes_on_reused_index(tmp_path: Path) -> None:
    source = f"import core\n{_LOOKUP}\n"
    _write(tmp_path, source)
    with CodeMap(tmp_path) as cm:
        first = cm.structure.locality(_TARGET, result_mode="dependents-context")
        assert "possible_attribute_keys" in first
        (tmp_path / "use.py").write_text(source.replace('"der"', '"dex"'))
        after = cm.structure.locality(
            _TARGET, result_mode="dependents-context", refresh=False
        )
    assert "possible_attribute_keys" not in after
    assert after["negative_evidence_admissible"] is False


@pytest.mark.parametrize("mode", ["dependents", "dependents-context"])
def test_extra_lookup_candidates_cannot_displace_alias_anchors(
    tmp_path: Path, mode: str
) -> None:
    _write(tmp_path, "from core import render as draw\n" + "sink(draw)\n" * 8)
    with CodeMap(tmp_path) as cm:
        before = cm.structure.locality(_TARGET, result_mode=mode)
        for i in range(10):
            (tmp_path / f"decoy{i}.py").write_text(
                'import core\ngetattr(core, "other")\n' + "x = draw\n" * 6
            )
        after = cm.structure.locality(_TARGET, result_mode=mode)
    original = assert_object(before["possible_references"])
    expanded = assert_object(after["possible_references"])
    assert "possible_attribute_keys" not in after
    assert expanded["shown"] == original["shown"]
    assert expanded["unshown_alias_locations"] == original["unshown_alias_locations"]
    assert expanded["other_path_alias_occurrences"] == 53
    assert expanded["source_occurrences_not_examined"] == 7
    assert after["negative_evidence_admissible"] is False
