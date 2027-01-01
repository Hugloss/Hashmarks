"""Preserve native declaration locations instead of implying a unique overload."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from contract_assertions import assert_array, assert_records

from hashmarks.cli import main
from hashmarks.codemap import CodeMap
from hashmarks.mcp_surface import HashmarksMcpSurface


def _fixture(tmp_path: Path, *, same_line: bool = False) -> tuple[Path, Path, Path]:
    repo = tmp_path / "repo"
    repo.mkdir()
    first = "    fun total(base: Int): Int = base"
    second = "    fun total(base: Int, shipping: Int): Int = base + shipping"
    lines = [f"{first}; {second.strip()}"] if same_line else [first, second]
    source = "\n".join(["class Pricing {", *lines, "}"]) + "\n"
    (repo / "Pricing.kt").write_text(source, encoding="utf-8")
    second_column = lines[-1].rindex("total")
    index = tmp_path / "index.json"
    index.write_text(
        json.dumps(
            {
                "metadata": {
                    "toolInfo": {"name": "scip-kotlin", "version": "synthetic"}
                },
                "documents": [
                    {
                        "relativePath": "Pricing.kt",
                        "occurrences": [
                            {
                                "range": [
                                    1,
                                    first.index("total"),
                                    first.index("total") + 5,
                                ],
                                "symbol": "scip-kotlin maven demo 1.0 Pricing#total().",
                                "symbolRoles": 1,
                            },
                            {
                                "range": [
                                    2 if not same_line else 1,
                                    second_column,
                                    second_column + 5,
                                ],
                                "symbol": "scip-kotlin maven demo 1.0 Pricing#total(+1).",
                                "symbolRoles": 1,
                            },
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    return repo, tmp_path / "state", index


def _native_lines(packet: dict[str, object]) -> list[object]:
    return [
        row["lines"]
        for row in assert_records(packet["results"])
        if row["kind"] == "native-definition"
    ]


def _current(cm: CodeMap, monkeypatch: pytest.MonkeyPatch) -> None:
    def generation_status() -> tuple[int, int, bool]:
        generation = cm.store.generation()
        return generation, generation, False

    monkeypatch.setattr(cm.reads, "generation_status", generation_status)


def test_native_overloads_keep_both_locations_and_cannot_claim_uniqueness(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, state, index = _fixture(tmp_path)
    with CodeMap(repo, state_dir=state) as cm:
        cm.index.sync()
        assert cm.native.import_scip(index)["definitions"] == 2
        _current(cm, monkeypatch)
        packet = cm.search.packet("total")
        assert packet["freshness"] == "current"
        assert _native_lines(packet) == [[2, 2], [3, 3]]
        assert packet["observed_exact_match_count"] == 2
        assert packet["uniqueness_evidence"] == "not-applicable"
        assert packet["omissions"] == []
        assert packet["completeness"] == "complete"

        bounded = cm.search.packet("total", limit=1)
        assert len(_native_lines(bounded)) == 1
        assert bounded["truncated"] is True
        assert bounded["uniqueness_evidence"] == "not-admissible"


def test_same_line_native_collision_does_not_claim_complete_uniqueness(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, state, index = _fixture(tmp_path, same_line=True)
    with CodeMap(repo, state_dir=state) as cm:
        cm.index.sync()
        assert cm.native.import_scip(index)["definitions"] == 2
        _current(cm, monkeypatch)
        packet = cm.search.packet("total")
        assert _native_lines(packet) == [[2, 2]]
        assert packet["observed_exact_match_count"] == 1
        assert packet["freshness"] == "current"
        assert packet["uniqueness_evidence"] == "not-admissible"
        assert packet["completeness"] == "incomplete"
        assert packet["omissions"] == ["find-native-definition-locator-collision"]


def test_native_locations_same_library_cli_and_mcp_surface(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo, state, index = _fixture(tmp_path)
    args = ["--workspace", str(repo), "--state-dir", str(state), "find", "total"]
    with CodeMap(repo, state_dir=state) as cm:
        cm.index.sync()
        cm.native.import_scip(index)
        library = cm.search.packet("total")
    assert main(args) == 0
    cli = json.loads(capsys.readouterr().out)
    surface = HashmarksMcpSurface(str(repo), state_dir=str(state))
    try:
        mcp = surface.find("total")
    finally:
        surface.close()
    assert _native_lines(library) == [[2, 2], [3, 3]]
    assert cli == mcp == library


def test_stale_native_prefix_cannot_hide_a_bounded_fresh_suffix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    stale_source = repo / "a_stale.kt"
    fresh_source = repo / "z_fresh.kt"
    stale_lines = [
        f"    fun total({', '.join(f'p{i}: Int' for i in range(n + 1))}): Int = 0"
        for n in range(30)
    ]
    stale_source.write_text(
        "\n".join(["class Old {", *stale_lines, "}"]) + "\n", encoding="utf-8"
    )
    fresh_source.write_text(
        "class New {\n    fun total(base: Int): Int = base\n}\n", encoding="utf-8"
    )

    def capture(name: str, member: Path, count: int) -> Path:
        artifact = tmp_path / f"{name}.json"
        owner = "Old" if name == "old" else "New"
        artifact.write_text(
            json.dumps(
                {
                    "metadata": {"toolInfo": {"name": "scip-kotlin", "version": name}},
                    "documents": [
                        {
                            "relativePath": member.name,
                            "occurrences": [
                                {
                                    "range": [n + 1, 8, 13],
                                    "symbol": f"scip-kotlin maven demo 1.0 {owner}#total(+{n}).",
                                    "symbolRoles": 1,
                                }
                                for n in range(count)
                            ],
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        return artifact

    with CodeMap(repo, state_dir=tmp_path / "state") as cm:
        cm.index.sync()
        assert (
            cm.native.import_scip(capture("old", stale_source, 30))["definitions"] == 30
        )
        # A real source-generation publication invalidates the first producer.
        stale_source.write_text(
            stale_source.read_text(encoding="utf-8") + "// changed\n",
            encoding="utf-8",
        )
        cm.index.sync(["a_stale.kt"])
        assert (
            cm.native.import_scip(capture("fresh", fresh_source, 1))["definitions"] == 1
        )
        raw = cm.store.native_definitions("total", limit=31)
        assert [row["path"] for row in raw] == ["a_stale.kt"] * 30 + ["z_fresh.kt"]
        _current(cm, monkeypatch)
        # limit=10 reads a 30-row native window, all of which are stale.
        bounded = cm.search.packet("total", limit=10)
        assert _native_lines(bounded) == []
        assert bounded["observed_exact_match_count"] == 0
        assert bounded["freshness"] == "current"
        assert bounded["negative_evidence"] == "not-admissible"
        assert bounded["completeness"] == "incomplete"
        assert "find-native-definition-limit" in assert_array(bounded["omissions"])
        # Increasing the existing window sees the later fresh definition.
        wider = cm.search.packet("total", limit=20)
        assert _native_lines(wider) == [[2, 2]]
        assert any(
            row["path"] == "z_fresh.kt" and row["kind"] == "native-definition"
            for row in assert_records(wider["results"])
        )


def test_repeated_observation_of_one_native_locator_remains_exact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, state, index = _fixture(tmp_path)
    metadata = json.loads(index.read_text(encoding="utf-8"))
    metadata["documents"][0]["occurrences"].pop()
    index.write_text(json.dumps(metadata), encoding="utf-8")
    (repo / "Pricing.kt").write_text(
        "class Pricing {\n    fun total(base: Int): Int = base\n}\n",
        encoding="utf-8",
    )
    with CodeMap(repo, state_dir=state) as cm:
        cm.index.sync()
        assert cm.native.import_scip(index)["definitions"] == 1
        _current(cm, monkeypatch)
        # Exact and lexical queries both return the same retained declaration.
        first = cm.search.packet("total")
        assert _native_lines(first) == [[2, 2]]
        assert first["completeness"] == "complete"
        assert first["uniqueness_evidence"] == "admissible-within-declared-scope"
        assert first["omissions"] == []
        assert cm.search.packet("total") == first


def test_fuzzy_native_names_cannot_consume_the_exact_candidate_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    decoys = [f"total_decoy_{n}" for n in range(30)]
    documents = []
    for path, names in (("a_decoys.kt", decoys), ("z_live.kt", ["total"])):
        lines = [f"fun {name}(): Int = 0" for name in names]
        (repo / path).write_text("\n".join(lines) + "\n", encoding="utf-8")
        documents.append(
            {
                "relativePath": path,
                "occurrences": [
                    {
                        "range": [n, 4, 4 + len(name)],
                        "symbol": f"scip-kotlin maven demo 1.0 Pricing#{name}().",
                        "symbolRoles": 1,
                    }
                    for n, name in enumerate(names)
                ],
            }
        )
    index = tmp_path / "index.json"
    index.write_text(
        json.dumps(
            {
                "metadata": {
                    "toolInfo": {"name": "scip-kotlin", "version": "synthetic"}
                },
                "documents": documents,
            }
        ),
        encoding="utf-8",
    )
    with CodeMap(repo, state_dir=tmp_path / "state") as cm:
        cm.index.sync()
        assert cm.native.import_scip(index)["definitions"] == 31
        assert all(
            row["path"] == "a_decoys.kt"
            for row in cm.store.native_definitions("total", limit=30)
        )
        _current(cm, monkeypatch)
        exact = cm.search.packet("total", limit=10)
        assert _native_lines(exact) == [[1, 1]]
        assert [row["path"] for row in assert_records(exact["results"])] == [
            "z_live.kt"
        ]
        assert exact["observed_exact_match_count"] == 1
        assert exact["completeness"] == "complete"
        assert exact["omissions"] == []
        assert exact["uniqueness_evidence"] == "admissible-within-declared-scope"
