# Reproduce the 0.37.0 self-dogfood evidence

To reproduce the [self-profile report](../../NAVIGATION_PROFILE_SELF_DOGFOOD_0_37_0.md),
use a clean checkout of the release. Adding the report to the measured checkout
changes its repository identity. Keep the retained evidence, index state,
fixtures and command output outside that checkout.

## Use the released executable and source

```bash
git clone --branch v0.37.0 https://github.com/Hugloss/Hashmarks.git Hashmarks-v0.37.0
test "$(git -C Hashmarks-v0.37.0 rev-parse HEAD)" = be5e5b7f7444492bec6b0c5d6c38e167aade8e74 || exit 1
curl --fail --location --output hashmarks-linux-x86_64 \
  https://github.com/Hugloss/Hashmarks/releases/download/v0.37.0/hashmarks-linux-x86_64
echo 'f3496b0e14b5b4b085fdee7b21fc5fa98f2d114661bf912c615421b4ee7d0929  hashmarks-linux-x86_64' | sha256sum --check || exit 1
chmod +x hashmarks-linux-x86_64
./hashmarks-linux-x86_64 --version
```

The recorded runs used two CPUs. If cores 0 and 1 are unavailable on another
machine, choose two allowed cores and record that difference. The times in the
manifest are single wall-time observations, including startup and sync, not
performance acceptance criteria.

```bash
HM="$PWD/hashmarks-linux-x86_64"
REPO="$PWD/Hashmarks-v0.37.0"
STATE="$(mktemp -d "$PWD/hashmarks-profile-state.XXXXXX")"

taskset -c 0,1 "$HM" --workspace "$REPO" --state-dir "$STATE" \
  navigation-profile --overlap > root-cold.json
taskset -c 0,1 "$HM" --workspace "$REPO" --state-dir "$STATE" \
  navigation-profile --overlap > root-warm.json
cmp root-cold.json root-warm.json

taskset -c 0,1 "$HM" --workspace "$REPO" --state-dir "$STATE" \
  navigation-profile --path hashmarks --overlap > production.json
taskset -c 0,1 "$HM" --workspace "$REPO" --state-dir "$STATE" \
  navigation-profile --path hashmarks/codemap --overlap > codemap.json
taskset -c 0,1 "$HM" --workspace "$REPO" --state-dir "$STATE" \
  navigation-profile --path hashmarks --overlap --table > production-table.txt
```

The observed root cold and warm outputs are identical. An unrelated local
provider/environment difference can alter observations; inspect provenance and
bounds rather than treating a raw hash mismatch as proof of product failure.

## Freeze specific comparison targets

```bash
taskset -c 0,1 "$HM" --workspace "$REPO" --state-dir "$STATE" navigation-profile \
  hashmarks/codemap/navigation_profile.py::_profile \
  hashmarks/codemap/navigation_profile.py::_measure \
  hashmarks/codemap/navigation_overlap.py::navigation_overlap \
  hashmarks/navigation_table.py::navigation_table --overlap > navigation-self.json

taskset -c 0,1 "$HM" --workspace "$REPO" --state-dir "$STATE" navigation-profile \
  hashmarks/codemap/structural_locality.py::RepositoryStructure.navigation_profile \
  hashmarks/codemap/navigation_profile.py::navigation_profile \
  --overlap > navigation-public.json

taskset -c 0,1 "$HM" --workspace "$REPO" --state-dir "$STATE" navigation-profile \
  hashmarks/codemap/change_impact.py::_ImpactState.roles \
  hashmarks/codemap/change_relationship_projection.py::_change_impact_roles \
  hashmarks/codemap/cross_repository_evidence.py::RepositoryCrossRepository._cross_ownership_projection \
  hashmarks/codemap/freshness_map.py::EvidenceFreshnessMapMixin._ownership_projection \
  --overlap > review-pairs.json

taskset -c 0,1 "$HM" --workspace "$REPO" --state-dir "$STATE" structural-locality \
  hashmarks/codemap/navigation_profile.py::_measure \
  --max-depth 1 --call-limit 256 --ref-limit 1024 > navigation-self-detail.json
```

The larger bounds in the last command provide detailed evidence. They do not
resolve unsupported receiver bindings or increase the fixed verification depth.

## Reconstruct the function-local import controls

Set `EVIDENCE_DIR` to the absolute path of the directory containing this guide.
The input JSON contains exact source strings and SHA-256 digests, including the
empty package initializer. It contains no executable test harness supplied by
the inspected repository.

```bash
export EVIDENCE_DIR=/absolute/path/to/navigation-profile-0.37.0
export FIXTURE_ROOT="$(mktemp -d "$PWD/local-import-fixture.XXXXXX")"
LOCAL_IMPORT_STATE="$(mktemp -d "$PWD/local-import-state.XXXXXX")"
python3 - <<'PY'
import hashlib
import json
import os
from pathlib import Path

records = json.loads((Path(os.environ['EVIDENCE_DIR']) / 'local-import-inputs.json').read_text())
root = Path(os.environ['FIXTURE_ROOT'])
for path, record in records.items():
    raw = record['source'].encode('utf-8')
    assert hashlib.sha256(raw).hexdigest() == record['sha256']
    destination = root / path
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(raw)
PY

taskset -c 0,1 "$HM" --workspace "$FIXTURE_ROOT" \
  --state-dir "$LOCAL_IMPORT_STATE" navigation-profile \
  pkg/module_import.py::module_from \
  pkg/local_import.py::local_from \
  pkg/rebound.py::rebound_from > local-import-profile.json

taskset -c 0,1 "$HM" --workspace "$FIXTURE_ROOT" \
  --state-dir "$LOCAL_IMPORT_STATE" structural-locality \
  pkg/module_import.py::module_from --max-depth 1 > local-import-module-detail.json
taskset -c 0,1 "$HM" --workspace "$FIXTURE_ROOT" \
  --state-dir "$LOCAL_IMPORT_STATE" structural-locality \
  pkg/local_import.py::local_from --max-depth 1 > local-import-local-detail.json
taskset -c 0,1 "$HM" --workspace "$FIXTURE_ROOT" \
  --state-dir "$LOCAL_IMPORT_STATE" structural-locality \
  pkg/rebound.py::rebound_from --max-depth 1 > local-import-rebound-detail.json
```

Expected v0.37.0 behavior: the module import resolves the helper; the local import
and rebound case do not. This is a characterization of the released behavior,
not the desired regression expectation after a repair. The rebound safety
control must remain non-exact after the unshadowed case is improved.

## Reconstruct the CR-only metric defect

```bash
export CR_FIXTURE_ROOT="$(mktemp -d "$PWD/cr-only-fixture.XXXXXX")"
CR_STATE="$(mktemp -d "$PWD/cr-only-state.XXXXXX")"
python3 - <<'PY'
import os
from pathlib import Path
root = Path(os.environ['CR_FIXTURE_ROOT'])
(root / 'example.py').write_bytes(b'def example():\r    value = 2\r    return value\r')
PY
taskset -c 0,1 "$HM" --workspace "$CR_FIXTURE_ROOT" \
  --state-dir "$CR_STATE" navigation-profile > cr-only-profile.json
```

The release reports `file.lines=1` alongside `[1,3]` and `span_lines=3`.
The proposed corrected file metric is 3. Preserve the authored bytes.

## Replay the direct-helper controls

From the pinned source checkout, materialize its normal frozen environment with
`make init`, then use the recorded inputs to check the selected helpers:

```bash
cd "$REPO"
make init
uv run --frozen --offline --no-sync --group test python - <<'PY'
import json
import os
from pathlib import Path
from hashmarks import qualification_units, qualified_identity
from hashmarks.codemap.change_impact import _ImpactState
from hashmarks.codemap.change_relationship_projection import _change_impact_roles
from hashmarks.codemap.cross_repository_evidence import RepositoryCrossRepository
from hashmarks.codemap.freshness_map import EvidenceFreshnessMapMixin

p = json.loads((Path(os.environ['EVIDENCE_DIR']) / 'overlap-characterization.json').read_text())
for row in p['role_controls']:
    assert list(_ImpactState.roles(row['path'])) == row['expected']
    assert list(_change_impact_roles(row['path'])) == row['expected']
for row in p['ownership_controls']:
    assert RepositoryCrossRepository._cross_ownership_projection(row['input']) == row['expected']
    assert EvidenceFreshnessMapMixin._ownership_projection(row['input']) == row['expected']
try:
    qualification_units._canonical_bytes({'x': float('nan')})
except ValueError:
    pass
else:
    raise AssertionError('qualification serializer unexpectedly accepted NaN')
assert qualified_identity._canonical_bytes({'x': float('nan')}) == b'{"x":NaN}'
print('9 role controls, 4 ownership controls, 2 serializer outcomes passed')
PY
```

The serializer counterexample characterizes distinct global dependencies of
matching `_identity` bodies. It is not a claim that either public API admits NaN.

## Existing focused test ring

From the pinned source checkout after `make init`:

```bash
taskset -c 0,1 uv run --frozen --offline --no-sync --group test python -m pytest -q \
  tests/test_navigation_profile.py \
  tests/test_navigation_profile_selection.py \
  tests/test_navigation_overlap.py
```

Recorded result: **35 passed in 0.95s**. These existing tests do not detect the
new local-import and CR-only cases. Proposed repairs need the corresponding
focused regressions described in the findings report.

## Check retained artifact integrity

```bash
python3 - <<'PY'
import hashlib
import json
import os
from pathlib import Path

root = Path(os.environ['EVIDENCE_DIR'])
manifest = json.loads((root / 'manifest.json').read_text())
for entry in manifest['artifacts']:
    raw = (root / entry['file']).read_bytes()
    assert len(raw) == entry['bytes'], entry['file']
    assert hashlib.sha256(raw).hexdigest() == entry['sha256'], entry['file']
    if entry['file'].endswith('.json'):
        value = json.loads(raw)
        if isinstance(value, dict) and 'evidence_identity' in value:
            expected = value.pop('evidence_identity')
            canonical = json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()
            assert expected == 'sha256:' + hashlib.sha256(canonical).hexdigest(), entry['file']
assert (root / 'root-cold.json').read_bytes() == (root / 'root-warm.json').read_bytes()
print('Artifact checksums, retained evidence identities and root replay equality passed')
PY
```

Manifest checksums establish byte integrity of these retained observations.
They are not proof that the measured repository is still current or that all
repository relationships were observed.
