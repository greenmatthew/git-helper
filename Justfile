# git-helper - task runner.
#
#   just                    list everything
#   just check              the gate: format, board, lint (Linux and Windows), tests, script tests
#   just package            build the pacman package and the Windows archive, as a release does,
#                           sending nothing
#   just install-windows    from WSL: build git-helper.exe and put it where Windows runs it from
#
# On Linux, git-helper is installed and upgraded by pacman, from the pkgs registry a v* tag's
# release job puts it in: `sudo pacman -Syu git-helper` (README.md, Installation). Nothing here
# runs `cargo install` any more (task 0003).
#
# `just` holds verbs; anything with control flow in it lives in scripts/, not in a recipe.
# `just --list` shows the last comment line above a recipe, so a recipe's summary goes last.
# `positional-arguments` is on so a recipe can hand its arguments on as "$@" with their quoting
# intact.

set positional-arguments

_default:
    @just --list

# The gate: everything that must pass before a task is closed as done. CI runs the same script.
check:
    @./scripts/check.sh

# Build the binary (debug) into target/debug/.
build:
    cargo build --locked

# Run git-helper from source: `just run clone -r origin URL`.
run *ARGS:
    @cargo run --quiet --locked -- "$@"

# The tests alone (the gate runs them too).
test:
    cargo test --locked

# Format the code in place (`just check` only reports).
fmt:
    cargo fmt --all

# Into target/arch and target/dist; without MinGW-w64's linker, the package alone, saying so.
# The pacman package, the Windows archive and the page's notes, as a release builds them, sending nothing.
package:
    @./scripts/release

# From WSL: cross-build git-helper.exe and copy it to %LOCALAPPDATA%\Programs\git-helper; rerun to update.
install-windows:
    @./scripts/install-windows

# From WSL: delete the git-helper.exe install-windows put on Windows.
uninstall-windows:
    @./scripts/install-windows --uninstall
