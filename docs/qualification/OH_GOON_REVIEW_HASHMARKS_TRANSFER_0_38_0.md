# Oh-Goon review: what should belong to Hashmarks instead

Audit date: 2026-12-22. Producer: Hashmarks 0.38.0 (source build, Python 3.13.15).
Target: oh-goon at `f9a0bd35`, scoped to `backend/src` (992 Python files,
11,688 symbols, 74,095 indexed call edges, 0 parse failures under 3.13).

## Method

- `navigation-profile --path backend/src --limit 16 --overlap
  --overlap-file-limit 4096 --diagnostics`, plus explicit-target profiles for
  the candidate methods below.
- Census of `import ast`, `ast.parse`/`ast.walk`, `import hashmarks`, and
  file-walking helpers across `backend/src/oh_goon`.
- Direct inspection of each candidate against the Hashmarks capability
  surface (`impact`, `locality`, `navigation_profile`, `declarations`,
  dependency evidence, verification membership).

## Boundary state: already enforced

The Hashmarks/oh-goon boundary is not aspirational in the current tree; it is
structural:

- Every `import hashmarks` in oh-goon lives inside
  `backend/src/oh_goon/integrations/hashmarks/` (the one lazy exception,
  `repository_tooling/verification_gate_control.py`, imports through that
  same SSOT). No second bridge exists.
- **Zero** `import ast` / `ast.parse` / `ast.walk` outside
  `repository_tooling/architecture/` (47 files, 14,558 lines). Oh-goon
  product code never parses Python source.
- Native collection is correctly external: Hashmarks states
  "native collection remains external" (`hashmarks/verification_collection.py`,
  `hashmarks/codemap/verification_membership.py`), and oh-goon's
  `collect_native_pytest` runs native pytest under the execution
  configuration/environment, then Hashmarks validates the supplied
  membership.
- Architecture contracts already consume Hashmarks for source authority:
  `architecture/common.py` reads source bytes through
  `observe_source_bindings` and only then parses locally for policy.

The 16 longest targets in the profile are dominated by governance tooling
(7 of 16 in `repository_tooling/`, 5 of them architecture contracts, plus
`development_verification.py` and `verification_gate_control.py`). That is
why oh-goon *looks* like it does repository intelligence: its largest code
is static policy about its own execution custody, not general intelligence.

## Transfer verdicts

| Candidate | Verdict | Hashmarks gap |
| --- | --- | --- |
| Architecture contract AST queries (22 files) | **Split** | No qualified absence queries; no value-level (constant/annotation) facts |
| `core/migration_detection.py` | **Split** | No project manifest-family observation |
| `pytest_member_selection.collect_native_pytest`, `frontend_test_results` | **Keep** | None — native collection is explicitly external |
| `repository_tooling/dependency_locks.py`, `dependency_resolution_bootstrap.py` | **Keep** | None — native uv authority already consumed via `integrations/hashmarks/dependencies.py` |
| `runtime/template_discovery.py` | **Keep** | None — Goon/Plan product domain |
| `services/dependency_advisory.py`, `dependency_aggregation` | **Keep** | None — delegates predicates to Hashmarks-backed observations |
| `repository_understanding_*` exam/material tooling | **Keep** | None — certification policy *about* Hashmarks evidence |
| `verification_gate_control.py` path-prefix owner proofs | **Split** | No qualified path→verifier nomination for non-code surfaces |
| Native-Git changed-path extraction (`engine/git.py`, `development_verification.py`) | **Keep** | None — caller-supplied changed paths are Hashmarks' own input model |
| Manifest safety checks (`python_goon_projects.py`, `fleet_extensions.py`, `python_project_checks.py`) | **Keep** | None — safety/launch checks; would benefit from the manifest surface above |

### Split: architecture contract AST queries

These checks (e.g. `_launch_contract_common.imported_modules`,
`owned_string_constant_violations`, `x0_single_execution_contract`'s local
`calls()` helpers) share one `python_ast(path)` helper over Hashmarks-bound
source bytes. The *relationship primitives* they use — imports of a file,
callers of a symbol, definitions in a scope — already exist in Hashmarks
(`impact`, `locality`, `symbols_for_path`). The *policy assertions* do not
belong in Hashmarks: "exactly one string owner", "forbidden import",
"annotation literal equals X", and absence claims ("no other file defines
this") are oh-goon execution-custody governance, and several are
value-level facts Hashmarks deliberately does not evaluate.

One hybrid is already half-moved: `architecture/common.py::python_semantic_facts()`
takes bindings from Hashmarks `observe_source_bindings()` and uses AST only to
correlate call ranges/classes; `python_import_dependencies()` is a pure-AST
import extractor, but governance-only. Only the positive relationship
lookups are movable, and only where the
contract does not require absence/completeness proof. A general move would
require Hashmarks to expose raw AST or value queries, which contradicts its
qualified-evidence model. The one Hashmarks capability that would unlock a
real subset is a **qualified absence query over imports/definitions for a
proven-complete indexed scope** — an observer primitive, not a policy
engine. Scoped admissible absence already exists inside dependency
projection and declaration correspondence; what is missing is the general
import/definition form. Without completeness proof, absence must stay
`unknown`.

### Split: `core/migration_detection.detect_migration_candidate`

The detection half — which manifest family a repository declares
(`uv.lock`, PEP 621 `[project]`, `[tool.poetry]`/`[tool.pdm]`/`[tool.rye]`,
`requirements.in`, `requirements*.txt`) — is reusable repository evidence
Hashmarks does not produce (it recognises `poetry.lock` only as a lockfile
surface and Poetry only for import source roots, plus uv/npm manifest
declarations). The readiness half
(`SAFE_AUTOMATIC` / `REVIEW_REQUIRED` / `UNSUPPORTED`, plus conversion
advice) is oh-goon migration policy and stays. A Hashmarks
**project manifest-family observation** (declaration-provider-shaped, no
readiness) would let oh-goon delete the raw `tomllib`/glob detection while
keeping its policy.

### Split: `verification_gate_control.py` path-prefix owner proofs

`get_bounded_owner_proofs`, `required_policy_tests`, and
`static_project_candidates` map changed paths to fixed test/static routes by
path prefix (e.g. `templates/plans/`, `backend/src/oh_goon/api/routes/`,
`frontend/src/`), explicitly "without inventing consumer relationships".
This is the closest remaining local verification *selector* heuristic. The
policy (which proofs a merge gate requires) is oh-goon's; the nomination
itself could come from Hashmarks `verification_relevance`/`changed_set`
where impact evidence exists. The gap is qualified nomination for
non-code surfaces (templates, generated files, docs) where no call graph
exists — Hashmarks verification nomination is syntax-based and
code-oriented. Do not replace the heuristic with a stronger local one; let
Hashmarks nominate where it can qualify, and keep the prefix fallback
explicitly unqualified until it can.

### Keep: everything else

Native pytest/vitest/playwright collection runs under execution
configuration and environment — execution-layer work by definition.
Native-Git changed-path extraction (`git status --porcelain=v2`,
`git diff --name-status`) is transport: Hashmarks `changed_set` takes
caller-supplied changed paths by design, and impact/selection is delegated
to it. A single display-only `git log -1` last-author lookup in
`catalog_showcase.py` is explicitly not ownership. Dependency-lock checks
invoke native uv. Template discovery is Goon/Plan domain knowledge.
Dependency advisory aggregation delegates version predicates to
Hashmarks-backed observation stores. The manifest safety checks
(`python_goon_projects.py`, `fleet_extensions.py::_validate_checkout`,
`python_project_checks.py`) parse `pyproject.toml`/`uv.lock` directly for
containment/allowlist policy — they would benefit from the manifest-family
surface in priority #1 but their checks are safety policy, not
intelligence. The `repository_understanding_*` tooling is certification
policy examining Hashmarks evidence; moving it upstream would invert the
boundary.

## What would make Hashmarks stronger (prioritized, bounded)

1. **Project manifest-family observation** — one declaration-provider
   surface reporting which dependency-manifest families a repository
   declares, with freshness/bounds. Feeds the migration-detection split
   and any future consumer; no readiness, no conversion advice.
2. **Qualified absence over imports/definitions** — absence only for a
   scope proven complete and non-truncated for that fact; otherwise
   `unknown`. This is the only change that would let a subset of oh-goon's
   architecture contracts consume Hashmarks instead of local AST walks.
3. **Qualified verification nomination for non-code surfaces** — templates,
   generated files, and docs have no call graph, so impact-based nomination
   cannot reach them. A bounded, explicitly qualified nomination for these
   surfaces would let `verification_gate_control.py` retire its path-prefix
   heuristic instead of strengthening it.
4. **Consumer action, not Hashmarks work:** oh-goon pins Hashmarks 0.37.0.
   Bumping to 0.38.0+ gains the navigation-profile coverage facts
   (`python_interpreter_ceiling`, `first_skipped_path`,
   `unresolved_caller_candidate_sites`) at no producer cost.

## Explicit non-goals

- No raw AST or constant/annotation evaluation surface in Hashmarks.
- No native test collection in Hashmarks (supplied membership stays
  external; Hashmarks validates it).
- No readiness/policy classification upstream — Hashmarks observes
  repository state; consumers decide what to do about it.
