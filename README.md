# git-helper-rs

A simple CLI tool that provides convenient abstractions for common Git commands. Built in Rust using the [Clap](https://github.com/clap-rs/clap) command line argument parser.

## Features

- Initialize Git repositories with multiple remotes at once
- Clone a repository and set up all of its remotes in one step
- Automatically configure an `all` remote group, so `git push all` pushes to every remote, Git LFS objects included
- Completely purge Git submodules with a single command

## Installation

There are two ways to install `git-helper`:

<details>
<summary><b>User-level installation</b></summary>

Install the binary to your Cargo bin directory:

```bash
just install
```

Note: Make sure Cargo's bin directory is part of your PATH, you'll need to do that to run git-helper from anywhere.

</details>
<details>
<summary><b>System-wide installation</b></summary>

Install the binary to /usr/local/bin (requires sudo):

```bash
just install-system
```

This method makes the binary available to all users on the system.

</details>

## Usage

For a list of available commands and options:

```
git-helper help
```

## Examples

Initialize a repository with multiple remotes (`-r` is short for `--remote`):
```
git-helper init --remote origin https://github.com/username/repo.git --remote gitlab https://gitlab.com/username/repo.git
```

Clone a repository from its first remote, then add the others and the `all` remote group. It clones into `repo/`, or into a directory you give after the remotes:
```
git-helper clone -r gitea https://gitea.example.com/username/repo.git -r github git@github.com:username/repo.git
```

Anything after `--` is passed to `git clone` unchanged. Submodules are not cloned by default, so add `--recursive` to fetch them too:
```
git-helper clone -r origin https://github.com/username/repo.git my-dir -- --recursive
```

Replace a repository's remotes (and its `all` group) with new ones:
```
git-helper remote reinit -r gitea https://gitea.example.com/username/repo.git -r github https://github.com/username/repo.git
```

### The `all` remote group

With more than one remote, git-helper writes a [remote group](https://git-scm.com/docs/git-push#_remote_groups) named `all` (`git config remotes.all "gitea github"`). `git push all master` then runs `git push gitea master` and `git push github master` in turn, and `git fetch all` fetches from each. Pushing to a group needs a recent git (2.56 has it); older ones say `'all' does not appear to be a git repository`.

Older versions of git-helper made `all` a single remote with several push URLs instead. That pushed the commits everywhere but sent Git LFS objects to only one of the URLs. To fix a repository set up that way, rerun `git-helper remote reinit` with its remotes. If it has LFS files, reinit prints the `git lfs push --all <remote>` commands that upload what each remote is missing.

A few things to know about groups:
- `git push -u all master` sets the branch's upstream to the last remote in the group. Use `git push -u gitea master` to choose which remote it tracks.
- A plain `git push` pushes only to the upstream. `remote.pushDefault` can't name a group.
- `--atomic` can't be used with a group.

Completely remove a submodule:
```
git-helper submodule purge path/to/submodule
```

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.