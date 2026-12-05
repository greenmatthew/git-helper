#!/usr/bin/env python3
"""The real debug build of git-helper, for the release scripts' tests that pack it: the package
test holds its description to what the binary's --help prints, and packs the real build once.

Built once per run of the tests, with `cargo build --locked --bins`: after the gate's `cargo test`
that finds everything built already, and from a fresh checkout it builds the binary. In the target
directory cargo metadata names, so CARGO_TARGET_DIR is honoured. Copied from insomniac's
scripts/tests/debug_build.py (its task 0004), itself droidctl's.
"""

import functools
import json
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent


@functools.cache
def debug_binary() -> pathlib.Path:
    """The debug build's git-helper."""
    subprocess.run(["cargo", "build", "--locked", "--bins", "--quiet"], cwd=ROOT, check=True)
    metadata = json.loads(subprocess.run(
        ["cargo", "metadata", "--no-deps", "--format-version", "1"], cwd=ROOT, check=True,
        capture_output=True, text=True).stdout)
    return pathlib.Path(metadata["target_directory"]) / "debug" / "git-helper"
