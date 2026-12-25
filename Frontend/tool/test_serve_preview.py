import functools
from unittest.mock import patch
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import urlopen
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer

from serve_preview import PreviewHandler

class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.TemporaryDirectory()
        directory = Path(self.root.name)
        (directory / 'index.html').write_text('root app', encoding='utf-8')
        (directory / 'flutter_bootstrap.js').write_text('bootstrap', encoding='utf-8')
        (directory / 'dhan-callback.html').write_text('callback', encoding='utf-8')
        (directory / 'aliceblue-callback.html').write_text('alice return', encoding='utf-8')
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(PreviewHandler, directory=directory))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = 'http://127.0.0.1:' + str(self.server.server_port)
    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(); self.root.cleanup()
    def read(self, path):
        with urlopen(self.url + path, timeout=3) as response:
            return response.read().decode(), response.headers
    def test_spa_routes_are_served_with_index(self):
        for path in ['/', '/p/ainextech/landing', '/p/ainextech/login',
                     '/p/ainextech/information/page/about-us', '/information/page/about-us']:
            body, headers = self.read(path)
            self.assertEqual(body, 'root app')
            self.assertIn('no-cache', headers['Cache-Control'])
    def test_existing_asset_and_broker_callback_are_not_rewritten(self):
        self.assertEqual(self.read('/flutter_bootstrap.js')[0], 'bootstrap')
        self.assertEqual(self.read('/dhan-callback.html')[0], 'callback')
    def test_callback_never_logs_query_and_is_not_cached(self):
        with patch.object(PreviewHandler, 'log_message') as log:
            body, headers = self.read('/aliceblue-callback.html?authCode=fixture-code&userId=fixture-id')
        self.assertEqual(body, 'alice return')
        self.assertIn('no-store', headers['Cache-Control'])
        self.assertNotIn('fixture-code', str(log.call_args_list))
        self.assertNotIn('fixture-id', str(log.call_args_list))
    def test_missing_assets_and_unknown_paths_are_404(self):
        for path in ['/missing.js', '/private', '/p/alpha/missing.js', '/.env']:
            with self.assertRaises(HTTPError) as error: self.read(path)
            self.assertEqual(error.exception.code, 404)

if __name__ == '__main__': unittest.main()
