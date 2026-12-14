# Navigation review integration

The four reports below describe measurements on their own pinned revisions.
Their corpus results and timings belong to those revisions. The combined
review starts at [4fe2418](https://github.com/Hugloss/Hashmarks/commit/4fe24182661cb5e97d2ddaec3a7d3692236d9f10).

| Input | Responsibility retained |
| --- | --- |
| [Learning app, #557](LEARNING_APP_NAVIGATION_RESWEEP.md) | Enclosing scope for computed method keys and admitted method and parameter decorators. |
| [Source and eval, #558](NAVIGATION_DOGFOOD_RESWEEP.md) | Exact byte columns and conservative handling of potentially direct eval with a local binding. |
| [Hashmarks, #559](NAVIGATION_PROFILE_RETENTION_SWEEP.md) | Builtin writes, inherited initializer witnesses and independently qualified measurement counters. |
| [Oh-Goon, #560](OH_GOON_NAVIGATION_PROFILE.md) | Forwarding from admitted source bytes and end-to-end checks for computed method keys. |

## Why the interpreter identity changes

Three different binding implementations used v8. A TypeScript method parameter
decorator that assigns to `require` made the problem observable. After indexing
with [#560](https://github.com/Hugloss/Hashmarks/commit/52b0329e911ea2d7fbdd1dc668f72d009bfb6766),
reopening the same state with [#557](https://github.com/Hugloss/Hashmarks/commit/de54baedc16df6c24fa0a92c18d4d9d121df29ff)
retained a false reverse relationship that a fresh #557 index omitted.

One lexical scope owner now handles keys, decorators and method bodies. Its
v9 signature distinguishes the combined interpretation from all three inputs.
The [reopen regression](https://github.com/Hugloss/Hashmarks/blob/91fa7eb6daf88664f9bf8efbc0e99ddffc36927e/tests/test_ecmascript_commonjs_relationships.py)
checks both a spurious edge and a missing edge with unchanged bytes, an
owner-only sync and a subsequent warm read. Native syntax remains the sole
structural input. The fixtures are observed without evaluating JavaScript.

## Additional integration checks

- The parser configuration also identifies the v6 artifact projection. A
  cached result with older coordinate coercions cannot survive a partial
  sync solely because source bytes and grammar versions match.
- [Named reads and literal owners](https://github.com/Hugloss/Hashmarks/blob/91fa7eb6daf88664f9bf8efbc0e99ddffc36927e/tests/test_source_symbol_column_qualification.py)
  qualify optional byte pairs against the captured lines. An invalid
  competing range cannot establish a unique neighbor by elimination.
  [Optional source projections](https://github.com/Hugloss/Hashmarks/blob/91fa7eb6daf88664f9bf8efbc0e99ddffc36927e/tests/test_source_read_owner_contract.py)
  preserve independent evidence when a body cannot be disclosed.
- [Forwarding checks](https://github.com/Hugloss/Hashmarks/blob/91fa7eb6daf88664f9bf8efbc0e99ddffc36927e/tests/test_locality_forwarding_source_binding.py)
  bind the observed bytes and retain per-file facts after the parser cache
  evicts a tree. Missing or ambiguous source cannot prove forwarding.
- [Delta checks](https://github.com/Hugloss/Hashmarks/blob/91fa7eb6daf88664f9bf8efbc0e99ddffc36927e/tests/test_structural_locality_delta_dimensions.py)
  preserve independently valid diagnostics when another counter fails.
  Matching omissions, malformed identities and contradictory freshness
  cannot establish comparable endpoints.

See the [source binding](../reference/SOURCE_BINDINGS.md),
[source observation](../reference/SOURCE_OBSERVATION.md) and
[locality](../reference/STRUCTURAL_LOCALITY.md) contracts for current semantics.
