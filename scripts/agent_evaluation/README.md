# External-agent evaluation tooling

This directory contains **development and measurement infrastructure**, not Hashmarks product runtime.

The tools here model worker behavior in deterministic fixtures, read retained traces, compare retrieval strategies, or measure evidence economics. They exist to evaluate Hashmarks repository intelligence. They do **not** define product authority and are not installed as part of the `hashmarks` Python package. Native-agent execution uses EvalShot's existing benchmark entry point.

Key rules:

- Hashmarks production code must not import this package.
- A benchmark result is evidence about Hashmarks, not automatic admission for a new product feature.
- Cross-repository dogfood and parity probes belong here as measurement infrastructure; they do not become Hashmarks acceptance authority.
- Agent workflow, attempt history, recovery, delegation, model routing, edits, and verification execution remain external responsibilities.
- New production behavior discovered through these experiments must pass `docs/reference/PRODUCT_BOUNDARY.md` before implementation.
- Invoke executable evaluation modules from the repository root with `python -m scripts.agent_evaluation.<module>` (normally through `make evaluation-help` targets), so package ownership and imports remain explicit.
- Evaluation schema versions describe serialized contracts; evaluation family identifiers describe semantic protocols/fixtures and must not be coupled to the Hashmarks package version.

A source-equivalent backend evidence A/B export is available as
`uv run -m scripts.agent_evaluation.backend_navigation_ablation`. It
freezes **syntax-only versus navigation-augmented** provider observations
from one source revision. This is an offline input for an externally owned
paired host/agent evaluation, **not** a recorded agent run, a tool delivery
receipt, or a claim of improved performance. See
`benchmarks/agent_evaluation/README.md` for the bounded manifest format,
failure modes, privacy constraints and experiment ownership.

Current product contracts live under `docs/reference/`. Superseded benchmark contracts and development experiments remain recoverable from Git and merged pull requests rather than a parallel historical-document tree.

Native-agent campaigns, independent scoring, and benchmark reports are owned by
[EvalShot](https://github.com/Hugloss/EvalShot). See the
[benchmark handoff](../../benchmarks/agent_evaluation/README.md) for current setup
and thin Make aliases. Reusable Skills and review guidance remain
agentsCookbook-owned. Historical evaluation receipts retain their source pins
and versioned schema identifiers.

The separate Codex economics runners, context bridge, selective scout and model
matrix have been retired. Use `make benchmark-check`, `make benchmark` and
`make benchmark-report` for EvalShot's configured experiment. The
[retirement and retained-tool inventory](../../benchmarks/agent_evaluation/README.md#retired-native-codex-experiments)
records the preserved model-free fixtures and historical receipt readers.
The [report migration notes](../../benchmarks/agent_evaluation/README.md#retired-agent-reports-and-eligibility-checks)
identify the two incompatible v1 experiment reports, their denominators and
the last source revision for trace, experiment, regret and format scoring.
Preserve existing receipts without regrading. Use the
[frozen format exporter](../../docs/qualification/AGENT_EVIDENCE_FORMATS.md)
for new evidence inputs. EvalShot owns attempt identity, grading and comparisons.

The legacy synthetic work-trace emitter/scorer, full-edit executor/batch wrapper,
and internal-agent execution ledger/grader are also retired. Their source pins,
schemas and reproduced verification limitations are recorded in the same
inventory. Proposed file locations, executed edits and independently verified
results remain distinct claims. The corpus generators and model-free
hard-decision/simulated-worker checks remain here; current agent execution and
grading use EvalShot's existing harness and independent oracles.
