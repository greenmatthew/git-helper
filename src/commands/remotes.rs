use std::path::Path;
use std::process::{Command, Stdio};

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
        return Err(String::from_utf8_lossy(&output.stderr).trim_end().to_string());
    }
    Ok(())
}

pub fn add_remote(dir: &Path, name: &str, url: &str) -> Result<(), String> {
    run_git(dir, &["remote", "add", name, url])
        .map_err(|e| format!("Failed to add remote {name}: {e}"))
}

/// Creates the `all` remote: it fetches from the first remote's URL and pushes to every URL.
pub fn create_all_remote(dir: &Path, remotes: &[(String, String)]) -> Result<(), String> {
    let Some((_, first_url)) = remotes.first() else {
        return Ok(());
    };

    run_git(dir, &["remote", "add", "all", first_url])
        .map_err(|e| format!("Failed to create 'all' remote: {e}"))?;

    for (_, url) in remotes {
        run_git(dir, &["remote", "set-url", "--add", "--push", "all", url])
            .map_err(|e| format!("Failed to update 'all' remote: {e}"))?;
    }
    Ok(())
}

/// Adds every remote, then `all` when there is more than one.
pub fn add_remotes(dir: &Path, remotes: &[(String, String)]) -> Result<(), String> {
    for (name, url) in remotes {
        add_remote(dir, name, url)?;
    }
    if remotes.len() > 1 {
        create_all_remote(dir, remotes)?;
    }
    Ok(())
}
