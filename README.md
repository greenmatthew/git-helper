# git-helper-rs

A simple CLI tool that provides convenient abstractions for common Git commands. Built in Rust using the [Clap](https://github.com/clap-rs/clap) command line argument parser.

## Features

- Initialize Git repositories with multiple remotes at once
- Clone a repository and set up all of its remotes in one step
- Automatically configure an `all` remote group, so `git push all` pushes to every remote, Git LFS objects included
- Completely purge Git submodules with a single command

## Installation

### Arch Linux (pacman)

Each release is a pacman package in the private `pkgs` registry on git.matthewgreen.gg. On a machine whose `/etc/pacman.conf` already names `[pkgs]`:

```bash
sudo pacman -Syu git-helper
```

`pacman -Syu` upgrades it with everything else. The package depends on git 2.55 or newer (the first `git push` that takes a remote group, which the `all` group needs); `git-lfs` is optional, for the `git lfs push` commands `remote reinit` prints.

If an older git-helper is still in `~/.cargo/bin` from `cargo install`, remove it so it does not shadow pacman's: `cargo uninstall git-helper`.

### Windows

Each release page has `git-helper-X.Y.Z-x86_64-pc-windows-gnu.zip`: put the `git-helper.exe` from it in a folder on your PATH.

From WSL, in a checkout, `just install-windows` cross-builds `git-helper.exe` and copies it to `%LOCALAPPDATA%\Programs\git-helper`; run it again at a newer checkout to update, and `just uninstall-windows` to remove it. The first time, it says how to put that folder on your PATH if it is not there. The build needs the Windows target and MinGW-w64's linker: `rustup target add x86_64-pc-windows-gnu` and `sudo pacman -S mingw-w64-gcc`.

### Building the package yourself

`just package` builds the pacman package into `target/arch` and the Windows archive into `target/dist`, as a release does, and sends nothing; `sudo pacman -U target/arch/git-helper-*.pkg.tar.gz` installs the local build. Releases are made by pushing a `v*` tag (`scripts/version tag`): the tag's CI run gates the commit, then builds both and publishes them (`scripts/release --upload`).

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

In a directory that already has a `.git`, init refuses and changes nothing. To start over, add `--force`: it deletes that `.git`, and with it every commit, branch and tag, and makes a new repository. The old `.git` is deleted only once the new one is set up, so if a remote can't be added it is put back as it was. To keep the history and change only the remotes, use `remote reinit` (below).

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

With more than one remote, git-helper writes a [remote group](https://git-scm.com/docs/git-push#_remote_groups) named `all` (`git config remotes.all "gitea github"`). `git push all master` then runs `git push gitea master` and `git push github master` in turn, and `git fetch all` fetches from each. Pushing to a group needs git 2.55 or newer, the first whose `git push` takes a group; older ones say `'all' does not appear to be a git repository`.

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