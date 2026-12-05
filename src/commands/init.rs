use std::env;
use std::fs;

use super::remotes::{add_remotes, check_remote_names, run_git};

pub fn execute(remotes: &[(String, String)]) -> Result<(), String> {
    check_remote_names(remotes)?;
    let current_dir =
        env::current_dir().map_err(|e| format!("Failed to get current directory: {e}"))?;

    // Delete existing .git directory if it exists
    let git_dir = current_dir.join(".git");
    if git_dir.exists() {
        fs::remove_dir_all(&git_dir)
            .map_err(|e| format!("Failed to remove existing .git directory: {e}"))?;
    }

    run_git(&current_dir, &["init"]).map_err(|e| format!("Git init failed: {e}"))?;

    if let Err(e) = add_remotes(&current_dir, remotes) {
        // Clean up by removing the .git directory
        let _ = fs::remove_dir_all(&git_dir);
        return Err(e);
    }

    Ok(())
}
