"""Diagnostic span claims stay bound to the selected Python source bytes."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from contract_assertions import assert_object, assert_records

from hashmarks import CodeMap
from hashmarks.codemap.repository_observation import packet_digest


def _span(data: bytes) -> str:
    return (
        "sha256:"
        + hashlib.sha256(b"hashmarks.repository-evidence-span.v1\0" + data).hexdigest()
    )


def _request(**claims: object) -> list[dict[str, object]]:
    return [
        {
            "bundle_id": "diagnostic",
            "producer": {},
            "scope": {},
            "completeness": "complete",
            "truncation": "complete",
            "anchors": [{"anchor_id": "frame", **claims}],
        }
    ]


def _anchor(packet: dict[str, object]) -> dict[str, object]:
    (bundle,) = assert_records(packet["bundles"])
    (anchor,) = assert_records(bundle["anchors"])
    return anchor


def _evidence(packet: dict[str, object]) -> list[dict[str, object]]:
    (binding,) = assert_records(
        assert_object(packet["repository_evidence"])["bindings"]
    )
    assert binding["binding_id"] == _anchor(packet)["repository_evidence_binding_id"]
    return assert_records(binding["evidence"])


@pytest.mark.parametrize(
    ("first", "other", "other_source"),
    [
        ("def load(): pass\n", "z.ts", "export function load() { return 7; }\n"),
        ("class Container:\n    def load(self): pass\n", "z.py", "def load(): pass\n"),
    ],
)
def test_ambiguous_names_replay_in_binding_order_without_reranking_candidates(
    tmp_path: Path, first: str, other: str, other_source: str
) -> None:
    (tmp_path / "a.py").write_text(first)
    (tmp_path / other).write_text(other_source)
    request = _request(symbol="load")
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        observed = cm.correlation.observe(request, include_relationships=False)
        resolution = assert_object(_anchor(observed)["resolution"])
        assert resolution["state"] == "resolved-ambiguous"
        candidates = [row["path"] for row in assert_records(resolution["candidates"])]
        assert set(candidates) == {"a.py", other}
        assert [row["path"] for row in _evidence(observed)] == candidates[::-1]
        replay = cm.correlation.observe(
            request, include_relationships=False, previous_correlation=observed
        )
    assert _anchor(replay)["resolution"] == resolution
    assert replay["correlation_identity"] == observed["correlation_identity"]


@pytest.mark.parametrize(
    ("prefix", "end", "tail"),
    [
        pytest.param(b"# header\n", b"\n", b"", id="lf"),
        pytest.param(b"# header\r\n", b"\r\n", b"", id="crlf"),
        pytest.param(b"# header\r", b"\n", b"", id="mixed"),
        pytest.param(b"# header\r", b"\r", b"", id="bare-cr"),
        pytest.param(b"# header\n", b"\n", b"# later\r# last\n", id="later-cr"),
    ],
)
def test_python_symbol_proves_only_its_own_original_bytes(
    tmp_path: Path, prefix: bytes, end: bytes, tail: bytes
) -> None:
    first = b"def first(): return 1" + end
    second = b"def second(): return 2" + end
    (tmp_path / "m.py").write_bytes(prefix + first + second + tail)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        assert cm.source.read("m.py::first")["content"] == first.decode().rstrip("\r\n")
        for data, expected in ((first, "proven"), (second, "mismatch")):
            request = _request(symbol="m.py::first", span_identity=_span(data))
            packet = cm.correlation.observe(request, include_relationships=False)
            replay = cm.correlation.observe(
                request, include_relationships=False, previous_correlation=packet
            )
            assert replay["correlation_identity"] == packet["correlation_identity"]
            assert (
                assert_object(_anchor(packet)["source_equivalence"])["state"]
                == expected
            )
            (row,) = _evidence(packet)
            assert row["span_identity"] == _span(first)


@pytest.mark.parametrize("claimed_symbol", [None, "first", "second"])
def test_explicit_physical_line_cannot_identify_a_different_declaration(
    tmp_path: Path, claimed_symbol: str | None
) -> None:
    second = b"def second(): return 2\n"
    (tmp_path / "m.py").write_bytes(b"# header\rdef first(): return 1\n" + second)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        physical = cm.bindings.observe(
            [
                {
                    "binding_id": "line",
                    "evidence": [{"path": "m.py", "start_line": 2, "end_line": 2}],
                }
            ],
            include_relationships=False,
        )
        (binding,) = assert_records(physical["bindings"])
        (span,) = assert_records(binding["evidence"])
        assert span["span_identity"] == _span(second)
        claim = {"symbol": claimed_symbol} if claimed_symbol is not None else {}
        request = _request(path="m.py", line=2, span_identity=_span(second), **claim)
        packet = cm.correlation.observe(request, include_relationships=False)
        replay = cm.correlation.observe(
            request, include_relationships=False, previous_correlation=packet
        )
        assert replay["correlation_identity"] == packet["correlation_identity"]
    anchor = _anchor(packet)
    resolution = assert_object(anchor["resolution"])
    if claimed_symbol == "first":
        assert resolution["state"] == "claim-conflict"
        assert assert_object(anchor["source_equivalence"])["state"] != "proven"
    else:
        assert resolution["state"] == "resolved-unique"
        assert assert_object(resolution["symbol"])["name"] == "second"
        assert assert_object(anchor["source_equivalence"])["state"] == "proven"


@pytest.mark.parametrize("symbol", [None, "m.py::first"])
def test_physical_line_with_multiple_syntax_lines_cannot_prove_symbol_span(
    tmp_path: Path, symbol: str | None
) -> None:
    line = b"def first(): return 1\rdef second(): return 2\n"
    (tmp_path / "m.py").write_bytes(line)
    symbol_claim = {} if symbol is None else {"symbol": symbol}
    request = _request(path="m.py", line=1, span_identity=_span(line), **symbol_claim)
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        packet = cm.correlation.observe(request, include_relationships=False)
        cm.correlation.observe(request, previous_correlation=packet)
    anchor = _anchor(packet)
    resolution = assert_object(anchor["resolution"])
    if resolution["state"] == "resolved-unique":
        assert resolution.get("symbol") is None
    if symbol is not None:
        assert assert_object(anchor["source_equivalence"])["state"] != "proven"
    else:
        assert assert_object(anchor["source_equivalence"])["state"] == "proven"


@pytest.mark.parametrize(
    "legacy_physical_binding", [False, True], ids=["equivalence", "legacy-binding"]
)
def test_replay_rejects_reinstated_equivalence_for_neighbor_span(
    tmp_path: Path,
    legacy_physical_binding: bool,
) -> None:
    first = b"def first(): return 1\n"
    second = b"def second(): return 2\n"
    (tmp_path / "m.py").write_bytes(b"# header\r" + first + second)
    request = _request(symbol="m.py::first", span_identity=_span(second))
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        packet = cm.correlation.observe(request, include_relationships=False)
        # A JSON round trip models the actual historical packet payload.
        forged = json.loads(json.dumps(packet))
        anchor = _anchor(forged)
        if legacy_physical_binding:
            # Older symbol-only observations used the same generic LF binding as
            # an explicit physical line. Reconstruct that historical shape from
            # its public producer to keep every nested observation identity valid.
            physical = cm.correlation.observe(
                _request(path="m.py", line=2, span_identity=_span(second)),
                include_relationships=False,
            )
            forged["repository_evidence"] = physical["repository_evidence"]
            for key in ("repository_evidence_binding_id", "repository_evidence"):
                anchor[key] = _anchor(physical)[key]
        anchor["source_equivalence"] = {
            "state": "proven",
            "basis": [{"kind": "span-identity", "matched": True}],
        }
        forged["correlation_identity"] = "sha256:" + packet_digest(
            str(forged["schema"]),
            {
                key: value
                for key, value in forged.items()
                if key not in {"correlation_identity", "delta_from_previous"}
            },
        )
        reason = "binding references" if legacy_physical_binding else "equivalence"
        with pytest.raises(ValueError, match=reason):
            cm.correlation.observe(request, previous_correlation=forged)
