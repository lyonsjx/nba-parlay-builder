"""Serve each version of the local app as one uncached module graph."""
from http.server import SimpleHTTPRequestHandler
from pathlib import Path
import hashlib
import io
import re


APP_SUFFIXES = {'.html', '.css', '.js', '.mjs'}
HTML_ASSET = re.compile(r'(?P<prefix>\b(?:src|href)=[\"\'])(?P<url>/[^\"\'?]+\.(?:css|js|mjs))(?P<end>[\"\'])')
MODULE_IMPORT = re.compile(r'(?P<prefix>\b(?:from\s*|import\s*)[\"\'])(?P<url>\.{1,2}/[^\"\'?]+\.m?js)(?P<end>[\"\'])')


def asset_revision(directory):
    digest = hashlib.sha256()
    for path in sorted(Path(directory).rglob('*')):
        if path.is_file() and path.suffix in APP_SUFFIXES:
            digest.update(str(path.relative_to(directory)).encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()[:16]


def version_asset(source, suffix, revision):
    pattern = HTML_ASSET if suffix == '.html' else MODULE_IMPORT if suffix in ('.js', '.mjs') else None
    if pattern is None:
        return source
    return pattern.sub(lambda match: f'{match["prefix"]}{match["url"]}?v={revision}{match["end"]}', source)


class AppAssetHandler(SimpleHTTPRequestHandler):
    def send_head(self):
        path = Path(self.translate_path(self.path))
        if path.is_dir():
            path = path / 'index.html'
        if not path.is_file() or path.suffix not in APP_SUFFIXES:
            return super().send_head()
        try:
            revision = asset_revision(self.directory)
            data = version_asset(path.read_text(), path.suffix, revision).encode()
        except OSError:
            self.send_error(404, 'File not found')
            return None
        # Never return a conditional 304 for app code. Previously cached modules
        # can otherwise survive an ordinary reload after the HTML has changed.
        self.send_response(200)
        self.send_header('Content-Type', self.guess_type(str(path)) + '; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        return io.BytesIO(data)
