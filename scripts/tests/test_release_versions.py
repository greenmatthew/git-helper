"""The keep-files rule, scripts/lib/release_versions.py: which releases keep their files, by
version number alone, so the order release jobs run or finish in never changes what is kept.

Copied whole from Otter (its task 421, which copied it from dnd-near's task 256), with the module
it tests, by ripcord's task 40, from ripcord by insomniac's task 0004 and from insomniac by
git-helper's task 0003; only this paragraph and the gate's line below differ. How git-helper's
release job applies the rule, to its pages' files and its registry's package versions, is tested
by test_release_page.py, test_arch_registry.py and test_release.py.

The user's words: "all patches and the last 3 minor or major... Maybe we should bump it to 5...
Oh and always keep the last majors... so if we went from v1 to v2... keep the very last v1 for
historical reasons. ALso handle non-continuous numbers seemlessly."

Run by the gate (scripts/check.sh): python3 -B -m unittest discover -s scripts/tests
"""

import pathlib
import random
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "lib"))
from release_versions import (  # noqa: E402
    LINES,
    TooOld,
    kept,
    releases_to_prune,
    rule,
    tag_key,
    version_key,
)


def tags(*versions):
    return {f"v{v}" for v in versions}


# The user's example, 2026-10-27.
EXAMPLE = tags("0.12.3", "0.12.2", "0.12.1", "0.12.0", "0.11.1", "0.11.0", "0.10.2", "0.10.1",
               "0.10.0", "0.9.0")


class VersionKeys(unittest.TestCase):
    def test_release_tags_compare_by_number_not_text(self):
        self.assertEqual(tag_key("v0.1.10"), (0, 1, 10))
        self.assertGreater(tag_key("v0.1.10"), tag_key("v0.1.9"))
        self.assertGreater(tag_key("v0.10.0"), tag_key("v0.9.99"))
        self.assertGreater(tag_key("v1.0.0"), tag_key("v0.999.999"))
        self.assertEqual(version_key("2.3.4"), (2, 3, 4))

    def test_anything_but_a_release_tag_is_not_one(self):
        for name in ["", "0.1.0", "v0.1", "v0.1.0.1", "v01.2.3", "v0.01.0", "v0.1.0-rc1",
                     "v1000.0.0", "latest", "nightly", "V0.1.0", " v0.1.0", "v0.1.0 "]:
            with self.subTest(name=name):
                self.assertIsNone(tag_key(name))
        self.assertIsNone(version_key(None))
        self.assertIsNone(version_key("v0.1.0"))


class TheRule(unittest.TestCase):
    def test_the_user_s_example(self):
        # Five lines: 0.12 the newest, then 0.11, 0.10 and 0.9, all four inside the window.
        self.assertEqual(LINES, 5)
        self.assertEqual(kept(EXAMPLE), tags("0.12.3", "0.12.2", "0.12.1", "0.12.0", "0.11.1",
                                             "0.10.2", "0.9.0"))
        self.assertEqual(releases_to_prune(EXAMPLE, "v0.12.3"),
                         ["v0.11.0", "v0.10.1", "v0.10.0"])

    def test_the_window_counts_lines(self):
        self.assertEqual(kept(EXAMPLE, lines=3), kept(EXAMPLE))  # the user's first count, 3
        self.assertEqual(kept(EXAMPLE, lines=2), tags("0.12.3", "0.12.2", "0.12.1", "0.12.0",
                                                      "0.11.1", "0.10.2"))
        self.assertEqual(kept(EXAMPLE, lines=0), tags("0.12.3", "0.12.2", "0.12.1", "0.12.0"))

    def test_a_line_never_tagged_is_not_counted(self):
        # 0.9 then 0.11: 0.10 does not exist, so the five lines before 0.11 reach back to 0.5.
        existing = tags("0.4.0", "0.5.0", "0.5.1", "0.6.0", "0.7.0", "0.8.0", "0.9.0", "0.9.1",
                        "0.11.0")
        self.assertEqual(kept(existing), tags("0.11.0", "0.9.1", "0.8.0", "0.7.0", "0.6.0",
                                              "0.5.1"))
        self.assertEqual(releases_to_prune(existing, "v0.11.0"), ["v0.9.0", "v0.5.0", "v0.4.0"])

    def test_the_last_of_an_older_major_is_kept_forever(self):
        existing = (tags(*[f"0.{m}.{p}" for m in range(4) for p in range(3)])
                    | tags(*[f"1.{m}.{p}" for m in range(8) for p in range(3)])
                    | tags(*[f"2.{m}.0" for m in range(13)]) | tags("2.12.1"))
        keep = kept(existing)
        self.assertEqual(keep, tags("2.12.1", "2.12.0", "2.11.0", "2.10.0", "2.9.0", "2.8.0",
                                    "2.7.0", "1.7.2", "0.3.2"))
        # Many later minors and patches change nothing for v1's last and v0's last.
        more = existing | tags(*[f"2.{m}.{p}" for m in range(13, 40) for p in range(4)])
        self.assertTrue(tags("1.7.2", "0.3.2") <= kept(more))
        self.assertNotIn("v1.7.1", kept(more))
        self.assertNotIn("v1.0.0", kept(more))

    def test_the_window_crosses_into_the_major_before(self):
        existing = tags("1.7.0", "1.8.0", "1.8.1", "1.9.0", "2.0.0")
        self.assertEqual(kept(existing, lines=2), tags("2.0.0", "1.9.0", "1.8.1"))
        self.assertEqual(kept(existing, lines=0), tags("2.0.0", "1.9.0"))  # v1's last

    def test_while_a_major_is_the_newest_its_old_lines_go_by_the_window(self):
        existing = tags(*[f"0.{m}.0" for m in range(1, 13)])
        self.assertEqual(kept(existing), tags("0.12.0", "0.11.0", "0.10.0", "0.9.0", "0.8.0",
                                              "0.7.0"))
        self.assertIn("v0.12.0", kept(existing | tags("1.0.0")))  # the last v0, once v1 is out

    def test_names_that_are_not_versions_are_never_counted_or_pruned(self):
        existing = EXAMPLE | {"nightly", "latest", "v9.0.0-rc1", "v01.2.3", "", "release-1"}
        self.assertEqual(kept(existing), kept(EXAMPLE))
        self.assertEqual(releases_to_prune(existing, "v0.12.3"), releases_to_prune(EXAMPLE, "v0.12.3"))
        self.assertEqual(kept({"nightly"}), set())

    def test_the_tag_being_released_counts_whether_or_not_it_is_listed(self):
        self.assertEqual(releases_to_prune(EXAMPLE - {"v0.12.3"}, "v0.12.3"),
                         releases_to_prune(EXAMPLE, "v0.12.3"))
        self.assertEqual(releases_to_prune(set(), "v0.1.0"), [])
        # A new line moves the old one into the window: its patches but the last lose theirs.
        self.assertEqual(releases_to_prune(EXAMPLE, "v0.13.0"),
                         ["v0.12.2", "v0.12.1", "v0.12.0", "v0.11.0", "v0.10.1", "v0.10.0"])

    def test_its_inputs_are_checked(self):
        with self.assertRaises(ValueError):
            releases_to_prune([], "0.1.0")
        with self.assertRaises(ValueError):
            kept([], lines=-1)

    def test_the_rule_in_words(self):
        self.assertEqual(rule(), "files stay on every release of the newest minor version, on "
                         "the newest release of each of the 5 minor versions before it, and on "
                         "the last release of every older major version")


class APatchToAnOldLine(unittest.TestCase):
    def test_inside_the_window_it_is_released_and_its_line_s_older_patch_goes(self):
        stale = releases_to_prune(EXAMPLE, "v0.10.3")
        self.assertIn("v0.10.3", kept(EXAMPLE | {"v0.10.3"}))
        self.assertEqual(stale, ["v0.11.0", "v0.10.2", "v0.10.1", "v0.10.0"])

    def test_outside_the_window_it_is_refused(self):
        existing = tags(*[f"0.{m}.0" for m in range(1, 13)])
        with self.assertRaises(TooOld) as refused:
            releases_to_prune(existing, "v0.5.1")
        self.assertEqual(str(refused.exception), (
            "v0.5.1 would lose its files at once: its minor version, 0.5, is 7 before the newest, "
            "0.12, past the 5 that keep their newest release's files. The rule: " + rule()
            + ". Nothing was written."))

    def test_an_older_patch_of_a_line_is_refused(self):
        with self.assertRaises(TooOld) as refused:
            releases_to_prune(EXAMPLE - {"v0.10.1"}, "v0.10.1")
        self.assertIn("v0.10.1 would lose its files at once: v0.10.2 is newer in its minor "
                      "version, 0.10.", str(refused.exception))

    def test_a_patch_to_an_old_major_s_last_release_takes_its_place(self):
        existing = tags("1.7.1", "1.7.2", "2.0.0", "2.1.0")
        self.assertEqual(releases_to_prune(existing, "v1.7.3", lines=1), ["v1.7.2", "v1.7.1"])
        with self.assertRaises(TooOld):
            releases_to_prune(existing, "v1.6.9", lines=1)


class TheOrderNeverMatters(unittest.TestCase):
    def test_any_order_listed_gives_one_answer(self):
        everything = sorted(EXAMPLE | tags("1.0.0", "1.0.1", "1.1.0", "2.0.0"), key=tag_key)
        want = kept(everything)
        rng = random.Random(256)
        for _ in range(100):
            order = list(everything)
            rng.shuffle(order)
            self.assertEqual(kept(order), want)
            self.assertEqual(releases_to_prune(order, "v2.0.0"), releases_to_prune(everything, "v2.0.0"))

    def test_jobs_in_any_order_never_delete_what_is_kept(self):
        # Every tag pushed, one push at a time, each push starting its release job, the jobs
        # running and finishing in any order after their pushes. A job counts every tag pushed
        # by then, as `git ls-remote` shows them, and the pages there are: it is refused when its
        # own tag would lose its files at once, and otherwise deletes the files the rule says.
        # No job ever deletes the files of a release the whole set keeps, every such release is
        # made, and the next job that knows every tag (here the newest's, run again) leaves the
        # files on exactly the kept set: before it, a job that knew fewer tags may have left
        # files a later one would delete, never the other way round.
        versions = ([f"0.{m}.{p}" for m in range(1, 9) for p in range(3)] + ["0.10.0", "0.10.1"]
                    + [f"1.{m}.{p}" for m in range(4) for p in range(2)] + ["2.0.0", "2.1.0"])
        everything = tags(*versions)
        want = kept(everything)
        rng = random.Random(19)
        for _ in range(60):
            pushes = list(everything)
            rng.shuffle(pushes)
            pushed, waiting, files, pages = set(), [], set(), set()
            while pushes or waiting:
                if pushes and (not waiting or rng.random() < 0.5):
                    tag = pushes.pop()
                    pushed.add(tag)
                    waiting.append(tag)
                    continue
                tag = waiting.pop(rng.randrange(len(waiting)))
                try:
                    stale = releases_to_prune(pushed | pages, tag)
                except TooOld:
                    self.assertNotIn(tag, want)
                    continue
                pages.add(tag)
                files.add(tag)
                files.difference_update(stale)
                self.assertEqual(set(stale) & want, set())
            self.assertTrue(want <= files)
            newest = max(everything, key=tag_key)
            files.difference_update(releases_to_prune(pushed | pages, newest))
            self.assertEqual(files, want)


if __name__ == "__main__":
    unittest.main()
