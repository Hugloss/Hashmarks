# Navigation-profile self-dogfood fixes

> This records the candidate measured in [#542](https://github.com/Hugloss/Hashmarks/pull/542).
> Consult the [current navigation contract](../reference/STRUCTURAL_LOCALITY.md#navigation-profiles)
> for the integrated fields, presentation and bounds. Historical receipts describe
> their recorded inputs only.

This implementation follows the six findings in
[PR #541](https://github.com/Hugloss/Hashmarks/pull/541). Its tested baseline is the
0.37.0 release source,
[`be5e5b7f7444492bec6b0c5d6c38e167aade8e74`](https://github.com/Hugloss/Hashmarks/tree/be5e5b7f7444492bec6b0c5d6c38e167aade8e74).
The final branch includes the subsequently merged findings documentation at
`7c4778049d34c082aa0bfcdb203511910e181eeb`; those incoming changes contain no
production or test modifications.
The changes are proposed for review. NP-3's complete structural-locality
qualification remains open, as described below.

## Changes and responsibility decisions

| Finding | Implemented change | Classification and retained boundary |
| --- | --- | --- |
| NP-1 | Qualify a preceding, unconditional function-local `from` import through the existing import owner; use it for forward calls and reverse caller nominations. | REFACTOR INTERNALLY. Existing Python scope, import and member-write evidence retain authority. |
| NP-2 | Display an overlap group's shared terms or setting key and explicit displayed/observed site counts. | KEEP COHESIVE. Terminal projection only; native packet contents and identities are unchanged by rendering. |
| NP-3 | Share the ordered impact-role mapping as `change_relationship_projection.change_impact_roles`. | REFACTOR INTERNALLY. Each accumulator retains its visibility, graph, verification and path-selection responsibilities. |
| NP-4 | Share the supplied four-field ownership summary as `freshness_map.project_ownership_summary`. | REFACTOR INTERNALLY. Freshness and cross-repository packet composition remain separate owners. |
| NP-5 | Count physical lines through the existing LF/CRLF/CR source-line owner. | KEEP COHESIVE. Byte counts retain their original meaning. |
| NP-6 | Document root → production → subsystem → explicit-target inspection, separate bounds, and the meaning of related test files. | KEEP COHESIVE. No new selection, sufficiency or refactoring policy is added. |

No production module, parallel resolver, persistent cache or execution authority
is introduced. The two projection rules each decrease from two implementations
to one, with their normalized statement bodies preserved. The four projection
modules have a net reduction of 32 lines; this is a maintenance observation,
not a performance claim.

## Dogfood result on Hashmarks itself

The same explicit public facade now reaches its implementation:

| `RepositoryStructure.navigation_profile` | Released 0.37.0 | Candidate |
| --- | ---: | ---: |
| Context lines | 14 | 30 |
| Symbols | 1 | 2 |
| Files | 1 | 2 |
| External or unindexed outgoing calls | 1 | 0 |

The implementation function also gains the facade as one exact caller. The
[candidate packet](evidence/navigation-profile-fixes/navigation-public-after.json)
retains the observed repository/source identities, dimensions and bounds. It was
captured before the incoming documentation and this qualification report were
added; the
[source/test hashes](evidence/navigation-profile-fixes/validation.json) bind the
measured implementation. The release-side packets remain in PR #541.

This is improved repository-edge recall. Context size is not an effort score,
and the related-test counts are not coverage or sufficiency claims. Other
unresolved caller candidates remain visible.

### Local-import authority controls

The new tests cover relative and absolute imports, renamed imports, re-exports,
multiline statements, and synchronous/asynchronous functions. Calls remain
non-exact for conflicting or conditional imports, shadowing, reassignment,
deletion, closures, global/nonlocal declarations, unavailable targets, cycles,
and calls before or on the import line.

Caller-side writes to an imported member also preserve uncertainty, including
writes to a defining member behind a re-export. Writes to an unrelated sibling
member do not invalidate the qualified call. Reverse discovery retains its
occurrence bound before deduplication and reports incomplete observations when
the underlying binding facts are unavailable. These cases exposed defects in
intermediate candidates and now have passing regressions.

## Projection preservation and locality limits

The [complete before/after observations](evidence/navigation-profile-fixes/projection-observations.json)
retain the nine-file fixture and four public packets: relationship impact, task
impact, freshness map and cross-repository evidence. All four canonical JSON
hashes match, including packet identities; no fields were scrubbed. New tests
also cover nonexclusive role order, missing paths, arbitrary mappings, absent
versus null fields, ambiguous ownership, and field order.

The [locality comparison](evidence/navigation-profile-fixes/projection-locality.json)
uses one fixed observer on corresponding declarations in eight exact source
files. Both sides use depth 2, a 1,024-call bound and a 1,024-reference bound.
This limited source scope is explicit; it does not prove complete callers across
the repository.

- **NP-4:** zero unresolved outgoing repository calls before and after within
  that scope. The shared summary has two exact observed callers and no uncertain
  caller candidates there.
- **NP-3: qualification OPEN.** Each original role mapper and the shared mapper
  retains one unresolved call to `classify_repository_path`. Its `@lru_cache`
  decorator prevents the current observer from proving that the authored
  declaration is the runtime callable. Search bounds are complete, but semantic
  uncertainty remains. The change does not special-case the decorator or reduce
  navigation depth to manufacture closure.

The matching behavior evidence supports reviewing the consolidation. It does
not close the repository's complete structural-locality requirement for NP-3.

## Validation

The [validation manifest](evidence/navigation-profile-fixes/validation.json)
records exact commands, file hashes, runtime versions and exclusions. The
[retained output](evidence/navigation-profile-fixes/validation-output.txt)
includes the unsuccessful baseline service tests as well as successful checks.

| Check | Result |
| --- | --- |
| Unchanged release-source baseline | 212 passed; 3 failed because this host rejected AF_UNIX socket creation |
| Combined candidate behavior ring | 290 passed; those same 3 service nodes explicitly deselected |
| Architecture and documentation ring | 92 passed |
| Import-authority and negative-evidence ring | 178 passed; 1 existing Python-version-conditional skip |
| New regression cases included in the candidate ring | 78: 45 imports, 20 projections, 10 line metrics, 3 table cases |
| `make agent-preflight` | Passed; canonical Ruff 0.16.8, zero complexity findings and no oversized production files |
| Source `compileall` | Passed |
| `make typecheck` | Passed; ty and Pyright, zero Pyright errors/warnings |

The four original direct-owner test files for the projection changes remain
byte-for-byte unchanged and were replayed in the candidate ring. The navigation
profile test file gains the newline cases; the other new cases live in three
new test files. The dependency lock, package version and packaging transform are
unchanged.

The PR description records the deterministic source tree/ZIP identity and the
focused replay from an independent extraction after packaging this note.
The local rings do not replace the complete native suite. The three service
tests still require an environment that permits Unix sockets; no test or product
behavior was changed to conceal that host limitation.

For table presentation, the retained
[production table](evidence/navigation-profile-fixes/production-table-after.txt)
renders the frozen release packet with the new formatter. Group terms and keys
remain escaped for terminal display, and omitted site counts are explicit.

## Scope held steady

Other matches from the findings PR remain separate: identity helpers with
different serialization contracts, wrappers that already share an owner,
constructors with different responsibilities, and repeated settings with
different consumers. Parameter annotations alone still do not establish a
runtime receiver. This PR implements the admitted fixes without broadening
those claims.
