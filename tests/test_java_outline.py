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
