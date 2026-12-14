# Reproduction notes for the retention sweep

These are review instructions, not an additional execution receipt. Use the
published final source/test hashes and the result receipts to distinguish the
completed runs from a new replay. `reproduction-selection.json` records the
explicit membership described below.

## Source authorities and environment

Keep the initial baseline `c54e29338ea195a531f407b51d72753c3f72cf00`, integrated
baseline `2d02c355576f02002729721fa90f7aac681c66e4`, and reviewed candidate in
separate source directories. The initial baseline supplied the 572-test
retention result and initial real-repository profiles. The integrated baseline
includes #553 and #554 and supplied the final builtin and dimension regression
comparisons. The initial and integrated baseline results are not interchangeable.

Use the committed `uv.lock`, with the test/typing groups and MCP/syntax extras:

```bash
uv sync --frozen --python 3.11.18 --group test --group typing --extra mcp --extra syntax
```

The recorded environment is Python 3.11.18, pytest 9.1.1,
tree-sitter-language-pack 0.13.0, MCP 2.2.0, ty 0.0.83 and Pyright 1.1.414.
Its lock SHA256 is
`8467daa70aa8b03e04a75094fea5a879db1b07019ba3965577042b8ceff6f889`.
Bind each replay to the intended source tree explicitly; do not rely on an
editable installation pointing at a different checkout. Run from that tree
with `PYTHONPATH` containing its root and `tests` directory, and check the
imported `hashmarks.__file__`. All recorded qualification processes use CPU
affinity `0,1`; their elapsed times are not performance comparisons.

## Three new regression files: 175 cases

Run the final candidate bytes with:

```bash
PYTHONPATH="$CANDIDATE_ROOT:$CANDIDATE_ROOT/tests" taskset -c 0,1 "$REPLAY_PYTHON" -m pytest -q --tb=short \
  tests/test_python_builtin_namespace_compositions.py \
  tests/test_python_inherited_initializer_mutations.py \
  tests/test_structural_locality_delta_dimensions.py
```

Set `CANDIDATE_ROOT` to the reviewed source directory and `REPLAY_PYTHON` to the
frozen environment's Python, and use that source directory as the working
directory. The files contain 60 builtin, 47 initializer and 68 dimension cases.
The recorded exact-byte comparisons are:

| Test family | Baseline authority | Baseline result | Candidate result |
| --- | --- | --- | --- |
| Inherited initializers | `c54e293` | 32 failed, 15 passed | 47 passed |
| Builtin namespace compositions | `2d02c355` | 51 failed, 9 passed | 60 passed |
| Dimension qualification | `2d02c355` | 54 failed, 14 passed | 68 passed |

For a baseline replay, keep the same final test bytes, but change the working
directory and `PYTHONPATH` to the stated baseline and pass the test file by its
absolute candidate path. The recorded replays verify the package origin
and record source/test hashes in `new-regressions.json`. A failing baseline is the expected reproduction
result; it is not a candidate regression. The dimension baseline's 14 passes
are 12 already-rejected malformed containers and two valid-count controls.

## Selected 33-file source ring

The complete source ring is the 20-file initial retention selection plus the
three new files and ten changed-consumer/inventory/MCP files. The exact ordered
33-file membership is `candidate_selection` in `reproduction-selection.json`.
The final ring receipt owns its collected/pass/skip/error counts; do not infer
them by adding older runs because incoming main added tests to existing files.

A replay should use that explicit array as the pytest arguments, preserve a
JUnit result and raw output, and verify that the three changed source owners
and all selected test hashes remain unchanged during the run. The original command and file hashes are recorded in
`candidate-validation.json`; replace its execution-machine paths with your
local checkout and frozen environment paths. This ring is selected source
qualification, not the full repository suite or an installed executable test.

## Real-repository navigation observations

Use one CodeMap state outside each observed source directory. The public requests captured from the selected tree are:

- The four explicit targets, with overlap disabled and then enabled:
  `structural_locality.py::RepositoryStructure.navigation_profile`,
  `navigation_profile.py::navigation_profile`,
  `python_bindings.py::PythonBindings._observe_property_writes`, and
  `structural_locality.py::RepositoryStructure._python_class_header_base`.
  Every path above has the prefix `hashmarks/codemap/`.
- Automatic selection with `path="hashmarks/codemap"`, `limit=5`, and
  `overlap=True`.

Keep the same explicit targets and bounds across source states. Automatic
selection may choose different declarations after edits, so its counts do not
constitute a fixed-sample improvement score. Read packet freshness, parser
configuration, coverage, omitted counts and source identities. Neither the
automatic subsystem sample nor the four-target sample establishes repository
absence, semantic completeness, or behavioral equivalence.

## Four builtin examples remain OPEN

These are two incorrectly qualified cross-operation patterns, each retained in both
source orders for the first two writes. The final candidate still reports
`pkg/impl.py::build` as an exact target and the consumer as an exact reverse
caller. The expected observation withholds those exact relationships. These
are remaining false-exact results, not successful controls or qualified
negative evidence.

The shared fixture contains `pkg/__init__.py`, an `impl.py` with
`def build(): return 'original'`, and this consumer prefix/suffix:

```python
import builtins
import pkg.impl as impl


def noop(*args):
    return {}


def replacement():
    return "replacement"


# Insert one of the operation sequences below here.


def invoke():
    from .impl import build

    return build()
```

The first operation sequence is:

```python
getattr(builtins, "__dict__")["vars"] = noop
vars(builtins)["setattr"] = noop
setattr(impl, "build", replacement)
```

The second is:

```python
setattr(builtins, "vars", noop)
vars(builtins)["getattr"] = noop
getattr(impl, "__dict__")["build"] = replacement
```

For each sequence, also swap its first two lines to obtain the other retained
example. Observe the source through `structure.locality("pkg/consumer.py::invoke")`
and `structure.locality("pkg/impl.py::build", max_depth=0)`; the fixture source
is not executed. Exact sources, selected forward/reverse fields, expected targets and raw
packet hashes are retained in `independent-review.json`. Complete reference
enumeration cannot establish exact semantic binding while these compositions
remain incorrectly qualified. The repair adds neither a fixed-point resolver nor a
runtime source-order model.

## Retained qualification limits

NP-3 remains OPEN: the `lru_cache`-decorated `classify_repository_path` call is
unresolved because the observer has not established that the decorated callable
retains the declaration's identity. A complete search bound does not resolve
that semantic uncertainty.

NP-4's earlier zero-unresolved result and two exact observed callers were
qualified within eight specified source files, depth two, and 1,024-call and
1,024-reference bounds. The current regression replay does not extend that
historical scope to all repository callers or consumer repositories.

For dimensions, nonempty matching string-key counter sets and genuine
nonnegative endpoint integers are required. Invalid counters withhold their
own differences; valid independent differences, including negative differences,
remain raw diagnostics. Symbol and verifier counts retain their inventory
owner's qualification, while remaining counter or container/key failures add
`dimensions`. An incomparable packet cannot produce an MCP `observed_change`
finding or a qualified native relationship change. Resealing binds the supplied
payload; it does not authenticate measurement truth or prove an exhaustive set
of future native fields.

## Evidence layout

`retained-regressions.json` preserves the initial 572-case selection, hashes,
counts and finding matrix. `new-regressions.json` retains the three final
red/green comparisons and earlier intermediate results. `independent-review.json`
contains the compact independent fixture/projection review, with the original,
failed interim and final observations kept separate.

`self-baseline.json` and `self-candidate.json` contain the full public navigation
packets, exact request shapes and their original serialized-packet digests.
Their metadata states which source snapshot was observed. Candidate source and
test hashes remain the final bytes; later report/evidence additions do not
retroactively become part of the observed repository snapshot.

`candidate-validation.json` records the selected source-ring command, file
hashes, environment, counts and completed normalization/compile/preflight checks.
`manifest.json` binds each retained evidence file. The deterministic source
archive's tree, SHA256, independent-extraction replay and full typing result are
reported in the PR
description because recording an archive's own digest inside itself would
change the archive.

Temporary absolute paths in receipts identify the original execution environment.
They are provenance, not portable source paths. Compact review projections name
the fields omitted from their raw packets. Log copies strip trailing whitespace;
raw-output digests remain separate where supplied. Historical unsuccessful
results and the four open controls are not rewritten as passes.
