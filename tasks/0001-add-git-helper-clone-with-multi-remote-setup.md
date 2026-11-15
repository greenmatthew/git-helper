---
id: 1
title: Add git-helper clone with multi-remote setup
type: task
status: done
priority: high
component:
milestone:
parent:
depends_on:
reporter: matthew-green
via: claude-opus-5-5
session: 2e518b13-953b-4bb7-a773-ffbba58876d8
created: 2026-11-15T10:55:25-06:00
updated: 2026-11-15T10:59:00-06:00
started: 2026-11-15T10:55:30-06:00
history:
  - 2026-11-15T10:55 backlog -> in-progress  claude-opus-5-5  2e518b13-953b-4bb7-a773-ffbba58876d8
  - 2026-11-15T10:59 in-progress -> done  claude-opus-5-5  2e518b13-953b-4bb7-a773-ffbba58876d8
assignee: claude-opus-5-5
resolution: done
resolved: 2026-11-15T10:59:00-06:00
---

## Goal

Clone a repo and set up its named remotes plus an 'all' push remote in one command, the way init and remote reinit already do

## Done when

- [x] git-helper clone -r NAME URL [-r NAME URL ...] [DIR] clones from the first remote (named by git clone -o) and adds the rest
- [x] more than one remote creates 'all' (fetch from the first URL, push to every URL), as init/reinit do
- [x] DIR left out is derived from the first URL (https, scp-style, ssh://, trailing slash, no .git)
- [x] flags after -- go to git clone unchanged; -o/--origin there is refused before anything is cloned
- [x] the short flag -r is an alias of --remote on init, remote reinit and clone
- [x] init and reinit share the remote-setup helpers with clone, and their git remote config is unchanged
- [x] README documents clone, including -- --recursive and that submodules are not cloned by default
- [x] cargo build, clippy and test pass, and the end-to-end checks in Notes were run

## Notes

- Prompted by mass-cloning repos after moving to CachyOS. The person asked: "maybe we should add something like `git-helper clone -o gitea https://... -o github https://...`".
- Decided with the person (plan: ~/.claude/plans/so-i-have-git-helper-enumerated-leaf.md):
  - keep `--remote NAME URL` and add `-r` on all three commands; no `-o` alias (git's `clone -o` takes only a name; easy to add later as a hidden `short_alias` on clone).
  - cargo-style passthrough after `--`; `-o`/`--origin` there is refused, because git uses the last `-o` and the first remote would end up misnamed.
  - `--recurse-submodules` is not the default; use `-- --recursive`. A dead or SSH-only submodule URL on a fresh OS would make the clone fail before the remotes are set up, and git leaves `clone` out of `submodule.recurse` too.
- Implementation: `git clone -o <first> <passthrough...> -- <url> <dir>`, then add the remaining remotes and `all` in `dir`. Shared helpers go in src/commands/remotes.rs.
- Baseline captured before the refactor (old binary, scratchpad base/): `init --remote a https://x/a.git --remote b git@y:b.git` gives a, b, and all (url a, pushurls a and b); `remote reinit --remote c ...` replaces origin with c.
- End-to-end checks to run: two local bare repos; clone with two `-r` (remotes, all, tracking against the first); explicit DIR; a single `-r` gives no all; `-- --depth 1` is shallow; `-- -o foo` is refused and creates no directory; init/reinit config matches the baseline.
- Done (all checks run 2026-11-15, git 2.56.1):
  - cargo build OK; cargo test 11 passed. These include the clap `debug_assert`, CLI parsing for clone/`-r`, URL to dir, and the `-o` guard. The `debug_assert` test was added after `git-helper clone --help` panicked: DIR and GIT_ARGS shared positional index 1, and the unit tests had not caught it. `cli()` now builds the command so tests can check it.
  - clippy: no new warnings. The 2 left (collapsible `if` in the submodule arm of main.rs) were there at HEAD and were left alone.
  - end-to-end, local bare repos: two remotes give gitea/github/all, `master` tracks `gitea/master`, and `git push all` lands in both. Explicit DIR works. One `-r` gives no all. `-- --depth 1` over file:// is shallow (1 commit). `-- -o foo` exits 1 and creates no directory. A bad URL shows git's fatal message and exits 1.
  - init/reinit regression vs the old binary: `git remote -v` identical. init's `.git/config` has the same entries, but `[remote "all"]` now comes after the other remotes (it used to sit between the first and second). Init still deletes .git when adding a remote fails.
- Guard covers `-o`, `-oX`, `--origin[=X]`, `--no-origin`, and git's abbreviations of those long options (`--orig`). It does not catch `-o` inside a cluster of short flags (`-qo foo`).
- No commit yet: git is left to the person.
