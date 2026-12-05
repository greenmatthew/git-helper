use std::env;
use std::fs;
use std::io;
use std::path::Path;
use std::process;

use super::remotes::{add_remotes, check_remote_names, run_git};

/// Initializes a git repository in the current directory and adds the remotes given.
///
/// A directory that already has a `.git` is refused, before anything is changed, unless `force`
/// is set. With `force`, the old `.git` is moved aside, and deleted only once the new repository
/// is set up: a failed init puts it back. Either way, a failed init removes only the `.git` it
/// made itself.
pub fn execute(remotes: &[(String, String)], force: bool) -> Result<(), String> {
    let current_dir =
        env::current_dir().map_err(|e| format!("Failed to get current directory: {e}"))?;
    init_in(&current_dir, remotes, force)
}

fn init_in(dir: &Path, remotes: &[(String, String)], force: bool) -> Result<(), String> {
    check_remote_names(remotes)?;

    let git_dir = dir.join(".git");
    // symlink_metadata rather than exists(): a .git file (a linked worktree's or a submodule's)
    // and a .git symlink, even a dangling one, count as a .git too.
    let old_git = if git_dir.symlink_metadata().is_ok() {
        if !force {
            return Err(refusal(dir, !remotes.is_empty()));
        }
        let aside = dir.join(format!(".git-helper-old-git-{}", process::id()));
        fs::rename(&git_dir, &aside).map_err(|e| {
            format!("Failed to move the existing .git aside, so nothing was changed: {e}")
        })?;
        Some(aside)
    } else {
        None
    };

    let setup = run_git(dir, &["init"])
        .map_err(|e| format!("Git init failed: {e}"))
        .and_then(|()| add_remotes(dir, remotes));

    if let Err(e) = setup {
        // Whatever is at .git now, this init made: an old one is aside, or there was none.
        let _ = remove(&git_dir);
        return Err(match old_git {
            None => e,
            Some(aside) => match fs::rename(&aside, &git_dir) {
                Ok(()) => format!("{e}\nThe existing .git was put back, unchanged."),
                Err(put_back) => format!(
                    "{e}\nThe existing .git could not be put back, and is now at '{}': {put_back}",
                    aside.display()
                ),
            },
        });
    }

    if let Some(aside) = old_git {
        remove(&aside).map_err(|e| {
            format!(
                "Initialized a new repository, but failed to delete the old .git, now at '{}': {e}",
                aside.display()
            )
        })?;
    }
    Ok(())
}

/// What init says when `dir` already has a `.git`: what is there, and how to start over.
fn refusal(dir: &Path, with_remotes: bool) -> String {
    let mut message = format!(
        "'{}' is already a git repository (it has a .git), so init changed nothing.\n\
         To start over, rerun with --force: it deletes that .git, and every commit, branch and tag in it.",
        dir.display()
    );
    if with_remotes {
        message.push_str(
            "\nTo keep the history and only replace the remotes, use 'git-helper remote reinit' with the same --remote options.",
        );
    }
    message
}

/// Deletes `path`: a directory with everything in it, or a file or symlink (a `.git` can be
/// either).
fn remove(path: &Path) -> io::Result<()> {
    if path.symlink_metadata()?.is_dir() {
        fs::remove_dir_all(path)
    } else {
        fs::remove_file(path)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;
    use std::process::Command;

    /// A directory of the test's own under the system's temp directory, deleted when dropped.
    struct Scratch(PathBuf);

    impl Scratch {
        fn new(name: &str) -> Self {
            let dir = env::temp_dir().join(format!("git-helper-init-{name}-{}", process::id()));
            let _ = fs::remove_dir_all(&dir);
            fs::create_dir_all(&dir).unwrap();
            Scratch(dir)
        }
    }

    impl Drop for Scratch {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    /// Runs git in `dir` and returns its trimmed stdout, or `None` when it fails. Commits need no
    /// identity or signing key from the machine's config.
    fn try_git(dir: &Path, args: &[&str]) -> Option<String> {
        let output = Command::new("git")
            .args(["-c", "user.name=test", "-c", "user.email=test@example.com"])
            .args(["-c", "commit.gpgsign=false"])
            .args(args)
            .current_dir(dir)
            .output()
            .unwrap();
        output
            .status
            .success()
            .then(|| String::from_utf8_lossy(&output.stdout).trim().to_string())
    }

    fn git(dir: &Path, args: &[&str]) -> String {
        try_git(dir, args).unwrap_or_else(|| panic!("git {args:?} failed in {}", dir.display()))
    }

    /// Makes `dir` a repository with one commit, and returns the commit's id.
    fn repo_with_commit(dir: &Path) -> String {
        git(dir, &["init", "-q"]);
        git(dir, &["commit", "-q", "--allow-empty", "-m", "keep me"]);
        git(dir, &["rev-parse", "HEAD"])
    }

    /// The names in `dir`, sorted: what init left there.
    fn entries(dir: &Path) -> Vec<String> {
        let mut names: Vec<String> = fs::read_dir(dir)
            .unwrap()
            .map(|entry| entry.unwrap().file_name().to_string_lossy().into_owned())
            .collect();
        names.sort();
        names
    }

    fn remotes(pairs: &[(&str, &str)]) -> Vec<(String, String)> {
        pairs
            .iter()
            .map(|(name, url)| ((*name).to_string(), (*url).to_string()))
            .collect()
    }

    /// Adding the second fails: git refuses a remote name it already has.
    fn duplicate_remotes() -> Vec<(String, String)> {
        remotes(&[
            ("origin", "https://example.invalid/a.git"),
            ("origin", "https://example.invalid/b.git"),
        ])
    }

    #[test]
    fn refuses_a_repository_and_changes_nothing() {
        let scratch = Scratch::new("refuses");
        let head = repo_with_commit(&scratch.0);

        let err = init_in(
            &scratch.0,
            &remotes(&[("origin", "https://example.invalid/r.git")]),
            false,
        )
        .unwrap_err();

        assert!(err.contains("is already a git repository"), "{err}");
        assert!(err.contains("--force"), "{err}");
        assert!(err.contains("git-helper remote reinit"), "{err}");
        assert_eq!(git(&scratch.0, &["rev-parse", "HEAD"]), head);
        assert_eq!(git(&scratch.0, &["remote"]), "");
        assert_eq!(entries(&scratch.0), [".git"]);
    }

    #[test]
    fn refuses_a_git_file_too() {
        // A linked worktree's or a submodule's .git is a file naming the real one.
        let scratch = Scratch::new("git-file");
        let git_file = scratch.0.join(".git");
        fs::write(&git_file, "gitdir: /elsewhere\n").unwrap();

        let err = init_in(&scratch.0, &[], false).unwrap_err();

        assert!(err.contains("--force"), "{err}");
        assert!(
            !err.contains("remote reinit"),
            "no remotes, no reinit: {err}"
        );
        assert_eq!(
            fs::read_to_string(&git_file).unwrap(),
            "gitdir: /elsewhere\n"
        );
    }

    #[test]
    fn force_starts_over() {
        let scratch = Scratch::new("force");
        repo_with_commit(&scratch.0);

        init_in(
            &scratch.0,
            &remotes(&[("origin", "https://example.invalid/r.git")]),
            true,
        )
        .unwrap();

        assert_eq!(
            try_git(&scratch.0, &["rev-parse", "-q", "--verify", "HEAD"]),
            None
        );
        assert_eq!(git(&scratch.0, &["remote"]), "origin");
        assert_eq!(entries(&scratch.0), [".git"], "the old .git is gone");
    }

    #[test]
    fn a_failed_remote_removes_the_git_init_made() {
        let scratch = Scratch::new("bad-remote");
        fs::write(scratch.0.join("notes.txt"), "mine").unwrap();

        let err = init_in(&scratch.0, &duplicate_remotes(), false).unwrap_err();

        assert!(err.contains("Failed to add remote origin"), "{err}");
        assert_eq!(entries(&scratch.0), ["notes.txt"]);
    }

    #[test]
    fn a_failed_remote_with_force_puts_the_old_git_back() {
        let scratch = Scratch::new("force-bad-remote");
        let head = repo_with_commit(&scratch.0);

        let err = init_in(&scratch.0, &duplicate_remotes(), true).unwrap_err();

        assert!(err.contains("put back, unchanged"), "{err}");
        assert_eq!(git(&scratch.0, &["rev-parse", "HEAD"]), head);
        assert_eq!(git(&scratch.0, &["remote"]), "");
        assert_eq!(entries(&scratch.0), [".git"]);
    }
}
