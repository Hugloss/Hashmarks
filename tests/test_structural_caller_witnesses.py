"""Grouped native caller evidence uses existing bounded source authority."""

from pathlib import Path
from unittest.mock import patch

from contract_assertions import (
    assert_array,
    assert_integer,
    assert_object,
    assert_records,
    assert_text,
)

from hashmarks import CodeMap
from hashmarks.codemap.structural_caller_witnesses import grouped_caller_witnesses


def _write(root: Path, path: str, text: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def _mixed(root: Path) -> None:
    _write(
        root,
        "core.py",
        "class Engine:\n    def render(self, x): return x\n    def show(self, x): return self.render(x)\n",
    )
    _write(
        root,
        "a_dynamic.py",
        'def run(engine, x): return getattr(engine, "render")(x)\n',
    )
    for index in range(16):
        _write(root, f"a_note{index:02}.md", "render\n")
    for index in range(4):
        _write(
            root,
            f"z_entry{index:03}.py",
            "def run(engine, value): return engine.render(value)\n",
        )


def test_grouped_source_witnesses_surface_local_and_unshown_candidates(
    tmp_path: Path,
) -> None:
    _mixed(tmp_path)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        with patch.object(cm.source, "member", wraps=cm.source.member) as reads:
            result = cm.structure.locality(
                "core.py::Engine.render", result_mode="dependents-witnesses"
            )
        for path in [
            "a_dynamic.py",
            "core.py",
            *[f"z_entry{i:03}.py" for i in range(4)],
        ]:
            observed = [
                call
                for call in reads.call_args_list
                if call.args == (path,) and call.kwargs.get("include_bytes")
            ]
            assert len(observed) == 1, (path, observed)
        revisions = {
            path: group["member_revision"]
            for group in assert_records(result["member_revisions"])
            for path in map(assert_text, assert_array(group["paths"]))
        }
        for path, revision in revisions.items():
            member = cm.source.observe(path)["member"]
            assert assert_object(member)["member_revision"] == revision
    assert result["schema"] == "hashmarks.structural-dependents-witnesses.v1"
    exact = assert_records(result["exact_callers"])
    assert [(row["path"], row["line"], row["text"]) for row in exact] == [
        ("core.py", 3, "    def show(self, x): return self.render(x)")
    ]
    candidates = assert_records(result["possible_call_references"])
    assert [(row["path"], row["line"], row["text"]) for row in candidates] == [
        (f"z_entry{i:03}.py", 1, "def run(engine, value): return engine.render(value)")
        for i in range(4)
    ]
    assert all(row["source_spelling"] == "dotted-call-spelling" for row in candidates)
    literals = assert_records(result["string_literal_mentions"])
    assert [(row["path"], row["line"], row["text"]) for row in literals] == [
        ("a_dynamic.py", 1, 'def run(engine, x): return getattr(engine, "render")(x)')
    ]
    assert result["negative_evidence_admissible"] is False
    assert assert_object(result["reference_scope"])["candidate_bound_reached"] is True


def test_grouped_witnesses_reobserve_edit_and_retain_unknown_receiver(
    tmp_path: Path,
) -> None:
    _mixed(tmp_path)
    with CodeMap(tmp_path) as cm:
        before = cm.structure.locality(
            "core.py::Engine.render", result_mode="dependents-witnesses"
        )
        _write(tmp_path, "z_entry003.py", 'def run(engine, value): return "render"\n')
        after = cm.structure.locality(
            "core.py::Engine.render", result_mode="dependents-witnesses"
        )
    assert before["evidence_identity"] != after["evidence_identity"]
    assert not any(
        row["path"] == "z_entry003.py"
        for row in assert_records(after["possible_call_references"])
    )
    assert after["negative_evidence_admissible"] is False


def test_grouped_witnesses_bound_physical_lines_and_disclose_omissions(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "core.py", "def render(x): return x\n")
    for index in range(12):
        _write(
            tmp_path,
            f"caller{index:02}.py",
            "from core import render\ndef use(x): return render(x)\n",
        )
    with CodeMap(tmp_path) as cm:
        result = cm.structure.locality(
            "core.py::render", result_mode="dependents-witnesses"
        )
    exact = assert_records(result["exact_callers"])
    assert 1 <= len(exact) <= 8
    assert (
        assert_integer(assert_object(result["omitted_locations"])["exact_callers"]) > 0
    )
    assert result["negative_evidence_admissible"] is False


def test_grouped_witnesses_denied_outline_not_read_and_long_line_marked(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "core.py", "def render(x): return x\n")
    _write(
        tmp_path,
        "long.py",
        'from core import render\ndef use(x): return render("' + "v" * 450 + '")\n',
    )
    _write(
        tmp_path,
        "hidden.py",
        'from core import render\ndef use(x): return render("PRIVATE_SENTINEL")\n',
    )
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern="hidden.py"\nvisibility="outline"\n',
    )
    with CodeMap(tmp_path) as cm:
        result = cm.structure.locality(
            "core.py::render", result_mode="dependents-witnesses"
        )
    exact = assert_records(result["exact_callers"])
    long = next(row for row in exact if row["path"] == "long.py")
    assert long["truncated_right"] is True
    assert "PRIVATE_SENTINEL" not in repr(result)
    assert result["negative_evidence_admissible"] is False


def test_grouped_witnesses_reject_incompatible_line_basis(tmp_path: Path) -> None:
    _write(tmp_path, "core.py", "def render(x): return x\n")
    (tmp_path / "mixed.py").write_bytes(
        b"from core import render\rdef use(x): return render(x)\n"
    )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        # A caller position is an existing relationship fact, even if its
        # physical Source line basis cannot be safely aligned.
        with cm.reads.session():
            got = grouped_caller_witnesses(
                cm.source,
                {"possible_references": {}, "related_tests": {}, "test_basis": "test"},
                target_path="core.py",
                exact=[
                    {
                        "path": "mixed.py",
                        "line": 2,
                        "source": "use",
                        "confidence": "static-name",
                    }
                ],
                unresolved=[],
            )
    row = assert_records(got["exact_callers"])[0]
    assert row["witness_state"] == "unavailable"
    assert row["reason"] == "incompatible-witness-line-basis"
    assert "text" not in row


def test_readable_witness_projection_keeps_groups_bounds_and_no_reads(
    tmp_path: Path,
) -> None:
    from hashmarks.caller_witness_text import caller_witness_text

    _mixed(tmp_path)
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality(
            "core.py::Engine.render", result_mode="dependents-witnesses"
        )
    native = repr(packet)
    with patch.object(Path, "read_bytes", side_effect=AssertionError("no source read")):
        text = caller_witness_text(packet)
    assert repr(packet) == native
    assert "Exact static caller lines" in text
    assert "Possible indexed call lines (receiver binding unknown)" in text
    assert (
        "String-literal name mentions (may be reflective lookup or inert text)" in text
    )
    assert (
        'Caller "Engine.show" at line 3 in "core.py":' in text
        and "self.render(x)" in text
    )
    assert "[same member]" in text
    for i in range(4):
        assert f'"z_entry{i:03}.py":1:' in text
    assert '"a_dynamic.py":1:' in text
    assert "negative evidence not admissible" in text
    assert "candidate_bound_reached" in text
    assert str(packet["evidence_identity"]) in text


def test_readable_witness_projection_does_not_hide_unavailable_and_truncated_lines(
    tmp_path: Path,
) -> None:
    from hashmarks.caller_witness_text import caller_witness_text

    _write(tmp_path, "core.py", "def render(x): return x\n")
    _write(
        tmp_path,
        "caller.py",
        'from core import render\ndef use(x): return render("' + "v" * 450 + '")\n',
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality(
            "core.py::render", result_mode="dependents-witnesses"
        )
    text = caller_witness_text(packet)
    assert "[truncated]" in text
    row = assert_records(packet["exact_callers"])[0]
    row.pop("text")
    row["witness_state"] = "unavailable"
    row["reason"] = "index-source-unavailable"
    assert "[source unavailable:" in caller_witness_text(packet)


def test_grouped_witnesses_prioritize_bounded_code_suffix_without_claiming_completeness(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "core.py",
        "class Warehouse:\n    def pack(self, x): return x\n    def send(self, x): return self.pack(x)\n",
    )
    for idx in range(16):
        _write(tmp_path, f"a_note{idx:02}.md", "pack\n")
    _write(tmp_path, "b_worker.py", "def use(store, x): return store.pack(x)\n")
    _write(
        tmp_path,
        "z_reflect.py",
        'def dispatch(store, x): return getattr(store, "pack")(x)\n',
    )
    with CodeMap(tmp_path) as cm:
        baseline = cm.structure.locality(
            "core.py::Warehouse.pack", result_mode="dependents-context"
        )
        packet = cm.structure.locality(
            "core.py::Warehouse.pack", result_mode="dependents-witnesses"
        )
    native = assert_object(baseline["possible_references"])
    assert not any(
        row["path"] == "z_reflect.py" for row in assert_records(native["shown"])
    )
    assert any(
        row["path"] == "z_reflect.py"
        and 'getattr(store, "pack")' in assert_text(row["text"])
        for row in assert_records(packet["string_literal_mentions"])
    )
    scope = assert_object(packet["reference_scope"])
    assert scope["source_path_order"] == "same-suffix-candidates-first"
    assert scope["candidate_bound_reached"] is True
    assert packet["negative_evidence_admissible"] is False


def test_dense_member_block_reuses_exact_source_and_retains_group_and_bounds(
    tmp_path: Path,
) -> None:
    from hashmarks.caller_witness_text import caller_witness_text

    _write(tmp_path, "core.py", "def render(x): return x\n")
    content = (
        "import core\nfrom core import render as draw\n"
        "def direct(x): return draw(x)\n"
        "def callback(xs): return map(draw, xs)\n"
        "def register(registry): registry.add(draw)\n"
        "def supply(provider): return provider(factory=draw)\n"
        "@draw\ndef wrapped(): pass\n"
        'def literal(x): return getattr(core, "render")(x)\n'
        "def dynamic(x, key): return getattr(core, key)(x)\n"
        'label = "render"\n# draw(1)\ndef shadow(draw):\n    return draw(2)\n'
    )
    _write(tmp_path, "use.py", content)
    with CodeMap(tmp_path) as cm:
        with patch.object(cm.source, "member", wraps=cm.source.member) as reads:
            result = cm.structure.locality(
                "core.py::render", result_mode="dependents-witnesses"
            )
        assert (
            len(
                [
                    call
                    for call in reads.call_args_list
                    if call.args == ("use.py",) and call.kwargs.get("include_bytes")
                ]
            )
            == 1
        )
        canonical = assert_object(cm.source.observe("use.py")["member"])
    (block,) = assert_records(result["source_member_blocks"])
    assert block["path"] == "use.py" and block["content"] == content
    assert block["physical_lines"] == 14
    assert any(
        "use.py" in assert_array(group["paths"])
        and group["member_revision"] == canonical["member_revision"]
        for group in assert_records(result["member_revisions"])
    )
    for key in ("exact_callers", "other_name_mentions", "string_literal_mentions"):
        for row in assert_records(result[key]):
            assert row["source_block"] is True and "text" not in row
    assert result["negative_evidence_admissible"] is False
    assert result["omitted_locations"]
    plain = caller_witness_text(result)
    assert 'Complete selected member "use.py"' in plain
    assert '10: "def dynamic(x, key): return getattr(core, key)(x)"' in plain
    assert "source unavailable" not in plain
    assert "negative evidence not admissible" in plain


def test_dense_display_keeps_member_byte_and_physical_line_bounds(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "core.py", "def render(x): return x\n")
    content = (
        "from core import render\n"
        + "\n".join(f"def call_{idx}(x): return render(x)" for idx in range(5))
        + "\n"
        + "# padding\n" * 25
    )
    _write(tmp_path, "long_member.py", content)
    with CodeMap(tmp_path) as cm:
        packet = cm.structure.locality(
            "core.py::render", result_mode="dependents-witnesses"
        )
    assert "source_member_blocks" not in packet
    assert all("text" in row for row in assert_records(packet["exact_callers"]))
    assert packet["negative_evidence_admissible"] is False


def test_unknown_same_suffix_source_mention_is_not_silently_discarded() -> None:
    from hashmarks.codemap.structural_caller_witnesses import _reference_locations

    groups, suppressed = _reference_locations(
        {
            "shown": [
                {
                    "path": "src/other.js",
                    "line": 2,
                    "kind": "unknown",
                    "enclosing_symbol": None,
                },
                {
                    "path": "README.md",
                    "line": 3,
                    "kind": "unknown",
                    "enclosing_symbol": None,
                },
            ]
        },
        "src/owner.js",
    )
    assert groups["other_name_mentions"] == [
        {"path": "src/other.js", "line": 2, "kind": "unknown"}
    ]
    assert suppressed == 1
