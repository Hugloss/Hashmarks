"""Exact option spellings are positive indexed/source witnesses, not ownership."""

from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING

import pytest

from hashmarks.cli import main
from hashmarks.codemap import CodeMap
from hashmarks.codemap.option_literals import long_option_spellings
from hashmarks.codemap.python_ast import lexical_records, parse_python
from hashmarks.codemap.task_evidence_contract import read_task_evidence
from hashmarks.evidence_inspection import task_brief_projection
from hashmarks.mcp_contract import validate_tool_response
from hashmarks.mcp_sdk_server import close_sdk_server
from hashmarks.mcp_server import build_server

if TYPE_CHECKING:
    from pathlib import Path


def _fixture(root: Path) -> None:
    (root / "src").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "src/cli.py").write_text(
        "def configure(parser):\n"
        '    parser.add_argument("--target")\n'
        '    parser.add_argument("--target-extra")\n'
        '    parser.add_argument("--TARGET")\n'
        '    parser.add_argument("--x")\n'
        '    label = "not--target or ---target"\n'
        '    other = "--target\u0301"\n'
    )
    (root / "src/decoy.py").write_text(
        'def decoy(parser):\n    parser.add_argument("--target-extra")\n'
    )
    (root / "tests/test_cli.py").write_text(
        "def test_configure():\n"
        '    args = ["--target", "value"]\n'
        '    assert args[0] == "--target"\n'
    )
    (root / "README.md").write_text(
        "The example --target is documentation, not Python.\n"
    )


def test_python_option_index_preserves_exact_spelling_as_additive_lexical_rows() -> (
    None
):
    text = 'x = "--target"\ny = "--target-extra"\nz = "--TARGET"\nq = "not--target ---target --target\u0301"\n'
    assert long_option_spellings(text) == ("--target", "--target-extra", "--TARGET")
    old = set(lexical_records(text))
    current = set(lexical_records(text, include_option_spellings=True))
    assert old <= current
    assert {(row.token, row.line) for row in current - old} == {
        ("--target", 1),
        ("--target-extra", 2),
        ("--target", 3),
    }
    artifact = parse_python(text, file_digest="test-digest")
    assert set(artifact.lexical) == current
    assert "python-ast.v30" in artifact.parser


def _assert_target_find(packet: dict[str, object]) -> None:
    assert packet["query_intent"] == "option-literal"
    assert (
        packet["negative_evidence"] == packet["uniqueness_evidence"] == "not-admissible"
    )
    assert packet["completeness"] == "incomplete"
    from contract_assertions import assert_records

    rows = assert_records(packet["results"])
    assert rows[0]["path"] == "src/cli.py"
    assert rows[0]["line"] == 2
    assert rows[0]["enclosing_symbol"] == "configure"
    assert rows[0]["quoted_spelling"] is True
    assert rows[1]["path"] == "tests/test_cli.py"
    assert rows[1]["enclosing_symbol"] == "test_configure"
    assert all(row["literal"] == "--target" for row in rows)
    # Same-path prefix, embedded, uppercase and combining-mark spellings
    # must not masquerade as the exact requested option.
    assert not any(row["path"] == "src/cli.py" and row["line"] != 2 for row in rows)
    assert not any(row["path"] == "src/decoy.py" for row in rows)


def test_native_cli_option_find_and_case_sensitive_controls(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "repo"
    _fixture(root)
    args = ["--workspace", str(root), "--state-dir", str(tmp_path / "state"), "find"]
    assert main([*args, "--limit", "4", "--", "--target"]) == 0
    packet = json.loads(capsys.readouterr().out)
    _assert_target_find(packet)
    assert main([*args, "--", "--TARGET"]) == 0
    uppercase = json.loads(capsys.readouterr().out)
    assert [(row["path"], row["line"]) for row in uppercase["results"]] == [
        ("src/cli.py", 4)
    ]
    assert main([*args, "--", "--x"]) == 0
    one = json.loads(capsys.readouterr().out)
    assert one["results"][0]["line"] == 5
    assert main([*args, "--", "--missing"]) == 0
    missing = json.loads(capsys.readouterr().out)
    assert missing["results"] == [] and missing["negative_evidence"] == "not-admissible"
    assert main([*args, "--limit", "3", "--", "--target --x"]) == 0
    pair = json.loads(capsys.readouterr().out)
    assert pair["option_observation"]["anchors"] == ["--target", "--x"]
    assert {row["literal"] for row in pair["results"][:2]} == {"--target", "--x"}


def test_option_task_projection_keeps_same_native_source_identity(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    _fixture(root)
    task = (
        "Where is --target accepted by the argument parser, and which tests mention it?"
    )
    with CodeMap(root, state_dir=tmp_path / "state") as code:
        code.index.sync()
        native = read_task_evidence(code.tasks.evidence(task, limit=8))
        assert "option_witnesses" in native["retrieval"]
        group = native["retrieval"]["option_witnesses"]
        facts = task_brief_projection(native)
        from contract_assertions import assert_object, assert_records

        brief = assert_object(assert_object(facts["details"])["option_witnesses"])
        assert (
            brief["ownership_authority"]
            is brief["negative_evidence_admissible"]
            is False
        )
        assert (
            brief["source_observation_identity"] == group["source_observation_identity"]
        )
        assert brief["observed_boundary_matches"] == group["observed_boundary_matches"]
        shown = assert_records(brief["shown"])
        assert shown[0]["path"] == "src/cli.py" and shown[0]["line"] == 2
        assert shown[1]["path"] == "tests/test_cli.py"
        assert not any(row["path"] == "src/decoy.py" for row in shown)
        # Non-option queries keep their ordinary retrieval schema.
        normal = code.tasks.evidence("Inspect configure behavior")
        assert "option_witnesses" not in normal["retrieval"]


@pytest.mark.host_mcp_sdk
def test_native_sdk_option_find_and_brief_share_qualified_rows(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    _fixture(root)
    server = build_server(root, state_dir=tmp_path / "state")
    task = "Where is --target accepted by the parser, and which tests mention it?"

    async def run() -> None:
        from contract_assertions import assert_object
        from mcp.types import CallToolResult, TextContent

        direct = await server.call_tool("find", {"query": "--target", "limit": 4})
        assert isinstance(direct, CallToolResult) and not direct.is_error
        _assert_target_find(assert_object(direct.structured_content))
        response = await server.call_tool(
            "task_evidence", {"task": task, "view": "brief", "limit": 8}
        )
        assert isinstance(response, CallToolResult) and not response.is_error
        brief = assert_object(response.structured_content)
        assert isinstance(response.content[0], TextContent)
        assert json.loads(response.content[0].text) == brief
        assert validate_tool_response("task_evidence", brief, view="brief") == brief
        details = assert_object(brief["details"])
        options = assert_object(details["option_witnesses"])
        assert options["ownership_authority"] is False
        modified = {
            **brief,
            "details": {
                **details,
                "option_witnesses": {**options, "ownership_authority": True},
            },
        }
        with pytest.raises(RuntimeError, match="option witnesses"):
            validate_tool_response("task_evidence", modified, view="brief")

    try:
        asyncio.run(run())
    finally:
        close_sdk_server(server)


def test_option_witnesses_do_not_disclose_hidden_or_outline_only_members(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    _fixture(root)
    (root / "hidden.py").write_text('parser.add_argument("--target")\n')
    (root / "outline.py").write_text('parser.add_argument("--target")\n')
    (root / ".hashmarks-context.toml").write_text(
        '[[rule]]\npattern = "hidden.py"\nvisibility = "deny"\n'
        '[[rule]]\npattern = "outline.py"\nvisibility = "outline"\n'
    )
    with CodeMap(root, state_dir=tmp_path / "state") as code:
        packet = code.search.packet("--target")
    _assert_target_find(packet)
    result = json.dumps(packet)
    assert "hidden.py" not in result and "outline.py" not in result


def test_option_witnesses_do_not_replay_removed_source_spelling(tmp_path: Path) -> None:
    import os

    root = tmp_path / "repo"
    _fixture(root)
    path = root / "src/cli.py"
    with CodeMap(root, state_dir=tmp_path / "state") as code:
        first = code.search.packet("--target")
        _assert_target_find(first)
        initial = path.stat()
        path.write_text(path.read_text().replace('"--target"', '"--change"'))
        assert path.stat().st_size == initial.st_size
        os.utime(path, ns=(initial.st_atime_ns, initial.st_mtime_ns))
        after = code.search.packet("--target")
        from contract_assertions import assert_records

        assert not any(
            row["path"] == "src/cli.py" for row in assert_records(after["results"])
        )
        assert after["negative_evidence"] == "not-admissible"


def test_two_requested_options_preserve_bounded_positive_locators(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    _fixture(root)
    (root / "tests/test_cli.py").write_text(
        "def test_configure():\n"
        '    assert "--target" in ["--target"]\n'
        '    assert "--x" in ["--x"]\n'
    )
    with CodeMap(root, state_dir=tmp_path / "state") as code:
        packet = code.tasks.evidence("Where are --target and --x accepted?", limit=8)
        brief = task_brief_projection(packet)
    from contract_assertions import assert_object, assert_records

    group = assert_object(assert_object(brief["details"])["option_witnesses"])
    rows = assert_records(group["shown"])
    assert {(row["literal"], row["path_role"]) for row in rows} == {
        (literal, role)
        for literal in ("--target", "--x")
        for role in ("non-test-path", "test-path")
    }
    assert (
        group["ownership_authority"] is group["negative_evidence_admissible"] is False
    )


def test_two_option_syntax_witnesses_keep_both_test_paths_under_brief_bound(
    tmp_path: Path,
) -> None:
    from contract_assertions import assert_object, assert_records

    from hashmarks.evidence_inspection import encode_record

    root = tmp_path / "repo"
    (root / "src").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "src/repository_command_line_interface.py").write_text(
        "def configure_repository_command_line_parser(parser):\n"
        '    parser.add_argument("--result-mode")\n'
        '    parser.add_argument("--per-role")\n'
    )
    for option in ("result-mode", "per-role"):
        name = option.replace("-", "_")
        (root / f"tests/test_repository_cli_{name}_help_meanings.py").write_text(
            f"def test_repository_cli_{name}_selection_and_identity():\n"
            f'    assert "--{option}" in ["--{option}"]\n'
        )
    with CodeMap(root, state_dir=tmp_path / "state") as code:
        brief = task_brief_projection(
            code.tasks.evidence("Where are --result-mode and --per-role accepted?")
        )
    group = assert_object(assert_object(brief["details"])["option_witnesses"])
    rows = assert_records(group["shown"])
    assert len(rows) == 4
    assert sum("option_call_context" in row for row in rows) == 2
    assert {row["path_role"] for row in rows} == {"test-path", "non-test-path"}
    assert len(encode_record(group).encode("utf-8")) <= 3584


def _paired_option_fixture(root: Path) -> None:
    (root / "src").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "src/cli.py").write_text(
        "import click\n\n"
        "@click.command()\n"
        '@click.option("--shout/--no-shout", default=False)\n'
        "def greet(shout):\n"
        '    return "HELLO" if shout else "hello"\n'
    )
    (root / "src/decoy.py").write_text(
        'EXAMPLE = "--shout"\n'
        'NO_EXAMPLE = "--no-shout"\n'
        '# click.option("--shout") is text, not an actual call.\n'
    )
    (root / "tests/test_cli.py").write_text(
        "def test_paired_option():\n"
        '    assert "--shout" in ["--shout"]\n'
        '    assert "--no-shout" in ["--no-shout"]\n'
    )


def test_direct_option_syntax_beats_quoted_decoy_for_paired_flags(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "repo"
    _paired_option_fixture(root)
    args = [
        "--workspace",
        str(root),
        "--state-dir",
        str(tmp_path / "state"),
        "find",
        "--limit",
        "2",
        "--",
    ]
    for flag in ("--shout", "--no-shout"):
        assert main([*args, flag]) == 0
        packet = json.loads(capsys.readouterr().out)
        source, test = packet["results"]
        assert source["path"] == "src/cli.py" and source["line"] == 4
        assert test["path"] == "tests/test_cli.py"
        assert source["quoted_spelling"] is False
        syntax = source["option_call_context"]
        assert syntax["option_spellings"] == ["--shout", "--no-shout"]
        assert syntax["argument_value"] == "--shout/--no-shout"
        assert syntax["callee_name"] == "option" and syntax["argument_index"] == 0
        assert syntax["runtime_binding"] == "unestablished"
        assert (
            packet["negative_evidence"]
            == packet["uniqueness_evidence"]
            == "not-admissible"
        )


def test_option_call_syntax_context_uses_utf8_coordinates_and_bare_cr(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    # Python AST byte columns differ from the source observer's codepoint
    # positions, and bare CR lines differ from physical LF lines.
    (root / "cli.py").write_bytes(
        '\ufefflabel = "é"; parser.add_argument("--target")\r'
        'parser.add_argument("--target-extra")\r'.encode("utf-8")
    )
    with CodeMap(root, state_dir=tmp_path / "state") as code:
        packet = code.search.packet("--target")
        from contract_assertions import assert_object, assert_records

        only = assert_records(packet["results"])[0]
        syntax = assert_object(only["option_call_context"])
        assert syntax["callee_name"] == "add_argument"
        assert syntax["argument_value"] == "--target"
        assert syntax["option_spellings"] == ["--target"]
        assert syntax["runtime_binding"] == "unestablished"


def test_lexical_option_decoy_does_not_get_direct_call_syntax(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "cli.py").write_text(
        'EXAMPLE = "--target"\n'
        '# parser.add_argument("--target")\n'
        'parser.add_argument("documentation --target")\n'
        'parser.add_argument("--target")\n'
    )
    with CodeMap(root, state_dir=tmp_path / "state") as code:
        result = code.search.packet("--target")
    from contract_assertions import assert_records

    rows = assert_records(result["results"])
    assert rows[0]["line"] == 4 and "option_call_context" in rows[0]
    assert all("option_call_context" not in row for row in rows if row["line"] != 4)


def test_option_call_alias_uses_ordered_module_syntax_not_local_shadowing(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    _paired_option_fixture(root)
    cli = root / "src/cli.py"
    cli.write_text(
        cli.read_text()
        .replace("import click\n", "import click\nfrom click import option as flag\n")
        .replace("@click.option(", "@flag(")
    )
    (root / "src/shadow.py").write_text(
        "from click import option as flag\n"
        "def local(flag):\n"
        '    return flag("--shout/--no-shout")\n'
    )
    (root / "src/rebound.py").write_text(
        "from click import option as flag\n"
        "flag = lambda value: value\n"
        'value = flag("--shout/--no-shout")\n'
    )
    with CodeMap(root, state_dir=tmp_path / "state") as code:
        result = code.search.packet("--shout", limit=8)
    from contract_assertions import assert_object, assert_records

    rows = assert_records(result["results"])
    assert rows[0]["path"] == "src/cli.py"
    syntax = assert_object(rows[0]["option_call_context"])
    assert syntax["direct_import_alias"] == {
        "basis": "ordered-source-module-import-syntax",
        "import_target": "click.option",
        "local_spelling": "flag",
    }
    assert syntax["runtime_binding"] == "unestablished"
    assert all(
        "option_call_context" not in row
        for row in rows
        if row["path"] in {"src/shadow.py", "src/rebound.py", "src/decoy.py"}
    )


def test_option_call_context_validator_cannot_promote_runtime_binding(
    tmp_path: Path,
) -> None:
    from copy import deepcopy

    from contract_assertions import assert_object, assert_records

    from hashmarks.codemap.option_literals import validate_option_witnesses

    root = tmp_path / "repo"
    _paired_option_fixture(root)
    with CodeMap(root, state_dir=tmp_path / "state") as code:
        task = code.tasks.evidence("Where is --shout accepted?")
        assert "option_witnesses" in task["retrieval"]
        witnesses = deepcopy(task["retrieval"]["option_witnesses"])
    validate_option_witnesses(witnesses)
    row = next(
        item
        for item in assert_records(witnesses["shown"])
        if "option_call_context" in item
    )
    assert_object(row["option_call_context"])["runtime_binding"] = "confirmed"
    with pytest.raises(RuntimeError, match="syntax authority"):
        validate_option_witnesses(witnesses)
