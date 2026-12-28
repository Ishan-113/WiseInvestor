"""Synthetic atomic-journal checks: no Django DB or live market data."""
import errno
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from . import scanner_journal as journal


class ScannerJournalTests(TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "fixture.progress"
        self.path.write_text('{"checked": 0}', encoding="utf8")

    def read(self):
        return json.loads(self.path.read_text(encoding="utf8"))

    def assert_no_owned_temp(self):
        self.assertEqual(list(self.path.parent.glob(f".{self.path.name}.*.tmp")), [])

    def test_transient_permission_failure_preserves_old_then_publishes(self):
        real_replace = os.replace
        attempts = []

        def replace(source, destination):
            attempts.append(source)
            self.assertEqual(self.read(), {"checked": 0})
            self.assertEqual(json.loads(Path(source).read_text(encoding="utf8")),
                             {"checked": 300})
            if len(attempts) == 1:
                raise PermissionError(errno.EACCES, "fixture sharing violation")
            real_replace(source, destination)

        with patch.object(journal.os, "replace", side_effect=replace), patch.object(journal.time, "sleep") as sleep:
            self.assertTrue(journal.write_json(self.path, {"checked": 300}, best_effort=True))
        self.assertEqual(self.read(), {"checked": 300})
        self.assertEqual(len(attempts), 2)
        self.assertEqual(attempts[0], attempts[1])
        sleep.assert_called_once_with(journal._RETRY_DELAYS[0])
        self.assert_no_owned_temp()

    def test_persistent_permission_error_does_not_abort_progress(self):
        old_attempt = self.path.with_suffix(".progress.tmp")
        old_attempt.write_text("untouched previous attempt", encoding="utf8")
        with (patch.object(journal.os, "replace", side_effect=PermissionError("fixture")) as replace,
              patch.object(journal.time, "sleep") as sleep,
              self.assertLogs(journal.logger, level="WARNING") as log):
            self.assertFalse(journal.write_json(self.path, {"checked": 300}, best_effort=True))
        self.assertEqual(self.read(), {"checked": 0})
        self.assertEqual(replace.call_count, len(journal._RETRY_DELAYS) + 1)
        self.assertEqual(sleep.call_count, len(journal._RETRY_DELAYS))
        self.assertIn("PermissionError", log.output[0])
        self.assertEqual(old_attempt.read_text(encoding="utf8"), "untouched previous attempt")
        self.assert_no_owned_temp()

    def test_persistent_permission_error_aborts_mandatory_write(self):
        with (patch.object(journal.os, "replace", side_effect=PermissionError("fixture")) as replace,
              patch.object(journal.time, "sleep") as sleep):
            with self.assertRaises(PermissionError):
                journal.write_json(self.path, {"checked": 300})
        self.assertEqual(self.read(), {"checked": 0})
        self.assertEqual(replace.call_count, len(journal._RETRY_DELAYS) + 1)
        self.assertEqual(sleep.call_count, len(journal._RETRY_DELAYS))
        self.assert_no_owned_temp()

    def test_non_sharing_error_not_retried(self):
        with (patch.object(journal.os, "replace", side_effect=OSError(errno.ENOSPC, "fixture")) as replace,
              patch.object(journal.time, "sleep") as sleep):
            with self.assertRaises(OSError):
                journal.write_json(self.path, {"checked": 300})
        replace.assert_called_once()
        sleep.assert_not_called()
        self.assertEqual(self.read(), {"checked": 0})
        self.assert_no_owned_temp()

    def test_invalid_json_is_not_a_mandatory_write_success(self):
        with self.assertRaises(ValueError):
            journal.write_json(self.path, {"value": float("nan")}, allow_nan=False)
        with self.assertLogs(journal.logger, level="WARNING"):
            self.assertFalse(journal.write_json(self.path, {"value": object()}, best_effort=True))
        self.assertEqual(self.read(), {"checked": 0})
        self.assert_no_owned_temp()

    def test_unique_temp_names_and_file_flush_for_mandatory_state(self):
        real_replace = os.replace
        attempts = []

        def replace(source, destination):
            attempts.append(source)
            return real_replace(source, destination)

        with (patch.object(journal.os, "replace", side_effect=replace),
              patch.object(journal.os, "fsync", wraps=os.fsync) as sync):
            self.assertTrue(journal.write_json(self.path, {"checked": 300}, indent=2))
            self.assertTrue(journal.write_json(self.path, {"checked": 600}, best_effort=True))
        self.assertNotEqual(attempts[0], attempts[1])
        sync.assert_called_once()
        self.assertEqual(self.read(), {"checked": 600})
        self.assert_no_owned_temp()

    @skipUnless(os.name == "nt", "Windows sharing-mode behavior")
    def test_actual_windows_open_reader_then_bounded_retry(self):
        # CRT file handles share read/write, not deletion. A live reader is
        # held open until the first retry; no timing-dependent threads needed.
        with self.path.open("rb") as reader:
            with (patch.object(journal.os, "replace", wraps=os.replace) as replace,
                  patch.object(journal.time, "sleep", side_effect=lambda _: reader.close()) as sleep):
                self.assertTrue(journal.write_json(self.path, {"checked": 300}, best_effort=True))
            self.assertEqual(replace.call_count, 2)
            sleep.assert_called_once()
        self.assertEqual(self.read(), {"checked": 300})
        self.assert_no_owned_temp()

    @skipUnless(os.name == "nt", "Windows process handles")
    def test_exited_windows_worker_with_open_process_handle(self):
        import subprocess
        import sys
        with subprocess.Popen([sys._base_executable, "-I", "-S", "-c", "pass"]) as child:
            self.assertEqual(child.wait(timeout=20), 0)
            self.assertTrue(journal.owner_gone(child.pid))
        self.assertFalse(journal.owner_gone(os.getpid()))
        self.assertFalse(journal.owner_gone(None))
