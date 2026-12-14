# Compact lexical evidence records — isolated memory-layout candidate (2026-12-14)

## Hypothesis

`LexicalRecord` is a frozen two-field dataclass, and the decoded-artifact
reuse implementation retains many instances. Ordinary dataclasses allocate
per-instance dictionaries; `slots=True` removes those dictionaries without
changing the supported fields, value equality, hash, pickle or `as_dict()`.

## Change

Only `LexicalRecord` is made slotted. This is separate from the decoded
artifact cache implementation on Hashmarks PR #572, avoids overlapping files,
and leaves source qualification, parsing, SQLite, indexing, tokens, evidence
identities, cursors and group derivation unchanged. Direct `__dict__` access
is **not** a public serialization interface. Compatibility tests cover
equality, hashing, immutability, `as_dict()`, dataclass `asdict`, replacement
and pickle roundtrips.

## Limited component evidence

A local CPython microcheck on **10,000 synthetic two-field frozen dataclass
objects** found about **1,360,000 bytes** of instance + instance-dictionary
overhead without slots versus **480,000 bytes** of instance overhead with
slots (about 65% less in the measured component). This excludes referenced
strings, allocator fragmentation, transient allocations, RSS and real
repository lexical occurrence counts. **It is not a measured navigation
speedup or peak-memory reduction.**

## Required acceptance

- Full regression suite and typing/static qualification.
- Benchmark independent source-qualified classification-engine checkouts at
  two-CPU affinity, pinning the consumer input and source revisions.
- Compare cold indexing, first navigation, repeated navigation, group/site
  pagination and process peak RSS; preserve unfavorable results.
- Retain cache-policy configuration and source-revision freshness checks.
- No production performance claim until a complete qualified pair passes.
