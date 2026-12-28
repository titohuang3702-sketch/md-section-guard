import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from guard import Conflict, merge, commit, lock, load


class GuardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "note.md"
        self.before = b"\xef\xbb\xbf# Notes\r\n"
        self.start = (
            merge(self.before, "news", "Monday", create=True) + b"\r\nMy edits.\r\n"
        )
        self.file.write_bytes(self.start)

    def test_preservation(self):
        data = merge(self.start, "news", "中文\nTuesday")
        self.assertTrue(data.startswith(self.before))
        self.assertIn(b"\r\nTuesday\r\n", data)
        self.assertTrue(data.endswith(b"My edits.\r\n"))
        self.assertEqual(merge(data, "news", "中文\nTuesday"), data)

    def test_edit(self):
        with self.assertRaises(Conflict):
            merge(self.start.replace(b"Monday", b"Friday"), "news", "Tuesday")

    def test_damaged_markers(self):
        for data in [
            self.start + self.start,
            self.start.replace(b"/guard:", b"/g:"),
            self.before,
        ]:
            with self.assertRaises(Conflict):
                merge(data, "news", "new")

    def test_two_sections(self):
        a = merge(self.start, "other", "private", create=True)
        self.assertIn(b"private", merge(a, "news", "today"))

    def test_reject_reserved(self):
        for val in [" ", "<!-- guard:test -->"]:
            with self.assertRaises(ValueError):
                merge(self.start, "news", val)

    def test_backup(self):
        backup = commit(self.file, self.start, b"Updated")
        self.assertEqual(backup.read_bytes(), self.start)
        self.assertIsNone(commit(self.file, b"Updated", b"Updated"))
        commit(self.file, b"Updated", backup.read_bytes())
        self.assertEqual(load(self.file), self.start)

    def test_failure_keeps_original(self):
        with patch("guard.os.replace", side_effect=OSError("simulated")):
            with self.assertRaises(OSError):
                commit(self.file, self.start, b"Updated")
        self.assertEqual(load(self.file), self.start)

    def test_locked(self):
        with lock(self.file):
            with self.assertRaises(Conflict):
                commit(self.file, self.start, b"Updated")
        with self.assertRaises(Conflict):
            commit(self.file, b"stale", b"Updated")

    def test_symlink(self):
        link = self.file.with_name("alias.md")
        try:
            link.symlink_to(self.file)
        except OSError:
            self.skipTest("Symlinks unavailable")
        with self.assertRaises(Conflict):
            load(link)

    def test_cli_preview_update_conflict_restore(self):
        import sys
        import subprocess

        def cli(*args, status=0):
            p = subprocess.run(
                [
                    sys.executable,
                    Path(__file__).resolve().parents[1] / "guard.py",
                    self.file,
                    *args,
                ],
                capture_output=True,
            )
            self.assertEqual(p.returncode, status, p.stderr)
            return p.stdout

        fragment = self.file.with_name("weekly.md")
        fragment.write_text("Tuesday", encoding="utf-8")
        update = ["--section", "news", "--from", fragment]
        self.assertIn(b"Preview only", cli(*update))
        self.assertEqual(self.file.read_bytes(), self.start)
        cli(*update, "--write")
        updated = self.file.read_bytes()
        self.assertIn(b"Tuesday", updated)
        (backup,) = self.file.parent.glob(".note.md.guard-*.bak")
        self.assertEqual(backup.read_bytes(), self.start)
        manual = updated.replace(b"Tuesday", b"Wednesday")
        self.file.write_bytes(manual)
        cli(*update, "--write", status=2)
        self.assertIn(b"Preview only", cli("--restore", backup))
        self.assertEqual(self.file.read_bytes(), manual)
        cli("--restore", backup, "--write")
        self.assertEqual(self.file.read_bytes(), self.start)
        copies = [p.read_bytes() for p in self.file.parent.glob(".note.md.guard-*.bak")]
        self.assertCountEqual(copies, [self.start, manual])

    def test_hard_link(self):
        link = self.file.with_name("other.md")
        try:
            link.hardlink_to(self.file)
        except OSError:
            self.skipTest("Hard links unavailable")
        with self.assertRaises(Conflict):
            commit(self.file, self.start, b"changed")
        self.assertEqual(link.read_bytes(), self.start)
