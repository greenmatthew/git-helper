use std::path::Path;
use std::process::Command;

use super::remotes::{add_remote, check_remote_names, create_all_group, describe};

/// Clones from the first remote, under its name, then adds the other remotes and the `all` group.
pub fn execute(
    remotes: &[(String, String)],
    dir: Option<&str>,
    git_args: &[String],
) -> Result<(), String> {
    let Some((first_name, first_url)) = remotes.first() else {
        return Err("clone needs at least one --remote NAME URL".to_string());
    };

    check_remote_names(remotes)?;
    check_passthrough(git_args)?;

    let dir = match dir {
        Some(dir) => dir.to_string(),
        None => repo_dir_from_url(first_url).ok_or_else(|| {
            format!(
                "Could not work out a directory name from '{first_url}'; give one after the remotes"
            )
        })?,
    };

    // stdout and stderr are inherited so git's progress and errors show as they would for git clone.
    let status = Command::new("git")
        .args(["clone", "-o", first_name])
        .args(git_args)
        .arg("--")
        .arg(first_url)
        .arg(&dir)
        .status()
        .map_err(|e| format!("Failed to run git clone: {e}"))?;

    if !status.success() {
        return Err(format!("git clone failed ({status})"));
    }

    let dir_path = Path::new(&dir);
    let setup = remotes[1..]
        .iter()
        .try_for_each(|(name, url)| add_remote(dir_path, name, url))
        .and_then(|()| {
            if remotes.len() > 1 {
                create_all_group(dir_path, remotes)
            } else {
                Ok(())
            }
        });

    if let Err(e) = setup {
        // The clone itself worked: keep it, and say what is missing.
        return Err(format!(
            "Cloned into '{dir}', but setting up its remotes failed: {e}"
        ));
    }

    println!("Cloned into '{dir}' with remotes: {}", describe(remotes));
    Ok(())
}

/// Refuses `-o`/`--origin` (and `--no-origin`, and git's abbreviations of them) in the arguments
/// passed through to git clone: the first remote's name is the origin's name, and git would
/// quietly let a later `-o` win.
fn check_passthrough(args: &[String]) -> Result<(), String> {
    for arg in args {
        let sets_origin = if let Some(long) = arg.strip_prefix("--") {
            let name = long.split('=').next().unwrap_or_default();
            !name.is_empty()
                && ("origin".starts_with(name) || (name.len() > 3 && "no-origin".starts_with(name)))
        } else {
            arg.starts_with("-o")
        };

        if sets_origin {
            return Err(format!(
                "'{arg}' can't be passed to git clone: the first --remote's name is used as the origin's name"
            ));
        }
    }
    Ok(())
}

/// The directory git clone would make for `url`: its last path segment, without `.git`.
fn repo_dir_from_url(url: &str) -> Option<String> {
    let trimmed = url.trim_end_matches('/');
    let trimmed = trimmed
        .strip_suffix("/.git")
        .unwrap_or(trimmed)
        .trim_end_matches('/');
    let last = trimmed.rsplit(['/', ':']).next()?;
    let name = last.strip_suffix(".git").unwrap_or(last);
    (!name.is_empty()).then(|| name.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn args(list: &[&str]) -> Vec<String> {
        list.iter().map(ToString::to_string).collect()
    }

    #[test]
    fn dir_from_https_url() {
        assert_eq!(
            repo_dir_from_url("https://github.com/me/repo.git").as_deref(),
            Some("repo")
        );
        assert_eq!(
            repo_dir_from_url("https://github.com/me/repo").as_deref(),
            Some("repo")
        );
        assert_eq!(
            repo_dir_from_url("https://github.com/me/repo.git/").as_deref(),
            Some("repo")
        );
    }

    #[test]
    fn dir_from_scp_style_url() {
        assert_eq!(
            repo_dir_from_url("git@github.com:me/repo.git").as_deref(),
            Some("repo")
        );
        assert_eq!(
            repo_dir_from_url("git@host:repo.git").as_deref(),
            Some("repo")
        );
    }

    #[test]
    fn dir_from_ssh_url_with_port() {
        assert_eq!(
            repo_dir_from_url("ssh://git@host:2222/me/repo.git").as_deref(),
            Some("repo")
        );
    }

    #[test]
    fn dir_from_local_path() {
        assert_eq!(
            repo_dir_from_url("/srv/git/repo.git").as_deref(),
            Some("repo")
        );
        assert_eq!(repo_dir_from_url("../repo/.git").as_deref(), Some("repo"));
    }

    #[test]
    fn dir_from_url_with_no_name() {
        assert_eq!(repo_dir_from_url("/"), None);
        assert_eq!(repo_dir_from_url(".git"), None);
    }

    #[test]
    fn passthrough_refuses_origin() {
        for bad in [
            "-o",
            "-ofoo",
            "--origin",
            "--origin=foo",
            "--orig",
            "--no-origin",
            "--no-orig",
        ] {
            assert!(
                check_passthrough(&args(&[bad])).is_err(),
                "{bad} should be refused"
            );
        }
    }

    #[test]
    fn passthrough_allows_other_flags() {
        let ok = args(&[
            "--depth",
            "1",
            "--recursive",
            "--branch",
            "dev",
            "--recurse-submodules",
            "-q",
        ]);
        assert!(check_passthrough(&ok).is_ok());
        assert!(check_passthrough(&args(&["--no-checkout", "--server-option=x"])).is_ok());
    }
}
