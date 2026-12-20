"""Source-qualified verifier roles and bounded shared-support applicability.

Conftest/configuration ancestry is an applicability observation, not a claim
that every descendant consumes a fixture or is collected by a test runner.
Imports and literal file reads remain with the existing relevance owner.
"""

from __future__ import annotations

import ast
import configparser
import tomllib
from collections.abc import Mapping
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, cast

from hashmarks.paths import normalize_relative_path
from hashmarks.python_ast_cache import parse_python_ast

from .python_binding_scope import PythonScopes
from .repository_domains import RepositoryDomain, classify_repository_path
from .repository_observation import evidence_identity
from .source_binding_contract import BindingObservationBound
from .verification_context import MAX_CONTEXT_ANCESTORS
from .verification_defaults import VERIFICATION_RELEVANCE_DEFAULTS
from .verification_plan import _UnqualifiedNominationMember
from .verification_reference_syntax import python_test_declarations

if TYPE_CHECKING:
    from .evidence_verification import RepositoryVerification
    from .verification_relevance_model import _VerificationRelevanceState

_SUPPORT_SCAN_LIMIT = 512
_INI_CONFIG = {
    "pytest.ini": "pytest",
    ".pytest.ini": "pytest",
    "tox.ini": "pytest",
    "setup.cfg": "tool:pytest",
}
_JS_SUFFIXES = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"}
_PYTEST_NAME_OPTIONS = {
    "python_files",
    "python_classes",
    "python_functions",
}
_PYTEST_SELECTION_OPTIONS = _PYTEST_NAME_OPTIONS | {
    "addopts",
    "testpaths",
    "norecursedirs",
    "pythonpath",
}
_PYTEST_TOML_CONFIG = {"pytest.toml", ".pytest.toml"}
_PathDetails = tuple[str, str, list[str]]


def _pytest_flag_write(tree: ast.Module, targets: set[ast.AST]) -> bool:
    """Keep writes that could set a flag on a module, class or collected object."""
    if not targets:
        return False
    if any(isinstance(target, ast.Attribute) for target in targets):
        # The receiver may alias a collected object. Leave native selection open.
        return True
    try:
        syntax = PythonScopes(tree)
    except BindingObservationBound:
        return True
    return (
        "__test__" in syntax.root.bindings
        or "__test__" in syntax.root.external_writes
        or any(
            scope.kind == "class"
            and scope.parent is syntax.root
            and "__test__" in scope.bindings
            for scope in syntax.scopes
        )
    )


def _pytest_dynamic_features(tree: ast.Module) -> list[str]:
    features: set[str] = set()
    flag_targets: set[ast.AST] = set()
    annotation_only: set[ast.AST] = set()
    for node in ast.walk(tree):
        match node:
            case ast.Name(id="pytest_plugins"):
                features.add("pytest-plugin-consumers-not-observed")
            case (
                ast.Name(id="__test__", ctx=ast.Store() | ast.Del())
                | ast.Attribute(attr="__test__", ctx=ast.Store() | ast.Del())
                | ast.alias(asname="__test__")
                | ast.alias(name="__test__", asname=None)
            ):
                flag_targets.add(node)
            case ast.AnnAssign(
                target=ast.Name(id="__test__") | ast.Attribute(attr="__test__"),
                value=None,
            ):
                annotation_only.add(node.target)
            case ast.Attribute(attr="getfixturevalue"):
                features.add("dynamic-fixture-consumers-not-observed")
            case (
                ast.FunctionDef(name="pytest_generate_tests")
                | ast.AsyncFunctionDef(name="pytest_generate_tests")
            ):
                features.add("dynamic-test-generation-not-observed")
    if _pytest_flag_write(tree, flag_targets - annotation_only):
        features.add("pytest-test-flag-not-interpreted")
    return sorted(features)


def _python_path_details(raw: bytes, *, conftest: bool) -> _PathDetails:
    try:
        tree = parse_python_ast(raw)
    except (SyntaxError, ValueError, UnicodeError):
        return "unknown", "python-source-syntax-unqualified", []
    unsupported = _pytest_dynamic_features(tree)
    if conftest:
        return "verification-support", "pytest-conftest", unsupported
    if "pytest-test-flag-not-interpreted" in unsupported:
        return "unknown", "pytest-test-flag-not-interpreted", unsupported
    try:
        if (
            next(python_test_declarations(tree, raw, include_methods=True), None)
            is not None
        ):
            return "verifier", "python-test-declaration", unsupported
    except BindingObservationBound:
        return "unknown", "python-test-declarations-unqualified", unsupported
    return "verification-support", "test-domain-support-source", unsupported


class _AuthoredIniOptions(configparser.ConfigParser):
    """Use the stdlib parser with its supported case-preserving extension."""

    def optionxform(self, optionstr: str) -> str:
        return optionstr


def _ini_options(name: str, raw: bytes) -> Mapping[str, object] | None:
    parser = _AuthoredIniOptions(interpolation=None, strict=True, default_section="")
    try:
        parser.read_string(raw.decode("utf-8"))
    except (UnicodeError, configparser.Error):
        raise _UnqualifiedNominationMember(
            "pytest-configuration-syntax-unqualified"
        ) from None
    # pytest.ini itself establishes the configuration location, even if empty.
    section = _INI_CONFIG[name]
    if parser.has_section(section):
        return dict(parser.items(section))
    return {} if name in {"pytest.ini", ".pytest.ini"} else None


def _test_filename(path: PurePosixPath) -> bool:
    return (
        ".test." in path.name
        or ".spec." in path.name
        or path.name.endswith("_test.go")
        or "__tests__" in path.parts
    )


class VerificationSupportMixin:
    def _verification_pythonpath_context(
        self, state: _VerificationRelevanceState, path: str
    ) -> tuple[str, ...]:
        """Retain one explicit pytest import context, without choosing a config.

        Only a single source-qualified declaration with a TOML string array is
        supported. Configuration precedence, ini tokenization, plugins and
        runtime imports remain native/external; none is reconstructed here.
        """
        if path in state.pythonpath_contexts:
            return state.pythonpath_contexts[path]
        state.pythonpath_contexts[path] = ()
        if not path.endswith(
            ".py"
        ) or RepositoryDomain.TEST not in classify_repository_path(path):
            return ()
        members: list[dict[str, object]] = []
        declared = self._pytest_selection_declarations(path, members, reconcile=False)
        if state.inputs is not None:
            # Missing or competing declarations can suppress the entire context.
            state.inputs.record(members)
        declarations = cast("list[dict[str, object]]", declared.get("declarations", []))
        if declared.get("state") != "declared" or len(declarations) != 1:
            return ()
        declaration = declarations[0]
        options = cast("Mapping[str, object]", declaration["options"])
        configured = options.get("pythonpath")
        if (
            not isinstance(configured, list)
            or not configured
            or len(configured) > 32
            or any(
                not isinstance(root, str)
                or not root
                or PurePosixPath(root).is_absolute()
                for root in configured
            )
        ):
            return ()
        parent = PurePosixPath(str(declaration["path"])).parent
        roots: list[str] = []
        try:
            for root in configured:
                roots.append(
                    normalize_relative_path((parent / root).as_posix(), allow_root=True)
                )
        except ValueError:
            return ()
        state.import_owner_contributors.setdefault(path, set()).add(
            str(declaration["path"])
        )
        state.import_context_evidence[path] = {
            "kind": "declared-pytest-pythonpath",
            "declaration": declaration,
            "roots": roots,
            "configuration_resolution": "not-performed",
            "native_collection": "not-observed",
            "runtime_import": "not-established",
            "supporting_source_members": members,
        }
        state.pythonpath_contexts[path] = tuple(roots)
        return tuple(roots)

    @staticmethod
    def _verification_candidate_import_context(
        state: _VerificationRelevanceState, path: str
    ) -> dict[str, object]:
        paths = {state.edit_path, path, *state.indirect_via_paths.get(path, ())}
        contexts = {
            ref: context
            for ref, context in state.import_context_evidence.items()
            if ref in paths
        }
        if not contexts:
            return {}
        context = dict(
            contexts.get(path, {"kind": "contributing-pytest-pythonpath-contexts"})
        )
        context["contributing_contexts"] = contexts
        members: dict[str, dict[str, object]] = {}
        for value in contexts.values():
            for member in cast(
                "list[dict[str, object]]", value["supporting_source_members"]
            ):
                members[str(member["path"])] = member
        context["supporting_source_members"] = list(members.values())
        return {"import_context": context}

    """Extend the verification owner with syntax and scope observations only."""

    def _pytest_config_options(
        self, filename: str, raw: bytes
    ) -> Mapping[str, object] | None:
        """Observe an authored configuration without choosing a native winner."""
        if TYPE_CHECKING:
            self = cast("RepositoryVerification", self)
        if filename == "pyproject.toml":
            return self._pytest_manifest_options(raw)
        if filename in _PYTEST_TOML_CONFIG:
            options = tomllib.loads(raw.decode("utf-8")).get("pytest", {})
            if not isinstance(options, Mapping):
                raise _UnqualifiedNominationMember("pytest-configuration-options")
            return options
        return _ini_options(filename, raw)

    def _pytest_selection_options(self, filename: str, raw: bytes) -> dict[str, object]:
        options = self._pytest_config_options(filename, raw)
        return (
            {
                key: options[key]
                for key in sorted(_PYTEST_SELECTION_OPTIONS)
                if key in options
            }
            if isinstance(options, Mapping)
            else {}
        )

    def _pytest_selection_declarations(
        self, path: str, members: list[dict[str, object]], *, reconcile: bool
    ) -> dict[str, object]:
        """Retain source declarations, never reproduce pytest's selection rules."""
        if TYPE_CHECKING:
            self = cast("RepositoryVerification", self)
        declarations: list[dict[str, object]] = []
        try:
            parent = PurePosixPath(path).parent
            ancestors = (parent, *parent.parents)
            if len(ancestors) > MAX_CONTEXT_ANCESTORS:
                raise _UnqualifiedNominationMember("manifest-ancestor-limit")
            for ancestor in ancestors:
                for filename in (
                    "pyproject.toml",
                    *sorted(_PYTEST_TOML_CONFIG),
                    *_INI_CONFIG,
                ):
                    manifest = (ancestor / filename).as_posix()
                    raw = self._nomination_source_member(
                        manifest, members, reconcile=reconcile
                    )
                    if raw is None:
                        continue
                    selected = self._pytest_selection_options(filename, raw)
                    if selected:
                        declarations.append({"path": manifest, "options": selected})
        except (_UnqualifiedNominationMember, UnicodeError, tomllib.TOMLDecodeError):
            return {
                "state": "unknown",
                "declarations": declarations,
                "reason": "pytest-selection-configuration-unqualified",
                "collection": "not-observed",
                "selection_authority": "native-pytest",
                "configuration_resolution": "not-performed",
            }
        return {
            "state": "declared" if declarations else "not-observed",
            "declarations": declarations,
            "custom_name_patterns": any(
                _PYTEST_NAME_OPTIONS.intersection(
                    cast(Mapping[str, object], row["options"])
                )
                for row in declarations
            ),
            "collection": "not-observed",
            "selection_authority": "native-pytest",
            "configuration_resolution": "not-performed",
        }

    def _native_path_details(self, path: PurePosixPath, raw: bytes) -> _PathDetails:
        if TYPE_CHECKING:
            self = cast("RepositoryVerification", self)
        try:
            tree = self._verification_syntax(path.as_posix(), raw)
            if tree is None:
                return "unknown", "native-source-syntax-unavailable", []
            if _test_filename(path):
                return "verifier", "native-test-file-syntax", []
            if path.suffix in {".js", ".mjs", ".cjs"}:
                if self._tree_test_import(tree, raw):
                    return "verifier", "node-test-import", []
        except (ImportError, LookupError, OSError, RuntimeError, TypeError, ValueError):
            return "unknown", "native-source-syntax-unqualified", []
        return "verification-support", "test-domain-support-source", []

    def _support_path_details(self, rel: str, raw: bytes) -> _PathDetails:
        if TYPE_CHECKING:
            self = cast("RepositoryVerification", self)
        path = PurePosixPath(rel)
        if path.name == "conftest.py":
            return _python_path_details(raw, conftest=True)
        if (
            path.name == "pyproject.toml"
            or path.name in _PYTEST_TOML_CONFIG
            or path.name in _INI_CONFIG
        ):
            try:
                if self._pytest_config_options(path.name, raw) is not None:
                    return "verification-support", "pytest-configuration", []
            except (
                _UnqualifiedNominationMember,
                UnicodeError,
                tomllib.TOMLDecodeError,
            ):
                return "unknown", "pytest-configuration-syntax-unqualified", []
            if path.name in _INI_CONFIG:
                return "source", "repository-source", []
        return self._test_domain_details(path, raw)

    def _test_domain_details(self, path: PurePosixPath, raw: bytes) -> _PathDetails:
        if RepositoryDomain.TEST not in classify_repository_path(path.as_posix()):
            return "source", "repository-source", []
        if path.suffix == ".py":
            return _python_path_details(raw, conftest=False)
        if path.suffix in _JS_SUFFIXES or path.suffix == ".go":
            return self._native_path_details(path, raw)
        return "verification-support", "test-domain-repository-member", []

    def _verification_reference_role(
        self, state: _VerificationRelevanceState, path: str
    ) -> str:
        """Keep role inputs even if this reference never reaches a candidate row."""
        role = self._verification_path_kind(path, reconcile=False)
        if state.inputs is not None:
            state.inputs.record_support(role)
        return str(role["kind"])

    def _verification_path_kind(
        self, path: str, *, reconcile: bool = True
    ) -> dict[str, object]:
        """Classify a qualified member, never promote a test-directory helper."""
        if TYPE_CHECKING:
            self = cast("RepositoryVerification", self)
        rel = normalize_relative_path(path, allow_root=False)
        if reconcile:
            self.source.ensure_current(rel)
        member, raw = self.source._bounded_source_observation(
            rel, VERIFICATION_RELEVANCE_DEFAULTS.source_member_bytes
        )
        supporting = [member]
        selection = None
        if member.get("state") == "known-present" and raw is not None:
            kind, reason, unsupported = self._support_path_details(rel, raw)
            if PurePosixPath(rel).suffix == ".py":
                selection = self._pytest_selection_declarations(
                    rel, supporting, reconcile=reconcile
                )
                if selection["state"] == "unknown" or selection.get(
                    "custom_name_patterns"
                ):
                    kind, reason = "unknown", "pytest-selection-scope-unqualified"
            if (
                kind in {"verifier", "verification-support"}
                and PurePosixPath(rel).suffix in _JS_SUFFIXES | {".go"}
                and self.source.member(rel, include_bytes=True)[0] != member
            ):
                kind, reason = "unknown", "source-changed-during-observation"
        else:
            kind = "unknown"
            reason = str(member.get("reason") or "source-evidence-unqualified")
            unsupported = []
        payload: dict[str, object] = {
            "path": rel,
            "kind": kind,
            "reason": reason,
            "source_member_revision": member.get("member_revision"),
            "supporting_source_members": supporting,
            "unsupported_features": unsupported,
            "authority": "repository-source-syntax-only",
            "collection_authority": "external",
            "native_collection": "not-observed",
            "negative_evidence_admissible": False,
            "native_selection": selection,
        }
        self._verification_attach_ecmascript_static(rel, payload, supporting)
        return {
            **payload,
            "evidence_identity": evidence_identity(
                "hashmarks.verification-path-role.v1", payload
            ),
        }

    def _support_candidate_paths(self, path: str) -> list[str]:
        if TYPE_CHECKING:
            self = cast("RepositoryVerification", self)
        parent = PurePosixPath(path).parent.as_posix()
        paths = self.store.paths_under("" if parent == "." else parent)
        return sorted(
            target
            for target in paths
            if target != path
            and target.endswith(".py")
            and RepositoryDomain.TEST in classify_repository_path(target)
        )

    def _support_relationship(
        self, source: dict[str, object], target: dict[str, object]
    ) -> dict[str, object]:
        if TYPE_CHECKING:
            self = cast("RepositoryVerification", self)
        relation = (
            "pytest-conftest-scope"
            if source["reason"] == "pytest-conftest"
            else "pytest-configuration-scope"
        )
        return {
            **self.relationship_evidence(
                source=str(source["path"]),
                target=str(target["path"]),
                classification="related",
                relation_kind=relation,
                provenance="qualified-source-syntax-and-directory-ancestry",
            ),
            "source_member_revision": source["source_member_revision"],
            "target_member_revision": target["source_member_revision"],
            "supporting_source_members": [
                *cast("list[dict[str, object]]", source["supporting_source_members"]),
                *cast("list[dict[str, object]]", target["supporting_source_members"]),
            ],
            "qualification": "structural-applicability-only",
            "fixture_consumption": "unknown",
            "collection": "unknown",
        }

    def _support_scope_rows(
        self, source: dict[str, object], candidates: list[str]
    ) -> tuple[list[dict[str, object]], list[str], list[str]]:
        rows: list[dict[str, object]] = []
        unresolved: list[str] = []
        unsupported: set[str] = set(cast("list[str]", source["unsupported_features"]))
        for path in candidates[:_SUPPORT_SCAN_LIMIT]:
            target = self._verification_path_kind(path)
            unsupported.update(cast("list[str]", target["unsupported_features"]))
            if target["kind"] == "verifier":
                rows.append(self._support_relationship(source, target))
            elif target["kind"] == "unknown":
                unresolved.append(path)
        return rows, unresolved, sorted(unsupported)

    def _verification_support_scope(
        self, source: dict[str, object], *, limit: int
    ) -> dict[str, object]:
        """Project one qualified source role; dynamic consumer scope stays unknown."""
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError("verification support limit must be between 1 and 1000")
        path = str(source["path"])
        applicable = source["reason"] in {"pytest-conftest", "pytest-configuration"}
        candidates = self._support_candidate_paths(path) if applicable else []
        rows, unresolved, unsupported = self._support_scope_rows(source, candidates)
        truncated = len(candidates) > _SUPPORT_SCAN_LIMIT or len(rows) > limit
        reasons = [
            "dynamic-collection-and-fixture-consumption-not-observed"
            if applicable
            else "explicit-reference-evidence-required"
        ]
        reasons.extend(unsupported)
        if unresolved:
            reasons.append("candidate-source-evidence-unqualified")
        if truncated:
            reasons.append("support-projection-bounded")
        payload: dict[str, object] = {
            "path": source["path"],
            "scope": "indexed-python-test-descendants" if applicable else "unknown",
            "scope_root": PurePosixPath(path).parent.as_posix(),
            "targets": [row["target"] for row in rows[:limit]],
            "relationships": rows[:limit],
            "supporting_source_members": source["supporting_source_members"],
            "candidate_count": len(candidates),
            "observed_candidate_count": min(len(candidates), _SUPPORT_SCAN_LIMIT),
            "unqualified_candidates": unresolved,
            "completeness": "incomplete" if truncated or unresolved else "unknown",
            "projection_completeness": "incomplete" if truncated else "complete",
            "truncated": truncated,
            "negative_evidence_admissible": False,
            "unsupported_features": unsupported,
            "reasons": reasons,
        }
        return {
            **payload,
            "evidence_identity": evidence_identity(
                "hashmarks.verification-support-scope.v1", payload
            ),
        }
