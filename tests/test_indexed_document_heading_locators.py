"""Bounded lexical nominations must be requalified as authored headings."""

from pathlib import Path
from unittest.mock import patch

from contract_assertions import assert_object, assert_records

from hashmarks.codemap import CodeMap


def _write(root: Path, path: str, text: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def _layout(root: Path) -> None:
    _write(root, "docs/README.md", "# Topics\n- [Witness](guide.md)\n")
    _write(root, "docs/guide.md", "# Unrelated guide\n")
    _write(root, "docs/actual.md", "# Intro\n\n### Qualified witness nomination\n")
    # Same-line lexical hits in fenced examples and bodies are not headings.
    _write(
        root,
        "docs/a-example.md",
        "# Example\n```md\n### Qualified witness nomination\n```\n",
    )
    _write(root, "docs/b-prose.md", "# Example\nQualified witness nomination.\n")
    _write(root, "docs/private.md", "### Qualified witness nomination\n")
    _write(root, "docs/outline.md", "### Qualified witness nomination\n")
    _write(
        root,
        ".hashmarks-context.toml",
        '[[rule]]\npattern="docs/private.md"\nvisibility="deny"\n'
        '[[rule]]\npattern="docs/outline.md"\nvisibility="outline"\n',
    )
    _write(root, "a.py", "# Qualified witness nomination\n")


def test_exact_heading_is_found_without_unrelated_link_followthrough(
    tmp_path: Path,
) -> None:
    _layout(tmp_path)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        with patch.object(cm.source, "member", wraps=cm.source.member) as reads:
            toc = assert_object(
                cm.context.orient(
                    toc_query="Where do I find qualified witness nomination?"
                )["documentation_toc"]
            )
        observed = [
            call.args[0]
            for call in reads.call_args_list
            if call.kwargs.get("include_bytes")
        ]
        assert observed == [
            "docs/README.md",
            "docs/a-example.md",
            "docs/actual.md",
            "docs/b-prose.md",
        ]
        assert (
            cm.store.lexical_candidates(
                ["qualified", "witness", "nomination"], paths=[]
            )
            == []
        )
        assert [
            row["path"]
            for row in cm.store.lexical_candidates(
                ["qualified", "witness", "nomination"],
                source_only=True,
                paths=["a.py", "docs/outline.md", "docs/private.md"],
            )
        ] == ["a.py"]
    assert toc["selection"] == "all-literal-indexed-heading-terms"
    assert toc["entries"] == []
    matches = assert_object(toc["indexed_heading_locators"])
    rows = assert_records(matches["entries"])
    assert len(rows) == 1
    assert (rows[0]["path"], rows[0]["heading_line"], rows[0]["authored_excerpt"]) == (
        "docs/actual.md",
        3,
        "### Qualified witness nomination",
    )
    assert rows[0]["member_revision"]
    assert matches["negative_evidence_admissible"] is False
    assert toc["negative_evidence_admissible"] is False


def test_indexed_heading_candidates_preserve_bounded_ambiguity(tmp_path: Path) -> None:
    _write(tmp_path, "README.md", "# Intro\n")
    _write(tmp_path, "docs/a.md", "## Semantic transition protocol\n")
    _write(tmp_path, "docs/b.md", "## Semantic transition protocol\n")
    _write(tmp_path, "docs/c.md", "## Semantic transition protocol\n")
    with CodeMap(tmp_path) as cm:
        toc = assert_object(
            cm.context.orient(toc_query="Where is semantic transition protocol?")[
                "documentation_toc"
            ]
        )
    matches = assert_object(toc["indexed_heading_locators"])
    assert [r["path"] for r in assert_records(matches["entries"])] == [
        "docs/a.md",
        "docs/b.md",
    ]
    assert matches["omitted_candidate_paths"] == 1
    assert matches["negative_evidence_admissible"] is False


def test_body_and_fence_only_never_become_heading_or_how_answer(tmp_path: Path) -> None:
    _layout(tmp_path)
    (tmp_path / "docs/actual.md").write_text("Qualified witness nomination.\n")
    with CodeMap(tmp_path) as cm:
        locator = assert_object(
            cm.context.orient(
                toc_query="Where do I find qualified witness nomination?"
            )["documentation_toc"]
        )
        how = assert_object(
            cm.context.orient(toc_query="How do I find qualified witness nomination?")[
                "documentation_toc"
            ]
        )
    assert locator["selection"] == "bounded-partial"
    assert assert_object(locator["indexed_heading_locators"])["entries"] == []
    assert locator["negative_evidence_admissible"] is False
    assert "indexed_heading_locators" not in how
