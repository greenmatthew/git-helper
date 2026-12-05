"""Which releases keep their files, by version number alone: a rule for pruning what a release
carries (the files on its page, the images built for it) while every release page stays, so that
the order release jobs run or finish in never changes what is kept.

Generic on purpose: nothing here names a project, so the file can be copied whole into another
repository. Standard library only, Python 3.9 or later.

**The rule.** A *line* is a (major, minor) that has at least one vMAJOR.MINOR.PATCH tag; a line
never tagged does not exist, so tags v0.9.0 then v0.11.0 are two lines side by side and 0.10
counts for nothing. Files stay on:

  - every release of the newest line;
  - the newest release of each of the LINES lines before it (5 by default), whatever their
    majors;
  - the newest release of every major older than the newest line's, forever: the last v1 once v2
    exists, the last v0 once v1 does.

Every other release loses its files. A tag outside that set, counted among the tags it is decided
with, is refused (TooOld): released, it would lose its files at once.

Names that are not vMAJOR.MINOR.PATCH, each part 0-999 with no leading zeros (`latest`,
`v1.0.0-rc1`, `v01.2.3`), are ignored: never counted, never pruned. The answer depends on the set
of tags alone, never on the order they are listed or were made in.

**Why the order of jobs cannot matter.** A release outside the kept set of some tags is outside
the kept set of every larger set of them: a newer tag only moves the newest line up, pushes a
line further from it, or makes a release no longer the newest of its line or major. (The one way
up, becoming the last of an older major, needs the release to be the newest of its major, which
the newest line holds while that major is the newest.) So a job that prunes knowing fewer tags
than a later job never deletes what the later one keeps, and a release refused once is refused
by every later job too.
"""

from __future__ import annotations

import re

# How many lines before the newest keep their newest release's files.
LINES = 5

# vMAJOR.MINOR.PATCH, each part 0-999 with no leading zeros.
_TAG = re.compile(r"^v(0|[1-9][0-9]{0,2})\.(0|[1-9][0-9]{0,2})\.(0|[1-9][0-9]{0,2})$")


def tag_key(tag):
    """(major, minor, patch) for a release tag such as "v0.12.3", or None for any other name."""
    match = _TAG.match(tag or "")
    return tuple(int(part) for part in match.groups()) if match else None


def version_key(version):
    """(major, minor, patch) for a bare version such as "0.12.3", or None for anything else."""
    return tag_key(f"v{version}") if version else None


def rule(lines=LINES):
    """The rule in a few words, for a page or a refusal to say."""
    return (f"files stay on every release of the newest minor version, on the newest release of "
            f"each of the {lines} minor versions before it, and on the last release of every "
            f"older major version")


class TooOld(Exception):
    """The tag being released is outside the releases that keep their files: released, it would
    lose them at once, so nothing is written."""


def _lines(tags):
    """{(major, minor): its newest tag} of the release tags among TAGS."""
    newest = {}
    for tag in tags:
        key = tag_key(tag)
        if key is None:
            continue
        line = key[:2]
        if line not in newest or key > tag_key(newest[line]):
            newest[line] = tag
    return newest


def kept(tags, lines=LINES):
    """The release tags among TAGS whose releases keep their files, by the rule above."""
    if lines < 0:
        raise ValueError("lines must be 0 or more.")
    versioned = {t for t in tags if tag_key(t) is not None}
    newest_of = _lines(versioned)
    if not newest_of:
        return set()
    order = sorted(newest_of, reverse=True)  # newest line first
    top = order[0]
    keep = {t for t in versioned if tag_key(t)[:2] == top}
    keep |= {newest_of[line] for line in order[1:1 + lines]}
    last_of_major = {}
    for line in order:
        last_of_major.setdefault(line[0], newest_of[line])
    keep |= {t for major, t in last_of_major.items() if major < top[0]}
    return keep


def why_not_kept(tags, tag, lines=LINES):
    """Why TAG is not among kept(TAGS + TAG), in a few words, or None when it is."""
    versioned = {t for t in tags if tag_key(t) is not None} | {tag}
    if tag in kept(versioned, lines):
        return None
    newest_of = _lines(versioned)
    order = sorted(newest_of, reverse=True)
    line = tag_key(tag)[:2]
    if newest_of[line] != tag:
        return f"{newest_of[line]} is newer in its minor version, {line[0]}.{line[1]}"
    top = order[0]
    return (f"its minor version, {line[0]}.{line[1]}, is {order.index(line)} before the newest, "
            f"{top[0]}.{top[1]}, past the {lines} that keep their newest release's files")


def releases_to_prune(existing, tag, lines=LINES):
    """Which of the EXISTING release tags lose their files once TAG is released.

    EXISTING is every release tag known, in any order: the pages and the tags themselves, so a
    tag whose release is still being made counts. TAG counts whether or not it is among them.
    Returns the tags outside the kept set, newest first; raises TooOld when TAG is one of them,
    and ValueError for a TAG that is not vMAJOR.MINOR.PATCH.
    """
    if tag_key(tag) is None:
        raise ValueError(f"{tag} is not vMAJOR.MINOR.PATCH.")
    versioned = {t for t in existing if tag_key(t) is not None} | {tag}
    why = why_not_kept(versioned, tag, lines)
    if why is not None:
        raise TooOld(f"{tag} would lose its files at once: {why}. The rule: {rule(lines)}. "
                     "Nothing was written.")
    keep = kept(versioned, lines)
    return sorted(versioned - keep, key=tag_key, reverse=True)
