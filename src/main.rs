use clap::{Arg, ArgMatches, Command};
use std::process::exit;
mod commands;

const VERSION: &str = env!("CARGO_PKG_VERSION");
const LICENSE: &str = include_str!("../LICENSE");

/// The `--remote NAME URL` argument that init, remote reinit and clone share.
fn remote_arg(required: bool) -> Arg {
    Arg::new("remote")
        .short('r')
        .long("remote")
        .value_names(["NAME", "URL"])
        .help("Add a remote to the repository. When more than one is given, a remote group named 'all' is also made (git config remotes.all), so 'git push all' and 'git fetch all' reach every remote, Git LFS objects included")
        .num_args(2)
        .action(clap::ArgAction::Append)
        .required(required)
}

/// The NAME/URL pairs given with `--remote`, in order.
fn parse_remotes(matches: &ArgMatches) -> Vec<(String, String)> {
    let Some(values) = matches.get_many::<String>("remote") else {
        return Vec::new();
    };
    let values: Vec<&String> = values.collect();
    let (pairs, _) = values.as_chunks::<2>();
    pairs
        .iter()
        .map(|[name, url]| ((*name).clone(), (*url).clone()))
        .collect()
}

fn cli() -> Command {
    Command::new("git-helper")
        .version(VERSION)
        .about("A CLI tool to simplify Git repository management")
        .arg_required_else_help(true)
        .arg(
            Arg::new("license")
                .long("license")
                .help("Display the license information")
                .action(clap::ArgAction::SetTrue),
        )
        .subcommand(
            Command::new("init")
                .about("Initializes a git repository")
                .long_about("Initializes a git repository in the current directory and adds the remotes given. In a directory that already has a .git, init refuses and changes nothing; --force starts over. A failed init leaves the directory as it was.")
                .arg(remote_arg(false))
                .arg(
                    Arg::new("force")
                        .long("force")
                        .help("Start over in a directory that already has a .git: delete it, and with it the repository's history (every commit, branch and tag), then initialize a new repository. The old .git is deleted only once the new one is set up")
                        .action(clap::ArgAction::SetTrue),
                ),
        )
        .subcommand(
            Command::new("clone")
                .about("Clones a repository from the first remote and sets up the rest")
                .long_about("Clones a repository from the first remote, naming it after that remote, then adds the other remotes. When more than one remote is given, the 'all' remote group is made, as with init.")
                .arg(remote_arg(true))
                .arg(
                    Arg::new("DIR")
                        .help("Directory to clone into [default: the repository's name, from the first remote's URL]")
                        .index(1),
                )
                .arg(
                    Arg::new("GIT_ARGS")
                        .help("Arguments passed to git clone unchanged, after --, such as --recursive or --depth 1. -o/--origin is not allowed: the first remote's name is used")
                        .index(2)
                        .num_args(0..)
                        .last(true)
                        .allow_hyphen_values(true),
                )
                .after_help("Examples:\n  git-helper clone -r gitea https://gitea.example.com/me/repo.git -r github git@github.com:me/repo.git\n  git-helper clone -r origin https://github.com/me/repo.git my-dir -- --recursive"),
        )
        .subcommand(
            Command::new("remote")
                .about("Commands for managing Git remotes")
                .arg_required_else_help(true)
                .subcommand(
                    Command::new("reinit")
                        .about("Reinitializes the remote configuration for an existing repository")
                        .long_about("Removes every remote, then adds the ones given, and the 'all' remote group when there is more than one. Rerun it on a repository set up with the old 'all' remote (one remote with several push URLs, which sent Git LFS objects to only one of them) to turn that into the group.")
                        .arg(remote_arg(true)),
                ),
        )
        .subcommand(
            Command::new("submodule")
                .about("Commands for managing Git submodules")
                .arg_required_else_help(true)  // Add this line
                .subcommand(
                    Command::new("purge")
                        .about("Completely removes a submodule by deinitializing, removing from git modules, and deleting the directory")
                        .arg(
                            Arg::new("PATH")
                                .help("Path to the submodule to purge")
                                .required(true)
                                .index(1),
                        ),
                ),
        )
}

fn main() {
    let matches = cli().get_matches();

    if matches.get_flag("license") {
        println!("{LICENSE}");
        return;
    }

    match matches.subcommand() {
        Some(("init", sub_matches)) => {
            if let Err(e) =
                commands::init::execute(&parse_remotes(sub_matches), sub_matches.get_flag("force"))
            {
                eprintln!("Error: {e}");
                exit(1);
            }
        }
        Some(("clone", sub_matches)) => {
            let dir = sub_matches.get_one::<String>("DIR").map(String::as_str);
            let git_args: Vec<String> = sub_matches
                .get_many::<String>("GIT_ARGS")
                .into_iter()
                .flatten()
                .cloned()
                .collect();

            if let Err(e) = commands::clone::execute(&parse_remotes(sub_matches), dir, &git_args) {
                eprintln!("Error: {e}");
                exit(1);
            }
        }
        Some(("remote", sub_matches)) => {
            if let Some(("reinit", reinit_matches)) = sub_matches.subcommand()
                && let Err(e) = commands::remote::reinit::execute(&parse_remotes(reinit_matches))
            {
                eprintln!("Error: {e}");
                exit(1);
            }
        }
        Some(("submodule", sub_matches)) => {
            if let Some(("purge", purge_matches)) = sub_matches.subcommand()
                && let Some(path) = purge_matches.get_one::<String>("PATH")
                && let Err(e) = commands::submodule::purge(path)
            {
                eprintln!("Error: {e}");
                exit(1);
            }
        }
        _ => {
            panic!(
                "Unexpected command - This should not be reached due to arg_required_else_help(true)"
            );
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn cli_definition_is_valid() {
        cli().debug_assert();
    }

    #[test]
    fn clone_parses_remotes_dir_and_passthrough() {
        let matches = cli()
            .try_get_matches_from([
                "git-helper",
                "clone",
                "-r",
                "gitea",
                "https://g/repo.git",
                "--remote",
                "github",
                "git@h:me/repo.git",
                "my-dir",
                "--",
                "--depth",
                "1",
                "--recursive",
            ])
            .unwrap();
        let (name, sub) = matches.subcommand().unwrap();
        assert_eq!(name, "clone");
        assert_eq!(
            parse_remotes(sub),
            [
                ("gitea".to_string(), "https://g/repo.git".to_string()),
                ("github".to_string(), "git@h:me/repo.git".to_string()),
            ]
        );
        assert_eq!(
            sub.get_one::<String>("DIR").map(String::as_str),
            Some("my-dir")
        );
        let git_args: Vec<&String> = sub.get_many::<String>("GIT_ARGS").unwrap().collect();
        assert_eq!(git_args, ["--depth", "1", "--recursive"]);
    }

    #[test]
    fn short_r_works_on_init_and_reinit() {
        let init = cli()
            .try_get_matches_from(["git-helper", "init", "-r", "a", "x"])
            .unwrap();
        assert_eq!(parse_remotes(init.subcommand().unwrap().1).len(), 1);
        let reinit = cli()
            .try_get_matches_from([
                "git-helper",
                "remote",
                "reinit",
                "-r",
                "a",
                "x",
                "-r",
                "b",
                "y",
            ])
            .unwrap();
        let (_, remote) = reinit.subcommand().unwrap();
        assert_eq!(parse_remotes(remote.subcommand().unwrap().1).len(), 2);
    }

    #[test]
    fn init_starts_over_only_with_the_long_force_flag() {
        let get_force = |args: &[&str]| {
            let matches = cli().try_get_matches_from(args).unwrap();
            matches.subcommand().unwrap().1.get_flag("force")
        };
        assert!(!get_force(&["git-helper", "init", "-r", "a", "x"]));
        assert!(get_force(&["git-helper", "init", "--force"]));
        // Deleting a repository's history takes the whole word.
        assert!(
            cli()
                .try_get_matches_from(["git-helper", "init", "-f"])
                .is_err()
        );
    }

    #[test]
    fn clone_requires_a_remote() {
        assert!(
            cli()
                .try_get_matches_from(["git-helper", "clone", "my-dir"])
                .is_err()
        );
    }
}
