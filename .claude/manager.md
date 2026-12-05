# git-helper-rs's manager slots

What skill `manager` reads for this repository. The rules are the skill's; these are
git-helper-rs's facts. A `CLAUDE.md`, once the repository has one, is the project's rulebook and
wins over anything here.

## Queue
- **The board is the queue.** `task-board next` names the next task, and `task-board ready` lists
  the whole queue in order (never `tb`: CachyOS aliases it to a pastebin). Set
  `TB_AGENT=claude-opus-5-5` first. When the owner has named an order for a run, the manager
  handoff's `## State` holds it and takes precedence.
- **`task-board waiting`** lists what is parked on the owner. No agent can clear those; list them
  at the end of the run.
- **`task-board validate`** runs after every landing, and before every `[board]` commit, the
  manager's included.
- An empty queue means stop. Never invent tasks.

## Verify
- **The subject** is `[NNNN] Title` (the task's id, as `task-board commit-msg N` prints it), or
  `[board] ...` for a board-only commit. Trailers in order: `Verified:` (what was run, and its
  result), `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`, `Claude-Session:`.
- The pushable signal is the prefix plus the `Verified:` trailer, together with the agent's
  **quoted** last line of the gate (`cargo test` and clippy until task 3 adds `just check`; then
  `just check`). Never re-run the gate.
- `task-board validate` reports no problems, and `task-board show N` has the task done, or parked
  on matthew-green with a `## Waiting on you`.
- `git status --short` is clean apart from the sandbox's mount points: inside Claude Code's
  sandbox, `.bash_profile`, `.bashrc`, `.gitconfig`, `.gitmodules`, `.idea`, `.mcp.json`,
  `.profile`, `.ripgreprc`, `.vscode`, `.zprofile`, `.zshrc` and parts of `.claude/` are
  `/dev/null` mounted over the path, not files. They show as untracked; never add them. Commits
  name their paths (`git commit --only -- <paths>`), never `git add -A`.
- **A commit that changes the binary or the package bumps the version** (semantic versioning,
  `Cargo.toml` and `Cargo.lock`): a fix bumps the patch, new behaviour the minor (0.x). Docs, the
  board, tests and scripts alone bump nothing.
- **A commit that ships carries its tag** (the owner, 2026-12-05: "you should basically always
  push and always push tags with the commits"). The agent tags after its commit: `scripts/version
  tag` once task 3 adds it, `git tag -a vX.Y.Z -m "git-helper X.Y.Z"` before. `git tag --points-at
  <sha> 'v*'` names one annotated tag whose version is the commit's `Cargo.toml` version, past
  every earlier tag. A tag never moves. v0.2.0 (981a893) was the first.
- **Once `.gitea/workflows/` exists, every push's CI run is checked**: Gitea's latest runs
  (`/api/v1/repos/mgreen/git-helper/actions/runs`, read with git's stored credential; the
  repository was renamed from git-helper-rs on 2026-12-05, and the old name's API path does not
  answer). A failed run becomes a task before the next dispatch. Poll it from a tick, in a short
  command: **never leave a long-running Bash command (a watcher loop) running in this repository**.
  While a sandboxed command runs, an empty read-only `.git/config.lock` sits on disk, and every git
  config write of the owner's fails ("could not lock config file .git/config: File exists"); it
  goes when the command ends (seen 2026-12-05 with a CI watcher, which broke the owner's
  `git-helper remote reinit`).

## Liveness
`[c]argo (build|test|clippy|check|fmt)|[j]ust check|[s]cripts/check|[m]akepkg`

## Heartbeat
`3,18,33,48 * * * *`

## Push
The owner has the manager push each verified landing as it lands.

- **The command:** `git push all <sha>:refs/heads/master` for a commit that ships nothing, and
  `git push all <sha>:refs/heads/master vX.Y.Z` for one that carries its tag: the commit and its
  tag in one push, one tag per push. One landing per push, oldest first, and the next only after
  the last returns. Once the release pipeline exists, a tag's run is the release: check it like
  any run.
- **A red release run stops every tag push** until a fix has landed and a tag's run is green
  again. Commits still go out alone; their tags wait, unpushed.
- `all` is a remote group (`remotes.all = gitea github`, since the owner's `git-helper remote
  reinit` of 2026-12-05): `git push all ...` runs the same push to Gitea (git.matthewgreen.gg,
  mgreen/git-helper) and then to the GitHub mirror (greenmatthew/git-helper). A group has no
  remote-tracking refs, so what is unpushed is `git log --reverse gitea/master..master`, after a
  `git fetch -q gitea`.
- Inside the sandbox git prints `unable to get credential storage lock ... Read-only file system`
  after each push: the credential helper cannot rewrite its store. The push itself succeeded;
  read the `To <url>` lines.

## Lease
None. This machine has no `lease` tool, so git-helper-rs is not leased.
