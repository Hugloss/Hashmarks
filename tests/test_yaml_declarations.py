"""Selected YAML syntax stays authored evidence, never interpretation."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from hashmarks.codemap import (
    CodeMap,
    RepositoryDeclarationProviderError,
    YamlDeclarations,
)
from hashmarks.codemap.repository_declaration_contract import MAX_GROUPS
from hashmarks.codemap.yaml_declarations import MAX_YAML_BYTES

_FIELDS = ("metadata.name", "metadata.owner", "spec.system", "spec.lifecycle")


def _write(root: Path, name: str, content: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _observe(root: Path, *paths: str) -> dict:
    with CodeMap(root) as repository:
        repository.index.sync()
        return repository.declarations.discover(
            [YamlDeclarations(paths, fields=_FIELDS)]
        )


def _values(packet: dict) -> dict[str, dict]:
    return {
        group["group_id"]: group["declarations"][0]["value"]["fields"]
        for group in packet["declarations"]["groups"]
    }


def test_yaml_fields_are_reported_per_document(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "configs/values.yaml",
        "nested: {metadata: {name: unselected-marker}}\n",
    )
    _write(
        tmp_path,
        "records.yml",
        "metadata: {name: one, owner: team}\nspec: {system: demo}\n"
        "---\n[skip]\n---\nmetadata: {name: two}\n",
    )
    packet = _observe(tmp_path, "configs/values.yaml", "records.yml", "missing.yaml")
    assert _values(packet) == {
        "configs/values.yaml#0": {},
        "records.yml#0": {
            "metadata.name": "one",
            "metadata.owner": "team",
            "spec.system": "demo",
        },
        "records.yml#2": {"metadata.name": "two"},
    }
    assert "unselected-marker" not in json.dumps(packet)
    provider = packet["providers"][0]
    assert provider["provenance"]["negative_evidence_admissible"] is False
    assert provider["provenance"]["missing_selected_paths"] == ["missing.yaml"]
    assert all(
        group["coverage"]["state"] == "incomplete"
        for group in packet["declarations"]["groups"]
    )
    assert (
        _observe(tmp_path, "configs/values.yaml", "records.yml", "missing.yaml")
        == packet
    )
    _write(tmp_path, "records.yml", "metadata: {name: changed}\n")
    after = _observe(tmp_path, "configs/values.yaml", "records.yml", "missing.yaml")
    assert _values(after)["records.yml#0"] == {"metadata.name": "changed"}
    assert provider["inputs"] != after["providers"][0]["inputs"]


def test_missing_and_non_scalar_fields_are_omitted(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "values.yaml",
        "metadata:\n  name: demo\n  owner:\n    tier: backend\n",
    )
    packet = _observe(tmp_path, "values.yaml")
    assert _values(packet)["values.yaml#0"] == {"metadata.name": "demo"}


def test_provider_validates_paths_and_fields() -> None:
    with pytest.raises(ValueError, match="unique exact paths"):
        YamlDeclarations(("a.yaml", "a.yaml"))
    with pytest.raises(ValueError, match="must not contain"):
        YamlDeclarations(("../escape.yaml",))
    with pytest.raises(ValueError, match="dotted names"):
        YamlDeclarations(("a.yaml",), fields=(".leading",))


def test_yaml_scalar_text_preserves_authored_values(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "values.yaml",
        "metadata: {name: 001, owner: [on, off, true, null, 2025-01-01]}\n"
        "spec: {system: false, lifecycle: .inf}\n",
    )
    assert _values(_observe(tmp_path, "values.yaml"))["values.yaml#0"] == {
        "metadata.name": "001",
        "metadata.owner": ["on", "off", "true", "null", "2025-01-01"],
        "spec.system": "false",
        "spec.lifecycle": ".inf",
    }


@pytest.mark.parametrize(
    "source",
    [
        "metadata: {name: original, name: other}",
        "metadata: {name: one}\nmetadata: {name: two}",
        "metadata: {<<: {name: inherited}}",
        "unused: &base {name: alias}\nmetadata: *base",
        "metadata: {name: !!str tagged}",
        "metadata: {name: [malformed}",
        "metadata: {name: example}\n---\n" + "[" * 100 + "]" * 100,
        "---\n{}\n" * (MAX_GROUPS + 1),
        "unused: " + "x" * MAX_YAML_BYTES,
    ],
    ids=[
        "duplicate-field",
        "duplicate-parent",
        "merge",
        "alias",
        "tag",
        "malformed",
        "depth",
        "documents",
        "bytes",
    ],
)
def test_unqualified_yaml_fails_without_partial_values_or_error_snippets(
    tmp_path: Path, source: str
) -> None:
    _write(
        tmp_path,
        "values.yaml",
        "metadata: {name: first}\n---\n" + source + " # unselected-marker\n",
    )
    with pytest.raises(RepositoryDeclarationProviderError) as error:
        _observe(tmp_path, "values.yaml")
    assert "unselected-marker" not in str(error.value)


def test_yaml_dependency_is_optional(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write(tmp_path, "values.yaml", "metadata: {name: first}\n")
    monkeypatch.setitem(sys.modules, "yaml", None)
    with pytest.raises(RepositoryDeclarationProviderError, match="PyYAML"):
        _observe(tmp_path, "values.yaml")


def test_empty_selection_observes_only_mapping_document_scopes(tmp_path: Path) -> None:
    _write(tmp_path, "one.yaml", "metadata: {name: unselected-marker}\n")
    with CodeMap(tmp_path) as cm:
        cm.index.sync()
        packet = cm.declarations.discover([YamlDeclarations(("one.yaml",))])
    assert _values(packet) == {"one.yaml#0": {}}
    assert "unselected-marker" not in json.dumps(packet)


def test_yaml_fields_require_explicit_nonempty_key_components() -> None:
    for fields in (("",), ("one. .name",), ("name", "name"), ("a..b",)):
        with pytest.raises(ValueError):
            YamlDeclarations(("one.yaml",), fields=fields)
    with pytest.raises(ValueError):
        YamlDeclarations((" one.yaml",))


@pytest.mark.parametrize("visibility", ["deny", "outline"])
def test_hidden_yaml_cannot_supply_selected_fields(
    tmp_path: Path, visibility: str
) -> None:
    _write(tmp_path, "values.yaml", "metadata: {name: unselected-marker}\n")
    _write(
        tmp_path,
        ".hashmarks-context.toml",
        f'[[rule]]\npattern = "values.yaml"\nvisibility = "{visibility}"\n',
    )
    with pytest.raises(RepositoryDeclarationProviderError):
        _observe(tmp_path, "values.yaml")
