---
id: 4
title: git-helper init deletes an existing .git without asking
type: bug
status: done
priority: high
component:
milestone:
parent:
depends_on:
links:
  - discovered-from 2
reporter: claude-opus-5-5
via:
session: https://claude.ai/code/session_016hMhGEZuyrK9JtGqEEifoZ
created: 2026-12-05T16:29:03-06:00
updated: 2026-12-05T17:32:13-06:00
started: 2026-12-05T17:28:55-06:00
history:
  - 2026-12-05T17:28 backlog -> in-progress  claude-opus-5-5  session_016hMhGEZuyrK9JtGqEEifoZ
  - 2026-12-05T17:32 in-progress -> done  claude-opus-5-5  session_016hMhGEZuyrK9JtGqEEifoZ
assignee: claude-opus-5-5
resolution: done
resolved: 2026-12-05T17:32:13-06:00
---

## Goal

git-helper init deletes an existing .git without asking

## Done when

- [x] init in a directory that already has a .git refuses, saying so, unless the person passes an explicit flag to start over
- [x] init still cleans up the .git it made itself when adding a remote fails

## Notes

- Found while working task 0002: src/commands/init.rs removes .git with remove_dir_all before git init, so running init in a repo wipes its history. Told the person on 2026-12-05; they have not decided how it should behave.
- Decided (the manager left it to the agent, 2026-12-05): the flag is `--force`, long only (no `-f`: deleting a repository's history takes the whole word). Its help says it deletes the .git and every commit, branch and tag. init refuses any .git (a directory, a worktree's or submodule's .git file, a symlink) before anything is changed, after the existing 'all' name check. The refusal: "'<dir>' is already a git repository (it has a .git), so init changed nothing. / To start over, rerun with --force: it deletes that .git, and every commit, branch and tag in it." plus, when remotes were given, "To keep the history and only replace the remotes, use 'git-helper remote reinit' with the same --remote options."
- --force moves the old .git aside (.git-helper-old-git-<pid>) and deletes it only once the new repository and its remotes are set up; a failed init removes the .git it made and puts the old one back, so --force with a mistyped remote no longer leaves no repository at all. With no old .git, a failed git init or remote add removes only the .git it made (git init's own failure is now cleaned up too).
- Done (2026-12-05, git 2.56.1): just check -> "OK: format, board, lint (Linux and Windows), tests and script tests." (19 cargo tests, 6 new: 5 in init.rs against throwaway repos under the temp dir, 1 CLI; 164 script tests). Run with CARGO_HOME under $TMPDIR: the sandbox has ~/.cargo/registry read-only and the Windows lint had to download once_cell. just package built git-helper-0.3.1-1-x86_64.pkg.tar.gz (no Windows zip: no MinGW-w64 here).
- End to end, debug build, scratch dirs under $TMPDIR: a repo with a commit: `init -r origin URL` and bare `init` exit 1 with the refusal, HEAD and remotes unchanged. `init --force` with a duplicate remote exits 1, 'The existing .git was put back, unchanged.', HEAD unchanged. `init --force -r gitea .. -r github ..` exits 0: no commits, remotes gitea and github, remotes.all = gitea github, old commit gone, work tree file kept, nothing left aside. A fresh dir with a duplicate remote: exit 1, only notes.txt left (no .git). Version 0.3.0 -> 0.3.1.
