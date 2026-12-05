"""Which releases keep their files, as one run of git-helper's release job decided it (task 0003).

`scripts/release-page keep` decides it before anything is built or uploaded and writes it to a
file; after the uploads, `scripts/release-page prune` deletes the page files and
`scripts/arch-registry --prune` the package versions it names. All three go by one decision,
made once from every release tag known then, by release_versions.py's rule:

    {"tag": "v0.7.0", "rule": "files stay on ...", "kept": ["v0.7.0", ...], "prune": [...]}

`tag` is the release the run makes, `kept` the releases whose files stay and `prune` the ones
whose files go, each newest first. Every page stays.

Copied from insomniac's scripts/lib/release_decision.py (its task 0004), itself ripcord's (its
task 40). It sits beside release_versions.py, which is Otter's copied whole and so is never edited
here. Standard library only.
"""

from __future__ import annotations

import json
from pathlib import Path

from release_versions import kept, releases_to_prune, rule, tag_key


def decide(known, tag: str) -> dict:
    """The decision once TAG is released, among the release tags KNOWN (in any order; TAG counts
    whether or not it is among them). Raises release_versions.TooOld when TAG would lose its own
    files at once, and ValueError for a TAG that is not vMAJOR.MINOR.PATCH."""
    stale = releases_to_prune(known, tag)
    every = {t for t in known if tag_key(t) is not None} | {tag}
    return {"tag": tag, "rule": rule(), "kept": sorted(kept(every), key=tag_key, reverse=True),
            "prune": stale}


def write(path: Path, decision: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(decision, indent=2) + "\n", encoding="utf-8")


def read(path: Path) -> dict:
    """The decision at PATH, checked; raises ValueError for anything `decide` could not have made:
    a file that is not one, a name that is not a release tag, or a release both kept and pruned
    -- its own tag above all, whose files the run has just uploaded."""
    try:
        decision = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError(f"{path} is not a decision scripts/release-page keep wrote: "
                         f"{error}") from None
    if not isinstance(decision, dict):
        raise ValueError(f"{path} is not a decision scripts/release-page keep wrote.")
    tag, keep, stale = decision.get("tag"), decision.get("kept"), decision.get("prune")
    if (not isinstance(tag, str) or tag_key(tag) is None
            or not isinstance(keep, list) or not isinstance(stale, list)
            or not all(isinstance(t, str) and tag_key(t) is not None for t in keep + stale)):
        raise ValueError(f"{path} is not a decision scripts/release-page keep wrote: it needs "
                         "`tag`, `kept` and `prune`, each a vMAJOR.MINOR.PATCH tag or a list of "
                         "them.")
    if tag not in keep or set(keep) & set(stale):
        raise ValueError(f"{path} prunes {tag}, the release it was made for, or another it keeps, "
                         "so it is not a decision scripts/release-page keep wrote. Nothing is "
                         "pruned.")
    return decision
