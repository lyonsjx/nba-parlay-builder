from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.request import Request, urlopen
import re
import gzip
import unittest

from web_assets import AppAssetHandler


class QuietHandler(AppAssetHandler):
    def log_message(self, *args):
        pass


class WebAssetTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root/'index.html').write_text('<link href="/style.css" rel="stylesheet"><script type="module" src="/app.js"></script>')
        (self.root/'style.css').write_text('body { color: green; }')
        (self.root/'app.js').write_text("import {ready} from './points.js';")
        (self.root/'points.js').write_text("import {value} from './math.mjs'; export const ready=value;")
        (self.root/'math.mjs').write_text('export const value=1;')
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), partial(QuietHandler, directory=self.temp.name))
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f'http://127.0.0.1:{self.server.server_port}'

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temp.cleanup()

    def read(self, path, **headers):
        with urlopen(Request(self.url+path, headers=headers), timeout=3) as response:
            return response.status, response.headers, response.read().decode()

    def test_html_and_entire_module_graph_share_a_revision(self):
        _, headers, html = self.read('/')
        revision = re.search(r'/app.js\?v=([a-f0-9]+)', html)[1]
        self.assertIn('/style.css?v='+revision, html)
        self.assertEqual(headers['Cache-Control'], 'no-store')
        for asset, dependency in [('app.js', 'points.js'), ('points.js', 'math.mjs')]:
            _, headers, source = self.read('/'+asset+'?v='+revision)
            self.assertIn(f'./{dependency}?v={revision}', source)
            self.assertEqual(headers['Cache-Control'], 'private, max-age=31536000, immutable')

    def test_dependency_edit_updates_entrypoint_and_nested_imports(self):
        before = self.read('/')[2]
        (self.root/'math.mjs').write_text('export const value=2;')
        after = self.read('/')[2]
        self.assertNotEqual(before, after)
        revision = re.search(r'/app.js\?v=([a-f0-9]+)', after)[1]
        self.assertIn('./math.mjs?v='+revision, self.read('/points.js')[2])

    def test_conditional_requests_never_reuse_old_app_code(self):
        for path in ['/', '/app.js', '/points.js', '/math.mjs', '/style.css']:
            with self.subTest(path=path):
                status, headers, body = self.read(path, **{'If-Modified-Since':'Fri, 01 Jan 2100 00:00:00 GMT'})
                self.assertEqual(status, 200)
                self.assertTrue(body)
                self.assertEqual(int(headers['Content-Length']), len(body.encode()))

    def test_head_describes_same_versioned_response(self):
        _, headers, body = self.read('/app.js')
        with urlopen(Request(self.url+'/app.js', method='HEAD'), timeout=3) as response:
            self.assertEqual(response.headers['Content-Length'], headers['Content-Length'])
            self.assertEqual(response.headers['Cache-Control'], 'no-store')
            self.assertEqual(response.read(), b'')

    def test_old_revision_cannot_cache_new_bytes_under_its_url(self):
        from urllib.error import HTTPError
        before=self.read('/')[2];revision=re.search(r'/app.js\?v=([a-f0-9]+)',before)[1]
        self.read('/app.js?v='+revision)
        (self.root/'math.mjs').write_text('export const value=3;')
        self.read('/')
        with self.assertRaises(HTTPError) as ctx:self.read('/app.js?v='+revision)
        self.assertEqual(ctx.exception.code,409);self.assertEqual(ctx.exception.headers['Cache-Control'],'no-store');ctx.exception.close()

    def test_gzip_dynamic_import_and_html_freshness(self):
        (self.root/'app.js').write_text("const tool=()=>import('./math.mjs');\n"*100)
        html=self.read('/')[2];revision=re.search(r'/app.js\?v=([a-f0-9]+)',html)[1]
        with urlopen(Request(self.url+'/app.js?v='+revision,headers={'Accept-Encoding':'gzip'})) as r:
            body=r.read();self.assertEqual(r.headers['Content-Encoding'],'gzip');self.assertEqual(r.headers['Vary'],'Accept-Encoding');self.assertIn("import('./math.mjs?v="+revision+"')",gzip.decompress(body).decode())

    def test_preloads_follow_only_eager_graph_with_coherent_revision(self):
        (self.root/'index.html').write_text('<head></head><script type="module" src="/app.js"></script>')
        (self.root/'app.js').write_text("import './points.js'; const lazy=()=>import('./lazy.mjs');")
        (self.root/'lazy.mjs').write_text('export const lazy=true;')
        (self.root/'math.mjs').write_text("export {ready} from './points.js';")
        _, _, html=self.read('/')
        revision=re.search(r'/app.js\?v=([a-f0-9]+)',html)[1]
        preloads=re.findall(r'<link rel="modulepreload" href="([^"]+)"',html)
        self.assertEqual(set(preloads),{'/'+p+'?v='+revision for p in ('app.js','points.js','math.mjs')})
        self.assertEqual(len(preloads),3)
        self.assertNotIn('/lazy.mjs',html)
        (self.root/'math.mjs').write_text('export const value=42;')
        after=self.read('/')[2]
        self.assertNotIn('?v='+revision,after)

    def test_preload_does_not_escape_asset_root(self):
        from web_assets import module_preloads
        root=self.root.resolve();outside=str(root.parent/'outside.mjs')
        graph={'revision':'abc','sources':{str(root/'app.js'):"import '../outside.mjs';",outside:'export const secret=1;'}}
        result=module_preloads(graph,root,'<script type="module" src="/app.js"></script>')
        self.assertEqual(result,'<link rel="modulepreload" href="/app.js?v=abc">')

