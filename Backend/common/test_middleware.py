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

    def test_generated_quoted_credentials_never_leak_escaped_suffixes(self):
        """Independent encoder/oracle; every case uses synthetic markers only."""
        import itertools
        import json
        keys = ('password', 'checksum', 'code', 'state', 'API_KEY', 'api-secret',
                'request_token', 'X-Refresh-Token', 'Authorization', 'custom.credential')
        prefixes = ('plain', 'escaped"quote', "escaped'quote", 'both\'"quotes',
                    'backslash\\', 'line\nfeed', 'tab\tspace', 'quoted"\\\'')
        for i, (key, prefix, encoder) in enumerate(itertools.product(keys, prefixes, ('json', 'repr'))):
            with self.subTest(case=i, key=key, encoder=encoder):
                marker = f'PRIVATE_FIXTURE_SUFFIX_{i:03d}'
                secret = prefix + marker
                if encoder == 'json':
                    message = json.dumps({key: secret, 'status': 400, 'page': 7})
                    expected = '{' + json.dumps(key) + ': REDACTED, "status": 400, "page": 7}'
                else:
                    message = repr({key: secret, 'status': 400, 'page': 7})
                    expected = '{' + repr(key) + ": REDACTED, 'status': 400, 'page': 7}"
                sanitized = sanitize_sensitive_log_text(message)
                self.assertNotIn(marker, sanitized)
                self.assertEqual(sanitized, expected)

    def test_header_shape_and_marker_invariant(self):
        import itertools
        sensitive = ('Authorization', 'x-auth-ref', 'X-API-KEY', 'ApiKey',
                     'token', 'x.credential', 'Secret', 'X-Refresh-Token')
        ordinary = ('Content-Type', 'X-Request-ID', 'Status', 'trace.id')
        for i, (field, indent, gap) in enumerate(itertools.product(sensitive + ordinary, ('', '  ', '\t'), (':', ' : ', ':\t'))):
            with self.subTest(case=i):
                header = indent + field + gap
                message = header + 'fixture suffix with space; punctuation!'
                expected = header + 'REDACTED' if field in sensitive else message
                self.assertEqual(sanitize_sensitive_log_text(message), expected)
        for n in (10, 100, 1000, 3000):
            long_non_header = 'token' * n + '!'
            self.assertEqual(sanitize_sensitive_log_text(long_non_header), long_non_header)

    def test_raw_multiline_escape_does_not_leave_credential_suffix(self):
        import itertools
        for quote, newline in itertools.product(('"', "'"), ('\n', '\r\n')):
            with self.subTest(quote=quote, newline=repr(newline)):
                message = 'password=' + quote + 'fixture\\' + newline + 'PRIVATE_FIXTURE_SUFFIX' + quote + ' status=400'
                self.assertEqual(sanitize_sensitive_log_text(message), 'password=REDACTED status=400')
