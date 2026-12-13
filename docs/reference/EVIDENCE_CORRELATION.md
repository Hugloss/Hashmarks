# Evidence correlation

**Status: public repository-intelligence contract.**

The governing rule is:

> **Hashmarks establishes repository truth and correlates evidence to it. The consuming agent decides what the evidence means and what action to take.**

Evidence correlation lets a consumer submit bounded, structured observations and ask Hashmarks where those observations correspond to the current repository. Hashmarks preserves the distinction between external claims and canonical repository evidence. Correlation never becomes causation, diagnosis, recommendation, execution, or certification authority.

Interpretation and action remain consumer-owned. Hashmarks reports correspondence, provenance, uncertainty, qualified source equivalence, and repository deltas; it does not decide what those observations mean for the consumer's next step.

## Evidence classes

Hashmarks may correlate several classes of evidence without collapsing their authority.

### Repository-native evidence

Repository-owned bytes and metadata are observed through existing Hashmarks repository authorities. Examples include:

- source files and tests;
- `uv.lock`, `pyproject.toml`, `package-lock.json`, and other admitted manifests or lockfiles;
- build/configuration files;
- repository-owned generated metadata that is explicitly admitted.

These inputs are repository evidence, not external claims.

### Externally derived evidence

A consumer may supply bounded observations produced outside Hashmarks, for example:

- `uv tree` or resolver diagnostics;
- SBOM or vulnerability-scanner findings;
- compiler/linter diagnostics;
- coverage output;
- CI result metadata.

Their fields remain caller claims until correlated with repository evidence.

### Runtime-observed evidence

The same correlation primitive accepts bounded runtime observations such as:

- traceback frames;
- application log anchors;
- Sentry/OpenTelemetry observations;
- profiler samples;
- failing-test locations.

Hashmarks does not ingest or retain the producing log stream. A parser, observability system, or agent extracts structured anchors and supplies only the bounded observations needed for repository correlation.

## Public Python surface

Use `CodeMap.correlation.observe(...)`:

~~~python
from hashmarks import CodeMap

bundles = [
    {
        "bundle_id": "failure:1",
        "producer": {"kind": "traceback"},
        "completeness": "complete",
        "anchors": [
            {
                "anchor_id": "frame:0",
                "path": "/app/src/worker.py",
                "line": 81,
                "symbol": "process_output_data",
                "metadata": {"handling_ident": "opaque-value"},
            }
        ],
    }
]

with CodeMap(".") as codemap:
    codemap.index.sync()
    packet = codemap.correlation.observe(
        bundles,
        path_mappings=[{"external_prefix": "/app", "repository_prefix": ""}],
    )
~~~

Schema: **`hashmarks.evidence-correlation.v2`**.

The CLI exposes the same request through `hashmarks correlate-evidence
--input-json request.json`. The JSON object requires `bundles` and accepts
`path_mappings`, `relationship_limit_per_path`, `include_relationships` and
`previous_correlation`. Omitted options retain the CodeMap defaults. Unknown
fields are rejected. Use `--presentation structured`, `compact` or `text` to
include a projection alongside the canonical correlation packet. The existing
MCP `correlate_evidence` tool exposes the same observation contract.

The result contains the original claims, resolution state, canonical repository evidence from the existing repository-evidence-binding authority, source-equivalence state, completeness, provenance-bearing repository identities, and an overall correlation identity. `definition_options` retains the normalized relationship request (`include_relationships` and `relationship_limit_per_path`, which is null when relationships were not requested). A previous v2 packet is checked against its retained definition inputs, anchor-to-binding references, source-equivalence and completeness projections, and same-target correspondence before delta comparison; v1 packets are not accepted as replay input. This does not re-resolve historical anchors against the current repository state.

## Anchor contract

Each anchor has a caller-controlled opaque `anchor_id` and at least one repository locator:

- `path` — repository-relative, or an absolute external path requiring an explicit mapping;
- `line` — one-based line, valid with an exact `path` or exact `module`;
- `symbol` — a symbol name, qualname, or exact `path::qualname` identifier;
- `module` — an exact dotted module identity resolved only through the existing indexed repository module owner.

Optional `metadata` is opaque JSON-compatible correlation material. Hashmarks does not interpret fields such as `commit`, `revision`, `version`, request IDs, timestamps, topic/partition values, or application correlation IDs unless a separate typed Hashmarks contract explicitly assigns semantics to them.

A Python lexical qualname such as `Worker.run` includes repeated declarations
within the claimed path or module. A line can distinguish those occurrences.
An exact symbol ID such as `worker.py::Worker.run@L12` addresses the indexed
occurrence directly and supplies its repository-relative path for a line claim.
Any separately supplied path, module and line must agree with that occurrence.
Exact IDs preserve spaces in member names. Lines accept positive integral values
within the signed 64-bit locator range. A physical line past the end of the
member is a claim conflict. A blank line or comment inside the member can
resolve at member scope.

A supplied `line` counts physical LF-delimited lines. For an indexed Python
member the binding records the inclusive interval of symbol line numbers
covered by that physical line in `python_symbol_lines`. For example, a bare
carriage return can put two native Python syntax lines in one physical line.
In that case the line binding keeps its exact bytes and symbol selection stays
unresolved. A singleton interval supplies the line for the indexed symbol
lookup. The original line claim remains in the packet.

A declaration that extends past the end of the observed member cannot
establish a symbol match. The line binding supplies the indexed file length
from the same revision and coordinate system within the current read.
A valid line keeps its own evidence even when its proposed owner has an
invalid range. For a symbol-only claim, the rejected candidate can remain
visible to identify the original span binding. Its resolution is unresolved
and its candidate coverage is unknown.

Bundle and anchor container order is presentation-only. Canonical correlation packets sort bundles by `bundle_id` and anchors within each bundle by `anchor_id`; reordering the same evidence set must not change `correlation_identity`. Any producer ordering that is itself evidence must be represented explicitly in bounded metadata or provenance rather than inferred from list position.

Two qualified identity claims are currently recognized:

- `member_revision` — the exact lowercase SHA-256 member revision used by repository evidence;
- `span_identity` — an exact `sha256:<digest>` line-span identity.

These typed claims may establish source equivalence. Arbitrary similarly named metadata cannot.

## Resolution states

Hashmarks resolves evidence conservatively. Relevant outcomes include:

- `resolved-unique`;
- `resolved-ambiguous`;
- `unresolved`;
- `claim-conflict`.

A path can resolve even when no containing symbol exists. Symbol-only evidence may resolve to multiple candidates. Exact module evidence may resolve only to admitted repository members; an external dependency module therefore remains unresolved unless the repository itself owns that module. Conflicting path/module or line/symbol claims remain conflicts rather than allowing one hint to silently override the other.

When the indexed Python member has a parse error and a symbol lookup within
that member finds no candidate, the resolution is `unresolved` with reason
`symbol-coverage-unavailable` and `candidate_completeness=unknown`. The
member and any supplied physical line keep their own repository evidence.

Path and module locators refresh their selected member before using its
declarations. Bare names recheck candidate members from the indexed generation.
An anchor naming only a member compares its observed digest with the indexed
revision within the selected generation. Drift leaves equivalence unknown.
Call `index.sync()` to discover new candidates across the repository after
edits. Candidate completeness describes the indexed lookup.

Module candidate bounds are presentation/economics bounds, not absence or uniqueness authority. Correlation probes one candidate beyond the returned module-candidate limit before repository-member qualification. If that raw probe fills the bound, post-filtering cannot prove either that no admitted module exists or that the one admitted candidate is unique: the resolution remains bounded (`unresolved` or `resolved-ambiguous`) with `candidate_completeness=bounded`. `module-not-found` and `resolved-unique` are admissible only after the raw module lookup is proven exhausted below that probe bound.

Hashmarks does not perform basename guessing, nearest-symbol guessing, hidden prefix stripping, or other fuzzy repairs that would strengthen a weak external claim.

## Explicit path mappings

Absolute runtime/container paths require an explicit mapping:

~~~json
{
  "external_prefix": "/app",
  "repository_prefix": ""
}
~~~

Mappings are bounded declarations. They cannot contain `..`, cannot redefine the repository root, and cannot escape it. Repository-relative claims need no mapping.

Path mapping establishes only a locator correspondence. It does not prove that the observed runtime bytes equal the current repository bytes.

## Source equivalence

Correlation and source equivalence are separate axes.

`source_equivalence.state` is:

- **`proven`** — every supplied qualified source identity was checked against repository evidence and matched;
- **`mismatch`** — at least one comparable qualified identity differs;
- **`unknown`** — no qualified identity could be checked, or at least one supplied identity could not be checked and none differed. The basis lists only checks that were possible.

A current repository observation therefore never implies that an older runtime failure was produced by the same bytes.

A retained digest from an unknown or unavailable member cannot establish
revision equivalence. Span equivalence requires observed span content. Replay
checks these qualifications against the binding in the supplied packet.

When a Python symbol supplies the span, the binding scope is
`python-symbol-lines`. Its `line_basis` records the coordinate convention of
the indexed declaration: `python-universal` for native Python syntax or
`physical-lf` for the range fallback. The span digest covers the original
bytes of the selected whole lines, including their original terminators.
For an explicit physical line and a claimed Python symbol, span comparison
requires a unique matching declaration. A member-revision claim has its own
qualification.

## Completeness

Each bundle declares `complete | incomplete | unknown`, an explicit caller-owned `scope` object, and `truncation = complete | truncated | unknown`. Hashmarks preserves those declarations and never infers that a supplied sample contains every runtime or derived observation.

A bundle may declare `completeness=complete` only when it also declares `truncation=complete`. This means only that the caller claims the supplied observations are complete for the declared scope; it does not make the producer authoritative about repository truth. Packet output marks producer/completeness authority as caller-claimed.

Negative external evidence is admissible only within declared scopes when every supplied bundle is complete and explicitly non-truncated. An incomplete, truncated, or unknown bundle may prove that an observation was supplied, but it cannot prove absence. Scope and truncation are part of the evidence-definition identity, so changing a time window, source selection, sampling boundary, or truncation state cannot masquerade as the same observation definition.

Bounds are fail-closed. Oversized bundle counts, anchor counts, path mappings, identifiers, scope metadata, or anchor metadata are rejected rather than silently truncated into stronger evidence.

The correlation request and emitted correlation packet each have one core-owned encoded JSON budget of **1 MiB**. MCP reuses these exact limits and must not add a stricter transport-only evidence budget. The emitted packet includes its active bounds. When independent relationship evidence would exceed the packet budget, Hashmarks fails closed and the consumer must reduce relationship bounds or split the external evidence set.

Repeated observations that resolve to the same repository evidence share one canonical repository-evidence binding. Anchors retain their individual external claims and opaque metadata, but the full canonical repository evidence is emitted once at packet scope and anchors reference it by binding identity. Repeated locator resolution is request-local reused work; it does not create persistent state or a new evidence authority.

## Request-scoped external evidence

External evidence is **request-scoped and not persisted** by the correlation contract. Hashmarks may continue to use its normal disposable repository-intelligence caches, but it does not acquire ownership of production logs, traces, incident history, agent memory, or observability storage.

## Before/after correlation

A consumer may supply a previous correlation packet:

~~~python
after = codemap.correlation.observe(
    bundles,
    previous_correlation=before,
)
~~~

The result includes a **`hashmarks.evidence-correlation-delta.v2`** packet. Repository change classification is delegated to the existing repository-evidence-binding delta authority.

A supplied previous packet is treated as untrusted serialized evidence. Hashmarks validates its schema and recomputes the packet's `correlation_identity` over the authoritative packet content before it may participate in a delta. Missing, malformed, or content-mismatched identities fail closed; changing nested repository evidence while retaining the old identity is rejected. A derived `delta_from_previous` field is excluded from the base packet identity because it describes comparison history rather than the correlation observation itself.

Older v2 packets may lack the coordinate evidence for a Python line or symbol
comparison. Replay rejects an untyped symbol-derived Python span or a line
resolution that needs a missing physical-to-symbol interval. Reobserve the
original source revision to obtain a qualified comparison input. Whole-member
bindings and non-Python spans retain their existing replay rules.

This supports dependency/toolchain upgrade investigations without adding causal reasoning to Hashmarks. For example:

1. repository state A contains one `uv.lock`;
2. a dependency upgrade changes `uv.lock` and related repository bytes;
3. tests fail and an external runner supplies structured failure/traceback anchors;
4. Hashmarks correlates those anchors to repository truth and reports repository evidence deltas;
5. the consuming agent decides whether the dependency change caused the failure and what repair is appropriate.

Hashmarks may report that the lockfile changed, a traceback resolves to a repository symbol, tests are structurally related, and qualified runtime source identity matches or does not match. It must not conclude that a particular dependency caused the regression merely because those observations correlate.

## MCP

The same primitive is exposed through the read-only `correlate_evidence` MCP tool. MCP is only a bounded transport adapter and reuses the core correlation request/packet budgets; parsing raw Splunk exports, JSONL streams, Sentry payloads, OpenTelemetry streams, or other producer-specific formats remains outside Hashmarks core.

For large logs or exports, the external parser should recover/validate the producer format, preserve parser diagnostics in its own provenance, mark incomplete or recovered samples accordingly, and submit bounded structured anchors. Hashmarks correlates those anchors; it does not become the CSV/log parser or retain the source stream.

Parser validity must name the layer actually validated. For example, a Splunk CSV adapter may prove that the CSV envelope is strict-valid or recovered while leaving `_raw` as an opaque producer payload. `csv_strict_valid` therefore says nothing about whether embedded JSON, application messages, stack fragments, or other `_raw` content are syntactically or semantically valid. Unless a separate typed producer contract explicitly validates such payloads, their validation state is `not-assessed`. Transport/parser recovery must not silently become application-payload authority.

Transport representation must also remain separate from producer schema identity. A leading UTF-8 BOM and ordinary CSV field quoting are encoding/serialization details, not extra header columns or renamed fields. An adapter may normalize those transport details before schema comparison, while the exact source bytes remain represented by source-artifact identity. The logical producer header itself remains exact: required column names, order, and cardinality must not be silently repaired or reordered.

For CSV producers, native CSV framing is the authority whenever the export is syntactically valid. Heuristic physical-line framing exists only as an explicit recovery path after native strict framing rejects damaged CSV. Valid multiline payload content must therefore never be split merely because a continuation line resembles a complete producer row. Reports should expose which framing authority was used so recovered evidence cannot masquerade as native parsing.

CSV field admission must not inherit an incidental host-runtime field-size default. When the finite source artifact is already the admitted input, the parser may derive its field-size ceiling from that artifact itself: no decoded field can exceed the artifact byte size. If the CSV runtime exposes only a process-global limit, the adapter must scope and restore that mutation so parsing one export cannot silently change unrelated parser behavior.

Producer extraction must also preserve every independently observed repository locator within the admitted observation scope. A single runtime event may contain several traceback frames or other locators. Event accounting counts that source observation once, while locator-occurrence accounting counts every extracted locator occurrence and unique-anchor accounting may aggregate repeated identical locators. A producer must not silently collapse multi-locator evidence to the first match; any deliberate extraction bound must be explicit and reported as truncation.

Producer adapters must not maintain a shadow copy of correlation locator validity. Extracted path/module/symbol/line claims should pass through the same evidence-locator admission owner used by correlation before they are emitted as anchors. A rejected claim remains an observed-but-unlocated producer event; adapters must not truncate, coerce, or heuristically repair it into a different repository locator merely to satisfy the consumer contract.

Admission applies to the complete observed token. Producers must not trim punctuation, salvage a valid-looking prefix, or otherwise alter a rejected module string before retrying admission. Correlation likewise must not strip leading/trailing dots from an exact dotted-module claim: empty dotted segments are invalid evidence, not formatting noise.

Recovery tokenization may still exclude syntax characters that are known transport delimiters rather than producer values. In malformed CSV recovery, a leaked closing quote must not become part of a `name=`, `handling_ident=`, or `commit=` token merely because strict CSV quoting was damaged. The underlying token remains otherwise opaque and must not be normalized further.

Typed traceback extraction must follow the producer syntax it claims to recognize rather than a narrower identifier approximation. Standard Python frames may use quoted paths containing commas and pseudo-symbol names such as `<module>`, `<lambda>`, comprehensions, or similar code-object names. Python location output may also omit the `, in <symbol>` clause entirely, as with `SyntaxError`; when path and positive line remain valid, preserve that path+line locator without inventing a symbol. Preserving those strings as opaque locator components does not grant Hashmarks interpretation authority over Python execution semantics.

Producer time ranges must distinguish timestamp representation from temporal ordering. When timestamps carry parseable UTC offsets, range endpoints are selected by the represented instant rather than lexical string order, while the original producer timestamp strings remain the emitted evidence. If instant ordering cannot be established for every admitted timestamp, any lexical fallback must be explicit in provenance and must not masquerade as a trustworthy chronological range. This remains producer-side evidence normalization; it does not create retained history or a Hashmarks clock authority.

For high-volume streams, consumers should aggregate repeated events into **unique repository locators** before correlation when event identity itself is not needed for repository truth. Occurrence counts, time windows, representative event IDs, and similar summary fields remain opaque consumer metadata. Hashmarks may also reuse repeated locators within one request, but its anchor/count bounds remain a repository-intelligence economics guard rather than a log-retention mechanism. Consumers should split independent locator sets only after aggregation; separate correlation packets do not imply that Hashmarks owns cross-chunk incident state.

Any bounded producer-side set that participates in evidence projection identity must retain values deterministically independent of observation arrival order. Truncation may reduce cardinality, but it must not turn container order into hidden semantic input. A deterministic bounded subset plus an explicit truncation marker is acceptable; “first N seen” is not when list order itself is not evidence.

Deliberate producer-side truncation must also propagate to the enclosing evidence projection. Anchor-count truncation, bounded scope truncation, or bounded non-sample anchor context truncation makes the bundle `truncation=truncated`; local field flags are diagnostics, not a substitute for the bundle contract. Fields explicitly named as representative samples may remain bounded samples without claiming projection completeness.

Producer projections must also fit the same encoded component budgets enforced by correlation. Producers should reuse the correlation budget owner rather than copy its byte constants or serialization rules. When an opaque scope or metadata value does not fit, omit that whole value deterministically and report truncation; never slice an opaque identifier into a new value merely to satisfy the byte envelope. Previously admitted values must be selected independently of observation arrival order.

Per-component admission is not sufficient when correlation also owns request-wide budgets. Producers must reuse the request-budget owner for total anchor metadata, total anchor count, and encoded request size. If the complete projection does not fit, retain a deterministic canonical subset of whole anchors according to the producer's existing priority order and report truncation. Do not shorten locator claims, split one locator across anchors, or invent a second budget policy.

Producer adapters must keep identity layers explicit rather than letting one digest silently own several meanings:

When a producer adapter reports source-artifact identity, the digest and every observation derived from that artifact must come from the same captured byte stream. Hashing a live path and then reopening that path for parsing is insufficient because concurrent replacement or mutation can bind provenance to different bytes than the emitted evidence. A request-local immutable snapshot is transport only: it may be discarded immediately after collection and does not create retained source history.

Producer-generated anchor IDs must be bounded, collision-resistant identifiers of the canonical locator claim rather than delimiter-joined copies of opaque locator strings. Readable module/path/line/symbol evidence remains in its typed fields; the anchor ID only supplies stable within-bundle identity and must satisfy the consumer contract independently of locator length or punctuation.

- **source artifact identity** names the exact producer bytes and belongs in provenance;
- **source occurrence identity** is an artifact-local reference to one occurrence and may legitimately depend on source ordering or serialization;
- **normalized observation identity** names the producer-normalized observation value and must not use transport-only row ordinals, CSV quoting, or equivalent serialization as semantic input;
- **repository locator identity** names the bounded path/module/symbol/line claim used for correlation and remains independent of runtime occurrence count;
- an aggregated **evidence projection identity** may name the bounded normalized evidence projection submitted for correlation, but it must not masquerade as source-artifact identity, incident identity, or repository identity.

Equivalent producer serialization may therefore preserve normalized-observation and evidence-projection identity while changing source-artifact and source-occurrence identity. Because exact source provenance remains part of the correlation request, the overall `correlation_identity` may still change when source bytes change; that does not imply semantic repository change. Repeated normalized observations may also have distinct source occurrences. Producer row numbers such as Splunk `_serial` are provenance unless a separate typed contract gives them stronger semantics.

These identities are request-scoped evidence vocabulary only. They do not create incident history, cross-request retention, Git/ref identity, branch/merge/rollback semantics, or repository mutation authority.

## Permanent boundary

Evidence correlation must not add:

- log ingestion, monitoring, search, or retention;
- incident/root-cause diagnosis;
- causal conclusions;
- repair recommendations;
- retry/recovery policy;
- test or process execution;
- agent workflow/history;
- certification or result authority.

The permanent split remains:

> **Hashmarks establishes repository truth and correlates evidence to it. The consuming agent decides what the evidence means and what action to take.**


## Temporal and source provenance

A bundle may carry bounded JSON-compatible `provenance` describing external observation facts such as event time, observation time, collection time, source service, or source placement. Hashmarks preserves these values as caller-claimed external provenance; it does not translate them into repository freshness.

Repository freshness remains independently established by repository evidence owners. A recent external timestamp cannot make stale or mismatched repository evidence current, and a repository revision cannot prove when an external event occurred.

Provenance participates in evidence-definition identity. Changing the external observation window/time/source question therefore changes the definition rather than masquerading as repository change.

## Delta comparability

Evidence-correlation delta is authoritative only when `evidence_definition_identity` is preserved. A preserved definition emits `comparability=comparable` and may include repository evidence delta. A changed definition emits `comparability=not-comparable` and suppresses repository evidence delta rather than presenting changes from two different questions as repository change.

This is deliberately non-causal: comparable correspondence changes still do not establish incident identity, culprit, root cause, or repair action.


## Locator portability and source equivalence

External absolute paths are correspondence claims, not repository identities. Explicit path mappings translate container, Linux, Windows, or WSL-style producer paths into repository-relative candidates; the longest matching prefix wins deterministically. Mappings remain confined to repository-relative paths and cannot escape through `..`.

Path translation proves only where to ask the repository owners for evidence. Source equivalence remains `unknown` unless an external anchor supplies an independently comparable typed identity. The admitted typed bases are repository `member_revision` and `span_identity`; exact agreement produces `proven`, any admitted disagreement produces `mismatch`, and absence of a comparable typed claim remains `unknown`.

Opaque commit labels, image digests, package versions, timestamps, and arbitrary metadata never strengthen source equivalence merely because their text resembles a repository identity.


## Compactness, MCP, and producer neutrality

Evidence correlation is already a bounded normalized projection rather than a retained copy of producer payloads. Repeated anchors reuse normalized repository-evidence bindings, and packet/request byte ceilings fail closed instead of silently dropping arrays, strings, provenance, completeness, truncation, or source-equivalence facts. A separate lossy `compact` mode is therefore not admitted: it would create a second representation whose authority would need to remain synchronized with the canonical packet.

The MCP surface exposes the same correlation owner and the same request/packet bounds. Evidence payloads are product inputs and outputs, not operational telemetry. Hashmarks does not emit those payloads as OpenTelemetry/logging data by default, persist them as an event store, or acquire producer query credentials.

Producer kind is descriptive provenance, not a dispatch authority. Normalized pytest, Ruff/type/compiler, coverage, dependency, SBOM/scanner, Splunk/Loki/CloudWatch/Sentry-style, and OpenTelemetry-style observations use the same bounded correlation contract. Producer-specific collection, parsing, retry, retention, diagnosis, and remediation remain outside Hashmarks.


## Cross-bundle correspondence

When independently normalized anchors from different bundles resolve uniquely to the same repository member or symbol, the canonical packet may expose `same-repository-target` correspondence. This is repository correspondence only. It does not establish that the observations belong to the same incident, share a cause, identify a culprit, or imply a repair.

Ambiguous and unresolved anchors do not participate in same-target correspondence. Correspondence is part of canonical packet identity, so post-issuance mutation is detected by the existing correlation packet integrity owner.

Final qualification includes deterministic replay and bounded projection at 1, 10, 100, and the maximum 256 anchors, alongside the existing ambiguity, conflict, truncation, oversized-packet, malicious/opaque metadata, source-equivalence, path-mapping, and tamper regressions.
