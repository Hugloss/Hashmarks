from __future__ import annotations

from pathlib import Path

from hashmarks.codemap import CodeMap
from hashmarks.codemap.parsers import classify_parse_error


def test_classify_parse_error_buckets() -> None:
    assert classify_parse_error("SyntaxError: bad") == "syntax"
    assert classify_parse_error("ValueError: bad") == "syntax"
    assert classify_parse_error("python-source-encoding-unqualified") == "encoding"
    assert classify_parse_error("UnicodeDecodeError: bad") == "encoding"
    assert classify_parse_error("native-syntax-unavailable") == "provider-unavailable"
    assert classify_parse_error("native-syntax-provider-changed") == "provider-changed"
    assert classify_parse_error("something else") == "other"


def test_sync_economics_classify_parse_error_causes(tmp_path: Path) -> None:
    (tmp_path / "good.py").write_text("def ok():\n    return 1\n")
    (tmp_path / "broken.py").write_text("def broken(:\n    return 1\n")
    (tmp_path / "bad_bytes.py").write_bytes(b"x = '\xff'\n")
    with CodeMap(tmp_path) as codemap:
        result = codemap.index.sync()
    assert result.parse_errors >= 2
    causes = result.economics["parse_error_causes"]
    assert causes.get("syntax") == 1
    assert causes.get("encoding") == 1


def test_warm_and_partial_sync_report_the_remaining_map_errors(tmp_path: Path) -> None:
    broken = tmp_path / "broken.py"
    broken.write_text("def example():\nreturn 1\n")
    (tmp_path / "encoding.py").write_bytes(b"x = '\xff'\n")
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        warm = cm.index.sync()
        assert warm.parsed_artifacts == 0
        assert warm.economics["parse_errors"] == 2
        assert warm.economics["parse_error_causes"] == {"syntax": 1, "encoding": 1}
        broken.write_text("def example():\n    return 1\n")
        partial = cm.index.sync(["broken.py"])
        assert partial.parse_errors == 0
        assert partial.economics["parse_errors"] == 1
        assert partial.economics["parse_error_causes"] == {"encoding": 1}
        assert cm.source.symbol("example")["matches"]
