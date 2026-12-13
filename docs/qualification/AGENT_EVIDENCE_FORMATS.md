# Evidence format qualification

Hashmarks exports frozen evidence and measures response fidelity in model-free
transport tests. EvalShot owns execution, grading and comparisons. Byte savings
alone cannot establish comprehension gains.

## Two distinct study axes

`production-response` reproduces the live response shape. Its four arms are
`native-json` (`none`), `typed-json` (`structured`), `compact-json` (`compact`),
and `grouped-text` (`text`). Formatted responses retain the canonical native
result alongside their presentation. Query responses retain their query envelope
and owner-derived query identity. This measures the actual optional product
contract, including information density and envelope overhead.

`encoding-only` renders one compact selection three ways: pretty JSON,
minified JSON, and grouped text. All three retain the same selected records,
qualifications, identities, references, and exclusions. Raw native JSON is not
an information-matched arm. Neither experiment rescans the repository between
arms.

A manifest contains `cases`, each with unique `id`, `prompt`, and a frozen
schema-bearing `packet`. Production cases also require `operation` and
`result_mode` describing the canonical native response. A query case supplies
the native query envelope, including its `surface` and `result`. Grading oracles
may remain in the input case metadata but are never exported into trials or
model-visible tool responses.

```bash
uv run --frozen -m scripts.agent_evaluation.agent_evidence_format_study emit \
  --axis production-response --input evidence-cases.json \
  --output production-trials.jsonl
uv run --frozen -m scripts.agent_evaluation.agent_evidence_format_study emit \
  --axis encoding-only --input evidence-cases.json \
  --output encoding-trials.jsonl
```

## Serialized evidence size measurement

Every emitted trial now contains `exported_response_utf8_bytes`, computed over
the **frozen export encoding**: the exact string for `encoding-only`, or a
canonical minified JSON representation of the complete
`production-response` object. The transport audit recomputes
this count when present and rejects changed values.
Only an absent field receives legacy treatment. A supplied null, boolean,
non-integer, negative count, or mismatching count is rejected.

When a caller supplies a host capture, its audit also records
`model_visible_utf8_bytes` for the exact captured UTF-8 string alongside
`model_visible_sha256` and the corresponding exported size. This permits
distinguishing actual host serialization overhead from producer payload shape.
Host captures remain **consumer claims**; their inclusion in an agent's actual
model request still requires host-native evidence.

Neither byte measurement estimates tokenizer-specific tokens, guarantees the
model saw the captured text, or proves agent comprehension or quality.
Measurements must not be used to silently change default formats. Existing
trial identities remain based on their frozen semantic payload.

## Frozen trial identities and host-capture reconciliation

Every emitted trial has a deterministic `trial_identity` SHA-256 digest of
its case, variant, prompt, axis, source schema, and exact `tool_response`.
This is **experimental payload identity**, never repository evidence authority,
a signed receipt, a host attestation, or evidence of model comprehension.
Changing a payload after emission invalidates that trial identity.

The model-free CLI and MCP tests call
`agent_evidence_format_study.audit_captures(captures, trials=trials, models=models)`
to compare a supplied serialization with the frozen response. The model name
labels the capture source and can identify a test fixture. The input list
contains one record per observed variant and model, for example

```json
{
  "case_id": "candidate-not-move",
  "model": "model-a",
  "variant": "compact-json",
  "trial_identity": "sha256:<digest-from-exported-trial>",
  "model_visible_response": "<exact UTF-8 text handed to the model>"
}
```

The model-visible text is recorded by the **consumer harness**, not generated
by Hashmarks. Missing, duplicated, mismatched or unexpected capture identities
cannot silently become verified evidence. A capture may be at most 1 MiB in UTF-8.
For `production-response`, the supplied text must parse as unambiguous JSON.
The audit compares canonical JSON values, preserving types and rejecting
duplicate keys at every level. For example, changing `true` to `1` fails
equivalence. Whitespace, escaping and key order may vary. For
`encoding-only`, the entire visible text must match the selected encoding
exactly (including whitespace and field order). A different string cannot be
credited as evidence for the claimed encoding. The audit retains the SHA-256
digest of each *exact captured UTF-8 text*, independently of the semantic
content comparison, so host text reformatting remains visible to reviewers.

The audit returns expected and observed capture counts, missing captures,
content mismatches, projection mismatches and byte measurements. It accepts
no grades. Its authority is `consumer-supplied-capture-content-only`.
The external harness must establish model request inclusion independently.

## Fixed MCP exposure for format comparisons

Hashmarks now supports optional binding to the explicit MCP tool projections
introduced by the canonical MCP projection contract. For a controlled
format-only study, use the `projection` object from
`hashmarks doctor --mcp --mcp-tool find --mcp-tool task_evidence` as the
top-level `mcp_projection` in the export manifest. It is normalized to its
canonical `schema`, `source_contract_identity`, ordered `tools`,
`instructions`, and `projection_identity` fields. Invalid projections,
unknown tools, duplicate tools, arbitrary instructions and forged identities
fail admission. The same projection is frozen into every format arm and its
`trial_identity`; the tool response itself does not gain experimental
metadata.

For a projection-bound case, each consumer-supplied host capture also provides:

```json
{
  "observed_tools": ["find", "task_evidence"],
  "observed_contract_identity": "sha256:<contract-digest>",
  "observed_projection_identity": "sha256:<projection-digest>"
}
```

The audit compares content and catalog observations independently. Reordered,
omitted or extra observed tools and mismatched contract or projection identities
appear in `projection_catalog_mismatches`. With no frozen projection,
`projection_equivalent_captures` remains null. A tool-catalog ablation requires
a separate external experiment.

## External execution and grades

Give EvalShot the frozen trials and an independently defined task and oracle.
The consumer must bind each grade and usage measurement to the actual attempt
and its exact frozen `trial_identity`. Include the prompt, selected response,
study axis and optional MCP projection when checking that digest. Keep missing
attempts visible and preserve unknown measurements. Preserve the actual host
capture, model request evidence, answer trace and independent verdict separately.

Hashmarks retired `summarize` and `summarize_grades`. The
[historical implementation](https://github.com/Hugloss/Hashmarks/blob/661fa55077a9870ee0ca97cea30d2dbd074afc02/scripts/agent_evaluation/agent_evidence_format_study.py#L488-L534)
produced `hashmarks.agent-evidence-format-study.v1`. It counted expected
case/model combinations and included only groups with every variant in its
arm summaries. Its optional capture subset required equivalent captures for
every variant. It joined grades by case, model and variant, so old grades
could attach to a changed prompt despite a different trial identity. Preserve
those reports under their original identities. There is no automatic conversion
to a new experimental result.

Use ambiguous owners, possible moves, shifted diagnostics, partial and stale
observations, qualified negative evidence, dependency version changes, body-only
revisions, and bounded projections in held-out cases. Review correctness and
unsupported claims before choosing defaults. No new default or demonstrated
agent benefit follows from the repository-only tests.

## Cross-harness qualification boundary

Hermes, Pi, OpenCode and DeepSeek Code Mode can invoke a repository evidence
tool while emitting only a selected intermediary to the next model request.
Tool invocation or MCP return alone therefore **cannot** prove that a model
received the canonical packet, any specific finding, or its uncertainty.

A host-neutral evaluator such as EvalShot should distinguish catalog
exposure, invocation, validated producer return, final submitted-request
inclusion, and later observable follow-through. A host lacking a captured
submitted-request boundary must report inclusion as **unknown**. The exact
source response identity, projection selection and host-delivered serialized
representation are independent identities. No Hashmarks packet may assert
`model_visible`, `agent_used`, or model comprehension from its own return.

Current `production-response` arms retain the full native result. In contrast
`encoding-only` uses exactly the same selected facts and is the correct
control for testing text/JSON encoding preference. Host-specific truncation,
elision, spill files, deferred tools and session compaction are not Hashmarks
repository evidence authorities.

## Source-bound call site and descriptor regression ring

The backend evidence integrity ring uses deterministic caller-supplied LSP
captures with exact source revisions and no language-server runtime. Positive
cases distinguish declaration identity, captured call-site range and actual
member correspondence; negatives cover changed revisions, out-of-scope caller
ranges, invalid encoded positions and digest-recomputed authority upgrades.

The portable evidence-reference ring checks source selector identity,
tampering, and unchanged/changed reobservation **claims** independently of
agent-session memory. These do not measure model request inclusion or
establish causal agent use, which remain external host/evaluator concerns.
