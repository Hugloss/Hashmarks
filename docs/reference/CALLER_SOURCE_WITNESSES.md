# Grouped caller and reference source witnesses

Observer ownership: this is a bounded display over the existing structural
caller/reference and admitted repository Source owners. It is not a new
index, binding resolver, runtime call graph, sufficiency judgment, or
agent policy.

For a concrete caller decision, the first result can include the actual
physical source lines and the already established evidence kinds:

```sh
hashmarks structural-locality prices.py::total --result-mode dependents-witnesses --plain
```

Native MCP:

```json
{"target":"prices.py::total","view":"witnesses"}
```

Use the ordinary JSON result for independent source-revision and
machine-readable details:

```sh
hashmarks structural-locality prices.py::total --result-mode dependents-witnesses
```

MCP `result_mode="dependents-witnesses"` without a focused view mirrors
that JSON. The explicit `view="witnesses"` selects this result mode and
returns readable text from the same observation, with the full native
structured result unchanged. Like other focused views, `presentation`
is ignored. CLI `--plain` requires this mode and no presentation wrapper.
The readable display retains the evidence identity and disclosures; it is
not itself a portable full JSON packet.

## Evidence and bounds

- Exact static caller rows remain distinct from unresolved caller
  candidates, possible indexed call references, string-literal name
  mentions, and other source name/import-spelling references.
- Exact callers have caller symbol, source line, confidence and same-member
  distinction; independent possible references retain available source
  spelling and enclosing-symbol evidence. A literal name may be reflective
  lookup or inert text. No receiver binding or execution is inferred.
- At most eight distinct physical line locations are displayed. Existing
  lexical and indexed-reference nomination limits still apply. In the new
  mode only, a bounded lexical path selection prefers the target's source
  suffix before other suffixes; this is a presentation order, not a binding
  rank or completeness statement. Unclassified same-suffix source mentions
  remain eligible; context-free unknown cross-suffix mentions may be
  suppressed and counted, never asserted absent.
- The same observation reuses admitted source bytes. Up to 128 KiB per
  selected member and 512 KiB across witness members are admitted. Source
  text outside visible/indexed scope is never exposed. Unavailable or
  incompatible physical-line evidence is marked explicitly, and long line
  excerpts remain clipped and marked. Identical member revisions can share
  a revision group, with every member path retained.
- When at least four selected physical locations occur in one small member,
  one complete admitted source member (at most 2 KiB / 24 physical lines)
  can be displayed instead of repeated source text. Grouped locator rows
  retain a reference to that same member. Additional source lines in the
  block are unclassified context, not additional confirmed callers or
  proven decoys; the caller/lexical bounds remain in force.
- Distinct omitted locations, coincident/unlocated rows, omitted caller
  lines, undisplayed lexical rows, source coverage and freshness remain
  separate qualifications. Related test paths are not sufficient test
  selection. Negative repository evidence is never admissible here.

For larger or unresolved tasks, inspect targeted source rather than
assuming missing rows are absent. A narrow ordinary search may be faster
and cheaper for simple questions. Existing result modes and their default
presentation behavior remain unchanged.
