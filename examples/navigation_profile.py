"""Show one repository's navigation summary and up to two pages of defaults."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from hashmarks import (
    CodeMap,
    navigation_target_evidence,
    overlap_evidence_page,
    overlap_evidence_pages,
)


def run_example(workspace: Path) -> dict[str, object]:
    with CodeMap(workspace) as repository:
        profile = repository.structure.navigation_profile
        first = profile(overlap=True, overlap_preview="wide")
        targets = navigation_target_evidence(first)
        families = overlap_evidence_pages(first)
        defaults = overlap_evidence_page(first, "python_defaults")
        groups = defaults.group_records()
        if defaults.next_group_cursor:
            second = profile(
                overlap=True,
                overlap_preview="wide",
                overlap_cursor=defaults.next_group_cursor,
            )
            defaults = overlap_evidence_page(second, defaults.family)
            groups.extend(defaults.group_records())

    return {
        "repository_identity": targets.repository_identity,
        "freshness": targets.freshness,
        "selected_targets": [row["target"] for row in targets.targets],
        "observed_groups": {page.family: page.observed_groups for page in families},
        "default_keys": [group["key"] for group in groups],
        "more_default_groups": defaults.next_group_cursor is not None,
        "negative_evidence_admissible": targets.negative_evidence_admissible,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    sys.stdout.write(
        json.dumps(run_example(parser.parse_args().workspace), indent=2) + "\n"
    )
