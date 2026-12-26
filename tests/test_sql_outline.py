"""SQL outlines are advisory declarations, never query semantics."""

from __future__ import annotations

from pathlib import Path

from contract_assertions import assert_array, assert_object
from test_structural_locality import _codemap, _write

from hashmarks.codemap.model import ParsedArtifact
from hashmarks.codemap.parsers import SQL_PARSER, parse_source

_SOURCE = """-- Create the jobs table
CREATE TABLE IF NOT EXISTS schema_version (
    version TEXT PRIMARY KEY
);

CREATE TABLE jobs (
    job_id TEXT PRIMARY KEY,
    status TEXT NOT NULL
);

CREATE UNIQUE INDEX idx_jobs_status ON jobs (status);
CREATE VIEW job_summary AS SELECT job_id FROM jobs;
CREATE TRIGGER update_jobs_updated_at
    BEFORE UPDATE ON jobs
    FOR EACH ROW EXECUTE FUNCTION touch_updated_at();
CREATE FUNCTION touch_updated_at() RETURNS trigger AS $$ BEGIN RETURN NEW; END; $$ LANGUAGE plpgsql;

SELECT status FROM jobs WHERE job_id = $1;
"""


def _artifact(source: str = _SOURCE) -> ParsedArtifact:
    return parse_source(source, file_digest="digest", language="sql")


def test_sql_outline_reports_created_objects() -> None:
    artifact = _artifact()
    assert artifact.parser == SQL_PARSER
    by_name = {symbol.name: symbol for symbol in artifact.symbols}
    assert by_name["schema_version"].kind == "table"
    assert by_name["jobs"].kind == "table"
    assert by_name["idx_jobs_status"].kind == "index"
    assert by_name["job_summary"].kind == "view"
    assert by_name["update_jobs_updated_at"].kind == "trigger"
    assert by_name["touch_updated_at"].kind == "function"
    assert len(artifact.symbols) == 6


def test_sql_outline_ignores_selects_and_comments() -> None:
    artifact = _artifact("SELECT 1;\n-- CREATE TABLE fake (id INT);\n")
    assert artifact.symbols == ()


def test_sql_files_are_admitted_with_declarations(tmp_path: Path) -> None:
    _write(tmp_path, "migrations/0001_init.sql", _SOURCE)
    with _codemap(tmp_path) as cm:
        coverage = assert_object(
            cm.structure.navigation_profile(path="migrations", limit=1)["coverage"]
        )
    assert coverage["admitted_files"] == 1
    sql = next(
        assert_object(row)
        for row in assert_array(coverage["languages"])
        if assert_object(row)["language"] == "sql"
    )
    assert sql["declaration_basis"] == "advisory-outline-with-optional-native-ranges"
    assert type(sql["indexed_symbols"]) is int and sql["indexed_symbols"] == 6


def test_sql_excludes_comments_body_strings_and_unsupported_names() -> None:
    source = """/* outer
/* inner */
CREATE TABLE hidden (x integer);
*/
CREATE FUNCTION answer() RETURNS void AS $body$
CREATE TABLE internal_table (x integer);
$body$ LANGUAGE sql;
SELECT '
CREATE VIEW also_hidden AS SELECT 1;
';
CREATE TABLE "too many words" (x integer);
CREATE TABLE data . "truncated name" (x integer);
CREATE VIEW data . "Visible" AS SELECT 'do not include';
"""
    artifact = _artifact(source)
    assert [(row.name, row.signature, row.start_line) for row in artifact.symbols] == [
        ("answer", "CREATE FUNCTION answer", 5),
        ('data."Visible"', 'CREATE VIEW data . "Visible"', 13),
    ]
    assert "do not include" not in artifact.outline


def test_table_only_file_has_advisory_coverage(tmp_path: Path) -> None:
    _write(tmp_path, "src/init.sql", "CREATE TABLE items (id INT);\n")
    with _codemap(tmp_path) as cm:
        profile = cm.structure.navigation_profile(path="src", overlap=True)
    coverage = assert_object(profile["coverage"])
    assert coverage["admitted_files"] == 1
    assert (
        assert_object(assert_array(coverage["languages"])[0])["syntax_qualified_files"]
        is None
    )
    assert assert_object(profile["overlap"])["files_observed"] == 1
    assert profile["targets"] == []
