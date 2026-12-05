#!/usr/bin/env python3
"""A v* tag's release page (task 0003; scripts/release-page), against a fake Gitea
(fake_gitea.py) and throwaway git repositories, so nothing here needs a server or touches this
checkout.

The notes: read from the tagged commit, never the working tree, with the subject, its task's Goal
one line per paragraph (a list keeps its lines), the version, the commit and each file (the pacman
package, the Windows archive) with its size and SHA-256; a board commit has no Goal, and a task the
commit lacks is said. The page: made with its notes and both files; a rerun writes nothing; a page
with other notes or another file gets the files first and its notes after; an upload that times
out is read back and taken when Gitea stored it, tried again when it did not, never after a 4xx;
one file that fails leaves the other uploaded and the notes unwritten; and a public repository
gets its page, the builds carrying their notices. Which releases keep their files: decided from
every tag on the remote and every page, refusing (exit 3) a tag that would lose its own at once.
The pruning: the pages outside the kept set lose their files and say so once, every page staying.

Copied from insomniac's scripts/tests/test_release_page.py (its task 0004), itself ripcord's (its
tasks 39, 40 and 77), with two files on a page and no refusal of a public repository.

Run by the gate (scripts/check.sh): python3 -B -m unittest discover -s scripts/tests
"""

import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
import pathlib
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from fake_gitea import PREFIX, REPO, TOKEN, FakeGitea  # noqa: E402

SCRIPT = HERE.parent / "release-page"
MTIME = 1_762_650_000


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


page = load("release_page", SCRIPT)

# No global or system config: a signing or hook setting of the user's must not reach in.
GIT_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Test",
    "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "Test",
    "GIT_COMMITTER_EMAIL": "test@example.com",
    "LC_ALL": "C",
}

TASK = """\
---
id: {id}
title: {title}
status: done
---

## Goal

{goal}

## Done when

- [x] it works
"""

GOAL = """\
The first line of the Goal,
wrapped onto a second.

A second paragraph:
- an item
- another"""


def task_file(task_id, title, goal=GOAL):
    return TASK.format(id=task_id, title=title, goal=goal)


class Repo:
    """A throwaway git repository."""

    def __init__(self, path: pathlib.Path):
        self.path = path
        path.mkdir(parents=True)
        self.git("init", "--quiet", "--initial-branch", "master")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.path, env=dict(os.environ, **GIT_ENV),
                              check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, subject, files):
        for name, text in files.items():
            target = self.path / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text)
        self.git("add", "-A")
        self.git("commit", "--quiet", "-m", subject)
        return self.git("rev-parse", "HEAD")

    def tag(self, name, at="HEAD"):
        self.git("tag", "-a", name, "-m", self.git("log", "-1", "--format=%s", at), at)


def package(path: pathlib.Path, binary=b"\x7fELF git-helper"):
    """A pacman package as scripts/arch-package lays one out (.PKGINFO, .MTREE, then the files
    and their folders), with small stand-in files."""
    with tarfile.open(path, mode="w:gz") as out:
        for name, data in ((".PKGINFO", b"pkgname = git-helper\n"), (".MTREE", b"#mtree\n")):
            info = tarfile.TarInfo(name)
            info.size, info.mtime = len(data), MTIME
            out.addfile(info, io.BytesIO(data))
        for name in ("usr", "usr/bin", "usr/share", "usr/share/licenses",
                     "usr/share/licenses/git-helper"):
            info = tarfile.TarInfo(name)
            info.type, info.mode, info.mtime = tarfile.DIRTYPE, 0o755, MTIME
            out.addfile(info)
        for name, data in (("usr/bin/git-helper", binary),
                           ("usr/share/licenses/git-helper/LICENSE", b"MIT"),
                           ("usr/share/licenses/git-helper/THIRD-PARTY-NOTICES.txt", b"notices")):
            info = tarfile.TarInfo(name)
            info.size, info.mtime = len(data), MTIME
            out.addfile(info, io.BytesIO(data))
    return path


def windows(path: pathlib.Path, exe=b"MZ git-helper"):
    """A Windows archive as scripts/release-archive lays one out, with small stand-in files."""
    with zipfile.ZipFile(path, "w") as out:
        for name, data in (("git-helper.exe", exe), ("LICENSE.txt", b"MIT"),
                           ("THIRD-PARTY-NOTICES.txt", b"notices")):
            out.writestr(zipfile.ZipInfo(name, date_time=(2025, 11, 9, 1, 0, 0)), data)
    return path


PACKAGE = "git-helper-0.3.0-1-x86_64.pkg.tar.gz"
ARCHIVE = "git-helper-0.3.0-x86_64-pc-windows-gnu.zip"


class Notes(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.dir = pathlib.Path(work.name)
        self.repo = Repo(self.dir / "repo")
        self.package = package(self.dir / PACKAGE)
        self.archive = windows(self.dir / ARCHIVE)

    def at_head(self):
        return page.Commit.at(self.repo.path, "HEAD")

    def test_the_subject_the_goal_one_line_a_paragraph_the_version_and_the_files(self):
        sha = self.repo.commit("[0039] release: a page for every tag",
                               {"tasks/0039-a-page-for-every-tag.md": task_file(39, "A page")})
        commit = self.at_head()
        held = [page.Asset.of(self.package), page.Asset.of(self.archive)]
        text = page.notes(commit, page.tasks_of(commit), tag="v0.3.0", assets=held)
        size, zip_size = self.package.stat().st_size, self.archive.stat().st_size
        digest = hashlib.sha256(self.package.read_bytes()).hexdigest()
        zip_digest = hashlib.sha256(self.archive.read_bytes()).hexdigest()
        self.assertEqual(text, (
            "**[0039] release: a page for every tag**\n"
            "\n"
            "The first line of the Goal, wrapped onto a second.\n"
            "\n"
            "A second paragraph:\n"
            "- an item\n"
            "- another\n"
            "\n"
            f"Version 0.3.0, commit `{sha[:10]}`.\n"
            "\n"
            f"- `{PACKAGE}`: Arch Linux, x86-64: the pacman package, as the pkgs registry holds "
            "it, installing `/usr/bin/git-helper`, `/usr/share/licenses/git-helper/LICENSE`, "
            "`/usr/share/licenses/git-helper/THIRD-PARTY-NOTICES.txt`. "
            f"0.0 MB ({size:,} bytes), SHA-256 `{digest}`.\n"
            f"- `{ARCHIVE}`: Windows, x86-64: `git-helper.exe`, `LICENSE.txt`, "
            f"`THIRD-PARTY-NOTICES.txt`. 0.0 MB ({zip_size:,} bytes), SHA-256 `{zip_digest}`.\n"
            "\n"
            f"{page.INSTALL}\n"))
        self.assertEqual(page.title(commit, "v0.3.0"),
                         "v0.3.0 - [0039] release: a page for every tag")

    def test_they_are_read_from_the_commit_never_the_working_tree(self):
        self.repo.commit("[0039] release: pages", {"tasks/0039-pages.md": task_file(39, "Pages")})
        (self.repo.path / "tasks" / "0039-pages.md").write_text(
            task_file(39, "Pages", "Edited since, and not committed."))
        commit = self.at_head()
        text = page.notes(commit, page.tasks_of(commit), tag="v0.3.0", assets=[])
        self.assertIn("The first line of the Goal, wrapped onto a second.", text)
        self.assertNotIn("Edited since", text)

    def test_a_board_commit_names_no_task_and_has_no_goal(self):
        sha = self.repo.commit("[board] 39: claimed", {"tasks/0039-pages.md": task_file(39, "P")})
        commit = self.at_head()
        self.assertEqual(page.tasks_of(commit), [])
        self.assertEqual(page.notes(commit, [], tag="v0.3.0", assets=[]),
                         f"**[board] 39: claimed**\n\nVersion 0.3.0, commit `{sha[:10]}`.\n")

    def test_a_task_the_commit_lacks_or_one_with_no_goal_is_said(self):
        self.repo.commit("[0012, 0099] two at once",
                         {"tasks/0012-no-goal.md": "---\nid: 12\n---\n\n## Done when\n\n- [ ] x\n"})
        commit = self.at_head()
        tasks = page.tasks_of(commit)
        text = page.notes(commit, tasks, tag="v0.3.0", assets=[])
        self.assertIn("Task 0012's file at this commit has no Goal.", text)
        self.assertIn("The commit holds no file for task 0099.", text)
        said = page.problems_of(commit, tasks, "v0.3.0")
        self.assertEqual(len(said), 2)
        self.assertIn("tasks/0012-no-goal.md has no ## Goal at v0.3.0", said[0])
        self.assertIn("names task 0099, but holds no tasks/0099-*.md", said[1])

    def test_two_tasks_each_get_their_goal_named(self):
        self.repo.commit("[0012 + 0034] both", {
            "tasks/0012-one.md": task_file(12, "One", "The first."),
            "tasks/0034-two.md": task_file(34, "Two", "The second."),
        })
        commit = self.at_head()
        text = page.notes(commit, page.tasks_of(commit), tag="v0.3.0", assets=[])
        self.assertIn("Task 0012: The first.\n\nTask 0034: The second.\n", text)

    def test_each_line_says_what_the_file_is_and_matches_listed(self):
        held = page.Asset("git-helper-1.0.0-1-x86_64.pkg.tar.gz", 2_500_000, "ab12",
                          ("usr/bin/git-helper",))
        self.assertEqual(held.line(), (
            "- `git-helper-1.0.0-1-x86_64.pkg.tar.gz`: Arch Linux, x86-64: the pacman package, "
            "as the pkgs registry holds it, installing `/usr/bin/git-helper`. 2.5 MB (2,500,000 "
            "bytes), SHA-256 `ab12`."))
        zipped = page.Asset("git-helper-1.0.0-x86_64-pc-windows-gnu.zip", 1, "cd",
                            ("git-helper.exe",))
        self.assertIn(": Windows, x86-64: `git-helper.exe`. 0.0 MB", zipped.line())
        for asset in (held, zipped):
            self.assertRegex(asset.line(), page.LISTED)

    def test_a_file_that_is_neither_is_refused(self):
        other = self.dir / "git-helper-0.3.0-linux-x86_64.tar.gz"
        other.write_bytes(self.package.read_bytes())
        with self.assertRaisesRegex(ValueError, "neither the pacman package"):
            page.Asset.of(other)
        odd = self.dir / "odd"
        odd.mkdir()
        not_a_package = odd / PACKAGE
        with tarfile.open(not_a_package, mode="w:gz"):
            pass
        with self.assertRaisesRegex(ValueError, "holds no .PKGINFO"):
            page.Asset.of(not_a_package)
        not_a_zip = odd / ARCHIVE
        not_a_zip.write_bytes(b"PK no")
        with self.assertRaisesRegex(ValueError, "is not a zip"):
            page.Asset.of(not_a_zip)

    def test_one_line_keeps_paragraphs_and_list_items(self):
        self.assertEqual(page.one_line("a\n  b\n\nc\n- d\n  e\n1. f\n"), "a b\n\nc\n- d e\n1. f")

    def test_the_command_line_writes_the_notes_from_a_ref(self):
        self.repo.commit("[0039] release: pages", {"tasks/0039-pages.md": task_file(39, "Pages")})
        out = self.dir / "notes.md"
        run = subprocess.run([sys.executable, str(SCRIPT), "--root", str(self.repo.path),
                              "notes", "--tag", "v0.3.0", "--out", str(out), str(self.package),
                              str(self.archive)],
                             env=dict(os.environ, **GIT_ENV), capture_output=True, text=True,
                             timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("**[0039] release: pages**", out.read_text())
        self.assertIn('"v0.3.0 - [0039] release: pages"', run.stdout)
        bad = subprocess.run([sys.executable, str(SCRIPT), "notes", "--tag", "0.3.0"],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(bad.returncode, 2)
        self.assertIn("is not vMAJOR.MINOR.PATCH", bad.stderr)


class Publish(unittest.TestCase):
    def setUp(self):
        self.gitea = FakeGitea()
        self.addCleanup(self.gitea.close)
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.dir = pathlib.Path(work.name)
        self.repo = Repo(self.dir / "repo")
        self.repo.commit("[0039] release: pages", {"tasks/0039-pages.md": task_file(39, "Pages")})
        self.repo.tag("v0.3.0")
        self.commit = page.Commit.at(self.repo.path, "refs/tags/v0.3.0")
        self.package = package(self.dir / PACKAGE)
        self.archive = windows(self.dir / ARCHIVE)
        self.client = page.Gitea(self.gitea.url, REPO, TOKEN)
        self.said, self.warned, self.slept = [], [], []

    def publish(self, **more):
        return page.publish(self.client, self.commit, "v0.3.0", [self.package, self.archive],
                            say=self.said.append, warn=self.warned.append, wait=0,
                            sleep=self.slept.append, **more)

    def expected_notes(self):
        tasks = page.tasks_of(self.commit)
        return page.notes(self.commit, tasks, tag="v0.3.0",
                          assets=[page.Asset.of(self.package), page.Asset.of(self.archive)])

    def both(self):
        """The files a page holds once published: the package and the archive, as built."""
        return {PACKAGE: self.package.read_bytes(), ARCHIVE: self.archive.read_bytes()}

    def stored(self):
        """Both files as fake_gitea.add takes them."""
        return [(PACKAGE, self.package.read_bytes()), (ARCHIVE, self.archive.read_bytes())]

    def test_a_new_page_gets_its_title_its_notes_and_both_files(self):
        self.assertEqual(self.publish(), [])
        made = self.gitea.page("v0.3.0")
        self.assertEqual(made["name"], "v0.3.0 - [0039] release: pages")
        self.assertEqual(made["body"], self.expected_notes())
        self.assertEqual(self.gitea.files("v0.3.0"), self.both())
        self.assertEqual(self.gitea.made(), ["v0.3.0"])
        # Cloudflare bans urllib's own agent: every call names the script.
        self.assertEqual({agent for _, _, agent in self.gitea.requests},
                         {"git-helper-release/1.0 "
                          "(+https://git.matthewgreen.gg/mgreen/git-helper-rs)"})

    def test_a_public_repository_gets_its_page(self):
        # git-helper-rs is public: its builds carry their notices, so nothing is refused.
        self.gitea.public = True
        self.assertEqual(self.publish(), [])
        self.assertEqual(self.gitea.files("v0.3.0"), self.both())

    def test_a_rerun_writes_nothing(self):
        self.assertEqual(self.publish(), [])
        before = len(self.gitea.writes())
        self.said.clear()
        self.assertEqual(self.publish(), [])
        self.assertEqual(len(self.gitea.writes()), before)
        self.assertIn("its title and notes are these already", self.said[0])
        for line, name in zip(self.said[1:], (PACKAGE, ARCHIVE)):
            self.assertIn(f"{name}: on the page already", line)
            self.assertIn("nothing to do", line)

    def test_notes_gitea_stored_trimmed_or_with_crlf_still_count_as_these(self):
        stored = self.expected_notes().strip().replace("\n", "\r\n")
        self.gitea.add("v0.3.0", body=stored, name="v0.3.0 - [0039] release: pages ",
                       assets=self.stored())
        self.assertEqual(self.publish(), [])
        self.assertEqual(self.gitea.writes(), [])

    def test_a_page_with_other_notes_gets_the_files_first_and_its_notes_after(self):
        self.gitea.add("v0.3.0", assets=[(PACKAGE, b"an older build, other bytes")],
                       body="Written by hand.")
        self.assertEqual(self.publish(), [])
        self.assertEqual(self.gitea.files("v0.3.0"), self.both())
        self.assertEqual(self.gitea.page("v0.3.0")["body"], self.expected_notes())
        writes = [(method, path.split("?")[0].removeprefix(PREFIX))
                  for method, path, _ in self.gitea.writes()]
        self.assertEqual([method for method, _ in writes], ["DELETE", "POST", "POST", "PATCH"])
        self.assertRegex(writes[0][1], r"/releases/1/assets/\d+")
        self.assertEqual(writes[1][1], "/releases/1/assets")
        self.assertEqual(writes[2][1], "/releases/1/assets")
        self.assertEqual(writes[3][1], "/releases/1")

    def test_the_same_notes_without_a_file_upload_it_and_leave_the_notes(self):
        self.gitea.add("v0.3.0", body=self.expected_notes(),
                       name="v0.3.0 - [0039] release: pages", assets=self.stored()[:1])
        self.assertEqual(self.publish(), [])
        self.assertEqual([m for m, _, _ in self.gitea.writes()], ["POST"])
        self.assertEqual(self.gitea.files("v0.3.0"), self.both())

    def test_a_file_of_another_size_is_replaced_even_beside_these_notes(self):
        self.gitea.add("v0.3.0", assets=[(PACKAGE, self.package.read_bytes()),
                                         (ARCHIVE, b"short")],
                       body=self.expected_notes(), name="v0.3.0 - [0039] release: pages")
        self.assertEqual(self.publish(), [])
        self.assertEqual([m for m, _, _ in self.gitea.writes()], ["DELETE", "POST"])
        self.assertEqual(self.gitea.files("v0.3.0"), self.both())

    def test_two_copies_of_the_name_are_both_replaced(self):
        self.gitea.add("v0.3.0", body=self.expected_notes(), name="v0.3.0 - [0039] release: pages",
                       assets=self.stored() + self.stored()[1:])
        self.assertEqual(self.publish(), [])
        self.assertEqual(self.gitea.files("v0.3.0"), self.both())

    def test_an_upload_that_timed_out_but_was_stored_is_taken(self):
        self.gitea.fail("POST", r"/releases/\d+/assets", 524, stored=True)
        self.assertEqual(self.publish(), [])
        self.assertEqual(len(self.gitea.uploaded()), 2)  # the package's, taken; the archive's
        self.assertEqual(self.slept, [0])
        self.assertTrue(any("Gitea stored it anyway" in line for line in self.said))
        self.assertEqual(self.gitea.files("v0.3.0"), self.both())

    def test_an_upload_that_timed_out_and_was_not_stored_is_tried_again(self):
        self.gitea.fail("POST", r"/releases/\d+/assets", 0)
        self.assertEqual(self.publish(), [])
        self.assertEqual(len(self.gitea.uploaded()), 3)
        self.assertTrue(any("try 1 of 3" in line for line in self.warned))
        self.assertTrue(any("on try 2 of 3" in line for line in self.said))

    def test_an_upload_that_fails_every_try_is_said_and_the_other_file_still_goes(self):
        self.gitea.add("v0.3.0", body="old notes")
        self.gitea.fail("POST", r"/releases/\d+/assets", 502, times=3)
        failed = self.publish()
        self.assertEqual(len(failed), 1)
        self.assertIn(f"{PACKAGE} is not on the v0.3.0 release page", failed[0])
        self.assertIn("3 tries failed and Gitea holds no copy of it", failed[0])
        self.assertEqual(self.slept, [0, 0, 0])
        self.assertEqual(self.gitea.files("v0.3.0"), {ARCHIVE: self.archive.read_bytes()})
        self.assertEqual(self.gitea.page("v0.3.0")["body"], "old notes")  # never ahead of a file

    def test_a_refused_upload_is_not_tried_again(self):
        self.gitea.refuse.append(("POST", r"/releases/\d+/assets", 413))
        failed = self.publish()
        self.assertEqual(len(self.gitea.uploaded()), 2)  # once for each file
        self.assertEqual(len(failed), 2)
        self.assertIn("Gitea refused it (413), so it was not tried again", failed[0])

    def test_a_copy_that_cannot_be_deleted_stops_its_upload(self):
        self.gitea.add("v0.3.0", assets=[(PACKAGE, b"old")], body="old notes")
        self.gitea.refuse.append(("DELETE", r"/releases/\d+/assets/\d+", 500))
        failed = self.publish()
        self.assertEqual(len(failed), 1)
        self.assertIn(f"{PACKAGE} was not replaced: the copy already there could not be deleted",
                      failed[0])
        self.assertEqual(len(self.gitea.uploaded()), 1)  # the archive's alone
        self.assertEqual(self.gitea.page("v0.3.0")["body"], "old notes")  # never ahead of a file

    def test_notes_that_cannot_be_written_are_said_after_the_archive(self):
        self.gitea.add("v0.3.0", body="old notes")
        self.gitea.refuse.append(("PATCH", r"/releases/\d+", 500))
        failed = self.publish()
        self.assertIn("holds its files, but its title and notes were not rewritten", failed[0])
        self.assertEqual(self.gitea.files("v0.3.0"), self.both())

    def cli(self, *args, **env):
        merged = {k: v for k, v in os.environ.items() if not k.startswith(("GITEA_", "GITHUB_"))}
        merged.update(GIT_ENV, GITEA_TOKEN=TOKEN, GITEA_URL=self.gitea.url, GITEA_REPO=REPO)
        for name, value in env.items():
            if value is None:
                merged.pop(name, None)
            else:
                merged[name] = value
        return subprocess.run([sys.executable, str(SCRIPT), "--root", str(self.repo.path),
                               *args], env=merged, capture_output=True, text=True, timeout=60)

    def test_the_command_line_publishes_and_never_prints_the_token(self):
        run = self.cli("publish", "--tag", "v0.3.0", str(self.package), str(self.archive))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn('Made the v0.3.0 release page, "v0.3.0 - [0039] release: pages".', run.stdout)
        again = self.cli("publish", "--tag", "v0.3.0", str(self.package), str(self.archive))
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn("nothing to do", again.stdout)
        for said in (run.stdout, run.stderr, again.stdout, again.stderr):
            self.assertNotIn(TOKEN, said)

    def test_the_command_line_exits_1_when_unset_or_given_a_file_that_is_not_there(self):
        unset = self.cli("publish", "--tag", "v0.3.0", str(self.package), str(self.archive),
                         GITEA_TOKEN=None)
        self.assertEqual(unset.returncode, 1)
        self.assertIn("GITEA_TOKEN is not set", unset.stderr)
        missing = self.cli("publish", "--tag", "v0.3.0", str(self.package),
                           str(self.dir / "none.zip"))
        self.assertEqual(missing.returncode, 1)
        self.assertIn("none.zip is not there", missing.stderr)
        self.assertEqual(self.gitea.writes(), [])

    def test_the_command_line_reads_the_tag_not_head(self):
        self.repo.commit("[board] later", {"later.txt": "later\n"})
        run = self.cli("publish", "--tag", "v0.3.0", str(self.package), str(self.archive))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.gitea.page("v0.3.0")["name"], "v0.3.0 - [0039] release: pages")


# Which releases keep their files, decided once by version, then the pages' files pruned.

# Pushed out of order, as tags and their jobs can arrive: two patches of 0.6 and of 0.1, and five
# lines between, so the newest 0.7.0 leaves 0.6.0 (an older patch of a line in the window), 0.1.1
# and 0.1.0 (a line past the window) outside the kept set.
OLDER = ["v0.4.0", "v0.1.1", "v0.6.0", "v0.2.0", "v0.6.1", "v0.1.0", "v0.5.0", "v0.3.0"]
KEPT = ["v0.7.0", "v0.6.1", "v0.5.0", "v0.4.0", "v0.3.0", "v0.2.0"]
PRUNED = ["v0.6.0", "v0.1.1", "v0.1.0"]


def listing(tag):
    """The package's line a page's notes give, as Asset.line() writes it."""
    return page.Asset(f"git-helper-{tag[1:]}-1-x86_64.pkg.tar.gz", 3_000_000, "ab12",
                      ("usr/bin/git-helper",)).line()


class Keep(unittest.TestCase):
    """Tags on a bare origin, pushed in no order, and pages in the fake Gitea."""

    def setUp(self):
        patched = mock.patch.dict(os.environ, GIT_ENV)
        patched.start()
        self.addCleanup(patched.stop)
        self.gitea = FakeGitea()
        self.addCleanup(self.gitea.close)
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.dir = pathlib.Path(work.name)
        self.origin = self.dir / "origin.git"
        subprocess.run(["git", "init", "--quiet", "--bare", str(self.origin)], check=True)
        self.work = Repo(self.dir / "work")
        self.work.git("remote", "add", "origin", str(self.origin))
        self.work.commit("[0040] release: keep files by version", {"a.txt": "a\n"})
        for tag in OLDER + ["nightly"]:  # a name that is no version is never counted
            self.work.tag(tag)
            self.work.git("push", "--quiet", "origin", tag)
        self.client = page.Gitea(self.gitea.url, REPO, TOKEN)

    def keep(self, tag="v0.7.0"):
        return page.keep(self.work.path, self.client, tag=tag, remote="origin")

    def cli(self, *args, **env):
        merged = {k: v for k, v in os.environ.items() if not k.startswith(("GITEA_", "GITHUB_"))}
        merged.update(GITEA_TOKEN=TOKEN, GITEA_URL=self.gitea.url, GITEA_REPO=REPO)
        merged.update(env)
        return subprocess.run([sys.executable, str(SCRIPT), "--root", str(self.work.path), *args],
                              env=merged, capture_output=True, text=True, timeout=60)

    def test_every_tag_on_the_remote_counts_in_any_order_and_the_tag_being_released_too(self):
        decision = self.keep()  # v0.7.0 is not pushed: its own job is the one deciding
        self.assertEqual(decision["tag"], "v0.7.0")
        self.assertEqual(decision["kept"], KEPT)
        self.assertEqual(decision["prune"], PRUNED)
        self.assertEqual(decision["rule"], page.rule())
        self.assertEqual(self.gitea.writes(), [])

    def test_a_page_counts_as_a_release_too(self):
        # A page whose tag the remote does not list still makes its line exist.
        self.gitea.add("v0.0.9")
        self.assertEqual(self.keep()["prune"], PRUNED + ["v0.0.9"])

    def test_a_patch_to_a_line_inside_the_window_is_released_and_its_older_patch_goes(self):
        decision = self.keep("v0.5.1")
        self.assertIn("v0.5.1", decision["kept"])
        # 0.6 is the newest line now, so both its patches keep theirs.
        self.assertEqual(decision["prune"], ["v0.5.0", "v0.1.0"])

    def test_a_tag_that_would_lose_its_files_at_once_is_refused(self):
        with self.assertRaisesRegex(page.TooOld, "v0.1.0 would lose its files at once: v0.1.1 "
                                                 "is newer in its minor version, 0.1"):
            self.keep("v0.1.0")
        with self.assertRaisesRegex(page.TooOld, "its minor version, 0.0, is 6 before the "
                                                 "newest, 0.6, past the 5"):
            self.keep("v0.0.1")

    def test_the_command_line_writes_the_decision_and_exits_3_when_refused(self):
        out = self.dir / "target" / "release-keep.json"
        run = self.cli("keep", "--tag", "v0.7.0", "--out", str(out))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(page.release_decision.read(out)["prune"], PRUNED)
        self.assertIn(f"Files stay on 6 release(s): {', '.join(KEPT)}.", run.stdout)
        self.assertIn(f"Once v0.7.0 is out, 3 lose them, every page staying: "
                      f"{', '.join(PRUNED)}.", run.stdout)
        self.assertIn(f"The rule: {page.rule()}.", run.stdout)
        out.unlink()
        refused = self.cli("keep", "--tag", "v0.1.0", "--out", str(out))
        self.assertEqual(refused.returncode, 3)
        self.assertIn("warning: v0.1.0 would lose its files at once", refused.stderr)
        self.assertNotIn("error:", refused.stderr)
        self.assertIn("Nothing was written.", refused.stderr)
        self.assertFalse(out.exists())

    def test_tags_that_cannot_be_listed_exit_1_with_nothing_written(self):
        out = self.dir / "keep.json"
        run = self.cli("keep", "--tag", "v0.7.0", "--remote", "nowhere", "--out", str(out))
        self.assertEqual(run.returncode, 1)
        self.assertIn("so which releases keep their files cannot be decided; nothing was "
                      "written", run.stderr)
        self.assertFalse(out.exists())


class Decision(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = pathlib.Path(work.name) / "keep.json"

    def test_it_reads_back_as_it_was_written(self):
        made = page.release_decision.decide(OLDER, "v0.7.0")
        page.release_decision.write(self.path, made)
        self.assertEqual(page.release_decision.read(self.path), made)
        self.assertEqual(made["kept"], KEPT)

    def test_anything_keep_could_not_have_written_is_refused(self):
        made = page.release_decision.decide(OLDER, "v0.7.0")
        for broken in ("not json", "[]", '{"tag": "v0.7.0"}',
                       json.dumps(dict(made, prune=["latest"])),
                       json.dumps(dict(made, prune=PRUNED + ["v0.7.0"])),  # its own release
                       json.dumps(dict(made, prune=PRUNED + ["v0.6.1"]))):  # one it keeps
            with self.subTest(broken=broken):
                self.path.write_text(broken)
                with self.assertRaisesRegex(ValueError, "not a decision scripts/release-page "
                                                        "keep wrote"):
                    page.release_decision.read(self.path)
        with self.assertRaisesRegex(ValueError, "is not a decision"):
            page.release_decision.read(self.path.with_name("none.json"))


class Prune(unittest.TestCase):
    """The pages of a decision made once v0.7.0 is out: each older release with a page."""

    def setUp(self):
        self.gitea = FakeGitea()
        self.addCleanup(self.gitea.close)
        self.client = page.Gitea(self.gitea.url, REPO, TOKEN)
        self.decision = page.release_decision.decide(OLDER, "v0.7.0")
        for tag in sorted(OLDER, key=page.tag_key):
            if tag == "v0.1.0":  # made by hand, notes only, never a file
                self.gitea.add(tag, body="**[0001] first**\n\nVersion 0.1.0.\n")
            elif tag == "v0.1.1":  # its file deleted by hand, its notes still listing it
                self.gitea.add(tag, body=f"**[0002] second**\n\n{listing(tag)}\n")
            else:
                name = f"git-helper-{tag[1:]}-1-x86_64.pkg.tar.gz"
                self.gitea.add(tag, assets=[(name, tag.encode())],
                               body=f"**[0003] a release**\n\n{listing(tag)}\n\n{page.INSTALL}\n")
        self.gitea.add("v0.7.0", assets=[("git-helper-0.7.0-1-x86_64.pkg.tar.gz", b"new")],
                       body=f"{listing('v0.7.0')}\n")
        self.before = {r["tag_name"]: dict(r) for r in self.gitea.releases.values()}
        self.said, self.warned = [], []

    def prune(self, dry_run=False):
        return page.prune(self.client, self.decision, dry_run=dry_run, say=self.said.append,
                          warn=self.warned.append)

    def test_the_files_of_the_releases_outside_the_kept_set_go_and_every_page_stays(self):
        done = self.prune()
        self.assertEqual(done.emptied, ["v0.6.0"])
        self.assertEqual(done.told, ["v0.6.0", "v0.1.1"])
        self.assertEqual(done.failed, [])
        self.assertEqual(self.gitea.files("v0.6.0"), {})
        self.assertEqual(self.gitea.page("v0.6.0")["body"],
                         self.before["v0.6.0"]["body"].rstrip() + f"\n\n{page.gone()}\n")
        self.assertEqual(self.gitea.page("v0.6.0")["name"], self.before["v0.6.0"]["name"])
        self.assertTrue(self.gitea.page("v0.1.1")["body"].endswith(f"\n\n{page.gone()}\n"))
        for tag in KEPT:
            with self.subTest(tag=tag):
                self.assertEqual(self.gitea.page(tag), self.before[tag])
        self.assertEqual(sorted(self.gitea.tags()), sorted(OLDER + ["v0.7.0"]))
        self.assertIn("9 release page(s), every one kept; files stay on 6 of them "
                      f"({', '.join(KEPT)}); deleted those of v0.6.0.", self.said)

    def test_a_page_that_never_held_files_is_never_told_its_files_went(self):
        self.prune()
        self.assertEqual(self.gitea.page("v0.1.0"), self.before["v0.1.0"])
        never_held = f"{PREFIX}/releases/{self.gitea.page('v0.1.0')['id']}"
        self.assertEqual([w for w in self.gitea.writes() if w[1].startswith(never_held)], [])

    def test_the_line_says_the_rule_and_that_the_page_stays(self):
        self.assertEqual(page.gone(), f"This version's files are no longer kept: {page.rule()}. "
                                      "The page stays.")
        self.assertEqual(page.with_gone("notes\n\n"), f"notes\n\n{page.gone()}\n")
        self.assertEqual(page.with_gone(""), f"{page.gone()}\n")

    def test_a_rerun_writes_nothing(self):
        self.prune()
        writes = len(self.gitea.writes())
        done = self.prune()
        self.assertEqual((done.emptied, done.told, done.failed), ([], [], []))
        self.assertEqual(len(self.gitea.writes()), writes)
        self.assertIn("no page outside the kept set held a file", self.said[-1])

    def test_a_dry_run_writes_nothing(self):
        done = self.prune(dry_run=True)
        self.assertEqual(done.told, ["v0.6.0", "v0.1.1"])
        self.assertEqual(self.gitea.writes(), [])
        self.assertIn("  v0.6.0: would delete git-helper-0.6.0-1-x86_64.pkg.tar.gz (6 bytes); "
                      "its page stays", self.said)

    def test_a_page_that_fails_is_said_and_the_rest_still_go(self):
        self.gitea.fail("DELETE", r"/releases/\d+/assets/\d+", 500)
        done = self.prune()
        self.assertEqual(done.failed, ["v0.6.0"])
        self.assertIn("v0.6.0: its page's files were not all deleted", self.warned[0])
        self.assertEqual(done.told, ["v0.1.1"])
        self.assertIn("v0.6.0 failed (above).", self.said[-1])
        self.assertEqual(self.prune().failed, [])  # the next job's run
        self.assertEqual(self.gitea.files("v0.6.0"), {})

    def cli(self, *args):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("GITEA_", "GITHUB_"))}
        env.update(GITEA_TOKEN=TOKEN, GITEA_URL=self.gitea.url, GITEA_REPO=REPO)
        return subprocess.run([sys.executable, str(SCRIPT), *args], env=env, capture_output=True,
                              text=True, timeout=60)

    def test_the_command_line_acts_on_the_decision_file_and_refuses_one_keep_did_not_write(self):
        with tempfile.TemporaryDirectory() as work:
            path = pathlib.Path(work) / "keep.json"
            page.release_decision.write(path, dict(self.decision,
                                                   prune=self.decision["prune"] + ["v0.7.0"]))
            refused = self.cli("prune", "--keep", str(path))
            self.assertEqual(refused.returncode, 1)
            self.assertIn("prunes v0.7.0, the release it was made for", refused.stderr)
            self.assertEqual(self.gitea.requests, [])
            page.release_decision.write(path, self.decision)
            run = self.cli("prune", "--keep", str(path))
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn("deleted those of v0.6.0.", run.stdout)
            self.assertNotIn(TOKEN, run.stdout + run.stderr)
        self.assertEqual(self.gitea.files("v0.6.0"), {})


if __name__ == "__main__":
    unittest.main()
