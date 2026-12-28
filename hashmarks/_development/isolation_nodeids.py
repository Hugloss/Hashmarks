"""Developer isolation nodeid lists: the one isolation override source.

Process-sensitive and expensive-benchmark members stay statically
identifiable so bounded promotion can separate correctness from
intentionally expensive empirical measurements.
"""

from __future__ import annotations

PROCESS_SENSITIVE_NODEIDS = (
    "tests/test_codemap_watcher.py::test_codemap_watcher_keeps_map_hot_without_identity_daemon",
    "tests/test_filesystem_lifecycle_native.py::test_native_child_replacement_is_separate_from_source_evidence",
)

# These are benchmark/measurement assertions, not release-correctness owners.
# Keep them statically identifiable so bounded promotion can separate correctness
# from intentionally expensive empirical measurements without changing runtime
# timeout/retry policy.
EXPENSIVE_BENCHMARK_NODEIDS = (
    "tests/test_agent_metrics_suite.py::test_blind_worker_ab_is_reproducible_and_scores_both_workers",
    "tests/test_agent_metrics_suite.py::test_worker_behavior_ab_is_answer_blind_and_reproducible",
    "tests/test_agent_metrics_suite.py::test_worker_inspection_ab_recovers_ambiguity_without_hidden_answers",
    "tests/test_agent_metrics_suite.py::test_worker_multistep_ab_improves_edit_safety_and_preserves_verification",
    "tests/test_agent_metrics_suite.py::test_worker_failed_verification_ab_recovers_without_hidden_answers",
    "tests/test_agent_metrics_suite.py::test_selective_scout_targets_only_observed_ambiguity",
)

ISOLATED_NODEIDS = tuple(
    dict.fromkeys((*PROCESS_SENSITIVE_NODEIDS, *EXPENSIVE_BENCHMARK_NODEIDS))
)
