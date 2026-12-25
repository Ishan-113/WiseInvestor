from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from audit_web_bundle import audit_bundle


class WebBundleAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(prefix="wise-bundle-audit-")
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        (self.directory / "index.html").write_text("<html>fixture</html>")
        (self.directory / "main.dart.js").write_text("const publicStrategy='v55-long';")

    def test_clean_fixture_and_expected_public_label(self):
        result = audit_bundle(self.directory)
        self.assertEqual(result["files_scanned"], 2)
        self.assertEqual(result["findings"], [])

    def test_redacted_signature_and_backend_marker(self):
        synthetic_token = "ghp_" + "Z" * 40
        (self.directory / "main.dart.js").write_text(synthetic_token + " publish_hybrid_research")
        report = audit_bundle(self.directory)
        self.assertEqual(report["verdict"], "review-required")
        self.assertEqual({x["rule"] for x in report["findings"]}, {"github-token-signature", "backend-only-research-marker"})
        self.assertNotIn(synthetic_token, json.dumps(report))

    def test_private_artifact_names(self):
        (self.directory / ".env").write_text("FIXTURE_ONLY=yes")
        (self.directory / "backup.sqlite3-wal").write_bytes(b"fixture")
        report = audit_bundle(self.directory)
        self.assertEqual({x["file"] for x in report["findings"]}, {".env", "backup.sqlite3-wal"})

    def test_signature_in_filename_is_detected_and_redacted(self):
        synthetic_token = "ghp_" + "Q" * 40
        (self.directory / (synthetic_token + ".py")).write_text("fixture")
        report = audit_bundle(self.directory)
        self.assertEqual(report["verdict"], "review-required")
        self.assertEqual({x["rule"] for x in report["findings"]}, {"path-github-token-signature", "private-or-backend-file"})
        self.assertNotIn(synthetic_token, json.dumps(report))
        self.assertTrue(all(x["file"].startswith("<redacted-path:") for x in report["findings"]))

    def test_missing_bundle_entrypoint_is_not_pass(self):
        (self.directory / "main.dart.js").unlink()
        with self.assertRaisesRegex(ValueError, "compiled Flutter"):
            audit_bundle(self.directory)


if __name__ == "__main__":
    unittest.main()
