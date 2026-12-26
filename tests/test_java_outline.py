"""Java outlines are advisory declarations, never call or resolution proof."""

from __future__ import annotations

from pathlib import Path

from contract_assertions import assert_array, assert_object
from test_structural_locality import _codemap, _write

from hashmarks.codemap.model import ParsedArtifact
from hashmarks.codemap.parsers import JAVA_PARSER, parse_source

_SOURCE = """package demo.app;

import java.util.List;
import static java.util.Objects.requireNonNull;

public class Greeter {
    private final String name;

    public Greeter(String name) {
        this.name = requireNonNull(name);
    }

    public String greet(List<String> parts) {
        if (parts.isEmpty()) {
            return name;
        }
        return String.join(",", parts);
    }
}

public interface Namer {
    String name();
}

public enum Colour {
    RED, GREEN
}

public record Point(int x, int y) {
}
"""


def _artifact(source: str = _SOURCE) -> ParsedArtifact:
    return parse_source(source, file_digest="digest", language="java")


def test_java_outline_reports_types_methods_and_imports() -> None:
    artifact = _artifact()
    assert artifact.parser == JAVA_PARSER
    by_qualname = {symbol.qualname: symbol for symbol in artifact.symbols}
    assert by_qualname["Greeter"].kind == "class"
    assert by_qualname["Greeter.Greeter"].kind == "method"
    assert by_qualname["Greeter.greet"].kind == "method"
    assert by_qualname["Namer"].kind == "interface"
    assert by_qualname["Colour"].kind == "enum"
    assert by_qualname["Point"].kind == "record"
    assert by_qualname["Namer.name"].kind == "method"
    targets = sorted(edge.target for edge in artifact.edges)
    assert targets == ["java.util.List", "java.util.Objects.requireNonNull"]


def test_java_outline_ignores_control_flow_and_comments() -> None:
    source = (
        "// public class CommentedOut {\n"
        "public class Real {\n"
        "    public int compute(int value) {\n"
        "        if (value > 0) {\n"
        "            return value;\n"
        "        }\n"
        "        return -value;\n"
        "    }\n"
        "}\n"
    )
    artifact = _artifact(source)
    assert [symbol.name for symbol in artifact.symbols] == ["Real", "compute"]


def test_java_files_are_admitted_with_declarations(tmp_path: Path) -> None:
    _write(tmp_path, "src/Greeter.java", _SOURCE)
    with _codemap(tmp_path) as cm:
        coverage = assert_object(
            cm.structure.navigation_profile(path="src", limit=1)["coverage"]
        )
    assert coverage["admitted_files"] == 1
    java = next(
        assert_object(row)
        for row in assert_array(coverage["languages"])
        if assert_object(row)["language"] == "java"
    )
    assert java["declaration_basis"] == "advisory-outline-with-optional-native-ranges"
    assert type(java["indexed_symbols"]) is int and java["indexed_symbols"] > 0


def test_java_headers_ignore_body_calls_block_comments_and_text_blocks() -> None:
    source = '''/*
import misleading.Example;
class Fake {
*/
class Empty {}
class Outer {
    String value = """
    class Example {}
    String misleading();
    """;
    void call() {
        String brace = "}";
        run();
        return another();
    }
    class Inner {
        public void run() { }
    }
    void last() { }
}
class Next {
    Next() { }
}
'''
    artifact = _artifact(source)
    assert [row.qualname for row in artifact.symbols] == [
        "Empty",
        "Outer",
        "Outer.call",
        "Outer.Inner",
        "Outer.Inner.run",
        "Outer.last",
        "Next",
        "Next.Next",
    ]
    assert artifact.edges == ()
    assert "misleading" not in artifact.outline


def test_java_native_constructor_and_class_ranges_remain_distinct() -> None:
    import pytest

    from hashmarks.codemap.providers import TreeSitterRangeProvider

    pytest.importorskip("tree_sitter_language_pack")
    # Same name and start line defeat nearest-name range matching.
    source = "class Example { Example() {\n  }\n  public void run() {}\n}\n"
    artifact = parse_source(
        source,
        file_digest="digest",
        language="java",
        range_provider=TreeSitterRangeProvider.auto(),
    )
    assert [
        (row.qualname, row.start_line, row.end_line) for row in artifact.symbols
    ] == [
        ("Example.Example", 1, 2),
        ("Example", 1, 4),
        ("Example.run", 3, 3),
    ]


def test_interface_only_file_has_advisory_coverage(tmp_path: Path) -> None:
    _write(tmp_path, "src/Empty.java", "interface Empty {}\n")
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile(path="src", overlap=True)
    assert assert_object(profile["coverage"])["admitted_files"] == 1
    assert assert_object(profile["overlap"])["files_observed"] == 1
    assert profile["targets"] == []


def test_java_native_outline_tracks_native_declarations_only() -> None:
    import pytest

    from hashmarks.codemap.providers import TreeSitterRangeProvider

    pytest.importorskip("tree_sitter_language_pack")
    source = 'class Sample { String label = "omitted"; void run() { int value = 2; } }'
    artifact = parse_source(
        source,
        file_digest="test",
        language="java",
        range_provider=TreeSitterRangeProvider.auto(),
    )
    assert "Sample.run" in artifact.outline
    assert "label" not in artifact.outline and "omitted" not in artifact.outline
    assert "value" not in artifact.outline
