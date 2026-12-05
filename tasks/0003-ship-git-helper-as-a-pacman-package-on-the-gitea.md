---
id: 3
title: Ship git-helper as a pacman package on the Gitea Arch registry, plus a Windows build
type: task
status: backlog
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
updated: 2026-12-05T16:57:18-06:00
---

## Goal

Ship git-helper as a pacman package on the Gitea Arch registry, plus a Windows build

## Done when

- [ ] versions follow semantic versioning, and a v* tag runs the release in Gitea CI, as droidctl does
- [ ] the release builds an Arch package that depends on git (git-lfs optional) and pushes it to the Gitea Arch registry, so pacman installs and updates git-helper
- [ ] old package versions in the registry are pruned the way droidctl prunes them
- [ ] each tag gets a Gitea release page with the Linux package and a Windows git-helper.exe
- [ ] how Windows installs and updates git-helper is decided with the person and works
- [ ] cargo install is gone from the Justfile and the README's install section; just package builds the package locally without sending anything

## Notes

- The person asked (2026-12-05): "Does this use pacman to install rather than cargo install? I want to ditch cargo install... ../clipper/ is a great example or ../droidctl/ etc... it uses just an Arch package and pushes that to a Gitea package manager... so I can easily install and update right from pacman. U can probably even make git a dependency... and anything else needed... And we can start doing proper semantic versioning and also arch package pruning just like those example... and release pages... and so on..."
- Then: "Also we still need to target Windows... I forgot about that... but I still want a dedicated Linux/CachyOS/pacman build uploaded to my arch repo."
- Models: droidctl (Rust: scripts/version, arch-package, release-keep, arch-registry, release, scripts/lib, scripts/tests, .gitea/workflows/check.yml, `just package`) and clipper (.NET, which may show how a Windows build is shipped).
- Today: `just install` is `cargo install --path .`; `install-system` copies to /usr/local/bin; `install-windows` runs cargo install through powershell.exe from WSL. No CI, no tags; Cargo.toml says 0.1.3.
- Pushing to a remote group (task 0002) needs a recent git: 2.56.1 has it; which release added it was not found. Look it up before setting a minimum git version in the package's depends.
- Windows, chosen by the manager from precedent (2026-12-05), the owner may change it: as clipper does (scripts/release-archives.py, scripts/publish.sh, scripts/lib/wsl.sh), the release page carries a Windows zip (git-helper-X.Y.Z-x86_64-pc-windows-*.zip, cross-built on Linux in CI) beside the Linux package, and a just recipe cross-builds the Windows exe and puts it where Windows finds it from WSL, replacing the cargo-install install-windows.
