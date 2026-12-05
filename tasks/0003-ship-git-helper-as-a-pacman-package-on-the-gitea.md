---
id: 3
title: Ship git-helper as a pacman package on the Gitea Arch registry, plus a Windows build
type: task
status: needs-user
priority: medium
component:
milestone:
parent:
depends_on:
links:
  - discovered-from 2
reporter: matthew-green
via: claude-opus-5-5
session: https://claude.ai/code/session_016hMhGEZuyrK9JtGqEEifoZ
created: 2026-12-05T16:28:55-06:00
updated: 2026-12-05T17:42:19-06:00
started: 2026-12-05T16:58:22-06:00
history:
  - 2026-12-05T16:58 backlog -> in-progress  claude-opus-5-5  session_016hMhGEZuyrK9JtGqEEifoZ
  - 2026-12-05T17:24 in-progress -> needs-user  claude-opus-5-5  session_016hMhGEZuyrK9JtGqEEifoZ
assignee: claude-opus-5-5
waiting_on: matthew-green
---

## Goal

Ship git-helper as a pacman package on the Gitea Arch registry, plus a Windows build

## Done when

- [x] versions follow semantic versioning, and a v* tag runs the release in Gitea CI, as droidctl does
- [x] the release builds an Arch package that depends on git (git-lfs optional) and pushes it to the Gitea Arch registry, so pacman installs and updates git-helper
- [x] old package versions in the registry are pruned the way droidctl prunes them
- [x] each tag gets a Gitea release page with the Linux package and a Windows git-helper.exe
- [ ] how Windows installs and updates git-helper is decided with the person and works
- [x] cargo install is gone from the Justfile and the README's install section; just package builds the package locally without sending anything

## Waiting on you

Box 5 is the one left: how Windows installs and updates git-helper is decided *with you*, and it must work on your WSL machine, which this one is not.

What was built, from the manager's precedent (clipper): each release page carries `git-helper-X.Y.Z-x86_64-pc-windows-gnu.zip` (git-helper.exe, LICENSE.txt, THIRD-PARTY-NOTICES.txt) beside the pacman package, and from WSL `just install-windows` cross-builds git-helper.exe and copies it to `%LOCALAPPDATA%\Programs\git-helper\git-helper.exe`; rerunning it at a newer checkout is the update, `just uninstall-windows` removes it. It never edits your PATH; it tells you once how to add the folder.

1. Decide: keep this route (my recommendation), or name another (a different folder, or have the script add the folder to your user PATH itself).
2. Try it once, on WSL, in a checkout at v0.3.0 or later:
   - `sudo pacman -S mingw-w64-gcc` and `rustup target add x86_64-pc-windows-gnu` (the cross-build's linker and target)
   - `just install-windows`, then add the folder it names to PATH if it says to
   - if it warns about `%USERPROFILE%\.cargo\bin\git-helper.exe`, run `cargo uninstall git-helper` in PowerShell
   - in a new Windows terminal: `git-helper --version` should print the version
3. Reply "Windows works" (and the route you chose), or paste what failed.

## Notes

- The person asked (2026-12-05): "Does this use pacman to install rather than cargo install? I want to ditch cargo install... ../clipper/ is a great example or ../droidctl/ etc... it uses just an Arch package and pushes that to a Gitea package manager... so I can easily install and update right from pacman. U can probably even make git a dependency... and anything else needed... And we can start doing proper semantic versioning and also arch package pruning just like those example... and release pages... and so on..."
- Then: "Also we still need to target Windows... I forgot about that... but I still want a dedicated Linux/CachyOS/pacman build uploaded to my arch repo."
- Models: droidctl (Rust: scripts/version, arch-package, release-keep, arch-registry, release, scripts/lib, scripts/tests, .gitea/workflows/check.yml, `just package`) and clipper (.NET, which may show how a Windows build is shipped).
- Today: `just install` is `cargo install --path .`; `install-system` copies to /usr/local/bin; `install-windows` runs cargo install through powershell.exe from WSL. No CI, no tags; Cargo.toml says 0.1.3.
- Pushing to a remote group (task 0002) needs a recent git: 2.56.1 has it; which release added it was not found. Look it up before setting a minimum git version in the package's depends.
- Windows, chosen by the manager from precedent (2026-12-05), the owner may change it: as clipper does (scripts/release-archives.py, scripts/publish.sh, scripts/lib/wsl.sh), the release page carries a Windows zip (git-helper-X.Y.Z-x86_64-pc-windows-*.zip, cross-built on Linux in CI) beside the Linux package, and a just recipe cross-builds the Windows exe and puts it where Windows finds it from WSL, replacing the cargo-install install-windows.
- 2026-12-05, claude-opus-5-5 (this session): built from insomniac's pipeline (the newest copy of droidctl's, with the release page) and clipper's Windows shape. What each file is: `scripts/version` (bump/tag, one crate), `arch-package` (the .pkg.tar.gz), `release-archive` (the Windows zip, cross-built for x86_64-pc-windows-gnu), `notices` (THIRD-PARTY-NOTICES.txt), `release-page` (notes, keep, publish, prune), `arch-registry` (upload and prune, Otter's rule copied whole), `release` (all of it; `just package` without --upload), `install-windows` (+ `lib/wsl.sh`), `check.sh` (the gate: fmt, board, clippy pedantic -D warnings for Linux and Windows, tests, script tests), `.gitea/workflows/check.yml` (gate on every push to master and v* tag; `release` job on a tag after its gate). 164 script tests run in the gate against a fake Gitea, throwaway repos and stand-in builds; nothing is sent.
- git version: `git push <group>` came in **git 2.55.0** (Documentation/RelNotes/2.55.0.adoc: '"git push" learned to take a "remote group" name to push to'). The package depends on `git>=2.55.0`, glibc and libgcc (measured: `ldd` names libc.so.6, ld-linux-x86-64.so.2, libgcc_s.so.1; pacman's database lists them in glibc and libgcc); optdepends `git-lfs`. README now says 2.55, not "2.56 has it".
- Overturned: the models refuse a public repository's release page (insomniac's and ripcord's `check_private`: their binaries carry no crate notices). git-helper-rs is **public** on Gitea (an unsigned GET of its API answers 200; every sibling that releases answers 404), so that refusal would have refused every page. Instead the builds carry the notices: `scripts/notices` writes THIRD-PARTY-NOTICES.txt from `cargo metadata --filter-platform` (normal deps only, no proc-macros or build deps: 11 crates on Linux, 16 on Windows, every licence file each ships, each text once), and the package installs it beside LICENSE in /usr/share/licenses/git-helper/; the zip carries it beside LICENSE.txt. Cargo.toml now says `license = "MIT"`.
- Left out of insomniac's copy, as droidctl leaves them: `scripts/gate-here` and `paths-ignore`. A commit pushed with its tag is gated twice (master's run and the tag's); only the tag's run releases.
- Gitea settings, read-only (GET .../actions/secrets and .../actions/variables with git's credential, 2026-12-05): secret `PACKAGES_TOKEN` ("pkgs-bot read-write token") and variable `PACKAGES_OWNER` = `pkgs` are set on mgreen/git-helper-rs, the names droidctl's and insomniac's workflows read; `GITEA_TOKEN` is the job's own. The repository has Actions and releases on. No runner is registered on the repository or the user, as for droidctl, whose runs succeed: the runner is the instance's, so it serves this repository too. Nothing was changed on Gitea.
- Verified here: `just check` passes (also the script tests under Python 3.12, older than CI's 3.13); `just package` builds git-helper-0.3.0-1-x86_64.pkg.tar.gz and, without MinGW-w64, says the Windows zip was skipped and why; `pacman -Qip` reads it (Depends On: git>=2.55.0 glibc libgcc; Licenses: MIT), and `fakeroot pacman -U --root <scratch> --nodeps` installed it into a scratch root where `pacman -Qkk` found 0 altered files and the installed binary printed `git-helper 0.3.0`.
- Not verified here: the Windows exe itself has never been linked. This machine has no MinGW-w64 linker (and no root to install one); the gate's `cargo clippy --target x86_64-pc-windows-gnu` compiles everything but the link. The first link is the v0.3.0 tag's release job, on Debian's gcc-mingw-w64-x86-64; it builds before anything is uploaded, so a failure there sends nothing. Boxes 2 and 4 are ticked on the pipeline and its fake-Gitea tests: v0.3.0's tag run, which the manager pushes and checks, is their first live run.
- Also in this commit: the gate's clippy -D warnings needed main.rs's collapsible ifs and `unwrap_or_default` rewritten and a closure in clone.rs's tests; `cargo fmt` reformatted src/ (no behaviour change); rust-toolchain.toml pins 1.97.1 (insomniac's, whose rust:1.97.1 image is proven), with `rust-version` in Cargo.toml and the CI image. Version 0.2.0 -> 0.3.0 (new behaviour: the package).
- The owner, 2026-12-05: "I am using CachyOS now... so I literally cannot test the windows install rn... I'll have to test it on my work laptop later." `## Waiting on you` rewritten for the work laptop: the release page's zip, no WSL. Meanwhile the v0.3.0 and v0.3.1 release runs built the Windows zip in CI (Debian's gcc-mingw-w64), so the exe links; it has not yet been run on Windows.
