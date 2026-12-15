from __future__ import annotations

import ast
import json
import tomllib
from collections.abc import Mapping
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, cast

from hashmarks.native_vitest import local_vitest
from hashmarks.operation_contract import operation_response, operation_schema
from hashmarks.paths import normalize_relative_path
from hashmarks.python_ast_cache import parse_python_ast

from .decision_session import ReadScopeOwner, decision_scoped, reconcile_decision
from .ecmascript_syntax import module_declarations
from .go_module_declaration import declared_go_module
from .providers import SourceSyntaxError, SourceSyntaxProvider, source_grammar
from .python_bindings import PythonBindings
from .repository_domains import RepositoryDomain, classify_repository_path
from .repository_observation import evidence_identity
from .source_binding_contract import BindingObservationBound
from .verification_defaults import VERIFICATION_RELEVANCE_DEFAULTS
from .verification_reference_syntax import python_flat_tests

if TYPE_CHECKING:
    from .evidence_verification import RepositoryVerification
    from .providers import StructuralTree
    from .task_evidence_types import (
        AvailableVerificationPlan,
        TaskVerificationPlan,
    )


class _UnqualifiedNominationMember(RuntimeError):
    """A supporting source could not be qualified by the canonical observer."""


def _parse_pytest_manifest(raw: bytes) -> tuple[bool, Mapping[str, object] | None]:
    """Extract the authored pytest table and whether it uses ini_options."""
    try:
        manifest = tomllib.loads(raw.decode("utf-8"))
    except (UnicodeError, tomllib.TOMLDecodeError) as exc:
        raise _UnqualifiedNominationMember("pyproject.toml") from exc
    tool = manifest.get("tool")
    options = tool.get("pytest") if isinstance(tool, Mapping) else None
    if options is None:
        return False, None
    if not isinstance(options, Mapping):
        raise _UnqualifiedNominationMember("pytest-configuration-options")
    if "ini_options" not in options:
        return False, options
    ini = options["ini_options"]
    if len(options) != 1 or not isinstance(ini, Mapping):
        raise _UnqualifiedNominationMember("pytest-configuration-options")
    return True, ini


# Reuse syntax only after the caller has qualified the current member.
# Bound exact byte keys separately from the source owner's admission limit.
_MAX_RETAINED_MANIFEST_BYTES = 64 * 1024
_cached_pytest_manifest = lru_cache(maxsize=16)(_parse_pytest_manifest)


class VerificationPlanMixin:
    """Repository-owned verification *nomination*, never execution authority.

    A legacy argv remains for existing consumers but is only an advisory
    candidate; native tool selection and executable command authority belong
    to the consuming agent or execution system.
    """

    def _pytest_declared(self) -> bool:
        """Only qualified root configuration can strengthen the advisory plan."""
        try:
            raw = self._nomination_source_member("pyproject.toml", [], reconcile=False)
            return raw is not None and self._pytest_manifest_declaration(raw)
        except _UnqualifiedNominationMember:
            return False

    @staticmethod
    def _verification_test_symbol(
        symbol: str | None, qualname: str | None
    ) -> str | None:
        if isinstance(symbol, str) and symbol.startswith("test"):
            return symbol
        if not isinstance(qualname, str):
            return None
        root_symbol = qualname.split(".", 1)[0]
        return root_symbol if root_symbol.startswith("test") else None

    def _python_verification_plan(
        self,
        rel: str,
        symbol: str | None,
        qualname: str | None,
        *,
        pytest_declared: bool | None = None,
    ) -> AvailableVerificationPlan:
        if pytest_declared is None:
            pytest_declared = self._pytest_declared()
        test_symbol = self._verification_test_symbol(symbol, qualname)
        target_arg = f"{rel}::{test_symbol}" if test_symbol else rel
        return {
            "schema": "hashmarks.verification-plan.v1",
            "path": rel,
            "available": True,
            "runner": "pytest",
            "argv": ["python", "-m", "pytest", "-q", target_arg],
            "working_directory": ".",
            "confidence": "high" if pytest_declared else "medium",
            "evidence": "pyproject-pytest-config"
            if pytest_declared
            else "python-test-domain",
            "scope": "test-node" if test_symbol else "test-file",
            "test_symbol": test_symbol,
        }

    def _go_verification_plan(
        self, rel: str, target: Path
    ) -> AvailableVerificationPlan | None:
        if TYPE_CHECKING:
            self = cast("RepositoryVerification", self)
        if (
            not target.name.endswith("_test.go")
            or not (self.workspace / "go.mod").is_file()
        ):
            return None
        package = target.parent.as_posix()
        package_arg = "." if package == "." else f"./{package}"
        return {
            "schema": "hashmarks.verification-plan.v1",
            "path": rel,
            "available": True,
            "runner": "go-test",
            "argv": ["go", "test", package_arg],
            "working_directory": ".",
            "confidence": "high",
            "evidence": "go-mod-plus-test-file",
        }

    @staticmethod
    def _vitest_runner(workspace: Path) -> str | None:
        vitest = local_vitest(workspace)
        if vitest is None:
            return None
        try:
            return vitest.relative_to(workspace).as_posix()
        except ValueError:
            return str(vitest)

    def _javascript_verification_plan(
        self, rel: str, target: Path
    ) -> AvailableVerificationPlan | None:
        if TYPE_CHECKING:
            self = cast("RepositoryVerification", self)
        runner = self._vitest_runner(self.workspace)
        if runner is not None:
            return {
                "schema": "hashmarks.verification-plan.v1",
                "path": rel,
                "available": True,
                "runner": "vitest",
                "argv": [runner, "run", rel],
                "working_directory": ".",
                "confidence": "high",
                "evidence": "local-vitest-plus-test-file",
                "scope": "test-file",
            }
        if target.suffix.lower() not in {".js", ".mjs", ".cjs"}:
            return None
        try:
            source = (self.workspace / rel).read_text(
                encoding="utf-8", errors="replace"
            )
        except OSError:
            source = ""
        if "node:test" not in source and "node:test/" not in source:
            return None
        return {
            "schema": "hashmarks.verification-plan.v1",
            "path": rel,
            "available": True,
            "runner": "node-test",
            "argv": ["node", "--test", rel],
            "working_directory": ".",
            "confidence": "high",
            "evidence": "node-test-import-plus-test-file",
            "scope": "test-file",
        }

    def _typescript_verification_plan(
        self, rel: str, target: Path
    ) -> AvailableVerificationPlan | None:
        if TYPE_CHECKING:
            self = cast("RepositoryVerification", self)
        if target.suffix.lower() not in {".ts", ".tsx", ".mts", ".cts"}:
            return None
        if not (self.workspace / "tsconfig.json").is_file():
            return None
        return {
            "schema": "hashmarks.verification-plan.v1",
            "path": rel,
            "available": True,
            "runner": "typescript-compiler",
            "argv": ["tsc", "--noEmit", "-p", "tsconfig.json"],
            "working_directory": ".",
            "confidence": "medium",
            "evidence": "tsconfig-plus-typescript-test-file",
            "scope": "typescript-project",
        }

    def _polyglot_verification_plan(
        self, rel: str, target: Path
    ) -> AvailableVerificationPlan | None:
        plan = self._go_verification_plan(rel, target)
        if plan is not None:
            return plan
        js_exts = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"}
        if target.suffix.lower() in js_exts:
            plan = self._javascript_verification_plan(rel, target)
            if plan is not None:
                return plan
            plan = self._typescript_verification_plan(rel, target)
            if plan is not None:
                return plan
        return None

    def _nomination_source_member(
        self, rel: str, members: list[dict[str, object]], *, reconcile: bool = True
    ) -> bytes | None:
        """Read one current supporting input through the canonical source owner."""
        if TYPE_CHECKING:
            self = cast("RepositoryVerification", self)
        observation, raw = self.source._bounded_source_observation(
            rel, VERIFICATION_RELEVANCE_DEFAULTS.source_member_bytes
        )
        # Refuse a known oversized/denied input before reconciliation can parse
        # it. Native refresh remains responsible for safe, absent/new or changed
        # contributors that the bounded source observation can admit.
        if reconcile and (
            observation.get("state") == "known-absent"
            or observation.get("state") == "known-present"
            and observation.get("index_state") == "unindexed"
            or observation.get("reason") == "member-revision-mismatch"
        ):
            self.source.ensure_current(rel)
            observation, raw = self.source._bounded_source_observation(
                rel, VERIFICATION_RELEVANCE_DEFAULTS.source_member_bytes
            )
        state = observation.get("state")
        if state == "known-absent":
            members.append({"path": rel, "state": "known-absent"})
            return None
        revision = observation.get("member_revision")
        if (
            state != "known-present"
            or not isinstance(revision, str)
            or not revision
            or raw is None
        ):
            members.append(observation)
            raise _UnqualifiedNominationMember(rel)
        members.append(
            {"path": rel, "state": "known-present", "member_revision": revision}
        )
        return raw

    @staticmethod
    def _unique_package_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
        """Reject ambiguous JSON keys without creating a second JSON parser."""
        result: dict[str, object] = {}
        for key, value in pairs:
            if key in result:
                raise _UnqualifiedNominationMember("package.json")
            result[key] = value
        return result

    @classmethod
    def _vitest_package_declaration(cls, raw: bytes) -> bool:
        """Qualify an authored, nonblank Vitest spec; never infer installation."""
        try:
            package = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=cls._unique_package_object,
            )
        except (UnicodeError, ValueError) as exc:
            raise _UnqualifiedNominationMember("package.json") from exc
        if not isinstance(package, Mapping):
            raise _UnqualifiedNominationMember("package.json")
        declared = False
        for key in ("dependencies", "devDependencies", "optionalDependencies"):
            if key not in package:
                continue
            dependencies = package[key]
            if not isinstance(dependencies, Mapping):
                raise _UnqualifiedNominationMember("package.json")
            if "vitest" in dependencies:
                value = dependencies["vitest"]
                if not isinstance(value, str) or not value.strip():
                    raise _UnqualifiedNominationMember("package.json")
                declared = True
        return declared

    def _vitest_declared(self, rel: str, members: list[dict[str, object]]) -> bool:
        """Interpret qualified authored package metadata, not installed tools."""
        if TYPE_CHECKING:
            self = cast("RepositoryVerification", self)
        _, raw = self._verification_manifest(rel, "package.json", members)
        return raw is not None and self._vitest_package_declaration(raw)

    @staticmethod
    def _tree_test_import(tree: StructuralTree, source: bytes) -> bool:
        """Consume the canonical module projection without parsing a second time."""
        imports = [
            row
            for row in module_declarations(tree, source)
            if row["parent_syntax_type"] == "program"
            and row["declaration_kind"] == "import"
            and not row["type_only"]
        ]
        if any(row["module_specifier"] == "node:test" for row in imports):
            return True
        if any(row["module_specifier"] is None for row in imports):
            raise _UnqualifiedNominationMember("node-test-import-unqualified")
        return False

    def _verification_syntax(self, rel: str, source: bytes) -> StructuralTree | None:
        """Bind verifier projections to the configured parser before and after."""
        if TYPE_CHECKING:
            self = cast("RepositoryVerification", self)
        provider = self.source.index.range_provider
        grammar = source_grammar(rel)
        if not isinstance(provider, SourceSyntaxProvider) or grammar is None:
            return None
        signature = provider.signature(grammar)
        if signature is None:
            return None
        tree = provider.syntax_tree(source, grammar)
        if provider.signature(grammar) != signature:
            raise SourceSyntaxError("native-syntax-provider-changed")
        return tree

    def _source_test_import(self, rel: str, source: bytes) -> bool:
        """Qualify a native import declaration in the captured member bytes."""
        try:
            tree = self._verification_syntax(rel, source)
            if tree is None:
                raise _UnqualifiedNominationMember("native-syntax-unavailable")
            return self._tree_test_import(tree, source)
        except (
            ImportError,
            LookupError,
            OSError,
            RuntimeError,
            TypeError,
            ValueError,
        ) as exc:
            raise _UnqualifiedNominationMember("node-test-source-syntax") from exc

    @staticmethod
    def _pytest_manifest_options(
        raw: bytes, *, ini_options_only: bool = False
    ) -> Mapping[str, object] | None:
        """Observe authored pytest options without interpreting native discovery."""
        retain = len(raw) <= _MAX_RETAINED_MANIFEST_BYTES
        parse = _cached_pytest_manifest if retain else _parse_pytest_manifest
        uses_ini, options = parse(raw)
        if ini_options_only and not uses_ini:
            return None
        if not retain or options is None:
            return options
        # Lists and nested tables can escape into caller-owned evidence packets.
        try:
            return deepcopy(options)
        except RecursionError:
            # TOML dotted keys can exceed deepcopy's recursion limit.
            return _parse_pytest_manifest(raw)[1]

    @staticmethod
    def _pytest_manifest_declaration(raw: bytes) -> bool:
        """Qualify authored pytest configuration by TOML syntax, not text hints."""
        return (
            VerificationPlanMixin._pytest_manifest_options(raw, ini_options_only=True)
            is not None
        )

    @staticmethod
    def _qualify_python_test_node(source: bytes, name: str) -> None:
        """Accept only one top-level declaration found in qualified test bytes.

        A class method or nested function cannot be represented by the current
        file::function target; a caller must not promote one to test-node.
        """
        try:
            tree = parse_python_ast(source)
        except (SyntaxError, ValueError, UnicodeError) as exc:
            raise _UnqualifiedNominationMember("python-test-syntax") from exc
        try:
            qualified = python_flat_tests(PythonBindings(tree, source))
        except BindingObservationBound as exc:
            raise _UnqualifiedNominationMember("python-test-node-unqualified") from exc
        if name not in qualified:
            raise _UnqualifiedNominationMember("python-test-node-unqualified")

    @staticmethod
    def _qualified_python_test_symbol(
        symbol: str | None, qualname: str | None
    ) -> str | None:
        """Refuse to flatten nested or contradictory requested source identities.

        The current nomination target can represent a flat file::function only.
        Preserve the legacy planner's historical symbol resolution separately.
        """
        if isinstance(symbol, str) and "." in symbol:
            raise _UnqualifiedNominationMember("python-test-symbol-not-flat")
        if isinstance(qualname, str) and "." in qualname:
            raise _UnqualifiedNominationMember("python-test-qualname-not-flat")
        for selector in (symbol, qualname):
            if selector is not None and (
                not isinstance(selector, str)
                or not selector.startswith("test")
                or not selector.isidentifier()
            ):
                raise _UnqualifiedNominationMember("python-test-selector-unqualified")
        if symbol is not None and qualname is not None and symbol != qualname:
            raise _UnqualifiedNominationMember("python-test-selection-conflict")
        return symbol or qualname

    def _python_surface_nomination(
        self,
        rel: str,
        source: bytes,
        members: list[dict[str, object]],
        *,
        symbol: str | None,
        qualname: str | None,
    ) -> tuple[str, str, str, str, str | None]:
        if TYPE_CHECKING:
            self = cast("RepositoryVerification", self)
        test_symbol = self._qualified_python_test_symbol(symbol, qualname)
        if test_symbol:
            self._qualify_python_test_node(source, test_symbol)
        _, raw = self._verification_manifest(rel, "pyproject.toml", members)
        declared = raw is not None and self._pytest_manifest_declaration(raw)
        return (
            "pytest",
            "test-node" if test_symbol else "test-file",
            "pyproject-pytest-config" if declared else "python-test-domain",
            "high" if declared else "medium",
            test_symbol,
        )

    def _go_surface_nomination(
        self, rel: str, members: list[dict[str, object]]
    ) -> tuple[str, str, str, str, str | None] | None:
        if not Path(rel).name.endswith("_test.go"):
            return None
        raw = self._nomination_source_member("go.mod", members)
        if raw is None:
            return None
        if declared_go_module(raw) is None:
            raise _UnqualifiedNominationMember("go.mod")
        return ("go-test", "go-package", "go-mod-plus-test-file", "high", None)

    def _ecmascript_surface_nomination(
        self, rel: str, source: bytes, members: list[dict[str, object]]
    ) -> tuple[str, str, str, str, str | None] | None:
        if TYPE_CHECKING:
            self = cast("RepositoryVerification", self)
        suffix = Path(rel).suffix.lower()
        if self._vitest_declared(rel, members):
            return (
                "vitest",
                "test-file",
                "package-manifest-vitest-declaration",
                "high",
                None,
            )
        if suffix in {".js", ".mjs", ".cjs"}:
            if self._source_test_import(rel, source):
                return (
                    "node-test",
                    "test-file",
                    "node-test-import-plus-test-file",
                    "high",
                    None,
                )
        if suffix in {".ts", ".tsx", ".mts", ".cts"}:
            _, config = self._verification_manifest(rel, "tsconfig.json", members)
            if config is not None:
                return (
                    "typescript-compiler",
                    "typescript-project",
                    "tsconfig-plus-typescript-test-file",
                    "medium",
                    None,
                )
        return None

    def _test_surface_nomination(
        self,
        rel: str,
        source: bytes,
        members: list[dict[str, object]],
        *,
        symbol: str | None,
        qualname: str | None,
    ) -> tuple[str, str, str, str, str | None] | None:
        """Dispatch one source-qualified repository nomination, without tool lookup."""
        suffix = Path(rel).suffix.lower()
        if suffix == ".py":
            return self._python_surface_nomination(
                rel, source, members, symbol=symbol, qualname=qualname
            )
        if symbol is not None or qualname is not None:
            raise _UnqualifiedNominationMember("polyglot-test-node-not-qualified")
        if suffix == ".go":
            return self._go_surface_nomination(rel, members)
        if suffix in {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"}:
            return self._ecmascript_surface_nomination(rel, source, members)
        return None

    @staticmethod
    def _bound_nomination(payload: dict[str, object]) -> dict[str, object]:
        """Bind this evidence projection without creating execution authority."""
        return {
            **payload,
            "nomination_identity": evidence_identity(
                operation_schema("verification_nomination"), payload
            ),
        }

    def _qualified_nomination(
        self, rel: str, *, symbol: str | None, qualname: str | None
    ) -> dict[str, object] | None:
        if TYPE_CHECKING:
            self = cast("RepositoryVerification", self)
        members: list[dict[str, object]] = []
        source = self._nomination_source_member(rel, members)
        if source is None:
            raise _UnqualifiedNominationMember(rel)
        nominated = self._test_surface_nomination(
            rel, source, members, symbol=symbol, qualname=qualname
        )
        if nominated is None:
            return None
        runner, scope, evidence, confidence, test_symbol = nominated
        if runner == "node-test":
            current, _ = self.source.member(rel, include_bytes=True)
            if (
                current.get("state") != "known-present"
                or current.get("member_revision") != members[0]["member_revision"]
            ):
                raise _UnqualifiedNominationMember("node-test-source-changed")
        return self._bound_nomination(
            {
                "schema": operation_schema("verification_nomination"),
                "available": True,
                "verification_target": {
                    "path": rel,
                    "test_symbol": test_symbol,
                },
                "source_member_revision": members[0]["member_revision"],
                "supporting_source_members": members,
                "scope": scope,
                "runner_evidence": runner,
                "source_evidence": evidence,
                "confidence": confidence,
                "authority": "repository-evidence-only",
                "execution_authority": "external",
            }
        )

    @operation_response("verification_nomination")
    @reconcile_decision
    @decision_scoped
    def nomination(
        self: ReadScopeOwner,
        path: str,
        *,
        symbol: str | None = None,
        qualname: str | None = None,
    ) -> dict[str, object]:
        """Observe one generation-bound verifier nomination with input revisions."""
        if TYPE_CHECKING:
            self = cast("RepositoryVerification", self)
        rel = normalize_relative_path(path, allow_root=False)
        reason: str | None = None
        if not self.files.is_admitted(rel):
            reason = "path-outside-analysis-scope"
        elif (
            not (self.workspace / rel).is_file() or (self.workspace / rel).is_symlink()
        ):
            reason = "source-file-unavailable"
        elif RepositoryDomain.TEST not in set(classify_repository_path(rel)):
            reason = "path-is-not-test-domain"
        else:
            try:
                nomination = self._qualified_nomination(
                    rel, symbol=symbol, qualname=qualname
                )
            except _UnqualifiedNominationMember:
                reason = "source-evidence-unqualified"
            else:
                if nomination is not None:
                    return nomination
                reason = "unsupported-repository-verification-source"
        return self._bound_nomination(
            {
                "schema": operation_schema("verification_nomination"),
                "available": False,
                "path": rel,
                "reason": reason,
                "authority": "repository-evidence-only",
                "execution_authority": "external",
            }
        )

    def _task_selection_plan(
        self, verify: Mapping[str, object] | None
    ) -> TaskVerificationPlan:
        """Project the verifier's nominated node or file into the advisory plan."""
        if TYPE_CHECKING:
            self = cast("RepositoryVerification", self)
        if verify is None or not verify.get("path"):
            return {
                "schema": "hashmarks.verification-plan.v1",
                "available": False,
                "reason": "no-verification-surface",
            }
        path = str(verify["path"])
        symbol = verify.get("verification_test_symbol")
        if path.endswith(".py"):
            return self.plan(path, symbol=symbol if isinstance(symbol, str) else None)
        fallback = symbol if symbol is not None else verify.get("name")
        qualname = verify.get("qualname")
        return self.plan(
            path,
            symbol=str(fallback) if fallback is not None else None,
            qualname=str(qualname) if qualname is not None else None,
        )

    def plan(
        self: ReadScopeOwner,
        path: str,
        *,
        symbol: str | None = None,
        qualname: str | None = None,
    ) -> TaskVerificationPlan:
        """Derive a bounded argv for a known verification surface."""
        if TYPE_CHECKING:
            self = cast("RepositoryVerification", self)
        rel = normalize_relative_path(path, allow_root=False)
        if not self.files.is_admitted(rel):
            return {
                "schema": "hashmarks.verification-plan.v1",
                "path": rel,
                "available": False,
                "reason": "path-outside-analysis-scope",
            }
        target = Path(rel)
        domains = set(classify_repository_path(rel))
        if RepositoryDomain.TEST not in domains:
            return {
                "schema": "hashmarks.verification-plan.v1",
                "path": rel,
                "available": False,
                "reason": "path-is-not-test-domain",
            }
        if target.suffix.lower() == ".py":
            nominated = self._python_verification_plan(rel, symbol, qualname)
        else:
            nominated = self._polyglot_verification_plan(rel, target)
            if nominated is None:
                return {
                    "schema": "hashmarks.verification-plan.v1",
                    "path": rel,
                    "available": False,
                    "reason": "unsupported-test-runner",
                }
        available_nomination: AvailableVerificationPlan = nominated
        # The repository-derived test target is the observer's result. The
        # historical argv/runner fields are advisory compatibility projections:
        # consumers must resolve their own executable and execution policy.
        available: AvailableVerificationPlan = {
            **available_nomination,
            "verification_target": {
                "path": rel,
                "test_symbol": available_nomination.get("test_symbol"),
            },
            "command_intent_authority": "advisory-only",
            "execution_authority": "external",
        }
        return available
