#!/usr/bin/env python3
"""git-helper on Windows from WSL (task 0003; scripts/install-windows): the exe copied to
%LOCALAPPDATA%\\Programs\\git-helper, whether that folder is on the user's PATH said, an old copy
from `cargo install` named, --uninstall deleting it, a machine that is not WSL refused, and one
that cannot cross-build refused before anything is copied.

Against stand-ins for what WSL offers (cmd.exe, powershell.exe and wslpath on PATH, a folder for
the C: drive), in a throwaway copy of the scripts, so nothing here needs WSL or Windows; the
cross-build itself is the release job's and is not run (scripts/release-archive's own test packs
a stand-in).

Run by the gate (scripts/check.sh): python3 -B -m unittest discover -s scripts/tests
"""

import os
import pathlib
import shutil
import subprocess
import tempfile
import textwrap
import unittest

HERE = pathlib.Path(__file__).resolve().parent
SCRIPTS = HERE.parent

# The stand-ins, each a small Python program: Windows' answers, as WSL interop gives them, with
# CRLF line endings.
CMD = """\
#!/usr/bin/env python3
import os, sys
name = sys.argv[-1].removeprefix("echo %").removesuffix("%")
known = {"LOCALAPPDATA": "C:\\\\Users\\\\me\\\\AppData\\\\Local", "USERPROFILE": "C:\\\\Users\\\\me"}
sys.stdout.write(known.get(name, f"%{name}%") + "\\r\\n")
"""
POWERSHELL = """\
#!/usr/bin/env python3
import os, sys
sys.stdout.write(os.environ.get("FAKE_USER_PATH", "") + "\\r\\n")
"""
WSLPATH = """\
#!/usr/bin/env python3
import os, sys
drive = os.environ["FAKE_DRIVE"]
how, path = sys.argv[1], sys.argv[2]
if how == "-u":
    print(drive + "/" + path.removeprefix("C:\\\\").replace("\\\\", "/"))
else:
    print("C:\\\\" + os.path.relpath(path, drive).replace("/", "\\\\"))
"""
# The stand-in for scripts/release-archive: --check fails when FAKE_NO_MINGW is set.
ARCHIVE = """\
#!/usr/bin/env bash
if [ "$1" = --check ] && [ -n "${FAKE_NO_MINGW:-}" ]; then
    echo "missing: MinGW-w64's linker, x86_64-w64-mingw32-gcc (the test's stand-in)" >&2
    exit 1
fi
echo "the stand-in release-archive was asked to build: $*" >&2
exit 1
"""

PROGRAMS = r"C:\Users\me\AppData\Local\Programs\git-helper"


class InstallWindows(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.dir = pathlib.Path(work.name)
        repo = self.dir / "repo"
        (repo / "scripts" / "lib").mkdir(parents=True)
        for name in ("install-windows", "version"):
            shutil.copy2(SCRIPTS / name, repo / "scripts" / name)
        shutil.copy2(SCRIPTS / "lib" / "wsl.sh", repo / "scripts" / "lib" / "wsl.sh")
        (repo / "scripts" / "release-archive").write_text(ARCHIVE)
        (repo / "scripts" / "release-archive").chmod(0o755)
        (repo / "Cargo.toml").write_text('[package]\nname = "git-helper"\nversion = "0.3.0"\n')
        self.script = repo / "scripts" / "install-windows"
        bin_dir = self.dir / "bin"
        bin_dir.mkdir()
        for name, text in (("cmd.exe", CMD), ("powershell.exe", POWERSHELL),
                           ("wslpath", WSLPATH)):
            (bin_dir / name).write_text(textwrap.dedent(text))
            (bin_dir / name).chmod(0o755)
        self.drive = self.dir / "c"
        (self.drive / "Users" / "me" / "AppData" / "Local").mkdir(parents=True)
        self.exe = self.dir / "git-helper.exe"
        self.exe.write_bytes(b"MZ a stand-in")
        self.installed = self.drive / "Users/me/AppData/Local/Programs/git-helper/git-helper.exe"
        self.env = dict(os.environ, PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
                        WSL_DISTRO_NAME="Arch", WSL_WINDOWS_CWD=str(self.drive),
                        FAKE_DRIVE=str(self.drive),
                        FAKE_USER_PATH=r"C:\Users\me\.cargo\bin;C:\Windows")

    def run_script(self, *args, **env):
        merged = dict(self.env, **env)
        for name, value in env.items():
            if value is None:
                del merged[name]
        return subprocess.run(["bash", str(self.script), *args], env=merged, capture_output=True,
                              text=True, timeout=60)

    def test_it_copies_the_exe_where_windows_keeps_a_user_s_programs(self):
        run = self.run_script("--exe", str(self.exe))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.installed.read_bytes(), self.exe.read_bytes())
        self.assertIn(f"Installed {PROGRAMS}\\git-helper.exe (0.3.0).", run.stdout)

    def test_a_folder_not_on_path_is_said_with_what_to_do_and_path_is_left_alone(self):
        run = self.run_script("--exe", str(self.exe))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("Its folder is not on your PATH yet", run.stdout)
        self.assertIn("rundll32.exe sysdm.cpl,EditEnvironmentVariables", run.stdout)
        self.assertIn(f"\n    {PROGRAMS}\n", run.stdout)

    def test_a_folder_on_path_in_any_case_or_with_a_trailing_backslash_is_found(self):
        for entry in (PROGRAMS, PROGRAMS.lower() + "\\"):
            with self.subTest(entry=entry):
                run = self.run_script("--exe", str(self.exe),
                                      FAKE_USER_PATH=rf"C:\Windows;{entry};D:\tools")
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertIn("It is on your PATH", run.stdout)
                self.assertNotIn("not on your PATH", run.stdout)

    def test_an_update_replaces_the_copy_there(self):
        self.assertEqual(self.run_script("--exe", str(self.exe)).returncode, 0)
        self.exe.write_bytes(b"MZ a newer stand-in")
        run = self.run_script("--exe", str(self.exe))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(self.installed.read_bytes(), b"MZ a newer stand-in")

    def test_an_old_copy_from_cargo_install_is_named(self):
        old = self.drive / "Users" / "me" / ".cargo" / "bin" / "git-helper.exe"
        old.parent.mkdir(parents=True)
        old.write_bytes(b"MZ old")
        run = self.run_script("--exe", str(self.exe))
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn(r"warning: the git-helper.exe that cargo install put in "
                      r"C:\Users\me\.cargo\bin\git-helper.exe is still", run.stderr)
        self.assertIn("cargo uninstall git-helper", run.stderr)
        self.assertTrue(old.exists())  # named, never deleted

    def test_uninstall_deletes_it_and_a_second_finds_nothing(self):
        self.assertEqual(self.run_script("--exe", str(self.exe)).returncode, 0)
        run = self.run_script("--uninstall")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertFalse(self.installed.exists())
        self.assertFalse(self.installed.parent.exists())
        self.assertIn(f"Deleted {PROGRAMS}\\git-helper.exe.", run.stdout)
        again = self.run_script("--uninstall")
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn("nothing to delete", again.stdout)

    def test_a_machine_that_is_not_wsl_is_refused(self):
        run = self.run_script("--exe", str(self.exe), WSL_DISTRO_NAME=None)
        self.assertEqual(run.returncode, 1)
        self.assertIn("this is not WSL", run.stderr)
        self.assertIn("git-helper-X.Y.Z-x86_64-pc-windows-gnu.zip", run.stderr)
        self.assertFalse(self.installed.exists())

    def test_a_machine_that_cannot_cross_build_is_refused_before_anything_is_copied(self):
        run = self.run_script(FAKE_NO_MINGW="1")
        self.assertEqual(run.returncode, 1)
        self.assertIn("error: git-helper.exe cannot be built here:\nmissing: MinGW-w64's linker",
                      run.stderr)
        self.assertFalse(self.installed.exists())

    def test_an_unknown_argument_is_refused(self):
        run = self.run_script("--uninstal")
        self.assertEqual(run.returncode, 2)
        self.assertIn("scripts/install-windows --uninstall", run.stderr)


if __name__ == "__main__":
    unittest.main()
