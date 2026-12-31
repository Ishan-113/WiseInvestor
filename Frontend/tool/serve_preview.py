"""Loopback-only server for compiled Flutter Web previews (not production hosting)."""
import argparse
import functools
import re
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

# Preserve Flutter deep links on direct navigation and refresh. Never serve the
# app shell in place of missing scripts, images, API paths, or callback files.
TENANT_ROUTE = re.compile(r'^/p/[a-zA-Z0-9_-]+/(?:landing|login(?:/otp)?|register(?:/verify)?|password-recovery|information(?:/page/[a-zA-Z0-9_-]+|/faqs|/announcements(?:/detail)?|/risk-disclosure)?)?/?$')
GLOBAL_INFORMATION_ROUTE = re.compile(r'^/information/page/[a-zA-Z0-9_-]+/?$')
APP_ROUTES = {'/', '/for-organizations', '/login', '/login/otp', '/register', '/register/verify', '/guest-preview', '/password-recovery', '/information', '/information/page', '/information/faqs', '/information/announcements', '/information/announcements/detail', '/information/risk-disclosure'}

class PreviewHandler(SimpleHTTPRequestHandler):
    def send_head(self):
        path = unquote(urlsplit(self.path).path)
        if path in APP_ROUTES or GLOBAL_INFORMATION_ROUTE.fullmatch(path) or TENANT_ROUTE.fullmatch(path):
            self.path = '/index.html'
        return super().send_head()

    def log_request(self, code='-', size='-'):
        path = urlsplit(self.path).path
        # OAuth responses may contain single-use credentials in a query string.
        self.log_message('"%s %s %s" %s %s', self.command, path, self.request_version, code, size)

    def list_directory(self, path):
        self.send_error(404)
        return None

    def end_headers(self):
        # Use conditional cache validation, so rebuilding does not leave a stale app.
        self.send_header('Cache-Control', 'no-store' if urlsplit(self.path).path.endswith('-callback.html') else 'no-cache')
        self.send_header('X-Content-Type-Options', 'nosniff')
        super().end_headers()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', required=True)
    parser.add_argument('--port', type=int, default=5173)
    options = parser.parse_args()
    directory = Path(options.directory).resolve(strict=True)
    if not (directory / 'index.html').is_file() or not (directory / 'flutter_bootstrap.js').is_file():
        parser.error('Directory is not a compiled Flutter Web build.')
    handler = functools.partial(PreviewHandler, directory=str(directory))
    with ThreadingHTTPServer(('127.0.0.1', options.port), handler) as server:
        print(f'WiseInvestor compiled preview: http://127.0.0.1:{options.port}/', flush=True)
        server.serve_forever()

if __name__ == '__main__':
    main()
