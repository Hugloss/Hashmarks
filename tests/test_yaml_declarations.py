"""Selected YAML syntax stays authored evidence, never interpretation."""

from __future__ import annotations

from pathlib import Path

import pytest

from hashmarks.codemap import CodeMap, YamlDeclarations

pytest.importorskip("yaml")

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
        "helm/values.yaml",
        "backstage:\n  metadata:\n    name: demo-api\n    owner: platform-team\n",
    )
    _write(
        tmp_path,
        "catalog-info.yaml",
        "apiVersion: backstage.io/v1alpha1\nkind: Component\nmetadata:\n"
        "  name: demo-api\n  owner: platform-team\nspec:\n  system: demo\n"
        "  lifecycle: production\n---\napiVersion: backstage.io/v1alpha1\n"
        "kind: Resource\nmetadata:\n  name: demo-db\nspec:\n  system: demo\n",
    )
    packet = _observe(tmp_path, "helm/values.yaml", "catalog-info.yaml")
    values = _values(packet)
    assert values["catalog-info.yaml#0"] == {
        "metadata.name": "demo-api",
        "metadata.owner": "platform-team",
        "spec.system": "demo",
        "spec.lifecycle": "production",
    }
    assert values["catalog-info.yaml#1"] == {
        "metadata.name": "demo-db",
        "spec.system": "demo",
    }
    assert len(packet["declarations"]["groups"]) == 3  # Two catalog documents.
    assert packet["providers"][0]["provenance"]["negative_evidence_admissible"] is False


def test_missing_and_non_scalar_fields_are_omitted(tmp_path: Path) -> None:
    _write(
        tmp_path,
        "values.yaml",
        "metadata:\n  name: demo\n  labels:\n    tier: backend\n",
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
