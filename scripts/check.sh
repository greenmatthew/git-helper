#!/usr/bin/env bash
# The gate: everything that must pass before a task is closed as done.
#
#   ./scripts/check.sh
#
# Run by `just check` and by CI (.gitea/workflows/check.yml). One file, so a local run and CI
# cannot drift: a gate that differs between them is not a gate. Copied from insomniac's
# scripts/check.sh (its task 0004), itself droidctl's and task-board's, with task-board's Windows
# lint put back: git-helper ships a Windows build (task 0003).
#
# Cheapest first, so a formatting slip is reported in seconds. --locked makes a Cargo.lock that is
# out of date with Cargo.toml fail here rather than be rewritten: the lockfile is committed, and CI
# builds exactly what was gated. cargo runs the toolchain rust-toolchain.toml pins (Rust 1.97.1),
# whatever rustup's default is.
#
# No step sends anything anywhere: the script tests run the release scripts against a fake Gitea
# on 127.0.0.1, in throwaway repositories, never this checkout's remotes or tags.
#
# It needs git, cargo with rustfmt and clippy, the Windows target's standard library (`rustup
# target add x86_64-pc-windows-gnu`, for the Windows lint), python3 (3.11 or newer, for tomllib)
# for the script tests, the network the first time (to fetch crates), and task-board for the
# board check where there is one (below).
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

echo "==> Format (cargo fmt --check)"
cargo fmt --all --check

echo ""
echo "==> Task board (task-board validate)"
# The board is checked by the installed task-board, called by that name: it is also `tb`, but
# CachyOS's shell config aliases `tb` to a pastebin. CI has one only once the project pins a
# release (`tb guide ci`), so where none is installed the step says it skipped rather than
# failing; nothing here reaches for a path on any one machine.
if command -v task-board >/dev/null 2>&1; then
    task-board validate
    board="board"
else
    echo "skipped: no task-board installed here (CI has one only if the project pins one: tb guide ci)"
    board="board skipped (no task-board)"
fi

echo ""
echo "==> Lint (cargo clippy, pedantic, warnings are errors)"
cargo clippy --all-targets --locked -- -D warnings

# The release ships a Windows build (scripts/release-archive), and a change that breaks it should
# fail here rather than in a tag's release job. clippy for the Windows target checks it from here
# with no linker, since a check never links: the GNU target's standard library is all it needs
# (task-board's scripts/check.sh). The build itself, which needs MinGW-w64's linker too, is the
# release job's and `just package`'s.
WINDOWS=x86_64-pc-windows-gnu
echo ""
echo "==> Lint for Windows (cargo clippy --target $WINDOWS)"
if ! rustup target list --installed 2>/dev/null | grep -qx "$WINDOWS"; then
    echo "error: the $WINDOWS target is not installed: rustup target add $WINDOWS" >&2
    exit 1
fi
cargo clippy --all-targets --locked --target "$WINDOWS" -- -D warnings

echo ""
echo "==> Tests (cargo test)"
# --no-fail-fast: every test binary runs, so one that fails never hides the others from CI's log;
# cargo still fails the step when any did.
cargo test --locked --no-fail-fast

echo ""
echo "==> Script tests (python3 -m unittest, scripts/tests: the version, the package, the release)"
# Standard-library unittest, against throwaway git repositories, a fake Gitea and the debug build
# `cargo test` just made (scripts/tests/debug_build.py), so last. -B leaves no __pycache__ in the
# tree. The output only when a test fails; otherwise its count. Nothing here reaches the real
# registry, the network or this checkout's tags.
if ! out="$(python3 -B -m unittest discover -s scripts/tests 2>&1)"; then
    echo "$out"
    exit 1
fi
echo "$out" | grep -E "^Ran "

echo ""
echo "OK: format, ${board}, lint (Linux and Windows), tests and script tests."
