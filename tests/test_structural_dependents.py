"""One incoming-evidence response is useful without claiming all references."""

from pathlib import Path

import pytest
from contract_assertions import assert_array, assert_object, assert_records

from hashmarks import CodeMap


def _write(root: Path, path: str, source: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(source, encoding="utf-8")


def _fixture(root: Path) -> None:
    _write(root, "pricing.py", "def price(x):\n    return x + 1\n")
    _write(
        root,
        "decoy.py",
        "def price(x):\n    return x - 1\ndef use(): return price(1)\n",
    )
    _write(
        root,
        "usage.py",
        "from pricing import price as adjust\nimport pricing\n"
        "def direct(xs): return adjust(xs[0])\n"
        "def callback(xs): return list(map(adjust, xs))\n"
        'def dynamic(xs): return getattr(pricing, "price")(xs[0])\n'
        'def same_line(xs): return adjust(xs[0]), "price"\n',
    )
    _write(root, "tests/test_usage.py", "from usage import callback\n")


def test_dependents_qualifies_calls_but_not_callback_or_string_mentions(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path)
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("pricing.py::price", result_mode="dependents")
        full = cm.structure.locality("pricing.py::price")
    assert packet["schema"] == "hashmarks.structural-dependents.v1"
    assert packet["negative_evidence_admissible"] is False
    nodes = assert_records(full["nodes"])
    caller_rows = assert_records(assert_object(packet["exact_callers"])["shown"])
    assert caller_rows == nodes[0]["exact_callers"]
    assert {row["source"] for row in caller_rows} == {"direct", "same_line"}
    assert all(row["path"] == "usage.py" for row in caller_rows)
    mentions = assert_object(packet["possible_references"])
    shown = assert_records(mentions["shown"])
    # An aliased callback and a literal getter remain observable independently
    # without becoming calls or proving the runtime value of their names.
    assert any(
        row["line"] == 4 and row.get("import_spelling") == "adjust" for row in shown
    )
    assert any(row["line"] == 5 and row["kind"] == "string-literal" for row in shown)
    assert isinstance(mentions["omitted"], int) and mentions["omitted"] > 0
    tests = assert_records(assert_object(packet["related_tests"])["shown"])
    assert tests == [{"path": "tests/test_usage.py", "basis": ["file-impact"]}]
    assert (
        packet["indexed_call_candidate_bound_complete"]
        == nodes[0]["caller_reference_bound_complete"]
    )


def _renamed_uses(
    cm: CodeMap, target: str
) -> tuple[set[tuple[object, object]], set[tuple[object, object]]]:
    packet = cm.structure.locality(target, result_mode="dependents")
    assert packet["negative_evidence_admissible"] is False
    assert "private.py" not in str(packet)
    exact = assert_records(assert_object(packet["exact_callers"])["shown"])
    mentions = assert_records(assert_object(packet["possible_references"])["shown"])
    return (
        {(r["path"], r["line"]) for r in exact},
        {
            (r["path"], r["line"])
            for r in mentions
            if r.get("import_spelling") == "draw"
        },
    )


@pytest.mark.parametrize("relative", [False, True])
def test_renamed_reexport_retains_callback_and_tracks_the_current_export(
    tmp_path: Path, relative: bool
) -> None:
    prefix = "pkg/" if relative else ""
    dot = "." if relative else ""
    if relative:
        _write(tmp_path, "pkg/__init__.py", "")
    for module in ("core", "decoy"):
        _write(tmp_path, f"{prefix}{module}.py", "def render(x): return x\n")
    use = prefix + "use.py"
    _write(
        tmp_path,
        use,
        f"from {dot}facade import export as draw\n"
        "def caller(x): return draw(x)\ndef callback(xs): return map(draw, xs)\n"
        "def shadow(draw): return draw(1)\ndef local():\n    draw = other\n    return draw(2)\n",
    )
    target = prefix + "core.py::render"
    with CodeMap(tmp_path) as cm:
        for module in ("core", "decoy", "core"):
            _write(
                tmp_path,
                prefix + "facade.py",
                f"from {dot}{module} import render as export\n",
            )
            exact, aliases = _renamed_uses(cm, target)
            if module == "core":
                assert exact == {(use, 2)}
                assert (use, 3) in aliases
            else:
                assert not exact and not aliases


def test_reexport_callback_without_direct_call_respects_reference_and_visibility_bounds(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "core.py", "def render(x): return x\n")
    _write(tmp_path, "facade.py", "from core import render as export\n")
    _write(
        tmp_path,
        "use.py",
        "from facade import export as draw\ndef callback(xs): return map(draw, xs)\n",
    )
    _write(tmp_path, "other.py", "def render(x): return x\n")
    _write(
        tmp_path,
        "private.py",
        "from facade import export as hidden\nregistry.add(hidden)\n",
    )
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern="private.py"\nvisibility="outline"\n',
    )
    with CodeMap(tmp_path) as cm:
        exact, aliases = _renamed_uses(cm, "core.py::render")
        assert not exact and ("use.py", 2) in aliases
        limited = cm.structure.locality(
            "core.py::render", result_mode="dependents", ref_limit_per_symbol=1
        )
        assert limited["indexed_call_candidate_bound_complete"] is False
        assert limited["negative_evidence_admissible"] is False
        assert not any(
            r.get("import_spelling") == "draw"
            for r in assert_records(
                assert_object(limited["possible_references"])["shown"]
            )
        )
        _write(
            tmp_path,
            "facade.py",
            "if choice:\n    from core import render as export\nelse:\n    from other import render as export\n",
        )
        assert _renamed_uses(cm, "core.py::render") == (set(), set())


@pytest.mark.parametrize(
    ("same_spelling", "reason"),
    [(False, "alias-spelling-limit"), (True, "alias-path-limit")],
)
def test_reexport_callback_obeys_existing_source_and_spelling_limits(
    tmp_path: Path, same_spelling: bool, reason: str
) -> None:
    _write(tmp_path, "core.py", "def render(x): return x\n")
    _write(tmp_path, "facade.py", "from core import render as export\n")
    for idx in range(14):
        spelling = "draw" if same_spelling else f"draw{idx}"
        _write(
            tmp_path,
            f"use{idx:02d}.py",
            f"from facade import export as {spelling}\ndef callback(xs): return map({spelling}, xs)\n",
        )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("core.py::render", result_mode="dependents")
    group = assert_object(packet["possible_references"])
    assert group["alias_gaps"] == [reason]
    assert group["candidate_path_count"] == (12 if same_spelling else 8)
    if same_spelling:
        assert group["candidate_bound_reached"] is True
    assert not assert_records(assert_object(packet["exact_callers"])["shown"])
    assert packet["negative_evidence_admissible"] is False


def test_same_line_string_is_not_discarded_as_confirmed_call(tmp_path: Path) -> None:
    _write(tmp_path, "pricing.py", "def price(x): return x\n")
    _write(
        tmp_path,
        "use.py",
        'from pricing import price as adjust\ndef f(): return adjust(1), "price"\n',
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("pricing.py::price", result_mode="dependents")
    shown = assert_records(assert_object(packet["possible_references"])["shown"])
    assert any(
        row["path"] == "use.py"
        and row["line"] == 2
        and row["kind"] == "string-literal"
        and row["location_relation"] == "shares-confirmed-call-line"
        for row in shown
    )


def test_literal_scope_is_bounded_and_no_negative_claim(tmp_path: Path) -> None:
    _write(tmp_path, "pricing.py", "def price(x): return x\n")
    for idx in range(20):
        _write(tmp_path, f"note{idx:02d}.txt", "price\n" * 100)
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality(
            "pricing.py::price", result_mode="dependents", ref_limit_per_symbol=1
        )
    mentions = assert_object(packet["possible_references"])
    assert mentions["candidate_bound_reached"] is True
    assert (
        isinstance(mentions["candidate_path_count"], int)
        and mentions["candidate_path_count"] <= 12
    )
    assert (
        isinstance(mentions["source_occurrences_not_examined"], int)
        and mentions["source_occurrences_not_examined"] > 0
    )
    assert packet["negative_evidence_admissible"] is False
    assert len(assert_records(mentions["shown"])) <= 4


def test_alias_reroute_drops_unrelated_import_spelling(tmp_path: Path) -> None:
    _fixture(tmp_path)
    with CodeMap(tmp_path) as cm:
        before = cm.structure.locality("pricing.py::price", result_mode="dependents")
        use = tmp_path / "usage.py"
        use.write_text(
            use.read_text().replace("from pricing import", "from decoy import")
        )
        after = cm.structure.locality("pricing.py::price", result_mode="dependents")
    assert before["evidence_identity"] != after["evidence_identity"]
    assert not assert_records(assert_object(after["exact_callers"])["shown"])
    shown = assert_records(assert_object(after["possible_references"])["shown"])
    assert not any(row.get("import_spelling") == "adjust" for row in shown)
    assert any(row["kind"] == "string-literal" and row["line"] == 5 for row in shown)


def test_dependents_rejects_unknown_mode_and_does_not_change_default(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path)
    with CodeMap(tmp_path) as cm:
        with pytest.raises(ValueError, match="result_mode"):
            cm.structure.locality("pricing.py::price", result_mode="unknown")
        assert (
            cm.structure.locality("pricing.py::price")["schema"]
            == "hashmarks.structural-locality.v1"
        )


def test_denied_or_outline_only_members_do_not_leak_mentions(tmp_path: Path) -> None:
    _write(tmp_path, "pricing.py", "def price(x): return x\n")
    for path in ("protected.py", "outline.py"):
        _write(tmp_path, path, 'def secret(): return "price"\n')
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern="protected.py"\nvisibility="deny"\n[[rule]]\npattern="outline.py"\nvisibility="outline"\n',
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("pricing.py::price", result_mode="dependents")
    shown = assert_records(assert_object(packet["possible_references"])["shown"])
    assert not any(row["path"] in ("protected.py", "outline.py") for row in shown)
    assert packet["negative_evidence_admissible"] is False


def test_too_short_name_is_not_negative_evidence(tmp_path: Path) -> None:
    _write(tmp_path, "pricing.py", "def f(x): return x\n")
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("pricing.py::f", result_mode="dependents")
    assert (
        assert_object(packet["possible_references"])["scope"]
        == "unsupported-name-nomination"
    )
    assert packet["negative_evidence_admissible"] is False


def test_caller_preview_keeps_an_imported_caller_among_local_calls(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "core.py",
        "def render(x): return x\n"
        + "".join(f"def local{i}(): return render({i})\n" for i in range(5)),
    )
    _write(
        tmp_path,
        "view.py",
        "from core import render as draw\ndef show(): return draw(1)\n",
    )
    target = "core.py::render"
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality(target, result_mode="dependents")
        full = cm.structure.locality(target, max_depth=0)
        limited = cm.structure.locality(
            target, result_mode="dependents", ref_limit_per_symbol=1
        )
    callers = assert_records(assert_records(full["nodes"])[0]["exact_callers"])
    assert len(callers) == 6 and callers[-1]["source"] == "show"
    group = assert_object(packet["exact_callers"])
    assert group["shown"] == [*callers[:3], callers[-1]]
    assert group["omitted"] == 2
    assert group["omitted_from_other_files"] == 0
    assert packet["negative_evidence_admissible"] is False
    assert limited["indexed_call_candidate_bound_complete"] is False
    assert "reference-limit" in assert_array(limited["caller_bound_reasons"])
    assert limited["negative_evidence_admissible"] is False


def test_caller_preview_separates_unresolved_rows_and_counts_hidden_rows(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "core.py", "def render(x): return x\n")
    for path in ("a.py", "b.py"):
        _write(
            tmp_path,
            path,
            "from core import render\nrender = other\n"
            + "".join(f"def use{i}(): return render({i})\n" for i in range(5)),
        )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("core.py::render", result_mode="dependents")
    assert assert_object(packet["exact_callers"]) == {"shown": [], "omitted": 0}
    candidates = assert_object(packet["unresolved_caller_candidates"])
    shown = assert_records(candidates["shown"])
    assert len(shown) == 4
    assert {row["path"] for row in shown} == {"a.py", "b.py"}
    assert candidates["omitted"] == candidates["omitted_from_other_files"] == 6
    assert all("candidate_search" in row for row in shown)
    assert packet["negative_evidence_admissible"] is False


def test_caller_preview_counts_mixed_omissions_beyond_four_files(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "a.py",
        "def render(x): return x\n"
        + "".join(f"def local{i}(): return render({i})\n" for i in range(4)),
    )
    for path in ("b.py", "c.py", "d.py", "e.py"):
        _write(tmp_path, path, "from a import render\ndef show(): return render(0)\n")
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("a.py::render", result_mode="dependents")
    callers = assert_object(packet["exact_callers"])
    assert [row["path"] for row in assert_records(callers["shown"])] == [
        "a.py",
        "b.py",
        "c.py",
        "d.py",
    ]
    assert callers["omitted"] == 4
    assert callers["omitted_from_other_files"] == 1


def test_crowded_local_name_mentions_keep_external_possible_reference(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "a_core.py",
        "def render(x): return x\n"
        + "\n".join(f"def local{i}(): return render({i})" for i in range(300))
        + "\n",
    )
    _write(
        tmp_path,
        "z_dynamic.py",
        'import a_core\ndef dynamic(x): return getattr(a_core, "render")(x)\n',
    )
    _write(
        tmp_path, "z_callback.py", "from a_core import render\ncallbacks = [render]\n"
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("a_core.py::render", result_mode="dependents")
    mentions = assert_object(packet["possible_references"])
    shown = assert_records(mentions["shown"])
    assert mentions["candidate_bound_reached"] is True
    assert mentions["candidate_path_count"] == 3
    assert any(
        row["path"] == "z_dynamic.py" and row["kind"] == "string-literal"
        for row in shown
    )
    assert any(row["path"] == "z_callback.py" and row["line"] == 2 for row in shown)
    assert packet["negative_evidence_admissible"] is False
    assert not any(
        row["path"] in {"z_dynamic.py", "z_callback.py"}
        for row in assert_records(assert_object(packet["exact_callers"])["shown"])
    )


def test_occurrence_bound_does_not_hide_late_external_string(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "a_core.py",
        "def render(x): return x\nvalue = [" + ",".join(["render"] * 100) + "]\n",
    )
    _write(
        tmp_path,
        "z_dynamic.py",
        'import a_core\ndef dynamic(x): return getattr(a_core, "render")(x)\n',
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("a_core.py::render", result_mode="dependents")
        brief = cm.structure.locality("a_core.py::render", result_mode="member-brief")
    mentions = assert_object(packet["possible_references"])
    assert mentions["candidate_bound_reached"] is False
    assert mentions["candidate_path_count"] == 2
    omitted = mentions["source_occurrences_not_examined"]
    assert isinstance(omitted, int) and omitted > 0
    assert any(
        row["path"] == "z_dynamic.py" and row["kind"] == "string-literal"
        for row in assert_records(mentions["shown"])
    )
    assert any(
        row["path"] == "z_dynamic.py" and row["kind"] == "string-literal"
        for row in assert_records(assert_object(brief["possible_references"])["shown"])
    )


def test_file_nomination_overflow_is_source_only_and_bounded(tmp_path: Path) -> None:
    _write(tmp_path, "a_core.py", "def render(x): return x\n" + "# render\n" * 300)
    for i in range(15):
        _write(tmp_path, f"b_hidden{i:02d}.py", "def f(): return 'render'\n")
    for i in range(14):
        _write(tmp_path, f"z_visible{i:02d}.py", "def f(): return 'render'\n")
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern="b_hidden*.py"\nvisibility="outline"\n',
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality("a_core.py::render", result_mode="dependents")
        paths = cm.store.lexical_file_candidates(["render"], limit=13, source_only=True)
    mentions = assert_object(packet["possible_references"])
    assert mentions["candidate_bound_reached"] is True
    assert mentions["candidate_path_count"] == 12
    assert (
        mentions["candidate_path_nomination"]
        == "source-visible-file-matches-after-line-bound"
    )
    assert len(paths) == 13
    assert all(row["path"].startswith(("a_core", "z_visible")) for row in paths)
    assert any(
        str(row["path"]).startswith("z_visible")
        for row in assert_records(mentions["shown"])
    )
    assert all(
        not str(row["path"]).startswith("b_hidden")
        for row in assert_records(mentions["shown"])
    )


def test_unqualified_member_call_paths_outrank_crowded_name_mentions(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "core.py", "class Engine:\n    def render(self, x): return x\n")
    for idx in range(16):
        _write(tmp_path, f"a_note{idx:02d}.md", "render\n")
    _write(
        tmp_path, "z_api.py", "def public(engine, value): return engine.render(value)\n"
    )
    _write(
        tmp_path,
        "z_cli.py",
        "def command(engine, value): return engine.render(value)\n",
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality(
            "core.py::Engine.render", result_mode="dependents"
        )
    callers = assert_object(packet["exact_callers"])
    assert callers["shown"] == []
    mentions = assert_object(packet["possible_references"])
    assert mentions["candidate_bound_reached"] is True
    path_count = mentions["candidate_path_count"]
    assert isinstance(path_count, int) and path_count <= 12
    shown = assert_records(mentions["shown"])
    assert {
        row["path"]
        for row in shown
        if row.get("location_relation") == "shares-indexed-call-candidate-line"
    } == {"z_api.py", "z_cli.py"}
    assert packet["negative_evidence_admissible"] is False


def test_unqualified_member_nomination_preserves_visibility_and_independent_literals(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "core.py", "class Engine:\n    def render(self, x): return x\n")
    for idx in range(16):
        _write(tmp_path, f"a_note{idx:02d}.md", "'render'\n")
    _write(
        tmp_path,
        "b_denied.py",
        "def forbidden(engine, value): return engine.render(value)\n",
    )
    _write(
        tmp_path,
        "c_outline.py",
        "def forbidden(engine, value): return engine.render(value)\n",
    )
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern="b_denied.py"\nvisibility="deny"\n[[rule]]\npattern="c_outline.py"\nvisibility="outline"\n',
    )
    _write(
        tmp_path, "z_api.py", "def public(engine, value): return engine.render(value)\n"
    )
    _write(
        tmp_path,
        "z_cli.py",
        "def command(engine, value): return engine.render(value)\n",
    )
    _write(
        tmp_path,
        "z_decoy.py",
        "class Different:\n    def render(self,x): return x+1\ndef use(other, x): return other.render(x)\n",
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality(
            "core.py::Engine.render", result_mode="dependents"
        )
        (tmp_path / "z_api.py").write_text(
            "def public(engine, value): return 'render'\n", encoding="utf-8"
        )
        after = cm.structure.locality(
            "core.py::Engine.render", result_mode="dependents"
        )
    shown = assert_records(assert_object(packet["possible_references"])["shown"])
    assert all(row["path"] not in {"b_denied.py", "c_outline.py"} for row in shown)
    assert any(
        row["path"] == "z_decoy.py"
        and row.get("location_relation") == "shares-indexed-call-candidate-line"
        for row in shown
    )
    assert any(row["kind"] == "unknown" for row in shown)
    assert assert_records(assert_object(packet["exact_callers"])["shown"]) == []
    after_shown = assert_records(assert_object(after["possible_references"])["shown"])
    assert not any(
        row["path"] == "z_api.py"
        and row.get("location_relation") == "shares-indexed-call-candidate-line"
        for row in after_shown
    )
    assert after["negative_evidence_admissible"] is False


def test_dependents_context_surfaces_unqualified_call_source_without_extra_reads(
    tmp_path: Path,
) -> None:
    from unittest.mock import patch

    _write(tmp_path, "core.py", "class Engine:\n    def render(self, x): return x\n")
    for idx in range(16):
        _write(tmp_path, f"a_note{idx:02d}.md", "render\n")
    _write(
        tmp_path,
        "z_api.py",
        "def public(engine, value):\n    return engine.render(\n        value,\n    )\n",
    )
    _write(
        tmp_path,
        "z_cli.py",
        "def command(engine, value): return engine.render(value)\n",
    )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        default = cm.structure.locality(
            "core.py::Engine.render", result_mode="dependents"
        )
        with patch.object(cm.source, "member", wraps=cm.source.member) as reads:
            result = cm.structure.locality(
                "core.py::Engine.render", result_mode="dependents-context"
            )
        for path in ("z_api.py", "z_cli.py"):
            byte_reads = [
                call
                for call in reads.call_args_list
                if call.args == (path,) and call.kwargs.get("include_bytes")
            ]
            assert len(byte_reads) == 1
        canonical = cm.source.observe("z_api.py", lines=[2, 3], anchor_context_lines=1)
    old = assert_records(assert_object(default["possible_references"])["shown"])
    new = assert_records(assert_object(result["possible_references"])["shown"])
    assert all("line_context" not in row for row in old)
    api = next(row for row in new if row["path"] == "z_api.py")
    assert api["location_relation"] == "shares-indexed-call-candidate-line"
    assert (
        assert_object(api["line_context"])["member_revision"]
        == assert_object(canonical["member"])["member_revision"]
    )
    assert [
        (row["line"], row["text"])
        for row in assert_records(assert_object(api["line_context"])["lines"])
    ] == [(2, "    return engine.render("), (3, "        value,")]
    cli = next(row for row in new if row["path"] == "z_cli.py")
    assert len(assert_records(assert_object(cli["line_context"])["lines"])) == 1
    assert result["negative_evidence_admissible"] is False
    assert assert_records(assert_object(result["exact_callers"])["shown"]) == []


def test_dependents_context_independent_literals_keep_truncation_and_no_exact_binding(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "core.py", "def render(x): return x\n")
    _write(
        tmp_path,
        "dynamic.py",
        'import core\ndef dynamic(x): return getattr(core, "render")('
        + "'"
        + "v" * 450
        + "'"
        + ")\n",
    )
    _write(
        tmp_path, "direct.py", "from core import render\ndef use(): return render(1)\n"
    )
    _write(tmp_path, "hidden.py", 'def secret(): return "render"\n')
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern="hidden.py"\nvisibility="outline"\n',
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality(
            "core.py::render", result_mode="dependents-context"
        )
    group = assert_object(packet["possible_references"])
    shown = assert_records(group["shown"])
    dynamic = next(
        row
        for row in shown
        if row["path"] == "dynamic.py" and row["kind"] == "string-literal"
    )
    line = assert_records(assert_object(dynamic["line_context"])["lines"])[0]
    assert line["line"] == 2 and line["truncated_right"] is True
    assert 'getattr(core, "render")' in str(line["text"])
    assert all(row["path"] != "hidden.py" for row in shown)
    assert all(
        "line_context" not in row
        for row in shown
        if row.get("location_relation")
        in {"shares-confirmed-call-line", "shares-target-declaration-line"}
    )
    assert packet["negative_evidence_admissible"] is False


def test_unshown_source_observed_call_candidate_path_is_not_lost(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "core.py", "class Engine:\n    def render(self, x): return x\n")
    for idx in range(16):
        _write(tmp_path, f"a_note{idx:02d}.md", "render\n")
    _write(
        tmp_path,
        "a_dynamic.py",
        'def dynamic(engine, x): return getattr(engine, "render")(x)\n',
    )
    for idx in range(4):
        _write(
            tmp_path,
            f"z_entry{idx}.py",
            "def public(engine, value): return engine.render(value)\n",
        )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality(
            "core.py::Engine.render", result_mode="dependents"
        )
        brief = cm.structure.locality(
            "core.py::Engine.render", result_mode="member-brief"
        )
        _write(tmp_path, "z_entry3.py", "def public(engine, value): return 'render'\n")
        after = cm.structure.locality(
            "core.py::Engine.render", result_mode="dependents"
        )
    group = assert_object(packet["possible_references"])
    shown = assert_records(group["shown"])
    assert any(
        row["path"] == "a_dynamic.py" and row["kind"] == "string-literal"
        for row in shown
    )
    candidate_paths = {
        row["path"]
        for row in shown
        if row.get("location_relation") == "shares-indexed-call-candidate-line"
    }
    omitted = assert_records(group["unshown_call_candidate_locations"])
    candidate_paths.update(row["path"] for row in omitted)
    assert candidate_paths == {f"z_entry{idx}.py" for idx in range(4)}
    assert all(row["line"] == 1 for row in omitted)
    assert assert_records(assert_object(packet["exact_callers"])["shown"]) == []
    assert packet["negative_evidence_admissible"] is False

    brief_group = assert_object(brief["possible_references"])
    brief_paths = {
        row["path"]
        for row in assert_records(brief_group["shown"])
        if row.get("location_relation") == "shares-indexed-call-candidate-line"
    }
    brief_paths.update(
        row["path"]
        for row in assert_records(brief_group["unshown_call_candidate_locations"])
    )
    assert brief_paths == candidate_paths
    after_group = assert_object(after["possible_references"])
    after_paths = {
        row["path"]
        for row in assert_records(after_group["shown"])
        if row.get("location_relation") == "shares-indexed-call-candidate-line"
    }
    after_paths.update(
        row["path"]
        for row in assert_records(
            after_group.get("unshown_call_candidate_locations", [])
        )
    )
    assert after_paths == candidate_paths - {"z_entry3.py"}


def test_local_exact_method_caller_does_not_hide_external_unqualified_candidates(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "core.py",
        "class Engine:\n    def render(self, x): return x\n    def wrapper(self,x): return self.render(x)\n",
    )
    for idx in range(16):
        _write(tmp_path, f"a_note{idx:02d}.md", "render\n")
    _write(
        tmp_path, "z_api.py", "def public(engine, value): return engine.render(value)\n"
    )
    _write(
        tmp_path,
        "z_cli.py",
        "def command(engine, value): return engine.render(value)\n",
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality(
            "core.py::Engine.render", result_mode="dependents"
        )
    exact = assert_records(assert_object(packet["exact_callers"])["shown"])
    assert [row["path"] for row in exact] == ["core.py"]
    group = assert_object(packet["possible_references"])
    shown = assert_records(group["shown"])
    assert {
        row["path"]
        for row in shown
        if row.get("location_relation") == "shares-indexed-call-candidate-line"
    } == {"z_api.py", "z_cli.py"}
    assert packet["negative_evidence_admissible"] is False


def test_external_method_candidate_line_survives_dense_local_literal_prefix(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "core.py",
        "class Engine:\n    def render(self, x): return x\n    def wrapper(self,x): return self.render(x)\n",
    )
    for idx in range(16):
        _write(tmp_path, f"a_note{idx:02d}.md", "render\n")
    _write(
        tmp_path,
        "z_api.py",
        "# render\n" * 100 + "def public(engine, value): return engine.render(value)\n",
    )
    _write(
        tmp_path,
        "z_cli.py",
        "# render\n" * 100
        + "def command(engine, value): return engine.render(value)\n",
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality(
            "core.py::Engine.render", result_mode="dependents"
        )
    group = assert_object(packet["possible_references"])
    shown = assert_records(group["shown"])
    assert {
        (row["path"], row["line"])
        for row in shown
        if row.get("location_relation") == "shares-indexed-call-candidate-line"
    } == {("z_api.py", 101), ("z_cli.py", 101)}
    omitted = group["source_occurrences_not_examined"]
    assert isinstance(omitted, int) and omitted > 0
    assert packet["negative_evidence_admissible"] is False


def test_member_brief_clipped_local_exact_callers_keep_external_locator_without_source_tests_cost(
    tmp_path: Path,
) -> None:
    from unittest.mock import patch

    _write(
        tmp_path,
        "core.py",
        "class Engine:\n    def render(self, x): return x\n    def wrapper(self,x):\n"
        + "".join("        self.render(x)\n" for _ in range(40)),
    )
    for idx in range(16):
        _write(tmp_path, f"b_note{idx:02d}.md", "render\n")
    _write(
        tmp_path, "a_api.py", "def public(engine,value): return engine.render(value)\n"
    )
    _write(
        tmp_path, "a_cli.py", "def command(engine,value): return engine.render(value)\n"
    )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        brief = cm.structure.locality(
            "core.py::Engine.render", result_mode="member-brief"
        )
        with patch.object(cm.source, "member", wraps=cm.source.member) as reads:
            focus = cm.structure.locality(
                "core.py::Engine.render", result_mode="source-tests"
            )
        assert not any(
            c.args
            and c.args[0] in {"a_api.py", "a_cli.py"}
            and c.kwargs.get("include_bytes")
            for c in reads.call_args_list
        )
    assert brief["caller_reference_bound_complete"] is False
    exact = assert_records(assert_object(brief["exact_callers"])["shown"])
    assert exact and all(row["path"] == "core.py" for row in exact)
    group = assert_object(brief["possible_references"])
    shown = assert_records(group["shown"])
    paths = {
        row["path"]
        for row in shown
        if row.get("location_relation") == "shares-indexed-call-candidate-line"
    }
    paths.update(
        row["path"]
        for row in assert_records(group.get("unshown_call_candidate_locations", []))
    )
    assert paths == {"a_api.py", "a_cli.py"}
    assert all(
        "context_excerpt" not in row and "line_context" not in row for row in shown
    )
    assert "possible_references" not in focus
    assert focus["target_source_identity"] == brief["target_source_identity"]
    assert focus["source_evidence_identity"] != brief["source_evidence_identity"]
    assert (
        assert_object(focus["definition"])["member_revision"]
        == assert_object(brief["definition"])["member_revision"]
    )
    assert brief["negative_evidence_admissible"] is False


def test_member_brief_clipped_local_only_method_does_not_scan_literals_without_external_sites(
    tmp_path: Path,
) -> None:
    from unittest.mock import patch

    _write(
        tmp_path,
        "core.py",
        "class Engine:\n    def render(self, x): return x\n    def wrapper(self,x):\n"
        + "".join("        self.render(x)\n" for _ in range(40)),
    )
    for idx in range(16):
        _write(tmp_path, f"note{idx:02d}.md", "render\n")
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        with patch.object(
            cm.source, "scoped_literals", wraps=cm.source.scoped_literals
        ) as scan:
            brief = cm.structure.locality(
                "core.py::Engine.render", result_mode="member-brief"
            )
        scan.assert_not_called()
    assert brief["caller_reference_bound_complete"] is False
    assert "possible_references" not in brief


def test_indexed_method_call_candidate_prefers_the_dotted_source_spelling(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path, "core.py", "class Engine:\n    def member(self, path): return path\n"
    )
    for idx in range(16):
        _write(tmp_path, f"a_note{idx:02d}.md", "member\n")
    line = '    member, raw = source.member(path), "source.member("\n'
    _write(tmp_path, "z_api.py", "def use(source,path):\n" + line)
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality(
            "core.py::Engine.member", result_mode="dependents"
        )
    shown = assert_records(assert_object(packet["possible_references"])["shown"])
    candidate = next(
        row
        for row in shown
        if row.get("location_relation") == "shares-indexed-call-candidate-line"
    )
    assert candidate["source_spelling"] == "dotted-call-spelling"
    assert candidate["column"] == line.index(".member(") + 2
    assert candidate["line"] == 2
    assert any(
        row["kind"] == "string-literal" and "source_spelling" not in row
        for row in shown
    )
    assert assert_records(assert_object(packet["exact_callers"])["shown"]) == []
    assert packet["negative_evidence_admissible"] is False
