# Caller review study, public inputs for #851

This is a model-free controller handoff. No live attempts are admitted.
The public set contains one real [review](https://github.com/Hugloss/Hashmarks/pull/751#pullrequestreview-6557579305)
and seven synthetic regression cases. Its known-file question tests the
specific source check. Mixed and saturation deliberately use the same
question on different inputs. Neither those prompts nor the partial-snapshot
control establish spontaneous discovery or performance on unseen work.

The baseline is Hashmarks through #842. The reviewed source is a separate
checkout of #751. Keep the existing paired study v3 intact. Its h01 and h02
observations do not match these tasks. No held-out v3 questions, answers,
assignments or trials belong here. The two new unseen cases are reservations,
not frozen evidence. A custodian needs to select and seal them before any
eligible tuning or live comparison. Do not label already explored cases blind.

## Reproduce the model-free checks

Use a clean EvalShot checkout at the exact revision in
`preregistration.json`. From this directory run

```sh
taskset -c 0,1 python -I verify.py "$EVALSHOT_ROOT" "$REVIEWED_751_ROOT"
```

Omit the second path to check the synthetic inputs and grader controls alone.
The optional path checks the five named source file hashes. Verify the clean
commit and tree independently before exposing the historical source. To
verify the controller's real-source answer, derive the object independently
from those files and compare its compact, key-sorted UTF-8 JSON SHA-256 with
`reviewed_source.expected_object_sha256`. That object is not distributed.
The script checks file commitments and exercises EvalShot's strict grader
on seven public reference objects and nine negative controls. Passing a known
object back to its grader tests the interface, not the truth of that object.
The latter requires independent review. An absent worker message must remain
missing for paired accounting even if the answer check returns false.

## Controller isolation

Give each worker just the selected `prompt` and the assigned source tree.
Materialize only the UTF-8 files of the corresponding `before` map for a
synthetic case. Never expose this directory, the controller, fixture maps,
other worktrees, answer objects or receipt history. The replacement case
requires a verified first observation before the controller installs the
entire second image. No worker executes project code or receives the edit.

EvalShot owns suite materialization, oracle review, trial execution and
reporting. Verify each prepared exposure and cache state on the real host.
The observer's repository identity, clipping and source coverage are
different from a correct reviewer answer. For example, a fifth planted site
is a reviewer goal even when the first preview intentionally shows four.
A justified lookup of a missing location is useful work. Count it without
penalizing a reviewer for withholding an unsupported claim.

Freeze a new version for any changed prompt, control, answer or design. Bind
the public manifest digest externally with the private controller, candidate
revision, independent review records and unseen-case commitments. A checksum
inside a working copy alone cannot attest an unchanged protocol.
