"""One exact member response preserves direct source and structural facts."""

from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks.cli import main
from hashmarks.codemap import CodeMap
from hashmarks.codemap.structural_locality import RepositoryStructure
from hashmarks.evidence_presentation import FORMATS
from hashmarks.evidence_presentation_response import presentation_response

if TYPE_CHECKING:
    from pathlib import Path

_TARGET = "src/core.py::calculate"


def _fixture(root: Path) -> None:
    (root / "src").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "src/helpers.py").write_text(
        "def normalize(value):\n    return value.strip()\n"
    )
    (root / "src/core.py").write_text(
        "from src.helpers import normalize as clean\n\n"
        "def calculate(value):\n    return clean(value)\n\n"
        "def call_dynamic(client, value):\n    return client.calculate(value)\n"
    )
    (root / "src/legacy.py").write_text(
        "def calculate(value):\n    return value.upper()\n"
    )
    (root / "tests/test_core.py").write_text(
        "from src.core import calculate as total\n\n"
        "def test_total():\n    assert total(' a ') == 'a'\n"
    )
    (root / "tests/test_legacy.py").write_text(
        "from src.legacy import calculate as total\n\n"
        "def test_total():\n    assert total('a') == 'A'\n"
    )


def _assert_member(packet: dict[str, object]) -> None:
    assert packet["schema"] == "hashmarks.structural-member.v1"
    assert packet["target"] == _TARGET
    assert packet["negative_evidence_admissible"] is False
    assert packet["ownership_authority"] is packet["execution_authority"] is False
    source = assert_object(packet["definition"])
    assert source["content_complete"] is True
    assert source["symbol_source_identity"] == packet["target_source_identity"]
    assert source["content"] == "def calculate(value):\n    return clean(value)"
    calls = assert_records(assert_object(packet["direct_calls"])["shown"])
    assert any(
        row["target_text"] == "clean"
        and row["resolved_symbol_id"] == "src/helpers.py::normalize"
        for row in calls
    )
    tests = assert_object(packet["related_tests"])
    assert tests["test_selection_authority"] is False
    exact = assert_records(assert_object(tests["exact_test_callers"])["shown"])
    assert any(
        row["path"] == "tests/test_core.py" and row["source"] == "test_total"
        for row in exact
    )
    assert not any(row["path"] == "tests/test_legacy.py" for row in exact)
    test_definition = assert_object(tests["test_definition"])
    assert test_definition["basis"] == "exact-static-caller"
    assert test_definition["path"] == "tests/test_core.py"
    assert test_definition["content_complete"] is True
    assert "assert total(' a ') == 'a'" in str(test_definition["content"])
    assert test_definition["execution_authority"] is False


def test_native_member_matches_source_and_full_root_call_evidence(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    _fixture(root)
    with CodeMap(root, state_dir=tmp_path / "state") as code:
        source = code.source.read(_TARGET, token_budget=512)
        full = code.structure.locality(
            _TARGET, max_depth=1, call_limit_per_symbol=16, ref_limit_per_symbol=32
        )
        original = RepositoryStructure._locality_node
        with patch.object(
            RepositoryStructure, "_locality_node", autospec=True, side_effect=original
        ) as observe:
            member = code.structure.locality(_TARGET, result_mode="member")
            assert observe.call_count == 1
        _assert_member(member)
        assert assert_object(member["definition"])["content"] == source["content"]
        root_node = next(
            row for row in assert_records(full["nodes"]) if row["symbol_id"] == _TARGET
        )
        assert root_node["symbol_source_identity"] == member["target_source_identity"]
        direct = [
            row
            for row in assert_records(full["edges"])
            if row["source_symbol_id"] == _TARGET
        ]
        shown = assert_records(assert_object(member["direct_calls"])["shown"])
        assert [
            (row["line"], row["target_text"], row["resolved_symbol_id"])
            for row in shown
        ] == [
            (row["line"], row["target_text"], row["resolved_symbol_id"])
            for row in direct
        ]
        assert (
            assert_object(member["exact_callers"])["shown"]
            == assert_records(root_node["exact_callers"])[:4]
        )
        navigation = code.relationships.test_navigation(
            "src/core.py", max_depth=3, limit=4
        )
        shown_tests = assert_object(
            assert_object(member["related_tests"])["file_import_witnesses"]
        )["tests"]
        assert shown_tests == navigation["tests"]
        for format in FORMATS:
            wrapped = presentation_response(
                "structural_locality", member, result_mode="member", format=format
            )
            assert wrapped.get("result", wrapped) == member


def test_native_member_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = tmp_path / "repo"
    _fixture(root)
    assert (
        main(
            [
                "--workspace",
                str(root),
                "--state-dir",
                str(tmp_path / "state"),
                "structural-locality",
                _TARGET,
                "--result-mode",
                "member",
            ]
        )
        == 0
    )
    packet = json.loads(capsys.readouterr().out)
    _assert_member(packet)


@pytest.mark.host_mcp_sdk
def test_native_member_mcp_mirrors_both_channels(tmp_path: Path) -> None:
    from mcp.types import CallToolResult, TextContent

    from hashmarks.mcp_contract import validate_tool_response
    from hashmarks.mcp_sdk_server import close_sdk_server
    from hashmarks.mcp_server import build_server

    root = tmp_path / "repo"
    _fixture(root)
    server = build_server(root, state_dir=tmp_path / "state")

    async def run() -> None:
        reply = await server.call_tool(
            "structural_locality", {"target": _TARGET, "result_mode": "member"}
        )
        assert isinstance(reply, CallToolResult) and not reply.is_error
        body = assert_object(reply.structured_content)
        _assert_member(body)
        assert isinstance(reply.content[0], TextContent)
        assert json.loads(reply.content[0].text) == body
        assert (
            validate_tool_response("structural_locality", body, result_mode="member")
            == body
        )

    try:
        asyncio.run(run())
    finally:
        close_sdk_server(server)


def test_member_large_source_is_not_partially_rendered(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    _fixture(root)
    (root / "src/core.py").write_text(
        "def calculate(value):\n"
        + "    value = value.strip()\n" * 250
        + "    return value\n"
    )
    with CodeMap(root, state_dir=tmp_path / "state") as code:
        packet = code.structure.locality(_TARGET, result_mode="member")
    definition = assert_object(packet["definition"])
    assert definition["content_complete"] is False
    assert definition["content_omitted"] == "source-token-bound"
    assert "content" not in definition


@pytest.mark.parametrize("mode", ["member", "source-tests"])
def test_member_outline_policy_never_discloses_source(
    tmp_path: Path, mode: str
) -> None:
    root = tmp_path / "repo"
    _fixture(root)
    (root / ".hashmarks-context.toml").write_text(
        '[[rule]]\npattern = "src/core.py"\nvisibility = "outline"\n'
    )
    with CodeMap(root, state_dir=tmp_path / "state") as code:
        packet = code.structure.locality(_TARGET, result_mode=mode)
    definition = assert_object(packet["definition"])
    assert definition["state"] == "unavailable"
    assert definition["reason"] == "source-visibility"
    assert "content" not in definition


def test_member_declares_call_bound_and_does_not_traverse_callees(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    _fixture(root)
    (root / "src/core.py").write_text(
        "from src.helpers import normalize as clean\n\n"
        "def calculate(value):\n"
        "    clean(value)\n"
        "    clean(value)\n"
        "    return clean(value)\n"
    )
    with CodeMap(root, state_dir=tmp_path / "state") as code:
        member = code.structure.locality(
            _TARGET, result_mode="member", max_depth=3, call_limit_per_symbol=1
        )
    direct = assert_object(member["direct_calls"])
    assert direct["observed_indexed_call_count"] == 3
    assert direct["not_examined_due_to_call_bound"] == 2
    assert len(assert_records(direct["shown"])) == 1
    assert direct["negative_evidence_admissible"] is False
    assert assert_object(member["bounds"])["direct_calls_only"] is True


def test_member_source_byte_bound_does_not_clip_unicode_body(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    _fixture(root)
    (root / "src/core.py").write_text(
        "def calculate(value):\n    return '" + "漢" * 1500 + "'\n",
        encoding="utf-8",
    )
    with CodeMap(root, state_dir=tmp_path / "state") as code:
        packet = code.structure.locality(_TARGET, result_mode="member")
    definition = assert_object(packet["definition"])
    assert definition["content_complete"] is False
    assert "content" not in definition
    assert definition["content_omitted"] in {"source-token-bound", "source-byte-bound"}


def test_member_without_exact_callers_shows_lexical_callback_witness(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    (root / "src").mkdir(parents=True)
    (root / "src/core.py").write_text(
        "def calculate(value):\n"
        "    return value.strip()\n\n"
        "def configure(parser):\n"
        "    parser.set_defaults(func=calculate)\n"
    )
    with CodeMap(root, state_dir=tmp_path / "state") as code:
        member = code.structure.locality(_TARGET, result_mode="member")
        old_dependents = code.structure.locality(_TARGET, result_mode="dependents")
    assert assert_object(member["exact_callers"])["shown"] == []
    group = assert_object(member["possible_references"])
    shown = assert_records(group["shown"])
    callback = next(row for row in shown if row["enclosing_symbol"] == "configure")
    assert callback["kind"] == "identifier"
    assert callback["line"] == 5
    assert "parser.set_defaults(func=calculate)" in str(
        assert_records(callback["context_excerpt"])[0]["text"]
    )
    assert member["negative_evidence_admissible"] is False
    assert member["ownership_authority"] is False
    old = assert_records(assert_object(old_dependents["possible_references"])["shown"])
    assert all("context_excerpt" not in row for row in old)


def test_member_definition_option_test_mentions_remain_advisory(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    (root / "src").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "src/core.py").write_text(
        "def calculate(value):\n"
        '    if value == "--target":\n        return True\n'
        "    return False\n"
    )
    (root / "tests/test_cli.py").write_text(
        'def test_command():\n    argv = ["--target"]\n    assert argv\n'
    )
    with CodeMap(root, state_dir=tmp_path / "state") as code:
        code.index.sync()
        original = code.source.member
        with patch.object(code.source, "member", wraps=original) as reads:
            member = code.structure.locality(_TARGET, result_mode="member")
        test_reads = [
            call
            for call in reads.call_args_list
            if call.args == ("tests/test_cli.py",) and call.kwargs.get("include_bytes")
        ]
        assert len(test_reads) == 1
        with patch.object(
            code.source, "scoped_literals", wraps=code.source.scoped_literals
        ) as scans:
            focused = code.structure.locality(_TARGET, result_mode="source-tests")
        assert scans.call_count == 1
        assert "--target" in scans.call_args.args[1]
    related = assert_object(focused["related_tests"])
    options = assert_object(related["definition_option_test_mentions"])
    (option,) = assert_records(options["shown_test_mentions"])
    assert (option["literal"], option["path"]) == ("--target", "tests/test_cli.py")
    definition = assert_object(related["test_definition"])
    assert definition["basis"] == "definition-option-spelling"
    assert "assert argv" in str(definition["content"])
    assert focused["source_evidence_identity"] != member["evidence_identity"]
    tests = assert_object(member["related_tests"])
    assert assert_object(tests["exact_test_callers"])["shown"] == []
    group = assert_object(tests["definition_option_test_mentions"])
    rows = assert_records(group["shown_test_mentions"])
    assert rows[0]["path"] == "tests/test_cli.py"
    assert rows[0]["enclosing_symbol"] == "test_command"
    assert rows[0]["literal"] == "--target"
    test_definition = assert_object(tests["test_definition"])
    assert test_definition["basis"] == "definition-option-spelling"
    assert test_definition["member_revision"] == rows[0]["member_revision"]
    assert test_definition["witness_line"] == rows[0]["line"]
    assert test_definition["content_complete"] is True
    assert "assert argv" in str(test_definition["content"])
    assert test_definition["test_selection_authority"] is False
    assert (
        group["test_selection_authority"]
        is group["negative_evidence_admissible"]
        is False
    )


def test_member_reuses_one_admitted_root_capture(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    _fixture(root)
    with CodeMap(root, state_dir=tmp_path / "state") as code:
        code.index.sync()
        original = code.source.member
        with patch.object(code.source, "member", wraps=original) as reads:
            member = code.structure.locality(_TARGET, result_mode="member")
        root_reads = [
            call
            for call in reads.call_args_list
            if call.args == ("src/core.py",) and call.kwargs.get("include_bytes")
        ]
        assert len(root_reads) == 1
        _assert_member(member)


@pytest.mark.parametrize("mode", ["member", "source-tests"])
def test_member_reuse_rejects_drift_between_capture_and_definition(
    tmp_path: Path,
    mode: str,
) -> None:
    import os

    from hashmarks.codemap.decision_session import DecisionRefreshRequired

    root = tmp_path / "repo"
    _fixture(root)
    path = root / "src/core.py"
    with CodeMap(root, state_dir=tmp_path / "state") as code:
        original = code.source.read
        first = code.structure.locality(_TARGET, result_mode=mode)
        before = path.stat()

        def change_before_read(
            query: str, *, token_budget: int = 4000, reuse_member: bool = False
        ) -> dict[str, object]:
            path.write_text(
                path.read_text().replace("return clean(value)", "return clean('new')")
            )
            assert path.stat().st_size == before.st_size
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
            return original(query, token_budget=token_budget, reuse_member=reuse_member)

        with patch.object(code.source, "read", side_effect=change_before_read):
            with pytest.raises(DecisionRefreshRequired):
                code.structure.locality(_TARGET, result_mode=mode)
        current = code.structure.locality(_TARGET, result_mode=mode)
        assert current["target_source_identity"] != first["target_source_identity"]
        assert "return clean('new')" in str(
            assert_object(current["definition"])["content"]
        )


def test_member_large_test_definition_omits_body_without_hiding_locator(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    _fixture(root)
    test = root / "tests/test_core.py"
    test.write_text(
        test.read_text()
        + "".join(f"    assert total('value{i}') == 'value{i}'\n" for i in range(100))
    )
    with CodeMap(root, state_dir=tmp_path / "state") as code:
        with patch.object(code.source, "member", wraps=code.source.member) as reads:
            member = code.structure.locality(_TARGET, result_mode="member")
        test_reads = [
            call
            for call in reads.call_args_list
            if call.args == ("tests/test_core.py",) and call.kwargs.get("include_bytes")
        ]
        assert len(test_reads) == 1
    related = assert_object(member["related_tests"])
    witness = assert_object(related["test_definition"])
    assert witness["path"] == "tests/test_core.py"
    assert witness["content_complete"] is False
    assert witness["content_omitted"] == "source-token-bound"
    assert "content" not in witness
    assert witness["execution_authority"] is False
    excerpt = assert_object(witness["witness_excerpt"])
    assert excerpt["state"] == "observed"
    assert excerpt["execution_authority"] is False
    anchor = next(
        row
        for row in assert_records(excerpt["context_excerpt"])
        if row["role"] == "anchor"
    )
    line = witness["witness_line"]
    assert isinstance(line, int)
    assert anchor["text"] == test.read_text().splitlines()[line - 1]
    assert "assert total(" in str(anchor["text"])


@pytest.mark.parametrize("mode", ["member", "source-tests"])
def test_member_reused_test_body_rejects_restored_mtime_mutation(
    tmp_path: Path,
    mode: str,
) -> None:
    import os

    from hashmarks.codemap.decision_session import DecisionRefreshRequired

    root = tmp_path / "repo"
    (root / "src").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "src/core.py").write_text(
        'def calculate(value):\n    return value == "--target"\n'
    )
    path = root / "tests/test_cli.py"
    path.write_text('def test_command():\n    argv = ["--target"]\n    assert argv\n')
    with CodeMap(root, state_dir=tmp_path / "state") as code:
        before = code.structure.locality(_TARGET, result_mode=mode)
        original = code.source.read
        stat = path.stat()

        def change_test(
            query: str, *, token_budget: int = 4000, reuse_member: bool = False
        ) -> dict[str, object]:
            if query.startswith("tests/test_cli.py::"):
                path.write_text(path.read_text().replace("assert argv", "assert True"))
                os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
                assert path.stat().st_size == stat.st_size
            return original(query, token_budget=token_budget, reuse_member=reuse_member)

        with patch.object(code.source, "read", side_effect=change_test):
            with pytest.raises(DecisionRefreshRequired):
                code.structure.locality(_TARGET, result_mode=mode)
        after = code.structure.locality(_TARGET, result_mode=mode)
    prior = assert_object(assert_object(before["related_tests"])["test_definition"])
    current = assert_object(assert_object(after["related_tests"])["test_definition"])
    assert prior["member_revision"] != current["member_revision"]
    assert "assert True" in str(current["content"])


def test_member_brief_retains_positive_locators_and_source_bodies(
    tmp_path: Path,
) -> None:
    from hashmarks.codemap.structural_member_brief import structural_member_brief

    root = tmp_path / "repo"
    _fixture(root)
    for i in range(5):
        (root / f"src/alternate{i}.py").write_text(
            "def calculate(value):\n    return value\n"
        )
    (root / "src/unbound.py").write_text(
        "value = calculate(1)\nfrom src.core import calculate\n"
    )
    with CodeMap(root, state_dir=tmp_path / "state") as code:
        native = code.structure.locality(_TARGET, result_mode="member")
        brief = code.structure.locality(_TARGET, result_mode="member-brief")
    assert brief == structural_member_brief(native)
    assert brief["source_evidence_identity"] == native["evidence_identity"]
    assert brief["target_source_identity"] == native["target_source_identity"]
    assert brief["portable_baseline"] is False
    assert brief["negative_evidence_admissible"] is False
    assert brief["ownership_authority"] is brief["execution_authority"] is False
    assert (
        assert_object(brief["definition"])["content"]
        == assert_object(native["definition"])["content"]
    )
    assert brief["exact_callers"] == native["exact_callers"]
    tests = assert_object(brief["related_tests"])
    assert (
        tests["test_definition"]
        == assert_object(native["related_tests"])["test_definition"]
    )
    assert tests["test_selection_authority"] is False
    native_group = assert_object(native["unresolved_caller_candidates"])
    brief_group = assert_object(brief["unresolved_caller_candidates"])
    assert native_group["omitted"] == brief_group["omitted"]
    native_rows = assert_records(native_group["shown"])
    brief_rows = assert_records(brief_group["shown"])
    assert native_rows and len(native_rows) == len(brief_rows)
    for old, new in zip(native_rows, brief_rows, strict=True):
        candidates = old["candidate_symbol_ids"]
        assert isinstance(candidates, list)
        assert new["target_in_native_candidate_ids"] == (_TARGET in candidates)
        alternatives = [item for item in candidates if item != _TARGET]
        assert new["other_candidate_ids"] == alternatives[:2]
        assert new["other_candidate_ids_omitted"] == max(0, len(alternatives) - 2)
        assert new["candidate_search"] == old["candidate_search"]
    assert any(row["other_candidate_ids_omitted"] for row in brief_rows)
    assert len(json.dumps(brief)) < len(json.dumps(native))


@pytest.mark.host_mcp_sdk
def test_member_brief_native_cli_and_mcp_share_projection(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from mcp.types import CallToolResult, TextContent

    from hashmarks.mcp_contract import validate_tool_response
    from hashmarks.mcp_sdk_server import close_sdk_server
    from hashmarks.mcp_server import build_server

    root = tmp_path / "repo"
    _fixture(root)
    state = tmp_path / "state"
    args = [
        "--workspace",
        str(root),
        "--state-dir",
        str(state),
        "structural-locality",
        _TARGET,
        "--result-mode",
        "member-brief",
    ]
    assert main(args) == 0
    cli = json.loads(capsys.readouterr().out)
    server = build_server(root, state_dir=state)

    async def run() -> None:
        reply = await server.call_tool(
            "structural_locality", {"target": _TARGET, "result_mode": "member-brief"}
        )
        assert isinstance(reply, CallToolResult) and not reply.is_error
        body = assert_object(reply.structured_content)
        assert isinstance(reply.content[0], TextContent)
        assert json.loads(reply.content[0].text) == body
        assert (
            validate_tool_response(
                "structural_locality", body, result_mode="member-brief"
            )
            == body
        )
        # CLI explicitly syncs; the MCP SDK can carry an independent observer
        # freshness basis. All admitted source and positive locator facts match.
        for key in (
            "definition",
            "direct_calls",
            "exact_callers",
            "unresolved_caller_candidates",
            "related_tests",
            "target_source_identity",
        ):
            assert body[key] == cli[key]

    try:
        asyncio.run(run())
    finally:
        close_sdk_server(server)


def test_member_body_and_test_decorator_syntax_share_admitted_bytes(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    _fixture(root)
    test_path = root / "tests/test_core.py"
    test_path.write_bytes(
        b"import pytest\r\nfrom src.core import calculate as total\r\n"
        b'@pytest.mark.parametrize("value", ["a", " b "])\r\n'
        b"def test_total(value):\r\n    assert total(value) == value.strip()\r\n"
    )
    with CodeMap(root, state_dir=tmp_path / "state") as code:
        code.index.sync()
        original = code.source.member
        with patch.object(code.source, "member", wraps=original) as reads:
            member = code.structure.locality(_TARGET, result_mode="member-brief")
        test_reads = [
            call
            for call in reads.call_args_list
            if call.args == ("tests/test_core.py",) and call.kwargs.get("include_bytes")
        ]
        assert len(test_reads) == 1
    test = assert_object(assert_object(member["related_tests"])["test_definition"])
    assert test["content_complete"] is True
    assert test["content_scope"] == "indexed-declaration-span"
    assert "@pytest" not in str(test["content"])
    context = assert_object(test["decorator_context"])
    assert context["runtime_binding"] == "unestablished"
    assert context["negative_evidence_admissible"] is False
    rows = assert_records(context["shown"])
    assert (
        rows[0]["expression_source"] == 'pytest.mark.parametrize("value", ["a", " b "])'
    )
    assert rows[0]["start_line"] == rows[0]["end_line"] == 3
    assert rows[0]["start_utf8_byte_column"] == 1


def test_member_decorated_definition_keeps_exact_source_and_runtime_unknown(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    _fixture(root)
    (root / "src/core.py").write_text(
        "def decorate(label):\n"
        "    return lambda fn: fn\n\n"
        '@decorate("åäö")\n'
        "def calculate(value):\n    return value.strip()\n"
    )
    with CodeMap(root, state_dir=tmp_path / "state") as code:
        member = code.structure.locality(_TARGET, result_mode="member")
        brief = code.structure.locality(_TARGET, result_mode="member-brief")
    definition = assert_object(member["definition"])
    context = assert_object(definition["decorator_context"])
    assert assert_object(brief["definition"])["decorator_context"] == context
    assert definition["content"] == "def calculate(value):\n    return value.strip()"
    row = assert_records(context["shown"])[0]
    assert row["expression_source"] == 'decorate("åäö")'
    assert row["end_utf8_byte_column"] == len('@decorate("åäö")'.encode("utf-8"))
    assert context["runtime_binding"] == "unestablished"
    assert member["execution_authority"] is False


def test_member_decorator_source_bound_is_explicit(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    _fixture(root)
    (root / "src/core.py").write_text(
        "def decorate(label):\n    return lambda fn: fn\n"
        + '@decorate("'
        + "x" * 1000
        + '")\n'
        + "def calculate(value):\n    return value.strip()\n"
    )
    with CodeMap(root, state_dir=tmp_path / "state") as code:
        brief = code.structure.locality(_TARGET, result_mode="member-brief")
    context = assert_object(assert_object(brief["definition"])["decorator_context"])
    row = assert_records(context["shown"])[0]
    assert row["expression_omitted"] == "source-byte-bound"
    assert "expression_source" not in row
    assert context["observed_decorator_count"] == 1
    assert context["negative_evidence_admissible"] is False


def _external_method_locations(
    packet: dict[str, object], limit: int = 2
) -> set[tuple[object, object]]:
    group = assert_object(packet["possible_references"])
    shown = assert_records(group["shown"])
    assert len(shown) <= limit
    return {
        (row["path"], row["line"])
        for row in shown
        if row.get("location_relation") == "shares-indexed-call-candidate-line"
    } | {
        (row["path"], row["line"])
        for row in assert_records(group.get("unshown_call_candidate_locations", []))
    }


def _dense_method_fixture(tmp_path: Path) -> tuple[Path, str, str, set[str]]:
    core = tmp_path / "core.py"
    definition = "class Engine:\n    def render(self, x): return x\n"
    wrapper = "    def show(self, x): return self.render(x)\n"
    for idx in range(16):
        (tmp_path / f"a_note{idx:02d}.md").write_text("render\n")
    (tmp_path / "a_dynamic.py").write_text(
        'def dynamic(engine, x): return getattr(engine, "render")(x)\n'
    )
    paths = {f"z_entry{idx}.py" for idx in range(4)}
    for path in paths:
        (tmp_path / path).write_text(
            "def public(engine, value): return engine.render(value)\n"
        )
    return core, definition, wrapper, paths


@pytest.mark.parametrize("mixed", [False, True])
def test_source_tests_avoids_unrelated_method_mentions(
    tmp_path: Path, mixed: bool
) -> None:
    core, definition, wrapper, paths = _dense_method_fixture(tmp_path)
    core.write_text(definition + (wrapper if mixed else ""))
    target = "core.py::Engine.render"
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        with (
            patch.object(
                cm.source, "scoped_literals", wraps=cm.source.scoped_literals
            ) as scans,
            patch.object(cm.source, "member", wraps=cm.source.member) as reads,
        ):
            focus = cm.structure.locality(target, result_mode="source-tests")
        scans.assert_not_called()
        assert [
            c.args[0] for c in reads.call_args_list if c.kwargs.get("include_bytes")
        ] == ["core.py"]
        brief = cm.structure.locality(target, result_mode="member-brief")
        dependents = cm.structure.locality(target, result_mode="dependents")
    assert _external_method_locations(brief) == {(p, 1) for p in paths}
    assert _external_method_locations(dependents, limit=4) == {(p, 1) for p in paths}
    assert "possible_references" not in focus
    assert focus["source_evidence_identity"] != brief["source_evidence_identity"]
    assert focus["target_source_identity"] == brief["target_source_identity"]
    assert (
        assert_object(focus["definition"])["member_revision"]
        == assert_object(brief["definition"])["member_revision"]
    )
    assert focus["negative_evidence_admissible"] is False


@pytest.mark.parametrize("mode", ["member", "member-brief"])
def test_complete_reference_lookup_keeps_mixed_external_method_locations(
    tmp_path: Path, mode: str
) -> None:
    core, definition, wrapper, paths = _dense_method_fixture(tmp_path)
    with CodeMap(tmp_path) as cm:
        target = "core.py::Engine.render"
        for extra in ("", wrapper, ""):
            core.write_text(definition + extra)
            packet = cm.structure.locality(target, result_mode=mode)
            assert packet["caller_reference_bound_complete"] is True
            assert packet["negative_evidence_admissible"] is False
            exact = assert_records(assert_object(packet["exact_callers"])["shown"])
            assert [(r["path"], r["line"]) for r in exact] == (
                [("core.py", 3)] if extra else []
            )
            assert _external_method_locations(packet) == {(p, 1) for p in paths}

        core.write_text(definition + wrapper)
        (tmp_path / "z_entry3.py").unlink()
        changed = cm.structure.locality(target, result_mode=mode)
        assert _external_method_locations(changed) == {
            (p, 1) for p in paths if p != "z_entry3.py"
        }

        (tmp_path / "other.py").write_text(
            "from core import Engine\ndef other(engine, x): return Engine.render(engine, x)\n"
        )
        qualified = cm.structure.locality(target, result_mode=mode)
        exact = assert_records(assert_object(qualified["exact_callers"])["shown"])
        assert [(r["path"], r["line"]) for r in exact] == [
            ("core.py", 3),
            ("other.py", 2),
        ]
        assert qualified["negative_evidence_admissible"] is False
