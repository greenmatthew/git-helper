---
id: 2
title: Make 'all' a git remote group so LFS objects reach every remote
type: bug
status: done
priority: high
component:
milestone:
parent:
depends_on:
reporter: matthew-green
via: claude-opus-5-5
session: https://claude.ai/code/session_016hMhGEZuyrK9JtGqEEifoZ
created: 2026-12-05T16:26:37-06:00
updated: 2026-12-05T16:28:45-06:00
started: 2026-12-05T16:26:37-06:00
history:
  - 2026-12-05T16:26 backlog -> in-progress  claude-opus-5-5  session_016hMhGEZuyrK9JtGqEEifoZ
  - 2026-12-05T16:28 in-progress -> done  claude-opus-5-5  session_016hMhGEZuyrK9JtGqEEifoZ
assignee: claude-opus-5-5
resolution: done
resolved: 2026-12-05T16:28:45-06:00
---

## Goal

Make 'all' a git remote group so LFS objects reach every remote

## Done when

- [x] init, clone and remote reinit with more than one remote write remotes.all = the remote names, in order, instead of an 'all' remote with several push URLs
- [x] remote reinit clears an old 'all' remote and an old remotes.all group, so rerunning it on a repo set up the old way fixes it
- [x] a remote named 'all' is refused when an 'all' group would be made, before anything is changed
- [x] remote reinit in a repo that tracks LFS files says to run git lfs push --all for each remote
- [x] the --remote help, clone's long help and the README describe the group
- [x] cargo build, clippy and test pass, and the end-to-end checks in Notes were run

## Notes

- The person runs: `git-helper remote reinit --remote gitea https://git.matthewgreen.gg/mgreen/docs.git --remote github https://github.com/greenmatthew/docs.git`, and said: "so if this made a group instead of an extra remote that'd be useful... I'd just rerun that command after the upgrade and it'd fix things."
- Cause, reproduced 2026-12-05 (git 2.56.1, git-lfs 3.8.1, two local bare repos over file://): the old `all` remote (url gitea, pushurls gitea and github) put the commits on both, but the LFS object only on github. git-lfs's pre-push hook sees only the remote name `all` and uploads to one of its push URLs (the last). With `git config remotes.all "gitea github"`, `git push all master` runs one push per member and both get the LFS object.
- Measured on the group: when a repo has both an `all` remote and a `remotes.all` group, `git push all` uses the group. `git fetch all` fetches every member. `git push -u all master` sets the upstream to the last member. `remote.pushDefault=all` fails ("'all' does not appear to be a git repository"): a plain `git push` cannot go to the group.
- The objects github got and gitea did not have to be uploaded once by hand per repo: `git lfs push --all gitea`. reinit only prints that; it never pushes.
- Done (checks run 2026-12-05, git 2.56.1, git-lfs 3.8.1):
  - cargo build OK; cargo test 13 passed (2 new: the `all` name check, and the closing message). Plain clippy: only the 2 collapsible-`if` warnings in main.rs that were there before. Pedantic clippy (`just clippy`): the 3 warnings HEAD already had in main.rs, none in the changed files.
  - End-to-end, local bare repos over file://: a repo set up the old way (all = url gitea, pushurls gitea and github, upstream `all`) with an LFS file had gitea=0 github=1 LFS objects. `remote reinit -r gitea .. -r github ..` left gitea, github and `remotes.all = gitea github`, no `remote.all`, and printed `git lfs push --all gitea` and `.. github`. After running those: gitea=1 github=1. A new LFS commit pushed with `git push all master` reached both (2 and 2). Rerunning reinit with the same remotes works; reinit with one remote leaves no `remotes.all`; `-r all` beside another remote exits 1 and leaves the remotes alone.
  - clone with two remotes: gitea and github, `remotes.all = gitea github`, master tracks gitea/master. One remote: no group. `-r all`: exit 1, no directory made. init with two remotes: `remotes.all = a b`. init with `-r all` in an existing repo exits 1 before `.git` is deleted (history kept).
- Uses `git config KEY VALUE` and `git config --unset-all KEY` (exit 5 = not set) rather than `git config set`/`unset`, which are newer: the person still needs Windows builds, where git may be older.
- reinit drops every remote, so branches lose their upstream, as before this change. reinit prints the LFS hint every time it runs in a repo with LFS files, not just the first time; `git lfs push --all` sends only what the server lacks.
- Committed and pushed as v0.2.0 on the person's go-ahead (2026-12-05).
