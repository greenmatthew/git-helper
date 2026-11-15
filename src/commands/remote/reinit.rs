use std::path::Path;
use std::process::Command;

use crate::commands::remotes::{add_remotes, run_git};

pub fn execute(remotes: &[(String, String)]) -> Result<(), String> {
    let dir = Path::new(".");

    // Get list of all existing remotes
    let remotes_output = Command::new("git")
        .args(["remote"])
        .output()
        .map_err(|e| format!("Failed to list remotes: {e}"))?;

    // Remove each remote
    for remote in String::from_utf8_lossy(&remotes_output.stdout).lines() {
        if !remote.is_empty() {
            run_git(dir, &["remote", "remove", remote])
                .map_err(|e| format!("Failed to remove remote {remote}: {e}"))?;
        }
    }

    add_remotes(dir, remotes)?;

    println!("Remote configuration has been successfully reinitialized.");
    Ok(())
}
