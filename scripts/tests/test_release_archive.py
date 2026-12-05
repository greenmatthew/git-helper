#!/usr/bin/env python3
"""git-helper's Windows archive (task 0003; scripts/release-archive):
git-helper-X.Y.Z-x86_64-pc-windows-gnu.zip holding git-helper.exe, LICENSE.txt and the crates'
notices at its root, each dated the commit's time with its Unix mode, so a rerun makes the same
bytes; an exe that is not x86-64 Windows, missing notices or a missing LICENSE refused; and
`--check` naming what this machine lacks to cross-build.

On a stand-in executable (a PE header for AMD64) and stand-in notices: the cross-build itself
needs MinGW-w64, which the gate does not ask for, and is the release job's and `just package`'s.

Run by the gate (scripts/check.sh): python3 -B -m unittest discover -s scripts/tests
"""

import importlib.machinery
import importlib.util
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
SCRIPT = HERE.parent / "release-archive"


def load_script():
    """scripts/release-archive as a module: it has no .py, so it is loaded by path, once."""
    if "release_archive" in sys.modules:
        return sys.modules["release_archive"]
    loader = importlib.machinery.SourceFileLoader("release_archive", str(SCRIPT))
    spec = importlib.util.spec_from_loader("release_archive", loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules["release_archive"] = module
    loader.exec_module(module)
    return module


release_archive = load_script()

MTIME = 1_762_650_000  # 2025-11-09 01:00:00 UTC
NOTICES = b"Third-party notices for git-helper, built for x86_64-pc-windows-gnu\n"
CARGO = '[package]\nname = "git-helper"\nversion = "{version}"\nedition = "2024"\n'


def pe(machine=0x8664):
    """The first bytes of a Windows executable for MACHINE (0x8664 is x86-64): the DOS header
    pointing at the PE signature, then the machine, then enough to be a file worth packing."""
    head = bytearray(0x80)
    head[:2] = b"MZ"
    head[0x3C:0x40] = (0x80).to_bytes(4, "little")
    return bytes(head) + b"PE\0\0" + machine.to_bytes(2, "little") + bytes(range(256)) * 200


def stand_ins(directory: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path]:
    """A stand-in git-helper.exe and notices in DIRECTORY, for the script's --exe and --notices."""
    exe = directory / "git-helper.exe"
    exe.write_bytes(pe())
    notices = directory / "notices.txt"
    notices.write_bytes(NOTICES)
    return exe, notices


class Archive(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.dir = pathlib.Path(work.name)
        self.root = self.dir / "repo"
        self.root.mkdir()
        (self.root / "Cargo.toml").write_text(CARGO.format(version="0.4.0"))
        (self.root / "LICENSE").write_text("MIT License\n")
        self.exe = self.dir / "git-helper.exe"
        self.exe.write_bytes(pe())

    def make(self, out="out", mtime=MTIME, notices=NOTICES):
        return release_archive.make(self.exe, self.dir / out, mtime, notices, root=self.root)

    def test_it_is_named_for_the_version_and_the_target(self):
        made = self.make()
        self.assertEqual(made.name, "git-helper-0.4.0-x86_64-pc-windows-gnu.zip")
        self.assertEqual(made.name, release_archive.file_name("0.4.0"))

    def test_the_exe_its_license_and_the_notices_at_its_root(self):
        with zipfile.ZipFile(self.make()) as archive:
            self.assertEqual(archive.namelist(),
                             ["git-helper.exe", "LICENSE.txt", "THIRD-PARTY-NOTICES.txt"])
            self.assertEqual(archive.read("git-helper.exe"), self.exe.read_bytes())
            self.assertEqual(archive.read("LICENSE.txt"), b"MIT License\n")
            self.assertEqual(archive.read("THIRD-PARTY-NOTICES.txt"), NOTICES)
            self.assertIsNone(archive.testzip())

    def test_each_entry_deflated_dated_the_commit_s_time_with_its_mode(self):
        with zipfile.ZipFile(self.make()) as archive:
            for info in archive.infolist():
                self.assertEqual(info.compress_type, zipfile.ZIP_DEFLATED, info.filename)
                self.assertEqual(info.date_time, time.gmtime(MTIME)[:6], info.filename)
                mode = info.external_attr >> 16
                self.assertEqual(mode, 0o100755 if info.filename.endswith(".exe") else 0o100644,
                                 info.filename)

    def test_a_rerun_makes_the_same_bytes(self):
        first = self.make("a").read_bytes()
        self.exe.touch()
        (self.root / "LICENSE").touch()
        self.assertEqual(self.make("b").read_bytes(), first)

    def test_a_foreign_exe_a_missing_file_or_empty_notices_is_named(self):
        for data, what in [(pe(machine=0xAA64), "arm64"), (b"\x7fELF" + bytes(200), "Linux"),
                           (b"MZ" + bytes(20), "truncated")]:
            with self.subTest(what=what):
                self.exe.write_bytes(data)
                with self.assertRaisesRegex(ValueError, "is not an x86-64 Windows executable"):
                    self.make()
        self.exe.unlink()
        with self.assertRaisesRegex(FileNotFoundError, "git-helper.exe is not there: cargo build "
                                                       "--release --target x86_64-pc-windows-gnu"):
            self.make()
        self.exe.write_bytes(pe())
        with self.assertRaisesRegex(ValueError, "the notices are empty"):
            self.make(notices=b"\n")
        (self.root / "LICENSE").unlink()
        with self.assertRaisesRegex(FileNotFoundError, "LICENSE is not there"):
            self.make()


class Script(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.dir = pathlib.Path(work.name)

    def run_script(self, *args, env=None):
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True,
                              text=True, timeout=60, env=env)

    def test_it_packs_a_build_and_prints_the_archive_and_its_sha256(self):
        exe, notices = stand_ins(self.dir)
        out = self.dir / "dist"
        run = self.run_script("--exe", str(exe), "--notices", str(notices), "--mtime", str(MTIME),
                              "--out", str(out))
        self.assertEqual(run.returncode, 0, run.stderr)
        [made] = out.iterdir()
        self.assertRegex(made.name, r"\Agit-helper-\d+\.\d+\.\d+-x86_64-pc-windows-gnu\.zip\Z")
        self.assertIn(f"{made}: {made.stat().st_size:,} bytes, SHA-256 ", run.stdout)

    def test_check_names_what_is_missing_and_passes_with_an_exe_given(self):
        # A PATH with python and nothing else: no rustup, no MinGW-w64 linker.
        bare = self.dir / "bin"
        bare.mkdir()
        (bare / "python3").symlink_to(sys.executable)
        env = dict(os.environ, PATH=str(bare))
        run = self.run_script("--check", env=env)
        self.assertEqual(run.returncode, 1)
        self.assertIn("missing: MinGW-w64's linker, x86_64-w64-mingw32-gcc: sudo pacman -S "
                      "mingw-w64-gcc on Arch, apt-get install gcc-mingw-w64-x86-64 on Debian",
                      run.stderr)
        exe, _ = stand_ins(self.dir)
        run = self.run_script("--check", "--exe", str(exe), env=env)
        self.assertEqual(run.returncode, 0, run.stderr)


if __name__ == "__main__":
    unittest.main()
