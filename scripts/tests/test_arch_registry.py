#!/usr/bin/env python3
"""git-helper's pacman package put in the pkgs org's Arch registry (task 0003;
scripts/arch-registry), against a fake Gitea (fake_gitea.py): uploaded with PACKAGES_TOKEN to
/api/packages/<owner>/arch/<owner>; a rerun that finds the same bytes there passes and one that
finds other bytes fails, saying how to delete them; an answer lost on the way is read back before
another try; a refusal is not tried again; a missing setting is named with where to set it. Its
owner is checked first: a registry anyone can read, a user's or a bot's, or an org not private,
is refused before the upload, or, on a registry with no package to read the owner's type from,
right after it, naming the DELETE that takes it out.

Copied from insomniac's scripts/tests/test_arch_registry.py (its task 0004), itself ripcord's (its
tasks 18 and 40), itself Clipper's adapted; only the names and the package's make-up differ. The
package is the real one scripts/arch-package makes, from a stand-in executable and stand-in
notices.

Run by the gate (scripts/check.sh): python3 -B -m unittest discover -s scripts/tests
"""

import importlib.machinery
import importlib.util
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from fake_gitea import (  # noqa: E402
    ARCH_PREFIX, PACKAGES_OWNER, PACKAGES_TOKEN, TOKEN, FakeGitea)

SCRIPT = HERE.parent / "arch-registry"
MTIME = 1_762_650_000
NAME = "git-helper-0.4.0-1-x86_64.pkg.tar.gz"

CARGO = """\
[package]
name = "git-helper"
version = "{version}"
edition = "2024"
"""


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


arch_package = load("arch_package", HERE.parent / "arch-package")
arch_registry = load("arch_registry", SCRIPT)
GiteaError = arch_registry.GiteaError
Registry = arch_registry.Registry
publish = arch_registry.publish
settings = arch_registry.settings


def elf():
    """The first bytes of a 64-bit little-endian x86-64 ELF executable, and some after them."""
    head = b"\x7fELF" + bytes([2, 1, 1, 0]) + bytes(8) + (3).to_bytes(2, "little")
    return head + (62).to_bytes(2, "little") + bytes(range(256)) * 64


class Upload(unittest.TestCase):
    def setUp(self):
        self.gitea = FakeGitea()
        self.addCleanup(self.gitea.close)
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.dir = pathlib.Path(work.name)
        root = self.dir / "repo"
        root.mkdir()
        (root / "Cargo.toml").write_text(CARGO.format(version="0.4.0"))
        binary = self.dir / "git-helper"
        binary.write_bytes(elf())
        # The binary and stand-in notices alone: the registry reads only .PKGINFO, and the
        # scratch repository's Cargo.toml names no licence, so no LICENSE is packed.
        self.package = arch_package.make(binary, self.dir / "out", MTIME, b"notices\n",
                                         root=root, installed=())
        self.registry = Registry(self.gitea.url, PACKAGES_OWNER, PACKAGES_TOKEN)
        self.said = []
        self.slept = []

    def publish(self, path=None, **kwargs):
        return publish(self.registry, path or self.package, say=self.said.append,
                       sleep=self.slept.append, **kwargs)

    def test_it_is_stored_under_its_own_name_in_the_owner_s_pacman_repository(self):
        self.assertEqual(self.package.name, NAME)
        self.assertEqual(self.publish(), "published")
        self.assertEqual(self.gitea.packages(), {NAME: self.package.read_bytes()})
        self.assertEqual([path for _, path, _ in self.gitea.puts()],
                         [f"{ARCH_PREFIX}/{PACKAGES_OWNER}"])
        self.assertIn(f"  {NAME}: uploaded to pkgs's Arch registry ([pkgs]), SHA-256 "
                      f"{arch_registry.sha256(self.package)}.", self.said)
        self.assertTrue(all(agent.startswith("git-helper-release/") for _, _, agent in
                            self.gitea.requests))

    def test_a_rerun_finding_the_same_bytes_passes(self):
        self.publish()
        self.said.clear()
        self.assertEqual(self.publish(), "there already")
        self.assertEqual(len(self.gitea.puts()), 2)
        self.assertIn("the same bytes", self.said[-1])
        self.assertIn("a rerun, nothing to do", self.said[-1])

    def test_other_bytes_there_fail_saying_how_to_delete_them(self):
        self.gitea.arch[(PACKAGES_OWNER, "x86_64")] = {NAME: b"another build"}
        with self.assertRaises(GiteaError) as raised:
            self.publish()
        message = str(raised.exception)
        self.assertIn(f"{NAME} is in pkgs's Arch registry ([pkgs]) already with other bytes",
                      message)
        self.assertIn("Gitea never replaces a stored package", message)
        self.assertIn(f"curl -X DELETE -H 'Authorization: token ...' "
                      f"{self.gitea.url}{ARCH_PREFIX}/pkgs/git-helper/0.4.0-1/x86_64", message)
        self.assertEqual(self.gitea.packages(), {NAME: b"another build"})

    def test_an_answer_lost_after_gitea_stored_it_is_read_back_not_sent_again(self):
        self.gitea.fail("PUT", r"/pkgs", 524, stored=True)
        self.assertEqual(self.publish(wait=30), "published")
        self.assertEqual(len(self.gitea.puts()), 1)
        self.assertEqual(self.slept, [30])
        self.assertIn(f"{NAME}: Gitea stored it after all", " ".join(self.said))

    def test_an_answer_lost_before_it_was_stored_is_tried_again(self):
        self.gitea.fail("PUT", r"/pkgs", 0)  # the connection closed with no answer
        self.gitea.fail("PUT", r"/pkgs", 502)
        self.assertEqual(self.publish(wait=30), "published")
        self.assertEqual(len(self.gitea.puts()), 3)
        self.assertEqual(self.slept, [30, 60])
        self.assertEqual(self.gitea.packages(), {NAME: self.package.read_bytes()})

    def test_one_that_never_goes_fails_after_three_tries(self):
        self.gitea.fail("PUT", r"/pkgs", 500, times=99)
        with self.assertRaisesRegex(GiteaError, "answered 500"):
            self.publish(wait=1)
        self.assertEqual(len(self.gitea.puts()), 3)
        self.assertEqual(self.slept, [1, 2])
        self.assertEqual(self.gitea.packages(), {})

    def test_a_refusal_is_not_tried_again(self):
        not_a_package = self.dir / NAME.replace("0.4.0", "0.4.1")
        not_a_package.write_bytes(b"not a tar")
        with self.assertRaisesRegex(GiteaError, "answered 400.*unsupported package container"):
            self.publish(not_a_package)
        self.assertEqual(len(self.gitea.puts()), 1)
        self.gitea.refuse.append(("PUT", r"/pkgs", 403))
        with self.assertRaisesRegex(GiteaError, "Gitea refused PACKAGES_TOKEN for that call"):
            self.publish()
        self.assertEqual(self.slept, [])

    def gets_before_the_put(self):
        put = next((i for i, r in enumerate(self.gitea.requests) if r[0] == "PUT"),
                   len(self.gitea.requests))
        return [path for method, path, _ in self.gitea.requests[:put] if method == "GET"]

    def held(self, owner):
        """The registry holding another package, so Gitea lists OWNER with it: as pkgs holds
        Clipper's."""
        self.gitea.owner.update(owner)
        self.gitea.arch[(PACKAGES_OWNER, "x86_64")] = {"clipper-0.14.16-1-x86_64.pkg.tar.gz": b"c"}

    def test_the_private_org_is_checked_before_the_upload_and_passes(self):
        self.held({})
        self.assertEqual(self.publish(), "published")
        self.assertEqual(self.gets_before_the_put(), [
            f"{ARCH_PREFIX}/repository.key", f"/api/v1/packages/{PACKAGES_OWNER}?type=arch&limit=1"])
        self.assertIn("  pkgs: a private organization, its registry not readable without signing "
                      "in.", self.said)

    def test_a_registry_anyone_can_read_is_refused_before_the_upload(self):
        self.gitea.owner["visibility"] = "public"
        with self.assertRaises(GiteaError) as raised:
            self.publish()
        message = str(raised.exception)
        self.assertIn("pkgs's Arch registry answers without signing in", message)
        self.assertIn(f"{self.gitea.url}{ARCH_PREFIX}/repository.key with no token answered 200",
                      message)
        self.assertIn("Set PACKAGES_OWNER to the private organization's name (in Gitea, the "
                      "git-helper-rs repository's Settings, Actions, Variables).", message)
        self.assertEqual(self.gitea.puts(), [])

    def test_a_bot_s_own_registry_is_refused_before_the_upload(self):
        # What happened to Clipper on 2026-11-16: PACKAGES_OWNER named the bot that writes.
        self.held({"type": "Bot"})
        with self.assertRaises(GiteaError) as raised:
            self.publish()
        message = str(raised.exception)
        self.assertIn("PACKAGES_OWNER is pkgs, a bot account, not an organization", message)
        self.assertIn("pkgs's own registry, [pkgs], not to the private organization's", message)
        self.assertIn("A bot account writes there as a member of one of its teams", message)
        self.assertEqual(self.gitea.puts(), [])

    def test_a_user_s_registry_is_refused_too(self):
        self.held({"type": "User"})
        with self.assertRaisesRegex(GiteaError, "pkgs, a user account, not an organization"):
            self.publish()
        self.assertEqual(self.gitea.puts(), [])

    def test_an_org_that_is_not_private_is_refused(self):
        self.held({"visibility": "limited"})
        with self.assertRaisesRegex(GiteaError, "pkgs is a limited organization, not a private "
                                                "one.*Settings, Visibility"):
            self.publish()
        self.assertEqual(self.gitea.puts(), [])

    def test_on_an_empty_registry_the_owner_is_read_after_the_upload(self):
        self.assertEqual(self.publish(), "published")
        self.assertIn("  pkgs: its registry not readable without signing in; whether it is an "
                      "organization is read once it holds this package.", self.said)
        self.assertEqual(self.said[-1], "  pkgs: a private organization.")

    def test_on_an_empty_registry_a_bot_found_after_the_upload_fails_naming_the_delete(self):
        self.gitea.owner["type"] = "Bot"
        with self.assertRaises(GiteaError) as raised:
            self.publish()
        message = str(raised.exception)
        self.assertIn("PACKAGES_OWNER is pkgs, a bot account, not an organization", message)
        self.assertIn(f"The package is in [pkgs] now: take it out (curl -X DELETE -H "
                      f"'Authorization: token ...' {self.gitea.url}{ARCH_PREFIX}/pkgs/git-helper/"
                      f"0.4.0-1/x86_64) and re-run the release job.", message)
        self.assertEqual(len(self.gitea.puts()), 1)

    def test_the_wrong_token_is_said_to_be_wrong(self):
        self.registry = Registry(self.gitea.url, PACKAGES_OWNER, TOKEN)  # the job's own
        with self.assertRaisesRegex(GiteaError, "answered 401.*did not accept PACKAGES_TOKEN"):
            self.publish()


def decision(tag, kept, prune):
    """A decision as scripts/release-page keep writes one (scripts/lib/release_decision.py)."""
    return {"tag": tag, "rule": "the rule", "kept": kept, "prune": prune}


# Made once v0.7.0 is out, with tags v0.1.0, v0.1.1, v0.2.0 to v0.6.0 and v0.6.1.
SEVEN = decision("v0.7.0", ["v0.7.0", "v0.6.1", "v0.5.0", "v0.4.0", "v0.3.0", "v0.2.0"],
                 ["v0.6.0", "v0.1.1", "v0.1.0"])


class Prune(unittest.TestCase):
    """The versions of the releases outside the kept set taken out of the registry."""

    def setUp(self):
        self.gitea = FakeGitea()
        self.addCleanup(self.gitea.close)
        self.registry = Registry(self.gitea.url, PACKAGES_OWNER, PACKAGES_TOKEN)
        self.said = []

    def prune(self, made=SEVEN, **kwargs):
        return arch_registry.prune(self.registry, made, say=self.said.append, **kwargs)

    def deleted(self):
        return [path for _, path, _ in self.gitea.unlisted()]

    def test_only_the_versions_of_the_releases_it_prunes_go(self):
        self.gitea.hold("0.1.0-1", "0.1.1-1", "0.2.0-1", "0.5.0-1", "0.6.0-1", "0.6.1-1",
                        "0.7.0-1")
        self.gitea.hold("0.14.16-1", name="clipper")  # another package in [pkgs]
        self.assertEqual(self.prune(), [])
        self.assertEqual(self.gitea.held(), ["0.2.0-1", "0.5.0-1", "0.6.1-1", "0.7.0-1"])
        self.assertEqual(self.gitea.held("clipper"), ["0.14.16-1"])
        self.assertEqual(self.deleted(), [f"{ARCH_PREFIX}/pkgs/git-helper/{v}/x86_64"
                                          for v in ("0.6.0-1", "0.1.1-1", "0.1.0-1")])
        self.assertIn("  git-helper-0.6.0-1-x86_64.pkg.tar.gz: deleted from [pkgs] (v0.6.0 is "
                      "pruned).", self.said)
        self.assertEqual(self.said[-1], "git-helper in [pkgs]: 7 version(s); deleted 0.6.0-1, "
                                        "0.1.1-1, 0.1.0-1.")

    def test_a_version_with_no_release_tag_is_never_touched(self):
        # 0.0.9 was never tagged, and 0.1.0rc1 is no release build: neither has a release the
        # decision could prune, whatever it says.
        self.gitea.hold("0.0.9-1", "0.1.0rc1-1", "0.1.0-1", "0.7.0-1")
        self.assertEqual(self.prune(decision("v0.7.0", ["v0.7.0"], ["v0.1.0"])), [])
        self.assertEqual(self.gitea.held(), ["0.0.9-1", "0.1.0rc1-1", "0.7.0-1"])
        self.assertIn("never touched, being no release's build: 0.1.0rc1-1", self.said[-1])

    def test_never_the_newest_version_the_registry_holds(self):
        # The tags and the registry disagree: v0.6.1's upload failed, so 0.6.0-1 is the newest
        # build pacman can install, though the rule prunes its release. It stays.
        self.gitea.hold("0.3.0-1", "0.6.0-1")
        made = decision("v0.3.0", ["v0.6.1", "v0.3.0"], ["v0.6.0"])
        self.assertEqual(self.prune(made), [])
        self.assertEqual(self.gitea.held(), ["0.3.0-1", "0.6.0-1"])
        self.assertEqual(self.gitea.unlisted(), [])
        self.assertIn("  git-helper 0.6.0-1: kept, though the rule prunes v0.6.0: it is the newest "
                      "version [pkgs] holds, the one pacman installs.", self.said)

    def test_nothing_is_deleted_while_the_release_s_own_package_is_not_there(self):
        self.gitea.hold("0.1.0-1", "0.6.1-1")
        with self.assertRaises(GiteaError) as raised:
            self.prune()
        self.assertIn("[pkgs] holds no git-helper package of v0.7.0, the release this run makes "
                      "(", str(raised.exception))
        self.assertIn("so nothing was deleted from it", str(raised.exception))
        self.assertEqual(self.gitea.unlisted(), [])
        self.assertEqual(self.gitea.held(), ["0.1.0-1", "0.6.1-1"])

    def test_one_gone_already_is_taken_as_done_and_a_rerun_deletes_nothing(self):
        self.gitea.hold("0.1.0-1", "0.1.1-1", "0.7.0-1")
        self.gitea.fail("DELETE", r"/pkgs/git-helper/0\.1\.1-1/x86_64", 404, stored=True)
        self.assertEqual(self.prune(), [])
        self.assertIn("  git-helper-0.1.1-1-x86_64.pkg.tar.gz: gone from [pkgs] already.", self.said)
        self.assertEqual(self.gitea.held(), ["0.7.0-1"])
        calls = len(self.gitea.requests)
        self.assertEqual(self.prune(), [])
        self.assertEqual(self.said[-1], "git-helper in [pkgs]: 1 version(s); none to delete.")
        self.assertEqual(len(self.gitea.unlisted()), 2)
        self.assertEqual(len(self.gitea.requests), calls + 2)  # the listing's two pages, no more

    def test_a_dry_run_deletes_nothing(self):
        self.gitea.hold("0.1.0-1", "0.7.0-1")
        self.assertEqual(self.prune(dry_run=True), [])
        self.assertEqual(self.gitea.unlisted(), [])
        self.assertIn("  git-helper-0.1.0-1-x86_64.pkg.tar.gz: would be deleted from [pkgs] (v0.1.0 "
                      "is pruned).", self.said)

    def test_one_that_fails_is_said_and_the_rest_still_go(self):
        self.gitea.hold("0.1.0-1", "0.1.1-1", "0.6.0-1", "0.7.0-1")
        self.gitea.fail("DELETE", r"/pkgs/git-helper/0\.1\.1-1/x86_64", 500)
        failed = self.prune()
        self.assertEqual(len(failed), 1)
        self.assertIn("git-helper 0.1.1-1 was not deleted from [pkgs]: DELETE", failed[0])
        self.assertIn("answered 500", failed[0])
        self.assertEqual(self.gitea.held(), ["0.1.1-1", "0.7.0-1"])
        self.assertEqual(self.prune(), [])  # the next job's
        self.assertEqual(self.gitea.held(), ["0.7.0-1"])

    def test_every_version_is_read_page_by_page(self):
        older = [f"0.0.{n}-1" for n in range(120)]
        self.gitea.hold(*older, "0.1.0-1")
        tags = [f"v0.0.{n}" for n in range(119)]  # 0.0.119 is the newest of its line
        self.assertEqual(self.prune(decision("v0.1.0", ["v0.1.0", "v0.0.119"], tags)), [])
        self.assertEqual(self.gitea.held(), ["0.0.119-1", "0.1.0-1"])
        self.assertIn("git-helper in [pkgs]: 121 version(s); deleted", self.said[-1])

    def test_a_file_gitea_lists_under_another_version_is_never_deleted(self):
        self.gitea.hold("0.1.0-1", "0.7.0-1")
        real = self.registry.files
        self.registry.files = lambda name, version: (
            ["git-helper-0.7.0-1-x86_64.pkg.tar.gz"] if version == "0.1.0-1" else real(name, version))
        failed = self.prune()
        self.assertIn("Gitea lists git-helper-0.7.0-1-x86_64.pkg.tar.gz as a file of git-helper "
                      "0.1.0-1", failed[0])
        self.assertEqual(self.gitea.unlisted(), [])

    def test_the_command_line_prunes_by_the_decision_file(self):
        self.gitea.hold("0.1.0-1", "0.7.0-1")
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(("PACKAGES_", "GITEA_", "GITHUB_"))}
        env.update(PACKAGES_OWNER=PACKAGES_OWNER, PACKAGES_TOKEN=PACKAGES_TOKEN,
                   GITEA_URL=self.gitea.url)
        with tempfile.TemporaryDirectory() as work:
            path = pathlib.Path(work) / "keep.json"
            path.write_text(json.dumps(decision("v0.7.0", ["v0.7.0"], ["v0.1.0"])))

            def run(*args):
                return subprocess.run([sys.executable, str(SCRIPT), *args], env=env,
                                      capture_output=True, text=True, timeout=60)

            dry = run("--prune", str(path), "--dry-run")
            self.assertEqual(dry.returncode, 0, dry.stderr)
            self.assertEqual(self.gitea.unlisted(), [])
            done = run("--prune", str(path))
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn("deleted 0.1.0-1.", done.stdout)
            self.assertNotIn(PACKAGES_TOKEN, done.stdout + done.stderr)
            self.assertEqual(self.gitea.held(), ["0.7.0-1"])
            path.write_text(json.dumps(decision("v0.7.0", ["v0.7.0"], ["v0.7.0"])))
            refused = run("--prune", str(path))
            self.assertEqual(refused.returncode, 1)
            self.assertIn("error: the registry was not pruned:", refused.stderr)
            self.assertIn("prunes v0.7.0, the release it was made for", refused.stderr)
            wrong = run("--file", str(path), "--dry-run")
            self.assertEqual(wrong.returncode, 2)
            self.assertIn("--dry-run goes with --prune", wrong.stderr)
        self.assertEqual(self.gitea.held(), ["0.7.0-1"])


class Settings(unittest.TestCase):
    ENV = {"PACKAGES_OWNER": "pkgs", "PACKAGES_TOKEN": "t",
           "GITHUB_SERVER_URL": "https://git.example.org/"}

    def test_the_registry_is_the_owner_s_on_the_server_actions_names(self):
        self.assertEqual(settings(self.ENV), ("https://git.example.org", "pkgs", "t"))
        self.assertEqual(Registry(*settings(self.ENV)).base,
                         "https://git.example.org/api/packages/pkgs/arch/pkgs")
        self.assertEqual(settings(dict(self.ENV, GITEA_URL="http://other"))[0], "http://other")

    def test_a_missing_setting_is_named_with_where_to_set_it(self):
        for name, words in (("PACKAGES_OWNER", "Variables, the name of the private organization"),
                            ("PACKAGES_TOKEN", "Secrets, a token with the package: Read and "
                                               "Write scope")):
            for value in (None, "", "  "):
                env = dict(self.ENV)
                if value is None:
                    del env[name]
                else:
                    env[name] = value
                with self.assertRaises(GiteaError) as raised:
                    settings(env)
                self.assertIn(f"{name} is not set: in Gitea, the git-helper-rs repository's Settings, "
                              "Actions", str(raised.exception))
                self.assertIn(words, str(raised.exception))

    def test_an_owner_that_is_not_a_gitea_name_is_refused(self):
        for owner in ("pkgs/../x", "-pkgs", "pkgs org", "pkgs?x=1"):
            with self.assertRaisesRegex(GiteaError, "not a Gitea organization's name"):
                settings(dict(self.ENV, PACKAGES_OWNER=owner))

    def test_no_server_is_named(self):
        env = {k: v for k, v in self.ENV.items() if k != "GITHUB_SERVER_URL"}
        with self.assertRaisesRegex(GiteaError, "set GITEA_URL"):
            settings(env)


class Script(unittest.TestCase):
    def test_it_fails_plainly_naming_what_is_missing(self):
        with tempfile.TemporaryDirectory() as work:
            package = pathlib.Path(work) / NAME
            package.write_bytes(b"x")
            # This environment with none of the settings, whatever the one running the tests has.
            env = {k: v for k, v in os.environ.items()
                   if not k.startswith("PACKAGES_") and k not in ("GITEA_URL", "GITHUB_SERVER_URL")}
            run = subprocess.run([sys.executable, str(SCRIPT), "--file", str(package)],
                                 env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(run.returncode, 1)
            self.assertIn("error: the pacman package did not go to the registry: PACKAGES_OWNER "
                          "is not set", run.stderr)
            run = subprocess.run([sys.executable, str(SCRIPT), "--file", f"{work}/none.pkg.tar.gz"],
                                 capture_output=True, text=True, timeout=60)
            self.assertEqual(run.returncode, 1)
            self.assertIn("is not there: scripts/arch-package writes it.", run.stderr)


if __name__ == "__main__":
    unittest.main()
