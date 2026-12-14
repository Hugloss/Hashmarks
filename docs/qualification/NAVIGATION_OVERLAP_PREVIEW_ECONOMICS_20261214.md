# Navigation overlap: bounded wide-preview economics (2026-12-14)

## Owner and scope

This change is a **presentation-economics** optimization for existing
revision-qualified overlap observations. Hashmarks remains the source/structure
observer; it does not choose which methods to extract or recommend code edits.
No source cache, persistent evidence index or cursor replay authority is added.

Baseline is Hashmarks `c24a94b2c7c80ff8866684c06a644b3d8da1772d`.
The classification-engine dogfood observation is pinned to source
`3522a0955a3c06686ed304dc981e91576dfed3ab`, with 616 admitted
Python files. A separate, still-open [Hashmarks PR #569](https://github.com/Hugloss/Hashmarks/pull/569)
adds literal-normalized comprehension groups; this change starts from
the *merged* baseline without depending on that PR.

## Admission: opt-in projection, unchanged observation

- Default: **8 groups per family, 4 sites per group**.
- `overlap_preview="wide"`: **32 groups per family, 8 sites per group**.
- **No** change to the default 256-file scan, optional 1–4096 file bound,
  8 MiB source-byte bound, 512-node body bound, exact group membership,
  qualification, or `negative_evidence_admissible=false`.
- An explicit preview option requires `overlap=True`.
- The mode is part of the measurement configuration and cursor identity.
  Continuation requests must repeat the same mode. Source, policy and
  provider changes still invalidate a prior cursor.
- The larger response has a bounded maximum and may use more output bytes.
  Use default mode for small displays or constrained consumers.

## Measured request/re-observation economics

A deterministic public fixture with **54 Python-default groups across two
files** exercises the normal Python API, index synchronization and overlap
source observer on every page.

| Projection | Groups/page | Pages for 54 groups | Source-file observation calls |
| --- | ---: | ---: | ---: |
| Default | 8 | 7 | 14 |
| Wide | 32 | 2 | 4 |

**Five fewer full-sample reads and ten fewer file-observation calls**
(10/14 = **71.4% fewer**) for the selected 54-group family on that fixture.
The number of groups and returned source locations is unchanged. This is a
**work-count reduction, not a measured wall-time or CPU speedup**. The first
wide response is bigger, and other families/sites can require continuation.

The frozen classification-engine study reported 51 normalized-shape groups
on the merged baseline (54 in the separate #569 candidate). Their **group
paging lower bound** is also 7 requests at the default page size and 2 at
the wide page size. No new wall-time benchmark on that exact private corpus
is claimed by this PR.

Prior fresh-main individual continuation observations on the shared two-CPU
host took **13.57s and 15.62s**. They measure two **baseline** requests
only, not a controlled paired default-versus-wide result. Wall-time, cache
behavior and the value of the larger result to a consumer remain unqualified.

## Reproducible behavior and negative controls

The synthetic tests compare the full ordered group memberships, file
observation counts, default unchanged fields, and source-identity difference
between preview modes. They also verify an eight-site preview followed by a
two-site continuation, rejection of a wrong preview mode, source-edit
invalidation, invalid-argument rejection *before synchronization*, and the
Python/CLI/MCP native projection. All tests are in
`tests/test_navigation_overlap_preview.py`.

**Retained limitations:** Underlying overlap computation still re-observes
the selected source on each continuation; this change reduces the number of
required requests, but does not reduce work **per** request. Large previews
can cost more output bytes; no global latency/throughput speedup or semantic
equivalence claim is established. The preview does not recover excluded
files, invalid Python syntax, unknown identifiers, or truncated bodies.

The next optimization would require a paired source-bound measurement of
reusing admitted intermediate observations; it must not create another
persistent cache, background repository history, or weaken freshness.
