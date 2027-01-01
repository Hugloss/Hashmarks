"""Orientation offers bounded repository observations, not execution advice."""

from pathlib import Path

import pytest
from contract_assertions import (
    assert_array,
    assert_integer,
    assert_object,
    assert_records,
    assert_text,
)

from hashmarks.codemap import CodeMap
from hashmarks.evidence_presentation import present_repository_evidence


def _write(root: Path, path: str, text: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def _layout(root: Path) -> None:
    _write(root, "AGENTS.md", "root")
    _write(root, "src/AGENTS.override.md", "nested")
    _write(root, "src/agents.md", "lowercase decoy")
    _write(root, "docs/CODEMAP.md", "map")
    _write(root, "restricted/AGENTS.md", "hidden")
    _write(root, "restricted/CODEMAP.md", "hidden map")
    _write(root, "restricted/package.json", '{"scripts":{"test:hidden":"echo 1"}}')
    _write(
        root,
        ".hashmarks-context.toml",
        '[[rule]]\npattern = "restricted/**"\nvisibility = "deny"\n',
    )
    _write(root, "src/owner.py", "def len(value): return 2\n")
    _write(
        root,
        "src/work.py",
        "from src.owner import len as local_len\n"
        "from json import loads\n"
        "import builtins\n"
        "def observe(value):\n"
        + "    str(value); dict(); len(value); local_len(value); loads(value)\n"
        * 50,
    )
    _write(
        root,
        "Makefile",
        "# check-comment:\n"
        ".PHONY: test-decoy\n"
        "build:\n\t@echo test-recipe\n"
        "check: build\n\t@echo check\n"
        "test-unit:\n\t@echo test\n"
        "define HELP\ncheck-macro:\nendef\n"
        "DYNAMIC = check-dynamic\n$(DYNAMIC):\n\t@echo hidden\n",
    )
    _write(
        root,
        "package.json",
        '{"scripts":{"test":"node --test","check:lint":"eslint .","start":"node server.js"}}',
    )


def test_orientation_observes_imports_instruction_paths_and_check_declarations(
    tmp_path: Path,
) -> None:
    _layout(tmp_path)
    with CodeMap(tmp_path) as cm:
        packet = cm.context.orient()
        assert packet["schema"] == "hashmarks.repository-capsule.v1"
        assert assert_text(packet["frequent_dependency_targets_basis"]).startswith(
            "indexed import"
        )
        # A real explicit builtin import and real repository/external import
        # targets survive; unbound lexical calls do not become dependencies.
        assert packet["frequent_dependency_targets"] == [
            {"target": "builtins", "references": 1},
            {"target": "json.loads", "references": 1},
            {"target": "src.owner.len", "references": 1},
        ]
        assert packet["instruction_files"] == ["AGENTS.md", "src/AGENTS.override.md"]
        assert packet["repository_map_candidates"] == ["docs/CODEMAP.md"]
        assert packet["orientation_path_omissions"] == {
            "instruction_files": 0,
            "repository_map_candidates": 0,
        }
        checks = assert_records(packet["declared_check_candidates"])
        assert [(row["path"], row["kind"], row["names"]) for row in checks] == [
            ("Makefile", "make-target", ["check", "test-unit"]),
            ("package.json", "npm-script", ["test", "check:lint"]),
        ]
        for row in checks:
            member, raw = cm.source.member(assert_text(row["path"]), include_bytes=True)
            assert raw and member["member_revision"] == row["member_revision"]
            assert row["state"] == "observed-syntax" and row["omitted"] == 0
        assert "no execution or completeness claim" in assert_text(
            packet["orientation_scope"]
        )
        presentation = present_repository_evidence(packet, format="text")
        text = assert_text(presentation["text"])
        assert "AGENTS.md" in text and "Makefile" in text
        assert "indexed import target occurrences" in text


def test_orientation_reports_omissions_and_preserves_no_absence_claim(
    tmp_path: Path,
) -> None:
    for number in range(10):
        _write(tmp_path, f"area{number}/AGENTS.md", "instructions")
        _write(tmp_path, f"area{number}/CODEMAP.md", "map")
    _write(
        tmp_path,
        "Makefile",
        "".join(f"test-{number}:\n\t@echo selected\n" for number in range(10)),
    )
    with CodeMap(tmp_path) as cm:
        packet = cm.context.orient(max_areas=1)
        assert len(assert_array(packet["instruction_files"])) == 8
        assert len(assert_array(packet["repository_map_candidates"])) == 8
        assert packet["orientation_path_omissions"] == {
            "instruction_files": 2,
            "repository_map_candidates": 2,
        }
        check = assert_records(packet["declared_check_candidates"])[0]
        assert len(assert_array(check["names"])) == 8 and check["omitted"] == 2
        assert len(assert_array(packet["areas"])) == 1
        assert packet["stale"] is None  # Index continuity is not strengthened.


@pytest.mark.parametrize(
    ("package", "policy", "expected"),
    [
        (
            '{"scripts":{"test":"one","test":"two"}}',
            "",
            {
                "path": "package.json",
                "kind": "npm-script",
                "state": "unsupported-source",
            },
        ),
        (
            '{"scripts":{"test":"node --test"}}',
            '[[rule]]\npattern = "package.json"\nvisibility = "outline"\n',
            {
                "path": "package.json",
                "kind": "npm-script",
                "state": "unavailable",
                "reason": "source-evidence-not-visible",
            },
        ),
    ],
)
def test_orientation_does_not_invent_entries_from_unqualified_source(
    tmp_path: Path, package: str, policy: str, expected: dict[str, object]
) -> None:
    _write(tmp_path, "package.json", package)
    if policy:
        _write(tmp_path, ".hashmarks-context.toml", policy)
    with CodeMap(tmp_path) as cm:
        packet = cm.context.orient()
        assert packet["declared_check_candidates"] == [expected]


def test_orientation_rejects_ambiguous_custom_recipe_target_boundaries(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "Makefile", ".RECIPEPREFIX := >\ncheck:\n>echo test: decoy\n")
    with CodeMap(tmp_path) as cm:
        packet = cm.context.orient()
        assert packet["declared_check_candidates"] == [
            {"path": "Makefile", "kind": "make-target", "state": "unsupported-source"}
        ]


def test_orientation_updates_declared_check_names_after_reconciliation(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "Makefile", "check:\n\t@echo first\n")
    with CodeMap(tmp_path) as cm:
        first = cm.context.orient()
        _write(tmp_path, "Makefile", "test:\n\t@echo second\n")
        # No watcher proof: do not repeat the prior names when source bytes
        # and the indexed revision have diverged.
        unavailable = cm.context.orient()
        assert unavailable["declared_check_candidates"] == [
            {
                "path": "Makefile",
                "kind": "make-target",
                "state": "unavailable",
                "reason": "member-revision-mismatch",
            }
        ]
        cm.index.sync()
        second = cm.context.orient()
        previous = assert_records(first["declared_check_candidates"])[0]
        current = assert_records(second["declared_check_candidates"])[0]
        assert previous["names"] == ["check"] and current["names"] == ["test"]
        assert previous["member_revision"] != current["member_revision"]
        assert assert_integer(second["generation"]) > assert_integer(
            first["generation"]
        )


def test_documentation_toc_observes_author_text_and_local_targets(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "docs/README.md",
        "# Documentation\n"
        "## State owners\n"
        "- [`Ownership`](reference/OWNER.md#authority) — current source authority.\n"
        "- [external](https://example.invalid/authority)\n"
        "- [missing](missing.md)\n"
        "- [hidden](hidden.md)\n"
        "```markdown\n## Fake authority\n- [fake](reference/OWNER.md)\n```\n"
        "<!--\n## Hidden authority\n-->\n"
        "    ## Indented authority\n",
    )
    _write(tmp_path, "docs/reference/OWNER.md", "# Authority\n")
    _write(tmp_path, "docs/hidden.md", "# hidden\n")
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern = "docs/hidden.md"\nvisibility = "deny"\n',
    )
    with CodeMap(tmp_path) as cm:
        default = cm.context.orient()
        packet = cm.context.orient(toc_query="authority")
        assert "documentation_toc" not in default
        assert packet["schema"] == "hashmarks.repository-toc.v1"
        assert set(packet) == {
            "schema",
            "workspace",
            "generation",
            "identity_generation",
            "stale",
            "documentation_toc",
        }
        assert packet["generation"] == default["generation"]
        toc = assert_object(packet["documentation_toc"])
        entries = assert_records(toc["entries"])
        assert entries == [
            {
                "document": "docs/README.md",
                "kind": "declared-local-link",
                "line": 3,
                "label": "`Ownership`",
                "target": "docs/reference/OWNER.md",
                "description": "— current source authority.",
                "declared_fragment": "authority",
            }
        ]
        doc = assert_records(toc["documents"])[0]
        member, raw = cm.source.member("docs/README.md", include_bytes=True)
        assert raw and doc["member_revision"] == member["member_revision"]
        assert toc["negative_evidence_admissible"] is False
        assert "Ownership" in assert_text(
            present_repository_evidence(packet, format="text")["text"]
        )
        absent = assert_object(
            cm.context.orient(toc_query="unfindable")["documentation_toc"]
        )
        assert (
            absent["entries"] == [] and absent["negative_evidence_admissible"] is False
        )


def test_documentation_toc_preserves_bounded_and_stale_observations(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "README.md", "".join(f"## Topic {i}\n" for i in range(20)))
    _write(tmp_path, "AGENTS.md", "# Instructions\n")
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern = "AGENTS.md"\nvisibility = "outline"\n',
    )
    with CodeMap(tmp_path) as cm:
        first = assert_object(cm.context.orient(toc_query="topic")["documentation_toc"])
        assert len(assert_records(first["entries"])) == 8
        assert first["omitted_matching_entries"] == 12
        docs = assert_records(first["documents"])
        assert docs[0]["state"] == "unavailable"
        assert docs[0]["reason"] == "source-evidence-not-visible"
        _write(tmp_path, "README.md", "# Topic changed\n")
        stale = assert_object(cm.context.orient(toc_query="topic")["documentation_toc"])
        assert stale["entries"] == []
        assert (
            assert_records(stale["documents"])[1]["reason"]
            == "member-revision-mismatch"
        )
        cm.index.sync()
        fresh = assert_object(cm.context.orient(toc_query="topic")["documentation_toc"])
        assert assert_records(fresh["entries"])[0]["label"] == "Topic changed"


def test_documentation_toc_native_cli_and_sdk_match(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import asyncio
    import json

    from mcp.types import CallToolResult, TextContent

    from hashmarks.cli import main
    from hashmarks.mcp_sdk_server import close_sdk_server
    from hashmarks.mcp_server import build_server

    root = tmp_path / "repo"
    _write(
        root,
        "docs/README.md",
        "# Topics\n- [Freshness](freshness.md) — generation proof\n",
    )
    _write(
        root,
        "docs/freshness.md",
        "# Freshness\nBoundary follows the current member revision.\n",
    )
    state = tmp_path / "state"
    args = [
        "--workspace",
        str(root),
        "--state-dir",
        str(state),
        "orient",
        "--toc",
        "generation",
    ]
    assert main(args) == 0
    cli = json.loads(capsys.readouterr().out)
    server = build_server(root, state_dir=state)

    async def run() -> None:
        reply = await server.call_tool(
            "repository_context", {"result_mode": "toc", "toc_query": "generation"}
        )
        assert isinstance(reply, CallToolResult) and not reply.is_error
        body = assert_object(reply.structured_content)
        assert isinstance(reply.content[0], TextContent)
        assert json.loads(reply.content[0].text) == body
        assert body["documentation_toc"] == cli["documentation_toc"]
        assert main([*args, "--toc", "freshness"]) == 0
        cli_grouped = json.loads(capsys.readouterr().out)
        grouped = await server.call_tool(
            "repository_context",
            {"result_mode": "toc", "toc_query": ["generation", "freshness"]},
        )
        assert isinstance(grouped, CallToolResult) and not grouped.is_error
        assert isinstance(grouped.content[0], TextContent)
        assert json.loads(grouped.content[0].text) == grouped.structured_content
        toc = assert_object(
            assert_object(grouped.structured_content)["documentation_toc"]
        )
        assert toc == cli_grouped["documentation_toc"]
        assert len(assert_records(toc["documents"])) == 1
        topics = assert_records(toc["topics"])
        assert [x["query"] for x in topics] == ["generation", "freshness"]
        assert all(
            assert_records(x["entries"])[0]["target"] == "docs/freshness.md"
            for x in topics
        )

    try:
        asyncio.run(run())
    finally:
        close_sdk_server(server)


def test_toc_partial_native_cli_sdk_parity(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import asyncio
    import json

    from mcp.types import CallToolResult, TextContent

    from hashmarks.cli import main
    from hashmarks.mcp_sdk_server import close_sdk_server
    from hashmarks.mcp_server import build_server

    root = tmp_path / "repo"
    _write(root, "docs/README.md", "# Topics\n- [Freshness](freshness.md)\n")
    _write(
        root,
        "docs/freshness.md",
        "# Freshness\nBoundary follows the current member revision.\n",
    )
    state = tmp_path / "state"
    args = ["--workspace", str(root), "--state-dir", str(state), "orient"]
    server = build_server(root, state_dir=state)

    async def run() -> None:
        partial_args = [*args, "--toc", "freshness boundary"]
        assert main(partial_args) == 0
        partial_cli = json.loads(capsys.readouterr().out)
        partial = await server.call_tool(
            "repository_context",
            {"result_mode": "toc", "toc_query": "freshness boundary"},
        )
        assert isinstance(partial, CallToolResult) and not partial.is_error
        assert isinstance(partial.content[0], TextContent)
        assert json.loads(partial.content[0].text) == partial.structured_content
        partial_toc = assert_object(
            assert_object(partial.structured_content)["documentation_toc"]
        )
        assert partial_toc == partial_cli["documentation_toc"]
        excerpt = assert_records(
            assert_object(partial_toc["section_followthrough"])["entries"]
        )[0]
        assert (
            excerpt["authored_excerpt"]
            == "# Freshness\nBoundary follows the current member revision."
        )

    try:
        asyncio.run(run())
    finally:
        close_sdk_server(server)


def test_toc_topic_count_is_bounded() -> None:
    from hashmarks.codemap.documentation_toc import toc_topics

    for value in ([], ["a", "b", "c", "d"], ["x" * 257]):
        with pytest.raises(ValueError, match="toc query"):
            toc_topics(value)


def test_toc_prefers_complete_literal_matches_and_shares_group_reads(
    tmp_path: Path,
) -> None:
    from unittest.mock import patch

    _write(
        tmp_path,
        "docs/README.md",
        "# Topics\n"
        "- [State](state.md) — canonical state families\n"
        "- [Semantic state](semantic.md) — semantic state families and owners\n"
        "- [Receipts](receipts.md) — exact byte range receipts\n",
    )
    for name in ("state", "semantic", "receipts"):
        _write(tmp_path, f"docs/{name}.md", f"# {name}\n")
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        original = cm.source.member
        with patch.object(cm.source, "member", wraps=original) as reads:
            result = cm.context.orient(toc_query=["semantic state", "byte range"])
        assert [
            c.args[0] for c in reads.call_args_list if c.kwargs.get("include_bytes")
        ] == ["docs/README.md"]
    toc = assert_object(result["documentation_toc"])
    topics = assert_records(toc["topics"])
    assert [t["selection"] for t in topics] == [
        "all-literal-terms",
        "all-literal-terms",
    ]
    assert assert_records(topics[0]["entries"])[0]["target"] == "docs/semantic.md"
    assert topics[0]["omitted_matching_entries"] == 1
    assert len(assert_records(topics[0]["entries"])) == 1
    assert assert_records(topics[1]["entries"])[0]["target"] == "docs/receipts.md"


def test_toc_partial_topics_include_exact_one_hop_line_context(tmp_path: Path) -> None:
    from unittest.mock import patch

    _write(
        tmp_path, "docs/README.md", "# Topics\n- [Receipts](receipt.md) — byte ranges\n"
    )
    body = "# Receipts\n## Contract\n\nCoordinates use zero-based half-open offsets.\n"
    _write(tmp_path, "docs/receipt.md", body)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        with patch.object(cm.source, "member", wraps=cm.source.member) as reads:
            result = cm.context.orient(
                toc_query=["receipts zero based", "receipts half open"]
            )
        assert [
            c.args[0] for c in reads.call_args_list if c.kwargs.get("include_bytes")
        ] == ["docs/README.md", "docs/receipt.md"]
        toc = assert_object(result["documentation_toc"])
        for topic in assert_records(toc["topics"]):
            follow = assert_object(topic["section_followthrough"])
            evidence = assert_records(follow["entries"])[0]
            assert evidence["heading_line"] == 2
            assert evidence["start_line"] == evidence["end_line"] == 4
            assert evidence["authored_excerpt"] == body.splitlines()[3]
            assert evidence["via_document"] == "docs/README.md"
            assert evidence["via_line"] == 2
            assert follow["negative_evidence_admissible"] is False
            member, _ = cm.source.member("docs/receipt.md", include_bytes=True)
            assert evidence["member_revision"] == member["member_revision"]
        _write(tmp_path, "docs/receipt.md", "# Changed\n## Contract\nzero based\n")
        stale = assert_object(
            cm.context.orient(toc_query="receipts zero based")["documentation_toc"]
        )
        assert (
            assert_records(stale["section_documents"])[0]["reason"]
            == "member-revision-mismatch"
        )
        assert assert_object(stale["section_followthrough"])["entries"] == []


def test_toc_section_followthrough_respects_visibility_and_syntax(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "docs/README.md",
        "# Topics\n- [Receipts](receipt.md)\n- [Receipts](hidden.md)\n",
    )
    _write(
        tmp_path,
        "docs/receipt.md",
        "# Receipts\n- [contract](third.md)\n```\n## secret contract\nsecret magic\n```\n<!--\nsecret magic\n-->\n",
    )
    _write(tmp_path, "docs/hidden.md", "# Secret magic\nsecret magic\n")
    _write(tmp_path, "docs/third.md", "# Secret magic\nsecret magic\n")
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern = "docs/hidden.md"\nvisibility = "outline"\n',
    )
    with CodeMap(tmp_path) as cm:
        result = assert_object(
            cm.context.orient(toc_query="receipts secret magic")["documentation_toc"]
        )
        assert assert_object(result["section_followthrough"])["entries"] == []
        docs = assert_records(result["section_documents"])
        assert [d["path"] for d in docs] == ["docs/receipt.md", "docs/hidden.md"]
        assert docs[1]["reason"] == "source-evidence-not-visible"


def test_toc_section_read_budget_is_shared_by_topics(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "docs/README.md",
        "# Topics\n" + "".join(f"- [Topic{i}](doc{i}.md)\n" for i in range(6)),
    )
    for i in range(6):
        _write(tmp_path, f"docs/doc{i}.md", f"# Topic{i}\nNothing more.\n")
    with CodeMap(tmp_path) as cm:
        toc = assert_object(
            cm.context.orient(
                toc_query=[
                    "topic0 topic1 absent",
                    "topic2 topic3 absent",
                    "topic4 topic5 absent",
                ]
            )["documentation_toc"]
        )
    assert [row["path"] for row in assert_records(toc["section_documents"])] == [
        "docs/doc0.md",
        "docs/doc1.md",
        "docs/doc2.md",
    ]
    assert [
        assert_object(row["section_followthrough"])["examined_link_targets"]
        for row in assert_records(toc["topics"])
    ] == [2, 1, 0]


def test_toc_section_ranking_counts_link_and_excerpt_coverage(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "docs/README.md",
        "# Topics\n- [Source range receipts](receipt.md)\n- [Source](other.md)\n",
    )
    _write(
        tmp_path, "docs/receipt.md", "# Contract\nCoordinates use half-open offsets.\n"
    )
    _write(tmp_path, "docs/other.md", "# Other\nRange receipts are elsewhere.\n")
    with CodeMap(tmp_path) as cm:
        toc = assert_object(
            cm.context.orient(toc_query="source range receipts coordinates unknown")[
                "documentation_toc"
            ]
        )
    evidence = assert_records(assert_object(toc["section_followthrough"])["entries"])[0]
    assert evidence["path"] == "docs/receipt.md"
    assert evidence["additional_literal_terms"] == ["coordinates"]


def test_toc_fragment_links_keep_distinct_section_provenance_and_shared_read(
    tmp_path: Path,
) -> None:
    from unittest.mock import patch

    _write(
        tmp_path,
        "docs/README.md",
        "# Topics\n- [Receipt current](receipt.md#current)\n- [Receipt archive](receipt.md#archive)\n",
    )
    _write(
        tmp_path,
        "docs/receipt.md",
        "# Receipt\n## Current\nReceipt offsets are zero-based.\n## Archive\nReceipt offsets are one-based.\n",
    )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        with patch.object(cm.source, "member", wraps=cm.source.member) as reads:
            result = cm.context.orient(
                toc_query=["receipt current offsets", "receipt archive offsets"]
            )
        assert [
            c.args[0] for c in reads.call_args_list if c.kwargs.get("include_bytes")
        ] == ["docs/README.md", "docs/receipt.md"]
        topics = assert_records(assert_object(result["documentation_toc"])["topics"])
        for group, fragment, clause, via in zip(
            topics,
            ["current", "archive"],
            ["zero-based", "one-based"],
            [2, 3],
            strict=True,
        ):
            hit = assert_records(
                assert_object(group["section_followthrough"])["entries"]
            )[0]
            assert hit["declared_fragment"] == fragment
            assert hit["via_line"] == via
            assert hit["target_scope"] == "literal-heading-section-not-rendered-anchor"
            assert clause in str(hit["authored_excerpt"])
        both = assert_object(
            cm.context.orient(toc_query="receipt offsets")["documentation_toc"]
        )
        hit = assert_records(assert_object(both["section_followthrough"])["entries"])[0]
        assert hit["via_line"] == 2 and hit["heading"] == "Current"
        assert "zero-based" in str(hit["authored_excerpt"])


def test_toc_unverified_or_duplicate_fragment_does_not_scan_other_sections(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "docs/README.md", "# Topics\n- [Receipt](receipt.md#current)\n")
    _write(
        tmp_path,
        "docs/receipt.md",
        "# Receipt\n## Other\nReceipt offsets are one-based.\n",
    )
    with CodeMap(tmp_path) as cm:
        for text in (
            "# Receipt\n## Other\nReceipt offsets are one-based.\n",
            "# Receipt\n## Current\nReceipt offsets are zero-based.\n## Current\nReceipt offsets are one-based.\n",
        ):
            _write(tmp_path, "docs/receipt.md", text)
            cm.index.sync()
            toc = assert_object(
                cm.context.orient(toc_query="receipt offsets")["documentation_toc"]
            )
            group = assert_object(toc["section_followthrough"])
            assert group["entries"] == []
            assert group["unqualified_fragment_link_targets"] == 1
            assert group["negative_evidence_admissible"] is False


def test_toc_fragment_scope_does_not_cross_hidden_or_oversized_boundary(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "docs/README.md", "# Topics\n- [Receipt](receipt.md#current)\n")
    with CodeMap(tmp_path) as cm:
        for boundary in ("## " + "x" * 250 + "\n", "```\n## Hidden\n```\n"):
            _write(
                tmp_path,
                "docs/receipt.md",
                "# Receipt\n## Current\nNo data here.\n"
                + boundary
                + "Receipt offsets are one-based.\n",
            )
            cm.index.sync()
            toc = assert_object(
                cm.context.orient(toc_query="receipt offsets")["documentation_toc"]
            )
            assert assert_object(toc["section_followthrough"])["entries"] == []


def test_toc_natural_question_does_not_rank_interrogative_filler_over_topic(
    tmp_path: Path,
) -> None:
    from unittest.mock import patch

    _write(
        tmp_path,
        "docs/README.md",
        "# Topics\n- [Semantic state owners](owners.md) — canonical state families\n",
    )
    _write(tmp_path, "docs/owners.md", "# Semantic state owners\n")
    _write(
        tmp_path,
        "AGENTS.md",
        "".join(f"## Where do I find unrelated item {i}?\n" for i in range(12)),
    )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        with patch.object(cm.source, "member", wraps=cm.source.member) as reads:
            result = cm.context.orient(
                toc_query="Where do I find semantic state owners?"
            )
        assert [
            c.args[0] for c in reads.call_args_list if c.kwargs.get("include_bytes")
        ] == ["docs/README.md", "AGENTS.md"]
        plain = cm.context.orient(toc_query="semantic state owners")
        missing = cm.context.orient(toc_query="Where do I find unfindable term?")
    toc = assert_object(result["documentation_toc"])
    assert toc["selection"] == "all-topic-terms"
    assert toc["topic_terms"] == ["owners", "semantic", "state"]
    assert [row["target"] for row in assert_records(toc["entries"])] == [
        "docs/owners.md"
    ]
    assert assert_object(plain["documentation_toc"])["entries"] == toc["entries"]
    assert assert_object(missing["documentation_toc"])["entries"] == []
    assert toc["negative_evidence_admissible"] is False


def test_toc_one_hop_keeps_meaningful_task_words_and_explicit_find_topic(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "docs/README.md",
        "# Topics\n- [Impact](impact.md) — impact evidence\n- [Find tool](find.md) — literal search\n",
    )
    _write(
        tmp_path,
        "docs/impact.md",
        "# Impact\n## Scope\nChange file evidence remains local.\n",
    )
    _write(tmp_path, "docs/find.md", "# Find tool\n")
    with CodeMap(tmp_path) as cm:
        result = cm.context.orient(
            toc_query=[
                "change impact",
                "Where do I find information about change impact?",
                "Where do I find find tool?",
            ]
        )
    topics = assert_records(assert_object(result["documentation_toc"])["topics"])
    for topic in topics[:2]:
        section = assert_records(
            assert_object(topic["section_followthrough"])["entries"]
        )[0]
        assert section["path"] == "docs/impact.md"
        assert section["additional_literal_terms"] == ["change"]
        assert section["authored_excerpt"] == "Change file evidence remains local."
    assert topics[1]["topic_terms"] == ["change", "impact"]
    assert topics[2]["topic_terms"] == ["find", "tool"]
    assert [row["target"] for row in assert_records(topics[2]["entries"])] == [
        "docs/find.md"
    ]


def test_toc_observes_inline_prose_links_but_not_code_or_hidden_targets(
    tmp_path: Path,
) -> None:
    from unittest.mock import patch

    _write(
        tmp_path,
        "docs/README.md",
        "# Topics\n"
        "See the [private Secure MCP Tunnel setup](integration/MCP.md#chatgpt-through-secure-mcp-tunnel) for host setup.\n"
        "Example: `[private Secure MCP Tunnel](decoy.md)`\n"
        "Escaped \\[private Secure MCP Tunnel](decoy.md)\n"
        "![private Secure MCP Tunnel](decoy.md)\n"
        "See [private Secure MCP Tunnel](hidden.md).\n"
        "See [private Secure MCP Tunnel](https://example.invalid/tunnel).\n"
        "See [private Secure MCP Tunnel](missing.md).\n"
        "```markdown\nSee [private Secure MCP Tunnel](decoy.md)\n```\n"
        "<!-- See [private Secure MCP Tunnel](decoy.md) -->\n"
        "    See [private Secure MCP Tunnel](decoy.md)\n",
    )
    for path in ("docs/integration/MCP.md", "docs/decoy.md", "docs/hidden.md"):
        _write(tmp_path, path, "# Heading\n")
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern="docs/hidden.md"\nvisibility="deny"\n',
    )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        with patch.object(cm.source, "member", wraps=cm.source.member) as reads:
            result = cm.context.orient(
                toc_query="Where is the private secure MCP tunnel?"
            )
        assert [
            c.args[0] for c in reads.call_args_list if c.kwargs.get("include_bytes")
        ] == ["docs/README.md"]
    toc = assert_object(result["documentation_toc"])
    assert toc["selection"] == "all-topic-terms"
    assert assert_records(toc["entries"]) == [
        {
            "document": "docs/README.md",
            "kind": "declared-local-link",
            "line": 2,
            "label": "private Secure MCP Tunnel setup",
            "target": "docs/integration/MCP.md",
            "declared_fragment": "chatgpt-through-secure-mcp-tunnel",
        }
    ]
    assert toc["negative_evidence_admissible"] is False


def test_toc_inline_link_duplicates_do_not_consume_distinct_fragment_slots(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "docs/README.md", "# Topics\n- [Tunnel setup](guide.md#setup)\n")
    _write(
        tmp_path,
        "README.md",
        "Read [Tunnel setup](docs/guide.md#setup). Example: `[Tunnel fake](docs/guide.md#fake)`. Also [Tunnel checks](docs/guide.md#checks).\n",
    )
    _write(tmp_path, "docs/guide.md", "# Setup\n# Checks\n")
    with CodeMap(tmp_path) as cm:
        toc = assert_object(cm.context.orient(toc_query="tunnel")["documentation_toc"])
    rows = assert_records(toc["entries"])
    assert [(row["target"], row["declared_fragment"]) for row in rows] == [
        ("docs/guide.md", "setup"),
        ("docs/guide.md", "checks"),
    ]
    assert toc["duplicate_link_matches_omitted"] == 1
    assert toc["omitted_matching_entries"] == 1


def test_toc_catalog_absent_falls_back_to_bounded_source_visible_document_names(
    tmp_path: Path,
) -> None:
    from unittest.mock import patch

    _write(tmp_path, "README.md", "# Overview\n")
    _write(
        tmp_path,
        "docs/reference/SOURCE_RANGE_RECEIPTS.md",
        "# Source range receipts\nByte bounds are zero-based.\n",
    )
    _write(
        tmp_path,
        "docs/reference/STATE_AND_SEMANTIC_OWNERS.md",
        "# State and semantic owners\n",
    )
    _write(tmp_path, "docs/private/BYTE_RANGE_RECEIPTS.md", "# Secret bytes\n")
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern="docs/private/**"\nvisibility="deny"\n',
    )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        with patch.object(cm.source, "member", wraps=cm.source.member) as reads:
            result = cm.context.orient(
                toc_query=[
                    "Where do I find byte range receipts?",
                    "Where do I find semantic state owners?",
                ]
            )
        assert [
            c.args[0] for c in reads.call_args_list if c.kwargs.get("include_bytes")
        ] == ["README.md", "docs/reference/SOURCE_RANGE_RECEIPTS.md"]
    toc = assert_object(result["documentation_toc"])
    first, second = assert_records(toc["topics"])
    paths = assert_records(assert_object(first["path_candidates"])["shown"])
    assert paths == [
        {
            "path": "docs/reference/SOURCE_RANGE_RECEIPTS.md",
            "matched_path_terms": ["range", "receipts"],
        }
    ]
    evidence = assert_records(
        assert_object(first["path_candidate_context"])["entries"]
    )[0]
    assert evidence["path"] == paths[0]["path"]
    assert evidence["additional_literal_terms"] == ["byte"]
    assert "Byte bounds" in str(evidence["authored_excerpt"])
    assert evidence["member_revision"]
    assert assert_records(assert_object(second["path_candidates"])["shown"]) == [
        {
            "path": "docs/reference/STATE_AND_SEMANTIC_OWNERS.md",
            "matched_path_terms": ["owners", "semantic", "state"],
        }
    ]
    assert "path_candidate_context" not in second
    assert toc["negative_evidence_admissible"] is False


def test_toc_path_fallback_retains_bounded_unavailable_and_distinct_visible_candidates(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "README.md", "# Overview\n")
    _write(
        tmp_path, "docs/a_range_receipts.md", "# Range receipts\n" + "x" * 100000 + "\n"
    )
    _write(
        tmp_path,
        "docs/b_range_receipts.md",
        "# Range receipts\nByte bounds are zero-based.\n",
    )
    _write(tmp_path, "docs/c_range_receipts.md", "# Range receipts\nByte data.\n")
    _write(tmp_path, "docs/private/byte_range_receipts.md", "# Hidden\n")
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern="docs/private/**"\nvisibility="deny"\n',
    )
    with CodeMap(tmp_path) as cm:
        toc = assert_object(
            cm.context.orient(toc_query="Where do I find byte range receipts?")[
                "documentation_toc"
            ]
        )
    paths = assert_object(toc["path_candidates"])
    assert paths["candidate_bound_reached"] is True
    assert [row["path"] for row in assert_records(paths["shown"])] == [
        "docs/a_range_receipts.md",
        "docs/b_range_receipts.md",
    ]
    docs = assert_records(toc["section_documents"])
    assert docs[0]["reason"] == "source-size-bound"
    evidence = assert_records(assert_object(toc["path_candidate_context"])["entries"])[
        0
    ]
    assert evidence["path"] == "docs/b_range_receipts.md"
    assert evidence["additional_literal_terms"] == ["byte"]
    assert toc["negative_evidence_admissible"] is False


def test_toc_path_fallback_shares_existing_one_hop_read_budget(tmp_path: Path) -> None:
    from unittest.mock import patch

    _write(
        tmp_path,
        "docs/README.md",
        "# Topics\n- [Alpha A](alpha_a.md)\n- [Alpha B](alpha_b.md)\n- [Beta](beta.md)\n",
    )
    for path in ("alpha_a.md", "alpha_b.md", "beta.md"):
        _write(tmp_path, f"docs/{path}", "# Topic\nNo matching content.\n")
    _write(
        tmp_path,
        "docs/SOURCE_RANGE_RECEIPTS.md",
        "# Range receipts\nByte bounds are zero-based.\n",
    )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        with patch.object(cm.source, "member", wraps=cm.source.member) as reads:
            result = cm.context.orient(
                toc_query=["alpha rare", "beta rare", "byte range receipts"]
            )
        assert [
            c.args[0] for c in reads.call_args_list if c.kwargs.get("include_bytes")
        ] == ["docs/README.md", "docs/alpha_a.md", "docs/alpha_b.md", "docs/beta.md"]
    third = assert_records(assert_object(result["documentation_toc"])["topics"])[2]
    assert (
        assert_records(assert_object(third["path_candidates"])["shown"])[0]["path"]
        == "docs/SOURCE_RANGE_RECEIPTS.md"
    )
    context = assert_object(third["path_candidate_context"])
    assert (
        context["examined_paths"] == 0
        and context["omitted_paths"] == 1
        and context["entries"] == []
    )


def test_toc_path_fallback_uses_complete_authored_heading_without_body_flood(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "README.md", "# Overview\n")
    _write(
        tmp_path,
        "docs/SOURCE_RANGE_RECEIPTS.md",
        "# Exact source byte-range receipts\n" + "Extra body content.\n" * 50,
    )
    with CodeMap(tmp_path) as cm:
        toc = assert_object(
            cm.context.orient(toc_query="Where do I find byte range receipts?")[
                "documentation_toc"
            ]
        )
    evidence = assert_records(assert_object(toc["path_candidate_context"])["entries"])[
        0
    ]
    assert evidence["start_line"] == evidence["end_line"] == 1
    assert evidence["authored_excerpt"] == "# Exact source byte-range receipts"
    assert evidence["additional_literal_terms"] == ["byte"]


def test_toc_authored_fragment_terms_replace_irrelevant_partial_links_and_reads(
    tmp_path: Path,
) -> None:
    from unittest.mock import patch

    _write(
        tmp_path,
        "README.md",
        "# Overview\n"
        "See [Continue a preview](docs/reference.md#continue-a-bounded-overlap-preview).\n"
        "See [Overlap preview costs](docs/overlap.md).\n",
    )
    _write(tmp_path, "docs/reference.md", "# Unrelated heading\n")
    _write(tmp_path, "docs/overlap.md", "# Bounded overlap preview costs\n")
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        with patch.object(cm.source, "member", wraps=cm.source.member) as reads:
            result = cm.context.orient(
                toc_query="Where do I find continue a bounded overlap preview?"
            )
        assert [
            c.args[0] for c in reads.call_args_list if c.kwargs.get("include_bytes")
        ] == ["README.md"]
    toc = assert_object(result["documentation_toc"])
    assert toc["selection"] == "all-topic-terms"
    assert "section_followthrough" not in toc
    rows = assert_records(toc["entries"])
    assert len(rows) == 1
    assert rows[0]["declared_fragment"] == "continue-a-bounded-overlap-preview"
    assert rows[0]["target"] == "docs/reference.md"
    assert toc["negative_evidence_admissible"] is False


def test_toc_complete_indexed_path_is_not_hidden_by_unrelated_partial_link(
    tmp_path: Path,
) -> None:
    from unittest.mock import patch

    _write(tmp_path, "README.md", "# Overview\n- [Evidence](docs/other.md)\n")
    _write(tmp_path, "docs/other.md", "# Evidence\nUnrelated.\n")
    _write(tmp_path, "docs/PYTHON_UV_MANIFEST_EVIDENCE.md", "# Exact source\n")
    _write(tmp_path, "docs/denied/PYTHON_UV_MANIFEST_EVIDENCE.md", "# Hidden\n")
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        '[[rule]]\npattern = "docs/denied/**"\nvisibility = "deny"\n',
    )
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        with patch.object(cm.source, "member", wraps=cm.source.member) as reads:
            result = cm.context.orient(
                toc_query="Where do I find Python uv manifest evidence?"
            )
        assert [
            c.args[0] for c in reads.call_args_list if c.kwargs.get("include_bytes")
        ] == ["README.md"]
    toc = assert_object(result["documentation_toc"])
    assert toc["entries"] == []
    assert toc["omitted_matching_entries"] == 1
    assert "section_followthrough" not in toc
    paths = assert_object(toc["path_candidates"])
    assert paths["selection"] == "all-literal-basename-terms"
    assert assert_records(paths["shown"]) == [
        {
            "path": "docs/PYTHON_UV_MANIFEST_EVIDENCE.md",
            "matched_path_terms": ["evidence", "manifest", "python", "uv"],
        }
    ]
    assert paths["negative_evidence_admissible"] is False


def test_toc_complete_path_candidates_retain_ambiguity_and_authored_precedence(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "README.md", "# Overview\n- [Evidence](docs/other.md)\n")
    _write(tmp_path, "docs/other.md", "# Evidence\n")
    for folder in ("a", "b", "c"):
        _write(tmp_path, f"docs/{folder}/MANIFEST_EVIDENCE.md", "# Source\n")
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        toc = assert_object(
            cm.context.orient(toc_query="manifest evidence")["documentation_toc"]
        )
        paths = assert_object(toc["path_candidates"])
        assert [row["path"] for row in assert_records(paths["shown"])] == [
            "docs/a/MANIFEST_EVIDENCE.md",
            "docs/b/MANIFEST_EVIDENCE.md",
        ]
        assert paths["candidate_bound_reached"] is True
        assert paths["negative_evidence_admissible"] is False
        _write(
            tmp_path,
            "README.md",
            "# Overview\n- [Manifest evidence](docs/other.md)\n",
        )
        cm.index.sync()
        authored = assert_object(
            cm.context.orient(toc_query="manifest evidence")["documentation_toc"]
        )
        assert authored["selection"] == "all-literal-terms"
        assert "path_candidates" not in authored
        assert [row["target"] for row in assert_records(authored["entries"])] == [
            "docs/other.md"
        ]


def test_toc_where_question_uses_link_and_exact_heading_not_body_context(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "docs/README.md",
        "# Overview\n- [Range receipts](receipt.md)\n- [Range](other.md)\n",
    )
    _write(
        tmp_path,
        "docs/receipt.md",
        "# Receipts\n## Transport entry points\nDetails about transport APIs.\n",
    )
    _write(tmp_path, "docs/other.md", "# Range\nUnrelated.\n")
    with CodeMap(tmp_path) as cm:
        result = cm.context.orient(
            toc_query=[
                "Where do I find range receipts transport entry points?",
                "How do I find range receipts transport entry points?",
            ]
        )
    loc, body = assert_records(assert_object(result["documentation_toc"])["topics"])
    assert len(assert_records(loc["entries"])) == 1
    assert loc["omitted_matching_entries"] == 1
    locator = assert_object(loc["section_followthrough"])
    evidence = assert_records(locator["entries"])[0]
    assert evidence["authored_excerpt"] == "## Transport entry points"
    assert evidence["start_line"] == evidence["end_line"] == 2
    assert evidence["locator_heading_only"] is True
    assert locator["omitted_link_targets"] == 1
    assert locator["negative_evidence_admissible"] is False
    # Non-locator wording retains the previous body evidence and partial rows.
    assert len(assert_records(body["entries"])) == 2
    context = assert_records(assert_object(body["section_followthrough"])["entries"])[0]
    assert "Details about transport APIs." in str(context["authored_excerpt"])
    assert "locator_heading_only" not in context


def test_toc_where_locator_does_not_cross_unqualified_fragment_scope(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "README.md", "# Overview\n- [Receipts](receipt.md#missing)\n")
    _write(
        tmp_path,
        "receipt.md",
        "# Receipts\n## Transport entry points\nDetails about transport APIs.\n",
    )
    with CodeMap(tmp_path) as cm:
        toc = assert_object(
            cm.context.orient(
                toc_query="Where do I find receipts transport entry points?"
            )["documentation_toc"]
        )
    follow = assert_object(toc["section_followthrough"])
    assert follow["entries"] == []
    assert follow["unqualified_fragment_link_targets"] == 1
    assert follow["negative_evidence_admissible"] is False
