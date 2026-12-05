#!/usr/bin/env python3
"""A release, whole (task 0003; scripts/release): with --upload, a v* tag that is HEAD on a clean
tree builds the package and the Windows archive, gives the tag a release page holding its notes
and both files, and puts the package in the registry; a rerun of the same tag writes nothing new;
the release job's one-commit clone of the tag does the same; a missing PACKAGES_OWNER or
PACKAGES_TOKEN fails naming it, after the page; a machine that cannot cross-build builds the
package alone without --upload and is refused with it; a tag the keep rule refuses is skipped and
passes; the releases outside the kept set lose their files once both uploads are done; and a tag
that is not HEAD, no tag or a dirty tree is refused before anything is built.

Each test runs the real scripts/release, scripts/version, scripts/arch-registry,
scripts/arch-package, scripts/release-archive and scripts/release-page, copied into a throwaway git
repository with a small Cargo.toml and a bare origin, against a fake Gitea (fake_gitea.py). The
stand-ins are the builds: scripts/arch-package there is a wrapper that hands the real one
--binary, the real debug build (debug_build.py), and scripts/release-archive one that hands it
--exe, a stand-in Windows executable, each with stand-in --notices, so no `cargo build --release`
runs and no MinGW-w64 is needed. Nothing here touches this checkout, its tags or the user's git
config. Copied from insomniac's scripts/tests/test_release.py (its task 0004), itself ripcord's
(its tasks 18, 39, 40 and 77), with the Windows archive in place of the Linux one.

Run by the gate (scripts/check.sh): python3 -B -m unittest discover -s scripts/tests
"""

import importlib.machinery
import importlib.util
import os
import pathlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
SCRIPTS = HERE.parent
sys.path.insert(0, str(HERE))
from debug_build import debug_binary  # noqa: E402
from fake_gitea import PACKAGES_OWNER, PACKAGES_TOKEN, REPO, TOKEN, FakeGitea  # noqa: E402
from test_release_archive import pe  # noqa: E402


def load(name, path):
    """A script with no .py, as a module: loaded by path, once."""
    if name in sys.modules:
        return sys.modules[name]
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses look their module up here
    loader.exec_module(module)
    return module


CARGO = """\
[package]
name = "git-helper"
version = "{version}"
edition = "2024"
license = "MIT"
"""

LOCK = """\
version = 4

[[package]]
name = "git-helper"
version = "{version}"
"""

TASK = """\
---
id: {id}
title: {title}
---

## Goal

{goal}

## Done when

- [x] it works
"""

# The builds' stand-ins: the real scripts/arch-package and scripts/release-archive, handed a
# binary and notices rather than running cargo; the second says MinGW-w64 is missing when
# GIT_HELPER_TEST_NO_WINDOWS is set, as its own --check would.
WRAPPER = """\
#!/usr/bin/env bash
set -euo pipefail
exec "$(dirname "$0")/arch-package.real" --binary "$GIT_HELPER_TEST_BINARY" \\
    --notices "$GIT_HELPER_TEST_NOTICES" "$@"
"""
WINDOWS_WRAPPER = """\
#!/usr/bin/env bash
set -euo pipefail
if [ -n "${GIT_HELPER_TEST_NO_WINDOWS:-}" ]; then
    echo "missing: MinGW-w64's linker, x86_64-w64-mingw32-gcc (the test's stand-in)" >&2
    exit 1
fi
exec "$(dirname "$0")/release-archive.real" --exe "$GIT_HELPER_TEST_EXE" \\
    --notices "$GIT_HELPER_TEST_NOTICES" "$@"
"""

SUBJECT = "[0039] release: a page for every tag"
NAME = "git-helper-0.2.0-1-x86_64.pkg.tar.gz"
ARCHIVE = "git-helper-0.2.0-x86_64-pc-windows-gnu.zip"


class Release(unittest.TestCase):
    """Two commits: an older one with no release scripts (tagged v0.1.0 where a test needs an older
    tag), and the release commit, which holds them all."""

    def setUp(self):
        self.gitea = FakeGitea()
        self.addCleanup(self.gitea.close)
        work = tempfile.mkdtemp(prefix="git-helper-release-")
        self.addCleanup(shutil.rmtree, work)
        self.work = pathlib.Path(work)
        self.dir = self.work / "repo"
        self.origin = self.work / "origin.git"
        binary = debug_binary()
        exe = self.work / "git-helper.exe"
        exe.write_bytes(pe())
        notices = self.work / "notices.txt"
        notices.write_text("Third-party notices for git-helper (the test's stand-in)\n")
        # No global or system config: a signing or hook setting of the user's must not reach in.
        # None of Gitea's settings either, whatever the environment running the tests has.
        base = {k: v for k, v in os.environ.items()
                if not k.startswith(("PACKAGES_", "GITEA_", "GITHUB_"))}
        self.env = dict(
            base,
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_CONFIG_NOSYSTEM="1",
            GIT_AUTHOR_NAME="Test",
            GIT_AUTHOR_EMAIL="test@example.com",
            GIT_COMMITTER_NAME="Test",
            GIT_COMMITTER_EMAIL="test@example.com",
            LC_ALL="C",
            GIT_HELPER_TEST_BINARY=str(binary),
            GIT_HELPER_TEST_EXE=str(exe),
            GIT_HELPER_TEST_NOTICES=str(notices),
            GITHUB_SERVER_URL=self.gitea.url,
            GITHUB_REPOSITORY=REPO,
            GITEA_TOKEN=TOKEN,
            PACKAGES_OWNER=PACKAGES_OWNER,
            PACKAGES_TOKEN=PACKAGES_TOKEN,
        )
        self.dir.mkdir()
        self.git("init", "--quiet", "--initial-branch", "master")
        (self.dir / "tasks").mkdir()
        (self.dir / "tasks" / "0017-build-the-package.md").write_text(
            TASK.format(id=17, title="Build the package", goal="The package, built."))
        self.git("add", "-A")
        self.git("commit", "--quiet", "-m", "[0017] package: build it")

        scripts = self.dir / "scripts"
        scripts.mkdir()
        for name in ("release", "version", "arch-registry", "release-page"):
            shutil.copy2(SCRIPTS / name, scripts / name)
        (scripts / "lib").mkdir()
        for name in ("release_versions.py", "release_decision.py"):
            shutil.copy2(SCRIPTS / "lib" / name, scripts / "lib" / name)
        for name, wrapper in (("arch-package", WRAPPER), ("release-archive", WINDOWS_WRAPPER)):
            shutil.copy2(SCRIPTS / name, scripts / f"{name}.real")
            (scripts / name).write_text(wrapper)
            (scripts / name).chmod(0o755)
        (self.dir / "LICENSE").write_text("MIT License\n")
        (self.dir / "tasks" / "0039-a-page-for-every-tag.md").write_text(
            TASK.format(id=39, title="A page for every tag",
                        goal="Every tag gets a page,\nwrapped in its file."))
        (self.dir / "Cargo.toml").write_text(CARGO.format(version="0.2.0"))
        (self.dir / "Cargo.lock").write_text(LOCK.format(version="0.2.0"))
        (self.dir / "README.md").write_text("git-helper\n")
        (self.dir / ".gitignore").write_text("target/\n")
        self.git("add", "-A")
        self.git("commit", "--quiet", "-m", SUBJECT)
        subprocess.run(["git", "init", "--quiet", "--bare", str(self.origin)], env=self.env,
                       check=True)
        self.git("remote", "add", "origin", str(self.origin))

    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.dir, env=self.env, check=True,
                              capture_output=True, text=True).stdout.strip()

    def tag(self, name="v0.2.0", at="HEAD"):
        """Tags AT, as scripts/version tag does, and pushes it with master to origin."""
        self.git("tag", "-a", name, "-m", self.git("log", "-1", "--format=%s", at), at)
        self.git("push", "--quiet", "origin", "master", name)

    def release(self, *args, cwd=None, **env):
        merged = dict(self.env, **env)
        for name, value in env.items():
            if value is None:
                del merged[name]
        where = cwd or self.dir
        return subprocess.run(["bash", str(where / "scripts" / "release"), *args],
                              cwd=where, env=merged, capture_output=True, text=True, timeout=120)

    def built(self, where=None):
        return (where or self.dir) / "target" / "arch" / NAME

    def archive(self, where=None):
        return (where or self.dir) / "target" / "dist" / ARCHIVE

    def both(self, where=None):
        """The files a page holds once published: the package and the archive, as built."""
        return {NAME: self.built(where).read_bytes(), ARCHIVE: self.archive(where).read_bytes()}

    def test_without_upload_it_builds_the_package_the_archive_and_the_notes_and_sends_nothing(self):
        run = self.release()
        self.assertEqual(run.returncode, 0, run.stderr)
        with tarfile.open(self.built(), mode="r:gz") as held:
            self.assertEqual(held.extractfile("usr/bin/git-helper").read(),
                             debug_binary().read_bytes())
        with zipfile.ZipFile(self.archive()) as held:
            self.assertEqual(held.namelist(),
                             ["git-helper.exe", "LICENSE.txt", "THIRD-PARTY-NOTICES.txt"])
            self.assertEqual(held.read("git-helper.exe"), pe())
        notes = (self.dir / "target" / "dist" / "notes.md").read_text()
        self.assertTrue(notes.startswith(f"**{SUBJECT}**\n\nEvery tag gets a page, wrapped in its "
                                         "file.\n\nVersion 0.2.0, commit `"))
        self.assertIn(f"- `{NAME}`: Arch Linux, x86-64: the pacman package", notes)
        self.assertIn(f"- `{ARCHIVE}`: Windows, x86-64: `git-helper.exe`, `LICENSE.txt`, "
                      "`THIRD-PARTY-NOTICES.txt`.", notes)
        self.assertIn(f"OK. v0.2.0's pacman package is target/arch/{NAME}, its Windows archive "
                      f"target/dist/{ARCHIVE}", run.stdout)
        self.assertIn("nothing was uploaded", run.stdout)
        self.assertEqual(self.gitea.requests, [])

    def test_without_mingw_it_builds_the_package_alone_and_says_so(self):
        run = self.release(GIT_HELPER_TEST_NO_WINDOWS="1")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertTrue(self.built().is_file())
        self.assertFalse(self.archive().exists())
        self.assertIn("The v0.2.0 Windows archive: not built, since this machine cannot build "
                      "it:\n    missing: MinGW-w64's linker", run.stdout)
        notes = (self.dir / "target" / "dist" / "notes.md").read_text()
        self.assertIn(f"- `{NAME}`: ", notes)
        self.assertNotIn(ARCHIVE, notes)
        self.assertIn("the Windows\narchive was not built (above)", run.stdout)

    def test_with_upload_a_machine_without_mingw_is_refused_before_anything(self):
        self.tag()
        run = self.release("--upload", GIT_HELPER_TEST_NO_WINDOWS="1")
        self.assertEqual(run.returncode, 1)
        self.assertIn("error: the Windows archive cannot be built here, and a release page "
                      "carries it:\nmissing: MinGW-w64's linker", run.stderr)
        self.assertIn("Nothing was built or uploaded.", run.stderr)
        self.assertFalse((self.dir / "target").exists())
        self.assertEqual(self.gitea.requests, [])

    def test_a_tag_at_head_gets_its_page_and_its_package_and_a_rerun_writes_nothing_new(self):
        self.tag()
        run = self.release("--upload")
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertEqual(self.gitea.packages(), {NAME: self.built().read_bytes()})
        made = self.gitea.page("v0.2.0")
        self.assertEqual(made["name"], f"v0.2.0 - {SUBJECT}")
        self.assertEqual(made["body"], (self.dir / "target" / "dist" / "notes.md").read_text())
        self.assertEqual(self.gitea.files("v0.2.0"), self.both())
        self.assertIn(f"OK. v0.2.0's release page holds its notes, {NAME} and {ARCHIVE}",
                      run.stdout)
        self.assertNotIn(TOKEN, run.stdout + run.stderr)
        self.assertNotIn(PACKAGES_TOKEN, run.stdout + run.stderr)
        package, archive = self.built().read_bytes(), self.archive().read_bytes()
        writes = len(self.gitea.writes())

        rerun = self.release("--upload")
        self.assertEqual(rerun.returncode, 0, rerun.stdout + rerun.stderr)
        # The same bytes at one commit, so nothing new is written anywhere.
        self.assertEqual(self.built().read_bytes(), package)
        self.assertEqual(self.archive().read_bytes(), archive)
        self.assertEqual(len(self.gitea.writes()), writes)
        self.assertIn(f"{NAME}: on the page already", rerun.stdout)
        self.assertIn(f"{ARCHIVE}: on the page already", rerun.stdout)
        self.assertIn("holds it already, the same bytes", rerun.stdout)
        self.assertEqual(len(self.gitea.puts()), 2)  # the registry's 409, checked and passed

    def test_the_job_s_one_commit_clone_releases_its_tag_alone(self):
        self.tag("v0.1.0", at="HEAD~1")
        self.tag()
        clone = self.work / "clone"
        clone.mkdir()
        # The release job's checkout (check.yml): the tag alone, one commit deep.
        self.git("init", "--quiet", cwd=clone)
        self.git("remote", "add", "origin", f"file://{self.origin}", cwd=clone)
        self.git("fetch", "--quiet", "--depth", "1", "origin", "+refs/tags/v0.2.0:refs/tags/v0.2.0",
                 cwd=clone)
        self.git("checkout", "--quiet", "v0.2.0^{commit}", cwd=clone)
        run = self.release("--upload", cwd=clone)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        # v0.1.0 is counted (the decision reads origin's tags), and gets no page of this run's.
        self.assertIn("Files stay on 2 release(s): v0.2.0, v0.1.0.", run.stdout)
        self.assertEqual(self.gitea.made(), ["v0.2.0"])
        self.assertEqual(self.gitea.page("v0.2.0")["name"], f"v0.2.0 - {SUBJECT}")
        self.assertEqual(self.gitea.files("v0.2.0"), self.both(clone))
        self.assertEqual(self.gitea.packages(), {NAME: self.built(clone).read_bytes()})
        writes = len(self.gitea.writes())
        rerun = self.release("--upload", cwd=clone)
        self.assertEqual(rerun.returncode, 0, rerun.stdout + rerun.stderr)
        self.assertEqual(len(self.gitea.writes()), writes)

    def test_a_missing_setting_fails_naming_it_after_the_page(self):
        self.tag()
        for name in ("PACKAGES_OWNER", "PACKAGES_TOKEN"):
            for value in (None, ""):  # unset, and as `${{ vars.X }}` reads when it is not defined
                with self.subTest(name=name, value=value):
                    run = self.release("--upload", **{name: value})
                    self.assertEqual(run.returncode, 1)
                    self.assertIn(f"{name} is not set: in Gitea, the git-helper-rs repository's "
                                  "Settings, Actions", run.stderr)
                    self.assertIn("v0.2.0's pacman package is not in the Arch registry",
                                  run.stderr)
                    self.assertIn(f"The v0.2.0 release page holds its notes, {NAME} and "
                                  f"{ARCHIVE}.", run.stderr)
        self.assertEqual(self.gitea.puts(), [])
        self.assertEqual(self.gitea.files("v0.2.0"), self.both())

    def test_a_public_repository_gets_its_page(self):
        # git-helper-rs is public; its builds carry their notices, so nothing is refused.
        self.tag()
        self.gitea.public = True
        run = self.release("--upload")
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertEqual(self.gitea.files("v0.2.0"), self.both())
        self.assertEqual(self.gitea.packages(), {NAME: self.built().read_bytes()})

    def bump(self, version):
        """A release commit on top, moving Cargo.toml's version as scripts/version bump does."""
        (self.dir / "Cargo.toml").write_text(CARGO.format(version=version))
        (self.dir / "Cargo.lock").write_text(LOCK.format(version=version))
        (self.dir / "tasks" / "0040-keep-files-by-version.md").write_text(
            TASK.format(id=40, title="Keep files by version", goal="Old files go."))
        self.git("add", "-A")
        self.git("commit", "--quiet", "-m", "[0040] release: keep files by version")

    def assert_skipped(self, run, why):
        """RUN, of v0.2.0, was skipped by the keep rule (ripcord's task 77): said as a warning and
        never as an error, nothing built or sent, and exit 0, so the job passes and nobody is
        emailed."""
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn(f"warning: v0.2.0 would lose its files at once: {why}", run.stderr)
        self.assertIn("warning: v0.2.0 is skipped (above): released, it would lose its files at "
                      "once.\n         Nothing was built or uploaded, and the job passes",
                      run.stderr)
        self.assertNotIn("error:", run.stdout + run.stderr)
        self.assertFalse((self.dir / "target").exists())
        self.assertEqual(self.gitea.writes(), [])
        self.assertEqual(self.gitea.puts(), [])

    def test_a_tag_past_the_window_is_skipped_before_anything_is_built(self):
        # Six later minor versions on origin: 0.2 is past the five lines before the newest, 0.8.
        for minor in range(3, 9):
            self.tag(f"v0.{minor}.0", at="HEAD~1")
        self.tag()
        self.assert_skipped(self.release("--upload"), "its minor version, 0.2, is 6 before the "
                            "newest, 0.8, past the 5")

    def test_an_older_patch_of_its_line_is_skipped_before_anything_is_built(self):
        # ripcord's v0.8.1: its job, re-run after CI's outage, found v0.8.2 out already, and
        # a newer minor version too -- the newest minor version keeps every patch.
        self.tag("v0.2.1", at="HEAD~1")
        self.tag("v0.3.0", at="HEAD~1")
        self.tag()
        self.assert_skipped(self.release("--upload"),
                            "v0.2.1 is newer in its minor version, 0.2.")

    def test_a_run_that_cannot_decide_what_is_kept_fails_before_anything_is_built(self):
        # Only the rule's own answer is skipped: tags that cannot be listed are still a failure.
        self.tag()
        self.git("remote", "set-url", "origin", str(self.work / "nowhere.git"))
        run = self.release("--upload")
        self.assertEqual(run.returncode, 1)
        self.assertIn("error: which releases keep their files could not be decided (above), so "
                      "nothing\n       was built or uploaded.", run.stderr)
        self.assertFalse((self.dir / "target").exists())
        self.assertEqual(self.gitea.writes(), [])
        self.assertEqual(self.gitea.puts(), [])

    def test_the_releases_outside_the_kept_set_lose_their_files_after_the_uploads(self):
        self.bump("0.7.0")
        # Pushed out of order, each with a page holding its archive and a package in the
        # registry: 0.6.0 (an older patch of 0.6), 0.1.1 and 0.1.0 (past the window) go.
        older = ["0.4.0", "0.1.1", "0.6.0", "0.2.0", "0.6.1", "0.1.0", "0.5.0", "0.3.0"]
        for version in older:
            self.tag(f"v{version}", at="HEAD~1")
            self.gitea.add(f"v{version}",
                           assets=[(f"git-helper-{version}-1-x86_64.pkg.tar.gz", version.encode()),
                                   (f"git-helper-{version}-x86_64-pc-windows-gnu.zip", b"zip")],
                           body=f"**old**\n\n- `git-helper-{version}-1-x86_64.pkg.tar.gz`: Arch.\n")
        # 0.0.9 has no tag: no release the rule could prune, so it is never touched.
        self.gitea.hold(*(f"{v}-1" for v in older), "0.0.9-1")
        self.tag("v0.7.0")
        run = self.release("--upload")
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn("Once v0.7.0 is out, 3 lose them, every page staying: v0.6.0, v0.1.1, "
                      "v0.1.0.", run.stdout)

        for version in ("0.6.0", "0.1.1", "0.1.0"):
            with self.subTest(version=version):
                pruned = self.gitea.page(f"v{version}")
                self.assertEqual(pruned["assets"], [])
                self.assertTrue(pruned["body"].endswith(
                    "\n\nThis version's files are no longer kept: files stay on every release of "
                    "the newest minor version, on the newest release of each of the 5 minor "
                    "versions before it, and on the last release of every older major version. "
                    "The page stays.\n"))
        for version in ("0.6.1", "0.5.0", "0.4.0", "0.3.0", "0.2.0"):
            self.assertEqual(self.gitea.files(f"v{version}"),
                             {f"git-helper-{version}-1-x86_64.pkg.tar.gz": version.encode(),
                              f"git-helper-{version}-x86_64-pc-windows-gnu.zip": b"zip"})
        dist = self.dir / "target"
        self.assertEqual(self.gitea.files("v0.7.0"), {
            "git-helper-0.7.0-1-x86_64.pkg.tar.gz":
                (dist / "arch" / "git-helper-0.7.0-1-x86_64.pkg.tar.gz").read_bytes(),
            "git-helper-0.7.0-x86_64-pc-windows-gnu.zip":
                (dist / "dist" / "git-helper-0.7.0-x86_64-pc-windows-gnu.zip").read_bytes()})
        self.assertEqual(self.gitea.held(), ["0.0.9-1", "0.2.0-1", "0.3.0-1", "0.4.0-1",
                                             "0.5.0-1", "0.6.1-1", "0.7.0-1"])
        self.assertEqual(len(self.gitea.releases), 9)  # every page stays

        # The order: decided before anything is written, pruned once both uploads are done.
        calls = [(method, path) for method, path, _ in self.gitea.requests]
        first_write = next(i for i, (m, _) in enumerate(calls) if m != "GET")
        self.assertTrue(any(p.startswith("/api/v1/repos/") and "/releases?" in p
                            for _, p in calls[:first_write]))
        put = calls.index(("PUT", "/api/packages/pkgs/arch/pkgs"))
        attached = next(i for i, (m, p) in enumerate(calls) if m == "POST" and "/assets" in p)
        pruned_files = [i for i, (m, p) in enumerate(calls) if m == "DELETE" and "/assets/" in p]
        unlisted = [i for i, (m, p) in enumerate(calls)
                    if m == "DELETE" and p.startswith("/api/packages/")]
        self.assertEqual(len(pruned_files), 6)  # two files on each of three pages
        self.assertEqual(len(unlisted), 3)
        self.assertLess(attached, put)
        self.assertLess(put, min(pruned_files))
        self.assertLess(max(pruned_files), min(unlisted))

        writes, deletes = len(self.gitea.writes()), len(self.gitea.unlisted())
        rerun = self.release("--upload")
        self.assertEqual(rerun.returncode, 0, rerun.stdout + rerun.stderr)
        self.assertEqual(len(self.gitea.writes()), writes)
        self.assertEqual(len(self.gitea.unlisted()), deletes)
        self.assertIn("no page outside the kept set held a file", rerun.stdout)
        self.assertIn("git-helper in [pkgs]: 7 version(s); none to delete", rerun.stdout)

    def test_no_tag_is_refused_before_anything_is_built(self):
        run = self.release("--upload")
        self.assertEqual(run.returncode, 1)
        self.assertIn("there is no tag v0.2.0", run.stderr)
        self.assertIn("scripts/version tag makes it", run.stderr)
        self.assertFalse((self.dir / "target").exists())
        self.assertEqual(self.gitea.requests, [])

    def test_a_tag_on_another_commit_is_refused(self):
        self.tag()
        (self.dir / "README.md").write_text("later\n")
        self.git("add", "-A")
        self.git("commit", "--quiet", "-m", "[board] later")
        run = self.release("--upload")
        self.assertEqual(run.returncode, 1)
        self.assertRegex(run.stderr, r"v0\.2\.0 is [0-9a-f]+, not HEAD")
        self.assertFalse((self.dir / "target").exists())

    def test_a_dirty_tree_is_refused(self):
        self.tag()
        (self.dir / "README.md").write_text("changed\n")
        run = self.release("--upload")
        self.assertEqual(run.returncode, 1)
        self.assertIn("uncommitted changes, so this would not be v0.2.0", run.stderr)
        self.assertIn("README.md", run.stderr)
        self.assertFalse((self.dir / "target").exists())

    def test_an_unknown_argument_is_refused(self):
        run = self.release("--uplaod")
        self.assertEqual(run.returncode, 2)
        self.assertIn("scripts/release --upload", run.stderr)


if __name__ == "__main__":
    unittest.main()
