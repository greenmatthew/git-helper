---
id: 4
title: git-helper init deletes an existing .git without asking
type: bug
status: backlog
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
updated: 2026-12-05T16:29:03-06:00
---

## Goal

git-helper init deletes an existing .git without asking

## Done when

- [ ] init in a directory that already has a .git refuses, saying so, unless the person passes an explicit flag to start over
- [ ] init still cleans up the .git it made itself when adding a remote fails

## Notes

- Found while working task 0002: src/commands/init.rs removes .git with remove_dir_all before git init, so running init in a repo wipes its history. Told the person on 2026-12-05; they have not decided how it should behave.
