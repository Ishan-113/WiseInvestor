"""Configuration safety tests; no developer environment or external service."""
import secrets

from cryptography.fernet import Fernet
from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

from .production_validation import validate_production_secrets


class ProductionSecretValidationTests(SimpleTestCase):
    def setUp(self):
        self.signing = secrets.token_urlsafe(64)
        self.master = Fernet.generate_key().decode("ascii")

    def test_generated_master_and_signing_accepted(self):
        validate_production_secrets(self.signing, self.master, [])

    def test_rotation_fallback_and_empty_optional_entries_accepted(self):
        validate_production_secrets(
            self.signing, self.master, ["", Fernet.generate_key().decode("ascii"), ""]
        )

    def test_reserved_primary_prefix_rejected_but_rotation_fallback_allowed(self):
        prefix = "replace-with-"
        reserved = prefix + "A" * (43 - len(prefix)) + "="
        Fernet(reserved)  # A syntactically valid key reserved by the runtime.
        with self.assertRaisesMessage(
            ImproperlyConfigured,
            "ENCRYPTION_MASTER_KEY must contain a valid Fernet key in production.",
        ):
            validate_production_secrets(self.signing, reserved, [])
        validate_production_secrets(self.signing, self.master, [reserved])

    def test_weak_or_example_signing_keys_rejected_without_value(self):
        for invalid in (
            "",
            "abcdE" * 9,
            "abcd" * 20,
            "replace-with-a-long-random-50-plus-character-secret-key",
            "insecure-" + self.signing,
            "django-insecure-" + self.signing,
            "REPLACE-WITH-" + self.signing,
        ):
            with self.subTest(category="invalid-signing"), self.assertRaises(ImproperlyConfigured) as error:
                validate_production_secrets(invalid, self.master, [])
            self.assertEqual(
                str(error.exception),
                "DJANGO_SECRET_KEY must be set to a secure random value in production.",
            )

    def test_invalid_primary_key_rejected_without_value(self):
        for invalid in ("", "replace-with-fernet-base64-master-key", "not-a-fernet-key"):
            with self.subTest(category="invalid-primary"), self.assertRaises(ImproperlyConfigured) as error:
                validate_production_secrets(self.signing, invalid, [])
            self.assertEqual(
                str(error.exception),
                "ENCRYPTION_MASTER_KEY must contain a valid Fernet key in production.",
            )

    def test_invalid_fallback_key_rejected_even_with_valid_primary(self):
        valid_fallback = Fernet.generate_key().decode("ascii")
        for invalid in ("not-a-fernet-key", "replace-with-fernet-base64-master-key"):
            with self.subTest(category="invalid-fallback"), self.assertRaises(ImproperlyConfigured) as error:
                validate_production_secrets(self.signing, self.master, [valid_fallback, invalid])
            self.assertEqual(
                str(error.exception),
                "ENCRYPTION_FALLBACK_KEYS must contain a valid Fernet key in production.",
            )

class ExampleEnvironmentTests(SimpleTestCase):
    def test_example_keeps_production_redirect_default(self):
        import os
        from pathlib import Path
        from unittest.mock import patch

        import environ

        example = Path(__file__).resolve().parents[2] / ".env.example"
        with patch.dict(os.environ, clear=True):
            environ.Env.read_env(str(example))
            self.assertTrue(environ.Env().bool("SECURE_SSL_REDIRECT", default=True))
