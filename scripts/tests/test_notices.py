#!/usr/bin/env python3
"""The notices of the crates compiled into git-helper (task 0003; scripts/notices): which crates
are in the binary (normal dependencies, never a build dependency or a proc-macro crate, nor what
only those reach), each licence text once after the crates that ship it, and a crate that ships
none refused. On stand-in metadata, and on this checkout's own Cargo.lock for the Linux and the
Windows build, which is what the package and the archive carry.

Run by the gate (scripts/check.sh): python3 -B -m unittest discover -s scripts/tests
"""

import importlib.machinery
import importlib.util
import pathlib
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
SCRIPT = HERE.parent / "notices"


def load_script():
    """scripts/notices as a module: it has no .py, so it is loaded by path, once."""
    if "notices" in sys.modules:
        return sys.modules["notices"]
    loader = importlib.machinery.SourceFileLoader("notices", str(SCRIPT))
    spec = importlib.util.spec_from_loader("notices", loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules["notices"] = module  # dataclasses look their module up here
    loader.exec_module(module)
    return module


notices = load_script()

LINUX, WINDOWS = notices.TARGETS
# The crates in the binary on every target, and on Windows alone, at Cargo.lock's versions.
EVERYWHERE = {"anstream", "anstyle", "anstyle-parse", "anstyle-query", "clap", "clap_builder",
              "clap_lex", "colorchoice", "is_terminal_polyfill", "strsim", "utf8parse"}
WINDOWS_ONLY = {"anstyle-wincon", "once_cell", "windows-sys", "windows-targets",
                "windows_x86_64_gnu"}
# Crates that run in the compiler, never in the binary.
COMPILER_ONLY = {"clap_derive", "heck", "proc-macro2", "quote", "syn", "unicode-ident"}

MIT = "MIT License\n\nCopyright (c) Someone\n\nPermission is hereby granted..."


class StandIn:
    """cargo metadata's shape for a few packages, each with its folder holding its files."""

    def __init__(self, folder: pathlib.Path):
        self.folder = folder
        self.packages, self.nodes = [], []

    def add(self, name, files=None, deps=(), proc_macro=False, license="MIT", license_file=None):
        """A package NAME 1.0.0 with FILES ({name: text}) at its root, depending on DEPS, each a
        name or (name, kind)."""
        root = self.folder / name
        root.mkdir()
        (root / "Cargo.toml").write_text(f'[package]\nname = "{name}"\n')
        for file_name, text in (files if files is not None else {"LICENSE-MIT": MIT}).items():
            (root / file_name).write_bytes(text.encode() if isinstance(text, str) else text)
        self.packages.append({
            "id": f"{name} 1.0.0", "name": name, "version": "1.0.0", "license": license,
            "license_file": license_file, "repository": f"https://example.com/{name}",
            "manifest_path": str(root / "Cargo.toml"),
            "targets": [{"kind": ["proc-macro"] if proc_macro else ["lib"]}],
        })
        self.nodes.append({"id": f"{name} 1.0.0", "deps": [
            {"pkg": f"{dep} 1.0.0", "dep_kinds": [{"kind": kind, "target": None}]}
            for dep, kind in ((d, None) if isinstance(d, str) else d for d in deps)]})

    def metadata(self, root="git-helper"):
        return {"packages": self.packages,
                "resolve": {"root": f"{root} 1.0.0", "nodes": self.nodes}}


class Chosen(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.meta = StandIn(pathlib.Path(work.name))

    def names(self):
        return [c.name for c in notices.crates(self.meta.metadata())]

    def test_normal_dependencies_and_theirs_but_not_build_dependencies_or_proc_macros(self):
        add = self.meta.add
        add("git-helper", deps=["clap", ("cc", "build"), ("pretty", "dev")])
        add("clap", deps=["clap_builder", "clap_derive"])
        add("clap_builder", deps=["strsim"])
        add("strsim")
        add("clap_derive", deps=["syn", "strsim"], proc_macro=True)
        add("syn")
        add("cc")
        add("pretty")
        # strsim is reached through clap_builder as well as the proc-macro, so it is listed once.
        self.assertEqual(self.names(), ["clap", "clap_builder", "strsim"])

    def test_each_text_once_after_the_crates_that_ship_it(self):
        add = self.meta.add
        add("git-helper", deps=["b", "a", "c"])
        add("a", files={"LICENSE-MIT": MIT, "LICENSE-APACHE": "Apache License 2.0\r\n\r\n"})
        add("b", files={"LICENSE-MIT": MIT + "\n\n", "LICENSE-APACHE": "Apache License 2.0"})
        add("c", files={"COPYING": "Unlicense", "README.md": "not a licence"})
        text = notices.render("0.3.0", LINUX, notices.crates(self.meta.metadata()))
        self.assertTrue(text.startswith(
            f"Third-party notices for git-helper 0.3.0, built for {LINUX}\n\n"))
        # Sorted by name; each with its licence and repository.
        listed = [line for line in text.splitlines() if line.startswith("  ")]
        self.assertEqual([line.split()[0] for line in listed], ["a", "b", "c"])
        self.assertIn("  a 1.0.0  MIT  https://example.com/a", listed)
        # Line endings and trailing blank lines do not make two texts of one.
        self.assertEqual(text.count("Apache License 2.0"), 1)
        self.assertEqual(text.count("Permission is hereby granted"), 1)
        self.assertIn("LICENSE-APACHE of a 1.0.0; LICENSE-APACHE of b 1.0.0\n", text)
        self.assertIn("LICENSE-MIT of a 1.0.0; LICENSE-MIT of b 1.0.0\n", text)
        self.assertIn("COPYING of c 1.0.0\n", text)
        self.assertNotIn("not a licence", text)
        self.assertNotIn("\r", text)

    def test_a_licence_file_cargo_toml_names_is_read(self):
        self.meta.add("git-helper", deps=["a"])
        self.meta.add("a", files={"TERMS.txt": "Terms"}, license_file="TERMS.txt")
        [crate] = notices.crates(self.meta.metadata())
        self.assertEqual(crate.texts, (("TERMS.txt", "Terms"),))

    def test_a_crate_that_ships_no_licence_or_names_none_is_refused(self):
        self.meta.add("git-helper", deps=["a"])
        self.meta.add("a", files={"README.md": "hello"})
        with self.assertRaisesRegex(ValueError, "a 1.0.0 ships no licence file"):
            notices.crates(self.meta.metadata())
        self.meta.packages[1]["license"] = None
        (self.meta.folder / "a" / "LICENSE").write_text(MIT)
        with self.assertRaisesRegex(ValueError, "a 1.0.0's Cargo.toml names no licence"):
            notices.crates(self.meta.metadata())


class ThisCheckout(unittest.TestCase):
    """This checkout's Cargo.lock, for the two builds the release makes."""

    def test_the_linux_build_s_crates(self):
        found = notices.metadata(LINUX)
        names = {c.name for c in notices.crates(found)}
        self.assertEqual(names, EVERYWHERE)

    def test_the_windows_build_s_crates(self):
        found = notices.metadata(WINDOWS)
        names = {c.name for c in notices.crates(found)}
        self.assertEqual(names, EVERYWHERE | WINDOWS_ONLY)
        self.assertFalse(names & COMPILER_ONLY)

    def test_every_crate_s_licence_is_there_and_the_same_every_time(self):
        for target in notices.TARGETS:
            with self.subTest(target=target):
                text = notices.notices(target)
                self.assertEqual(text, notices.notices(target))
                self.assertIn(f"built for {target}\n", text)
                self.assertIn("Apache License", text)
                self.assertIn("Permission is hereby granted", text)
                for name in COMPILER_ONLY:
                    self.assertNotIn(f"\n  {name} ", text)

    def test_the_script_writes_them_and_refuses_another_target(self):
        with tempfile.TemporaryDirectory() as work:
            out = pathlib.Path(work) / "THIRD-PARTY-NOTICES.txt"
            run = subprocess.run([sys.executable, str(SCRIPT), "--target", LINUX, "--out",
                                  str(out)], capture_output=True, text=True, timeout=120)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(out.read_text(), notices.notices(LINUX))
        run = subprocess.run([sys.executable, str(SCRIPT), "--target", "aarch64-apple-darwin"],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 2)


if __name__ == "__main__":
    unittest.main()
