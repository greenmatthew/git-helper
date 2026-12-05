use std::path::Path;
use std::process::{Command, Stdio};

use crate::commands::remotes::{
    add_remotes, check_remote_names, clear_all_group, describe, run_git,
};

/// Replaces every remote with the ones given, and the `all` remote group with one naming them.
/// Rerunning it on a repository set up with the old `all` remote (several push URLs) turns that
/// remote into the group.
pub fn execute(remotes: &[(String, String)]) -> Result<(), String> {
    let dir = Path::new(".");
    check_remote_names(remotes)?;

    let remotes_output = Command::new("git")
        .args(["remote"])
        .output()
        .map_err(|e| format!("Failed to list remotes: {e}"))?;
    if !remotes_output.status.success() {
        return Err(format!(
            "Failed to list remotes: {}",
            String::from_utf8_lossy(&remotes_output.stderr).trim_end()
        ));
    }

    // Every remote goes, the old `all` remote among them.
    for remote in String::from_utf8_lossy(&remotes_output.stdout).lines() {
        if !remote.is_empty() {
            run_git(dir, &["remote", "remove", remote])
                .map_err(|e| format!("Failed to remove remote {remote}: {e}"))?;
        }
    }
    clear_all_group(dir)?;

    add_remotes(dir, remotes)?;

    println!(
        "Remote configuration has been successfully reinitialized: {}",
        describe(remotes)
    );

    if tracks_lfs_files(dir) {
        println!();
        println!("This repository has Git LFS files, and a remote may be missing some of them:");
        println!(
            "the old 'all' remote uploaded them to only one of its URLs. To upload what each is missing:"
        );
        for (name, _) in remotes {
            println!("  git lfs push --all {name}");
        }
    }
    Ok(())
}

/// Whether any tracked file goes through the LFS filter. Asks git's attributes, so it needs no
/// git-lfs; any failure counts as no.
fn tracks_lfs_files(dir: &Path) -> bool {
    Command::new("git")
        .args(["ls-files", "--", ":(attr:filter=lfs)"])
        .current_dir(dir)
        .stderr(Stdio::null())
        .output()
        .is_ok_and(|output| output.status.success() && !output.stdout.is_empty())
}
