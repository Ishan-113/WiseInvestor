"""Regression coverage for log redaction, including long field names."""
import logging
import unittest

from common.middleware import SensitiveDataLogFilter, sanitize_sensitive_log_text


class LogRedactionTests(unittest.TestCase):
    def test_long_benign_tokens_survive_and_following_credentials_are_removed(self):
        benign = 'identifier.' * 400
        self.assertEqual(
            sanitize_sensitive_log_text(f'trace={benign} request_token=fixture&status=400'),
            f'trace={benign} request_token=REDACTED&status=400',
        )

    def test_long_sensitive_field_name_is_redacted(self):
        field = 'prefix.' * 400 + 'API_KEY'
        self.assertEqual(
            sanitize_sensitive_log_text(f'{field}="fixture value"&page=4'),
            f'{field}=REDACTED&page=4',
        )

    def test_legacy_literal_suffix_and_adjacent_quoted_fields(self):
        self.assertEqual(
            sanitize_sensitive_log_text('prefixcode=fixture token="one"auth=two'),
            'prefixcode=REDACTED token=REDACTEDauth=REDACTED',
        )

    def test_urls_headers_known_secrets_and_exception_text_are_redacted(self):
        self.assertEqual(
            sanitize_sensitive_log_text('GET /callback/?ReQuEsT_ToKeN=fixture&page=4\nX-Refresh-Token: fixture2', secrets=('fixture2',)),
            'GET /callback/?ReQuEsT_ToKeN=REDACTED&page=4\nX-Refresh-Token: REDACTED',
        )
        record = logging.LogRecord('test', logging.ERROR, __file__, 1, 'api_key=%s', ('fixture',), None)
        record.exc_text = 'RuntimeError: Authorization: Bearer fixture2'
        self.assertTrue(SensitiveDataLogFilter().filter(record))
        self.assertEqual(record.getMessage(), 'api_key=REDACTED')
        self.assertNotIn('fixture2', record.exc_text)
