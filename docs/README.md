# Hashmarks repository intelligence documentation

This is the single catalog for the current maintained documentation in `docs/`.

## Getting started

- [`GETTING_STARTED.md`](GETTING_STARTED.md) — install, CodeMap workflow, CLI, Python API, cache/state basics.
- [`AGENT_QUICK_START.md`](AGENT_QUICK_START.md) — known Python symbol source and tests, oversized test witness line, owner discovery, callers, moves, change checks and cycle limits.

## Reference

- [`reference/AGENT_NATIVE_EVIDENCE.md`](reference/AGENT_NATIVE_EVIDENCE.md) — agent-facing typed evidence and bounded MCP exposure.
- [`reference/ARCHITECTURE.md`](reference/ARCHITECTURE.md) — architecture and authority model.
- [`reference/API_STABILITY.md`](reference/API_STABILITY.md) — supported Python/CLI surface and pre-1.0 compatibility policy.
- [`reference/CALLER_COVERAGE.md`](reference/CALLER_COVERAGE.md) — exact callers, unresolved candidates, possible mentions and incomplete lookups before a signature change.
- [`reference/CALLER_SOURCE_WITNESSES.md`](reference/CALLER_SOURCE_WITNESSES.md) — bounded grouped caller/reference source lines for decisions.
- [`reference/CHANGED_SET_VERIFICATION.md`](reference/CHANGED_SET_VERIFICATION.md) — changed source/test/support evidence, workspace context, logical membership, runtime correlation and external execution authority.
- [`reference/EVIDENCE_CORRELATION.md`](reference/EVIDENCE_CORRELATION.md) — bounded external-observation correlation and authority limits.
- [`reference/ECMASCRIPT_SOURCE_OBSERVATIONS.md`](reference/ECMASCRIPT_SOURCE_OBSERVATIONS.md) — native JavaScript/TypeScript alias, binding, property, and call syntax over canonical Source bytes.
- [`reference/FILESYSTEM_LIFECYCLE_EVIDENCE.md`](reference/FILESYSTEM_LIFECYCLE_EVIDENCE.md) — qualified Python filesystem checks, source-reference flow, protection syntax and uncertainty.
- [`reference/DEPENDENCY_EVIDENCE.md`](reference/DEPENDENCY_EVIDENCE.md) — producer-neutral dependency evidence, adapter boundaries, semantic authorities, and coverage rules.
- [`reference/DEPENDENCY_PROJECTION.md`](reference/DEPENDENCY_PROJECTION.md) — stable package/source-consumer projections, retained evidence requalification, scoped absence and npm metadata support.
- [`reference/INVARIANTS.md`](reference/INVARIANTS.md) — normative correctness, freshness, and authority guarantees.
- [`reference/INPUT_OBSERVATIONS.md`](reference/INPUT_OBSERVATIONS.md) — coherent selected-input identity, recursive inventory, counts, and local/daemon/CLI transport bounds.
- [`reference/MAKE_SHELL_EVIDENCE.md`](reference/MAKE_SHELL_EVIDENCE.md) — explicitly selected Make/shell declarations, invocation syntax, and unresolved expansion.
- [`reference/OBSERVER_DELTA.md`](reference/OBSERVER_DELTA.md) — observer/delta ownership and change semantics.
- [`reference/PRODUCT_BOUNDARY.md`](reference/PRODUCT_BOUNDARY.md) — normative feature-admission and ownership contract.
- [`reference/PYTHON_UV_MANIFEST_EVIDENCE.md`](reference/PYTHON_UV_MANIFEST_EVIDENCE.md) — authored Python dependencies, scripts, uv sources, and static workspace candidates.
- [`reference/REPOSITORY_EVIDENCE_BINDINGS.md`](reference/REPOSITORY_EVIDENCE_BINDINGS.md) — repository evidence bindings and change semantics.
- [`reference/REPOSITORY_DECLARATIONS.md`](reference/REPOSITORY_DECLARATIONS.md) — cross-artifact declaration correspondence, exact evidence, ambiguity, qualified absence, and factual deltas.
- [`reference/SOURCE_BINDINGS.md`](reference/SOURCE_BINDINGS.md) — qualified Python/ECMAScript source bindings, exact provenance, conditional relationships, and explicit unknowns.
- [`reference/SOURCE_OBSERVATION.md`](reference/SOURCE_OBSERVATION.md) — bounded source occurrences, observable scope, diagnostic correspondence, and source-shape evidence.
- [`reference/SOURCE_RANGE_RECEIPTS.md`](reference/SOURCE_RANGE_RECEIPTS.md) — exact original byte ranges, member revision binding, and canonical freshness.
- [`reference/STATE_AND_SEMANTIC_OWNERS.md`](reference/STATE_AND_SEMANTIC_OWNERS.md) — canonical state families, semantic owners, and reuse-before-new-owner rules.
- [`reference/STRUCTURAL_LOCALITY.md`](reference/STRUCTURAL_LOCALITY.md) — bounded structural-locality evidence for repository symbols.
- [`reference/STATIC_INTERFACE_EVIDENCE.md`](reference/STATIC_INTERFACE_EVIDENCE.md) — selected static Python route/tool syntax and bounded SCIP symbol evidence.
- [`reference/VERIFICATION_MEMBERSHIP_HANDOFF.md`](reference/VERIFICATION_MEMBERSHIP_HANDOFF.md) — source-bound supplied native membership and public retained-packet validation.

## Integration

- [`integration/MCP.md`](integration/MCP.md) — local read-only MCP server, freshness behavior, and host configuration.
- [`integration/OH_GOON_INTEGRATION.md`](integration/OH_GOON_INTEGRATION.md) — Hashmarks ↔ Oh-Goon evidence/authority boundary.
- [`integration/STANDALONE_CONSUMERS.md`](integration/STANDALONE_CONSUMERS.md) — installed-package consumer entry points, identity/inventory, membership handoff, declarations, and byte receipts.

## Maintainers

- [`maintainers/CI_VERIFICATION.md`](maintainers/CI_VERIFICATION.md) — local/PR test selection, nightly full qualification, and release safety.
- [`maintainers/CODEMAP.md`](maintainers/CODEMAP.md) — module ownership and request-flow guide.
- [`maintainers/DERIVED_AUTHORITY_AND_BOUNDED_COMPARISON_PLAN.md`](maintainers/DERIVED_AUTHORITY_AND_BOUNDED_COMPARISON_PLAN.md) — implementation plan for traceable derived authority and cheap endpoint comparison without historical-archive or Git-lifecycle ownership.
- [`maintainers/SEMANTIC_IDENTITY_WITHOUT_REPOSITORY_OWNERSHIP.md`](maintainers/SEMANTIC_IDENTITY_WITHOUT_REPOSITORY_OWNERSHIP.md) — accepted decision for semantic-subject/declaration/observation identity without branch, merge, mutation, or history ownership.
- [`maintainers/RELEASING.md`](maintainers/RELEASING.md) — current release procedure.
- [`maintainers/RESPONSIBILITY_REFACTORING.md`](maintainers/RESPONSIBILITY_REFACTORING.md) — responsibility-first refactoring policy.

## Plans

- [Navigation and voluntary MCP use](plans/ISSUE_CLOSURE_PLAN.md) — measurement limits and open questions for #577 and #289.
- [`plans/HASHMARKS_EVIDENCE_QUALITY_REQUIREMENTS.md`](plans/HASHMARKS_EVIDENCE_QUALITY_REQUIREMENTS.md) — proposed headless evidence-quality improvements, bounded acceptance scenarios and consumer handoff; no Pierre integration or presentation work.
- [`plans/STABILIZATION_PLAN.md`](plans/STABILIZATION_PLAN.md) — completed finite delivery: canonical ownership, current typing/regressions, representative public evidence and an advisory response-size target.
- [Component boundaries and evaluation](plans/CANONICAL_COMPONENT_REWRITE_PLAN.md) — ownership, API changes and the deferred research criteria.
- [`plans/HM_OBS_REPOSITORY_EVIDENCE_OWNER_CENSUS.md`](plans/HM_OBS_REPOSITORY_EVIDENCE_OWNER_CENSUS.md) — diagnostic-to-repository canonical owners, focused baseline, local regressions and standalone follow-on bundles.
- [`plans/HASHMARKS_TOCTOU_EVIDENCE_DISCOVERY_PLAN.md`](plans/HASHMARKS_TOCTOU_EVIDENCE_DISCOVERY_PLAN.md) — filesystem check/use implementation and required native/reference/external qualification.
- [`plans/COMPETITOR_EVIDENCE_CONSOLIDATED.md`](plans/COMPETITOR_EVIDENCE_CONSOLIDATED.md) — single-PR admission and implementation checklist for competitor-inspired repository evidence.
- [`plans/COMPETITOR_EVIDENCE_FOLLOWUP.md`](plans/COMPETITOR_EVIDENCE_FOLLOWUP.md) — post-#415 checkpoint boundaries, opt-in static handler syntax and deferred provider/measurement work.

## Qualification

- [`qualification/CLOSURE_EVIDENCE_702.md`](qualification/CLOSURE_EVIDENCE_702.md) — issue-by-issue closure evidence and limits, current watcher checks and code-health decisions (#774).
- [`qualification/PAIRED_AGENT_STUDY.md`](qualification/PAIRED_AGENT_STUDY.md) — frozen two-repository study, independent controls and the earlier model-free pilot.
- [`qualification/INDEX_STORE_OWNER_DIAGNOSIS.md`](qualification/INDEX_STORE_OWNER_DIAGNOSIS.md) — where the pinned index-store owner answer loses its owner (#712).
- [`qualification/LOCATOR_COST_QUALIFICATION.md`](qualification/LOCATOR_COST_QUALIFICATION.md) — existing native small-locator and task-evidence cost/coverage controls, including scope-rebuild and unresolved-owner negatives (#796).
- [Actual ChatGPT Dot CLI evidence-discovery pilot (repository-only)](https://github.com/Hugloss/Hashmarks/blob/main/docs/qualification/evidence/chatgpt-cli-pilot-793/REPORT.md.txt) — independent low/high agents, discovery controls, actual command timings and negative guidance conclusions (#793).
- [`qualification/RECEIPT_SCOPES.md`](qualification/RECEIPT_SCOPES.md) — which receipt scopes can support a current-evidence comparison (#714).
- [`qualification/RECEIPT_COST_FEASIBILITY.md`](qualification/RECEIPT_COST_FEASIBILITY.md) — native receipt comparison cost feasibility and negative delivery decision (#696).
- [`qualification/TEST_NAVIGATION_EVIDENCE.md`](qualification/TEST_NAVIGATION_EVIDENCE.md) — ordered bounded test-path evidence, full-response parity and readable change-impact qualification (#777).
- [`qualification/COLD_SYNC_COSTS.md`](qualification/COLD_SYNC_COSTS.md) — cold sync phase costs and parse-error cause classification (#697).
- [`qualification/SYMBOL_PUBLICATION_SKIP.md`](qualification/SYMBOL_PUBLICATION_SKIP.md) — bounded symbol-row publication reuse, exact parity, measured SQLite work and rejected fallback controls (#689).
- [`qualification/MCP_FIRST_RESPONSE_TARGETS.md`](qualification/MCP_FIRST_RESPONSE_TARGETS.md) — default MCP channel measurements and remaining target work (#713).
- [`qualification/OH_GOON_NAVIGATION_PROFILE.md`](qualification/OH_GOON_NAVIGATION_PROFILE.md) — v0.37.0 dogfood findings on pinned Oh-Goon source, capability controls, retained observations and review proposals.
- [Method body observations](qualification/METHOD_BODY_OBSERVATIONS_20261214.md)
- [Overlap preview costs](qualification/NAVIGATION_OVERLAP_PREVIEW_ECONOMICS_20261214.md)
- [`qualification/NAVIGATION_OVERLAP_REUSE_ECONOMICS_20261214.md`](qualification/NAVIGATION_OVERLAP_REUSE_ECONOMICS_20261214.md) — revision-validated bounded overlap result reuse, saved group/digest work, unchanged source checks and negative controls.
- [Sharing overlap evidence](qualification/NAVIGATION_OVERLAP_SHARED_EVIDENCE_20261214.md)
- [Measuring navigation and indexing costs](qualification/OPTIMIZATION_PREP.md)
- [Secondary index maintenance during bulk sync](qualification/INDEX_DEFER_DESIGN.md)
- [Lexical insertion experiment](qualification/LEXICAL_DEFERRAL_EXPERIMENT.md)
- [Paired navigation benchmark](qualification/NAVIGATION_PROFILE_E2E_BENCHMARK_20261214.md)
- [Navigation CPU attribution](qualification/NAVIGATION_PROFILE_CPU_ATTRIBUTION_20261214.md)
- [Decoded navigation artifacts](qualification/NAVIGATION_ARTIFACT_DECODE_REUSE_20261214.md)
- [`qualification/STABILIZATION_REPORT.md`](qualification/STABILIZATION_REPORT.md) — current stabilization evidence, source identity, complete checks and retained limitations; broad 5/5 research remains incomplete.
- [`qualification/DIAGNOSTIC_CORRESPONDENCE.md`](qualification/DIAGNOSTIC_CORRESPONDENCE.md) — standalone HM-OBS-01..09 implementation, local fixture replay, contract changes and comparable read economics.
- [`qualification/OPTIONAL_MCP_TESTS.md`](qualification/OPTIONAL_MCP_TESTS.md) — SDK-absent CI execution, preserved CLI coverage, SDK-present checks and inventory-independent economics assertions.

- [`qualification/AGENT_EVIDENCE_FORMATS.md`](qualification/AGENT_EVIDENCE_FORMATS.md) — frozen presentation exports, transport checks and the handoff to external grading.
- [`qualification/BACKEND_E2E.md`](qualification/BACKEND_E2E.md) — genuine backend revision workflows, source oracles and all-capability qualification accounting.
- [`qualification/BACKEND_E2E_CAMPAIGN.md`](qualification/BACKEND_E2E_CAMPAIGN.md) — frozen capability membership, current measurements and remaining backend qualification work.
- [`qualification/BACKEND_E2E_REMAINING_PLAN.md`](qualification/BACKEND_E2E_REMAINING_PLAN.md) — deferred broad backend research backlog and retained checkpoints; these scores do not block stabilization.
- [`qualification/REPOSITORY_QUALITY.md`](qualification/REPOSITORY_QUALITY.md) — repository-quality qualification semantics.
- [`qualification/NAVIGATION_PROFILE_SELF_DOGFOOD_0_37_0.md`](qualification/NAVIGATION_PROFILE_SELF_DOGFOOD_0_37_0.md) — Hashmarks 0.37.0 navigation profiles of its own code, with findings on call resolution, overlap and physical line counts.
- [`qualification/NAVIGATION_PROFILE_SELF_DOGFOOD_0_38_0.md`](qualification/NAVIGATION_PROFILE_SELF_DOGFOOD_0_38_0.md) — Hashmarks 0.38.0 on its own source, including caller search limits, virtual environments and overlap evidence.
- [`qualification/NAVIGATION_PROFILE_SELF_DOGFOOD_FIXES.md`](qualification/NAVIGATION_PROFILE_SELF_DOGFOOD_FIXES.md) — mutation qualification and original controls for Python imports, role and ownership projections, line counts and overlap display.
- [`qualification/DEPENDENCY_QUERY_SELF_DOGFOOD_REFACTOR.md`](qualification/DEPENDENCY_QUERY_SELF_DOGFOOD_REFACTOR.md) — dependency-query responsibility stages, frozen behavior preservation, complexity improvements and retained deeper-navigation tradeoffs.
- [`qualification/NAVIGATION_PROFILE_MUTATION_FOLLOWUP.md`](qualification/NAVIGATION_PROFILE_MUTATION_FOLLOWUP.md) — post-integration module-call witness and computed-receiver bound repairs, with retained unsuccessful stages and qualification limits.
- [`qualification/NAVIGATION_PROFILE_RETENTION_SWEEP.md`](qualification/NAVIGATION_PROFILE_RETENTION_SWEEP.md) — current-main self-dogfood and retained regressions, inherited initializer witnesses, composed builtin namespaces and qualified measurement counters.
- [Navigation profile coverage](qualification/NAVIGATION_PROFILE_COVERAGE.md)
- [Navigation relationship checks](qualification/NAVIGATION_PROFILE_RELATIONSHIP_FOLLOWUP.md)
- [`qualification/NAVIGATION_COMBINED_REVIEW.md`](qualification/NAVIGATION_COMBINED_REVIEW.md) — combined relationship, navigation-boundary, parser-provenance and native-qualification review with exact input revisions and interaction controls.
- [`qualification/NAVIGATION_REVIEW_FOLLOWUP.md`](qualification/NAVIGATION_REVIEW_FOLLOWUP.md) — continued #551 review: workspace coordinate qualification, cache upgrade and five-grammar MCP observations.
- [Navigation integration checks](qualification/NAVIGATION_RESWEEP_INTEGRATION.md)
- [`qualification/NAVIGATION_DOGFOOD_RESWEEP.md`](qualification/NAVIGATION_DOGFOOD_RESWEEP.md) — post-#551 replay, current-main integration, optional byte-column and locally bound eval repairs, and retained qualification limits.
- [Method evaluation scope](qualification/METHOD_EVALUATION_SCOPE.md)
- [`qualification/evidence/navigation-profile-0.37.0/REPRODUCE.md`](qualification/evidence/navigation-profile-0.37.0/REPRODUCE.md) — commands to replay the self-profile, reconstruct the fixtures and verify the retained evidence.
- [`qualification/evidence/navigation-retention-20261213/REPRODUCE.md`](qualification/evidence/navigation-retention-20261213/REPRODUCE.md) — pinned retention baselines, final regression selection, self-profile requests and the four open builtin compositions.
- [`qualification/TEST_RUNTIME_ECONOMICS.md`](qualification/TEST_RUNTIME_ECONOMICS.md) — test-proof scope and runtime-economics guidance.

Development-tool dependencies and configuration are owned by `pyproject.toml` and the committed `uv.lock`; contributor commands live in [`.github/CONTRIBUTING.md`](../.github/CONTRIBUTING.md). Public release history lives in [`CHANGELOG.md`](../CHANGELOG.md).
