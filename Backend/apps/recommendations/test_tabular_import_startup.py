"""Excel import must remain available without loading it on normal Django startup."""
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

from django.conf import settings
from django.test import SimpleTestCase, override_settings

from apps.recommendations.services import _read_tabular_rows
from common.exceptions import ValidationError


class NamedBytes(io.BytesIO):
    def __init__(self, content, name):
        super().__init__(content)
        self.name = name


class TabularImportStartupTests(SimpleTestCase):
    def test_csv_utf8_bom_still_works(self):
        file = NamedBytes(b"\xef\xbb\xbfrecommendation_code,entry_price\r\nABC,510.25\r\n", "synthetic.csv")
        self.assertEqual(_read_tabular_rows(file), [{"recommendation_code": "ABC", "entry_price": "510.25"}])

    def test_xlsx_rows_and_workbook_close(self):
        import openpyxl

        workbook = openpyxl.Workbook()
        workbook.active.append([" code ", "amount"])
        workbook.active.append(["ABC", 0])
        workbook.active.append([None, None])
        workbook.active.append([0, 0])
        workbook.active.append(["XYZ", 12])
        buf = io.BytesIO()
        workbook.save(buf)
        workbook.close()
        readonly = openpyxl.load_workbook(io.BytesIO(buf.getvalue()), read_only=True, data_only=True)
        with patch.object(readonly, "close", wraps=readonly.close) as close:
            with patch("openpyxl.load_workbook", return_value=readonly) as load:
                self.assertEqual(
                    _read_tabular_rows(NamedBytes(buf.getvalue(), "synthetic.xlsx")),
                    [{"code": "ABC", "amount": 0}, {"code": "XYZ", "amount": 12}],
                )
            self.assertTrue(load.call_args.kwargs["read_only"])
            self.assertTrue(load.call_args.kwargs["data_only"])
            close.assert_called_once_with()

    @staticmethod
    def xlsx_bytes():
        import openpyxl
        workbook = openpyxl.Workbook()
        workbook.active.append(["code", "amount"])
        workbook.active.append(["A", 10])
        workbook.active.append(["B", "=1+1"])
        buf = io.BytesIO()
        workbook.save(buf)
        workbook.close()
        return buf.getvalue()

    def assert_error_code(self, content, filename, code):
        with self.assertRaises(ValidationError) as caught:
            _read_tabular_rows(NamedBytes(content, filename))
        self.assertEqual(caught.exception.code, code)

    def test_workbook_close_on_parser_error(self):
        import openpyxl
        from unittest.mock import Mock

        workbook = Mock()
        workbook.active.max_column = 2
        workbook.active.max_row = 2
        workbook.active.iter_rows.side_effect = ValueError("malformed file")
        fixture = self.xlsx_bytes()
        with patch.object(openpyxl, "load_workbook", return_value=workbook):
            self.assert_error_code(fixture, "synthetic.xlsx", "INVALID_IMPORT_FILE")
        workbook.close.assert_called_once_with()

    def test_excel_load_failure_is_structured(self):
        import openpyxl

        fixture = self.xlsx_bytes()
        with patch.object(openpyxl, "load_workbook", side_effect=ValueError("synthetic malformed file")):
            self.assert_error_code(fixture, "synthetic.xlsx", "INVALID_IMPORT_FILE")

    def test_unsupported_extension_and_malformed_csv(self):
        self.assert_error_code(b"code\nABC\n", "synthetic.txt", "UNSUPPORTED_IMPORT_FILE")
        self.assert_error_code(b"code\n\xff", "synthetic.csv", "INVALID_IMPORT_FILE")
        self.assert_error_code(b"code\n\x00", "synthetic.csv", "INVALID_IMPORT_FILE")
        self.assert_error_code(b'code\n"unclosed', "synthetic.csv", "INVALID_IMPORT_FILE")
        self.assertEqual(_read_tabular_rows(NamedBytes(b"code\nABC\n", "valid.CSV")), [{"code": "ABC"}])

    @override_settings(HISTORICAL_IMPORT_MAX_BYTES=16)
    def test_actual_read_is_bounded_even_if_size_claim_is_false(self):
        fixture = NamedBytes(b"code\n" + b"x" * 1000, "synthetic.csv")
        fixture.size = 1
        with self.assertRaises(ValidationError) as caught:
            _read_tabular_rows(fixture)
        self.assertEqual(caught.exception.code, "IMPORT_LIMIT_EXCEEDED")
        self.assertEqual(fixture.tell(), 17)

    @override_settings(HISTORICAL_IMPORT_MAX_ROWS=1)
    def test_csv_and_excel_limit_data_row_count(self):
        self.assert_error_code(b"code\nABC\nDEF\n", "synthetic.csv", "IMPORT_LIMIT_EXCEEDED")
        self.assert_error_code(self.xlsx_bytes(), "synthetic.xlsx", "IMPORT_LIMIT_EXCEEDED")

    @override_settings(HISTORICAL_IMPORT_MAX_COLUMNS=1)
    def test_csv_and_excel_limit_column_count(self):
        self.assert_error_code(b"code,price\nABC,1\n", "synthetic.csv", "IMPORT_LIMIT_EXCEEDED")
        self.assert_error_code(b"code\nABC,1\n", "synthetic.csv", "IMPORT_LIMIT_EXCEEDED")
        self.assert_error_code(self.xlsx_bytes(), "synthetic.xlsx", "IMPORT_LIMIT_EXCEEDED")

    @override_settings(HISTORICAL_IMPORT_MAX_CELLS=3)
    def test_table_cell_limit(self):
        self.assert_error_code(b"code,price\nABC,1\n", "synthetic.csv", "IMPORT_LIMIT_EXCEEDED")
        self.assert_error_code(self.xlsx_bytes(), "synthetic.xlsx", "IMPORT_LIMIT_EXCEEDED")

    @override_settings(HISTORICAL_IMPORT_MAX_ZIP_BYTES=5)
    def test_excel_decompressed_limit(self):
        self.assert_error_code(self.xlsx_bytes(), "synthetic.xlsx", "IMPORT_LIMIT_EXCEEDED")

    @override_settings(HISTORICAL_IMPORT_MAX_ZIP_ENTRIES=1)
    def test_excel_archive_entry_limit(self):
        self.assert_error_code(self.xlsx_bytes(), "synthetic.xlsx", "IMPORT_LIMIT_EXCEEDED")

    def test_actual_corrupt_zip_and_formula_cached_value(self):
        self.assert_error_code(b"not a zip", "synthetic.xlsx", "INVALID_IMPORT_FILE")
        self.assertEqual(
            _read_tabular_rows(NamedBytes(self.xlsx_bytes(), "valid.XLSX")),
            [{"code": "A", "amount": 10}, {"code": "B", "amount": None}],
        )

    def test_django_url_checks_and_csv_do_not_import_excel(self):
        # In a fresh isolated interpreter: another test may already import openpyxl.
        allowed = {
            "PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "OS",
            "TEMP", "TMP", "USERPROFILE", "HOMEDRIVE", "HOMEPATH",
            "HOME", "APPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)",
            "PROGRAMW6432", "PROGRAMDATA", "SYSTEMDRIVE",
            "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "LANG", "TZ",
        }
        env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
        env.update(
            DJANGO_SETTINGS_MODULE="config.settings.test",
            FEATURE_AUTOMATED_EXECUTION_ENABLED="false",
            V55_AUTO_SCAN_ENABLED="false",
            PAYMENT_CHECKOUT_MODE="DEMO",
            MOCK_BROKER_ENABLED="true",
            PYTHONDONTWRITEBYTECODE="1",
        )
        code = (
            "import django,sys,io; django.setup(); "
            "from django.core.management import call_command; "
            "call_command('check', verbosity=0); "
            "from apps.recommendations.services import _read_tabular_rows; "
            "fixture=io.BytesIO(b'code\\nABC\\n'); fixture.name='fixture.csv'; assert _read_tabular_rows(fixture) == [{'code':'ABC'}]; "
            "assert 'openpyxl' not in sys.modules"
        )
        with tempfile.TemporaryDirectory() as fixture_path:
            env["LOCALAPPDATA"] = fixture_path
            completed = subprocess.run(
                [sys.executable, "-c", code], cwd=Path(settings.BASE_DIR),
                env=env, capture_output=True, text=True, timeout=120,
            )
        self.assertEqual(completed.returncode, 0, completed.stderr)
