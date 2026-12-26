"""Reusing parser metadata must preserve the complete canonical artifact address."""

import hashlib
import json
from dataclasses import replace
from unittest.mock import patch

import pytest

from hashmarks.codemap import parsers, providers
from hashmarks.codemap.model import ArtifactBinding
from hashmarks.codemap.providers import TreeSitterRangeProvider


def _reference(digest: str, language: str, grammar: str, parser: str) -> str:
    payload = json.dumps(
        {
            "schema": parsers.CODEMAP_SCHEMA,
            "parser": parser,
            "grammar": grammar,
            "file_digest": digest,
            "language": language,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(parsers._ARTIFACT_KEY_DOMAIN + payload).hexdigest()


@pytest.mark.parametrize(
    "digest", ["", "0" * 64, 'é\n"file_digest":""', "abc\\xyz", "🧭\x00\ud800"]
)
def test_artifact_address_matches_full_json_for_escaped_inputs(digest: str) -> None:
    signature = 'provider:"file_digest":""\\\n版本'
    key = _reference(digest, "typescript", "tsx", signature)
    binding = ArtifactBinding(key, digest, "typescript", signature)
    assert parsers.matches_artifact_key(binding, key, path="a.tsx")
    assert not parsers.matches_artifact_key(binding, key, path="a.ts")
    for changed in (
        replace(binding, file_digest=digest + "x"),
        replace(binding, language="javascript"),
        replace(binding, parser=signature + "x"),
    ):
        assert not parsers.matches_artifact_key(changed, key, path="a.tsx")


def test_unique_digests_share_only_metadata_and_resample_provider() -> None:
    provider = TreeSitterRangeProvider()
    with (
        patch.object(provider, "signature", return_value="sampled-tsx") as signature,
        patch.object(
            parsers, "_artifact_payload", wraps=parsers._artifact_payload
        ) as encode,
    ):
        parsers._cached_artifact_key.cache_clear()
        parsers._artifact_key_parts.cache_clear()
        for i in range(128):
            digest = f"member-{i}"
            key = parsers.artifact_key_for(
                digest, "typescript", range_provider=provider, path="owner.tsx"
            )
            assert key == _reference(
                digest, "typescript", "tsx", parsers.NODE_PARSER + "+sampled-tsx"
            )
        assert signature.call_count == 128
        assert encode.call_count == 1
        assert encode.call_args.args[0] == ""


def test_schema_and_domain_changes_preserve_canonical_encoding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    args = ("same", "go", "go", "parser")
    initial = parsers._artifact_key(*args)
    monkeypatch.setattr(parsers, "CODEMAP_SCHEMA", "other-schema")
    changed = parsers._artifact_key(*args)
    assert changed == _reference(*args) != initial
    monkeypatch.setattr(parsers, "_ARTIFACT_KEY_DOMAIN", b"other-domain\0")
    assert parsers._artifact_key(*args) == _reference(*args) != changed


def test_provider_pair_reuse_tracks_both_versions_and_grammar() -> None:
    provider = TreeSitterRangeProvider(version='v"1', binding_version="β")
    providers._cached_versions.cache_clear()
    with (
        patch.object(provider, "supports", return_value=True),
        patch.object(providers.json, "dumps", wraps=json.dumps) as encode,
    ):
        first = provider.signature("typescript")
        assert provider.signature("typescript") == first
        assert provider.signature("tsx") != first
        assert encode.call_count == 1
        provider.version = "v2"
        second = provider.signature("typescript")
        provider._binding_version = "v3"
        assert provider.signature("typescript") != second != first
        assert encode.call_count == 3


def test_oversized_metadata_bypasses_reuse() -> None:
    args = ("digest", "go", "go", "x" * 513)
    with patch.object(parsers, "_artifact_key_parts", side_effect=AssertionError):
        assert parsers._artifact_key(*args) == _reference(*args)
    provider = TreeSitterRangeProvider(version="x" * 256, binding_version="v")
    with (
        patch.object(provider, "supports", return_value=True),
        patch.object(providers, "_cached_versions", side_effect=AssertionError),
    ):
        assert provider.signature("python") is not None


def test_repeated_digest_keeps_live_provider_and_bounded_encoding() -> None:
    provider = TreeSitterRangeProvider()
    cache = parsers._cached_artifact_key
    cache.cache_clear()
    try:
        with patch.object(
            provider, "signature", side_effect=["one", "one", "two"]
        ) as sample:
            keys = [
                parsers.artifact_key_for(
                    "digest", "typescript", range_provider=provider, path="owner.tsx"
                )
                for _ in range(3)
            ]
        assert sample.call_count == 3
        assert keys[0] == keys[1] != keys[2]
        assert cache.cache_info().hits == 1
        assert keys[2] == _reference(
            "digest", "typescript", "tsx", parsers.NODE_PARSER + "+two"
        )
        for n in range(300):
            parsers._artifact_key(str(n), "python", "python", "parser")
        assert cache.cache_info().currsize == 256
        with patch.object(parsers, "_cached_artifact_key", side_effect=AssertionError):
            for digest, parser in (("x" * 129, "p"), ("x", "p" * 513)):
                args = (digest, "go", "go", parser)
                assert parsers._artifact_key(*args) == _reference(*args)
    finally:
        cache.cache_clear()
