#!/usr/bin/env python3
"""git-helper's pacman package (task 0003; scripts/arch-package):
git-helper-X.Y.Z-1-x86_64.pkg.tar.gz holding .PKGINFO and .MTREE first, then /usr/bin/git-helper,
its LICENSE and the crates' notices, each folder on the way, all owned by root and dated the
commit's time, so a rerun makes the same bytes. It depends on a git whose push takes a remote
group, and offers git-lfs.

The packing is tested on a stand-in executable and stand-in notices; the description, and the
package of this checkout, on the real debug build (debug_build.py). Copied from insomniac's
scripts/tests/test_arch_package.py (its task 0004), itself droidctl's, overseer's and ripcord's,
less the completions, man page and symlinks git-helper's package does not hold.

Run by the gate (scripts/check.sh): python3 -B -m unittest discover -s scripts/tests
"""

import gzip
import hashlib
import importlib.machinery
import importlib.util
import io
import pathlib
import re
import subprocess
import sys
import tarfile
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent
SCRIPT = HERE.parent / "arch-package"
sys.path.insert(0, str(HERE))
from debug_build import debug_binary  # noqa: E402


def load_script():
    """scripts/arch-package as a module: it has no .py, so it is loaded by path, once."""
    if "arch_package" in sys.modules:
        return sys.modules["arch_package"]
    loader = importlib.machinery.SourceFileLoader("arch_package", str(SCRIPT))
    spec = importlib.util.spec_from_loader("arch_package", loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules["arch_package"] = module  # dataclasses look their module up here
    loader.exec_module(module)
    return module


arch_package = load_script()

MTIME = 1_762_650_000  # 2025-11-09 01:00:00 UTC
NOTICES_TEXT = b"Third-party notices for git-helper, built for x86_64-unknown-linux-gnu\n"

# Gitea's checks of an uploaded package's .PKGINFO (modules/packages/arch/metadata.go).
GITEA_NAME = re.compile(r"\A[a-zA-Z0-9@._+-]+\Z")
GITEA_VERSION = re.compile(r"\A(?:\d:)?[\w.+~]+(?:-[-\w.+~]+)?\Z")

BINARY = "usr/bin/git-helper"
LICENSE = "usr/share/licenses/git-helper/LICENSE"
NOTICES = "usr/share/licenses/git-helper/THIRD-PARTY-NOTICES.txt"
FILES = {BINARY, LICENSE, NOTICES}

CARGO = """\
[package]
name = "git-helper"
version = "{version}"
edition = "2024"
{license}
[dependencies]
clap = {{ version = "4.5.37" }}
"""


def elf(machine=62, filler=b"\0"):
    """The first bytes of a 64-bit little-endian ELF executable for MACHINE (62 is x86-64), and
    enough after them to be a file worth hashing."""
    head = b"\x7fELF" + bytes([2, 1, 1, 0]) + bytes(8) + (3).to_bytes(2, "little")
    return head + machine.to_bytes(2, "little") + filler + bytes(range(256)) * 3000


def pkginfo_fields(text):
    """.PKGINFO as (key, value) pairs, in order, as pacman and Gitea read it."""
    return [tuple(part.strip() for part in line.split("=", 1))
            for line in text.splitlines() if "=" in line and not line.startswith("#")]


def with_folders(paths):
    """PATHS and every folder above one."""
    every = set(paths)
    for path in paths:
        parts = path.split("/")
        every |= {"/".join(parts[:i]) for i in range(1, len(parts))}
    return every


def members(path):
    with tarfile.open(path, "r:gz") as package:
        return {m.name.rstrip("/"): (m, package.extractfile(m).read() if m.isfile() else None)
                for m in package.getmembers()}


def mtree_of(held):
    """{path: {key: value}} of a package's .MTREE, as pacman reads it; and its first line."""
    lines = gzip.decompress(held[".MTREE"][1]).decode().splitlines()
    described = {}
    for line in lines[1:]:
        path, *pairs = line.split(" ")
        described[path] = dict(pair.split("=", 1) for pair in pairs)
    return described, lines[0]


class Package(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.dir = pathlib.Path(work.name)
        self.root = self.dir / "repo"
        self.root.mkdir()
        self.cargo("0.4.0", license="MIT")
        (self.root / "LICENSE").write_text("MIT License\n")
        self.binary = self.dir / "release" / "git-helper"
        self.binary.parent.mkdir()
        self.binary.write_bytes(elf())

    def cargo(self, version, license=None):
        line = f'license = "{license}"\n' if license is not None else ""
        (self.root / "Cargo.toml").write_text(CARGO.format(version=version, license=line))

    def make(self, out="out", mtime=MTIME, notices=NOTICES_TEXT, installed=()):
        return arch_package.make(self.binary, self.dir / out, mtime, notices, root=self.root,
                                 installed=installed)

    def pkginfo(self, path):
        return pkginfo_fields(members(path)[".PKGINFO"][1].decode())

    def test_it_is_named_as_makepkg_names_it_from_the_package_s_version(self):
        made = self.make()
        self.assertEqual(made.name, "git-helper-0.4.0-1-x86_64.pkg.tar.gz")
        self.assertEqual(made.name, arch_package.file_name("0.4.0"))
        self.cargo("0.5.1", license="MIT")
        self.assertEqual(self.make().name, "git-helper-0.5.1-1-x86_64.pkg.tar.gz")

    def test_metadata_first_then_every_path_sorted_with_its_folders(self):
        with tarfile.open(self.make(), "r:gz") as package:
            names = [m.name.rstrip("/") for m in package.getmembers()]
        self.assertEqual(names[:2], [".PKGINFO", ".MTREE"])
        rest = names[2:]
        self.assertEqual(rest, sorted(rest, key=str.encode))
        self.assertEqual(set(rest), with_folders(FILES))

    def test_the_binary_its_license_and_the_notices(self):
        held = members(self.make())
        self.assertEqual({name for name, (m, _) in held.items()
                          if m.isfile() and not name.startswith(".")}, FILES)
        self.assertEqual(held[BINARY][1], self.binary.read_bytes())
        self.assertEqual(held[LICENSE][1], b"MIT License\n")
        self.assertEqual(held[NOTICES][1], NOTICES_TEXT)

    def test_a_file_named_but_missing_or_a_path_held_twice_is_named(self):
        with self.assertRaisesRegex(FileNotFoundError, r"README\.md is not there"):
            self.make(installed=(("README.md", "usr/share/doc/git-helper/README.md", 0o644),))
        (self.root / "README.md").write_text("git-helper\n")
        with self.assertRaisesRegex(ValueError, f"two entries share a path: {BINARY}"):
            self.make(installed=(("README.md", BINARY, 0o755),))
        with self.assertRaisesRegex(ValueError, "is not a path the package can hold"):
            self.make(installed=(("README.md", "usr/share/doc/a readme", 0o644),))

    def test_empty_notices_are_refused(self):
        for notices in (b"", b"\n  \n"):
            with self.subTest(notices=notices):
                with self.assertRaisesRegex(ValueError, "the notices are empty"):
                    self.make(notices=notices)

    def test_each_entry_owned_by_root_dated_the_commit_s_time(self):
        held = members(self.make())
        for name, (member, _) in held.items():
            self.assertEqual((member.uid, member.gid, member.uname, member.gname, member.mtime),
                             (0, 0, "", "", MTIME), name)
            if member.isdir():
                self.assertEqual(member.mode, 0o755, name)
            else:
                self.assertTrue(member.isfile(), name)
                self.assertEqual(member.mode, 0o755 if name == BINARY else 0o644, name)
        self.assertTrue(held["usr/share/licenses/git-helper"][0].isdir())

    def test_pkginfo_says_what_pacman_and_gitea_read(self):
        made = self.make()
        held = members(made)
        fields = self.pkginfo(made)
        keys = [key for key, _ in fields]
        self.assertEqual(keys, ["pkgname", "pkgbase", "xdata", "pkgver", "pkgdesc", "url",
                                "builddate", "packager", "size", "arch", "license",
                                *["depend"] * len(arch_package.DEPENDS), "optdepend"])
        one = dict(fields)
        self.assertEqual((one["pkgname"], one["pkgbase"], one["pkgver"], one["arch"],
                          one["xdata"], one["builddate"], one["license"]),
                         ("git-helper", "git-helper", "0.4.0-1", "x86_64", "pkgtype=pkg",
                          str(MTIME), "MIT"))
        self.assertEqual(one["pkgdesc"], arch_package.DESCRIPTION)
        self.assertRegex(one["pkgname"], GITEA_NAME)
        self.assertRegex(one["pkgver"], GITEA_VERSION)
        installed = sum(len(data) for member, data in held.values()
                        if member.isfile() and not member.name.startswith("."))
        self.assertEqual(int(one["size"]), installed)

    def test_it_depends_on_a_git_that_pushes_to_a_group_and_offers_git_lfs(self):
        fields = self.pkginfo(self.make())
        depends = [value for key, value in fields if key == "depend"]
        # git 2.55.0's release notes: '"git push" learned to take a "remote group" name'.
        self.assertEqual(depends, ["git>=2.55.0", "glibc", "libgcc"])
        self.assertEqual(depends, sorted(depends))
        optdepends = [value for key, value in fields if key == "optdepend"]
        self.assertEqual(len(optdepends), 1)
        self.assertRegex(optdepends[0], r"\Agit-lfs: \S")  # makepkg's "name: why"

    def test_mtree_describes_every_entry_with_its_digests(self):
        held = members(self.make())
        described, first = mtree_of(held)
        self.assertEqual(first, "#mtree")
        self.assertEqual(set(described), {f"./{name}" for name in held if name != ".MTREE"})
        for name, (member, data) in held.items():
            if name == ".MTREE":
                continue
            keys = described[f"./{name}"]
            self.assertEqual((keys["uid"], keys["gid"], keys["time"], keys["mode"]),
                             ("0", "0", f"{MTIME}.0", f"{member.mode:o}"), name)
            if member.isfile():
                self.assertEqual(keys["type"], "file")
                self.assertEqual(keys["size"], str(len(data)))
                self.assertEqual(keys["sha256digest"], hashlib.sha256(data).hexdigest())
                self.assertNotIn("md5digest", keys)  # makepkg 7 asks bsdtar for sha256 alone
            else:
                self.assertEqual(keys["type"], "dir")

    def test_a_rerun_makes_the_same_bytes(self):
        first = self.make("a").read_bytes()
        self.binary.touch()
        (self.root / "LICENSE").touch()
        second = self.make("b").read_bytes()
        self.assertEqual(first, second)
        with gzip.open(io.BytesIO(first)) as unzipped:
            unzipped.read(1)
            self.assertEqual(unzipped.mtime, MTIME)

    def test_no_license_is_claimed_while_cargo_toml_names_none(self):
        self.cargo("0.4.0")
        made = self.make()
        self.assertNotIn("license", [key for key, _ in self.pkginfo(made)])
        self.assertNotIn(LICENSE, members(made))
        self.assertIn(NOTICES, members(made))

    def test_a_license_cargo_toml_names_needs_its_text(self):
        (self.root / "LICENSE").unlink()
        with self.assertRaisesRegex(FileNotFoundError, "LICENSE is not there"):
            self.make()

    def test_a_missing_binary_a_foreign_one_or_a_bad_version_is_named(self):
        self.binary.write_bytes(b"MZ" + bytes(500))  # a Windows build
        with self.assertRaisesRegex(ValueError, "git-helper is not an x86-64 Linux executable"):
            self.make()
        self.binary.write_bytes(elf(machine=183))  # aarch64
        with self.assertRaisesRegex(ValueError, "git-helper is not an x86-64 Linux executable"):
            self.make()
        self.binary.unlink()
        with self.assertRaisesRegex(FileNotFoundError,
                                    "git-helper is not there: cargo build --release"):
            self.make()
        self.binary.write_bytes(elf())
        self.cargo("0.4.0-rc.1", license="MIT")
        with self.assertRaisesRegex(ValueError, "not MAJOR.MINOR.PATCH"):
            self.make()

    def test_what_the_package_holds_is_only_what_exists(self):
        # A file is named in FILES only once it exists, so the package of this checkout can
        # always be built; and this checkout's Cargo.toml names the licence its LICENSE holds.
        for source, _, _ in arch_package.FILES:
            self.assertTrue((ROOT / source).is_file(), source)
        self.assertEqual(arch_package.manifest(ROOT).license, "MIT")
        self.assertIn("MIT License", (ROOT / "LICENSE").read_text())


class RealBuild(unittest.TestCase):
    """The package of this checkout, from the real debug build."""

    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.dir = pathlib.Path(work.name)
        cls.made = arch_package.make(debug_binary(), cls.dir / "out", MTIME, NOTICES_TEXT)
        cls.held = members(cls.made)

    def test_the_description_is_the_help_s_first_line(self):
        help = subprocess.run([str(debug_binary()), "--help"], capture_output=True, text=True,
                              check=True).stdout
        self.assertEqual(help.splitlines()[0], arch_package.DESCRIPTION)

    def test_the_package_holds_the_build_as_it_is(self):
        self.assertEqual(self.held[BINARY][1], debug_binary().read_bytes())
        self.assertEqual(self.held[LICENSE][1], (ROOT / "LICENSE").read_bytes())
        version = arch_package.manifest(ROOT).version
        self.assertEqual(self.made.name, f"git-helper-{version}-1-x86_64.pkg.tar.gz")
        self.assertEqual({name for name, (m, _) in self.held.items()
                          if m.isfile() and not name.startswith(".")},
                         FILES | {path for _, path, _ in arch_package.FILES})

    def test_the_script_packs_a_build_and_prints_the_package_and_its_sha256(self):
        out = self.dir / "cli"
        notices = self.dir / "notices.txt"
        notices.write_bytes(NOTICES_TEXT)
        run = subprocess.run([sys.executable, str(SCRIPT), "--binary", str(debug_binary()),
                              "--notices", str(notices), "--mtime", str(MTIME),
                              "--out", str(out)],
                             capture_output=True, text=True, timeout=120, check=False)
        self.assertEqual(run.returncode, 0, run.stderr)
        made = out / self.made.name
        self.assertEqual(made.read_bytes(), self.made.read_bytes())
        self.assertIn(f"{made}: {made.stat().st_size:,} bytes, "
                      f"SHA-256 {hashlib.sha256(made.read_bytes()).hexdigest()}", run.stdout)
        for args, said in [(["--binary", str(self.dir / "none"), "--notices", str(notices)],
                            "is not there: cargo build --release makes it."),
                           (["--binary", str(debug_binary()), "--notices", str(self.dir / "no")],
                            "is not there: scripts/notices writes it.")]:
            with self.subTest(args=args):
                run = subprocess.run([sys.executable, str(SCRIPT), *args, "--mtime", str(MTIME),
                                      "--out", str(out)],
                                     capture_output=True, text=True, timeout=60, check=False)
                self.assertEqual(run.returncode, 1)
                self.assertIn("error: ", run.stderr)
                self.assertIn(said, run.stderr)


if __name__ == "__main__":
    unittest.main()
