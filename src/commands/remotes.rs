use std::path::Path;
use std::process::{Command, Stdio};

/// The remote group made when there is more than one remote.
pub const ALL_GROUP: &str = "all";

/// Runs `git <args>` in `dir`, discarding stdout. On failure, returns git's stderr.
pub fn run_git(dir: &Path, args: &[&str]) -> Result<(), String> {
    let output = Command::new("git")
        .args(args)
        .current_dir(dir)
        .stdout(Stdio::null())
        .stderr(Stdio::piped())
        .output()
        .map_err(|e| format!("Failed to run git {}: {e}", args.join(" ")))?;

    if !output.status.success() {
        return Err(String::from_utf8_lossy(&output.stderr)
            .trim_end()
            .to_string());
    }
    Ok(())
}

/// Refuses a remote named `all` when the `all` group would be made too: the group would hide it.
/// Run it before changing anything.
pub fn check_remote_names(remotes: &[(String, String)]) -> Result<(), String> {
    if remotes.len() > 1 && remotes.iter().any(|(name, _)| name == ALL_GROUP) {
        return Err(format!(
            "A remote can't be named '{ALL_GROUP}' when there is more than one: '{ALL_GROUP}' is the remote group that pushes to all of them"
        ));
    }
    Ok(())
}

pub fn add_remote(dir: &Path, name: &str, url: &str) -> Result<(), String> {
    run_git(dir, &["remote", "add", name, url])
        .map_err(|e| format!("Failed to add remote {name}: {e}"))
}

/// Makes the `all` remote group, `remotes.all`, naming every remote in order. `git push all`
/// then runs one push per remote, so each gets its own pre-push hook and Git LFS uploads to each.
/// (A single `all` remote with several push URLs got the commits everywhere but the LFS objects
/// only on one of them.)
pub fn create_all_group(dir: &Path, remotes: &[(String, String)]) -> Result<(), String> {
    let names: Vec<&str> = remotes.iter().map(|(name, _)| name.as_str()).collect();
    let key = format!("remotes.{ALL_GROUP}");
    run_git(dir, &["config", &key, &names.join(" ")])
        .map_err(|e| format!("Failed to create the '{ALL_GROUP}' remote group: {e}"))
}

/// Removes the `all` remote group, if there is one.
pub fn clear_all_group(dir: &Path) -> Result<(), String> {
    let key = format!("remotes.{ALL_GROUP}");
    let output = Command::new("git")
        .args(["config", "--unset-all", &key])
        .current_dir(dir)
        .stdout(Stdio::null())
        .stderr(Stdio::piped())
        .output()
        .map_err(|e| format!("Failed to run git config: {e}"))?;

    // Exit 5: there was no such key.
    match output.status.code() {
        Some(0 | 5) => Ok(()),
        _ => Err(format!(
            "Failed to remove the '{ALL_GROUP}' remote group: {}",
            String::from_utf8_lossy(&output.stderr).trim_end()
        )),
    }
}

/// Adds every remote, then the `all` group when there is more than one.
pub fn add_remotes(dir: &Path, remotes: &[(String, String)]) -> Result<(), String> {
    for (name, url) in remotes {
        add_remote(dir, name, url)?;
    }
    if remotes.len() > 1 {
        create_all_group(dir, remotes)?;
    }
    Ok(())
}

/// What was set up, for the closing message: `gitea, github; 'git push all' pushes to every one`.
pub fn describe(remotes: &[(String, String)]) -> String {
    let names: Vec<&str> = remotes.iter().map(|(name, _)| name.as_str()).collect();
    let list = names.join(", ");
    if remotes.len() > 1 {
        format!("{list}; 'git push {ALL_GROUP}' pushes to every one")
    } else {
        list
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn remotes(names: &[&str]) -> Vec<(String, String)> {
        names
            .iter()
            .map(|n| ((*n).to_string(), format!("https://x/{n}.git")))
            .collect()
    }

    #[test]
    fn all_is_refused_only_when_the_group_is_made() {
        assert!(check_remote_names(&remotes(&["gitea", "all"])).is_err());
        assert!(check_remote_names(&remotes(&["all"])).is_ok());
        assert!(check_remote_names(&remotes(&["gitea", "github"])).is_ok());
    }

    #[test]
    fn describe_mentions_the_group_only_for_several_remotes() {
        assert_eq!(describe(&remotes(&["origin"])), "origin");
        assert_eq!(
            describe(&remotes(&["gitea", "github"])),
            "gitea, github; 'git push all' pushes to every one"
        );
    }
}
