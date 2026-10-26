"""Real HTTP checks for bundle identity, fallback, and lazy module boundaries."""
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from unittest.mock import patch
import gzip,hashlib,json,re,unittest
from startup_assets import HEAD,MANIFEST,load_bundle
from web_assets import AppAssetHandler

class Quiet(AppAssetHandler):
 def log_message(self,*args):pass

class BundleTests(unittest.TestCase):
 def setUp(self):
  self.temp=TemporaryDirectory();self.root=Path(self.temp.name)
  self.scripts=['<script type="module" src="/app.js"></script>','<script type="module">window.inlineRan=true;</script>']
  self.styles=['<link rel="stylesheet" href="/a.css">','<link rel="stylesheet" href="/b.css">']
  values={'index.html':'<head>'+''.join(self.styles)+'</head><body>'+''.join(self.scripts)+'</body>',
   'app.js':"import './shared.mjs'; const lazy=()=>import('./lazy.mjs');",'shared.mjs':'export const value=1;',
   'lazy.mjs':'export const lazy=true;','a.css':'body{color:red}','b.css':'body{color:green}',**{f:'// '+f for f in HEAD}}
  for name,body in values.items():(self.root/name).write_text(body)
  self.record={'schema':1,'page':'index.html','head':HEAD,'scripts':self.scripts,'styles':self.styles,
   'inputs':{name:hashlib.sha256(body.encode()).hexdigest() for name,body in values.items()},
   'files':{'startup-entry.js':"import './startup-shared.js'; const lazy=()=>import('./startup-lazy.js');\n"*30,
    'startup-shared.js':'export const value=1;','startup-lazy.js':'export const lazy=true;',
    'startup-style.css':values['a.css']+'\n'+values['b.css']}}
  self.write();self.server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,directory=str(self.root)))
  self.thread=Thread(target=self.server.serve_forever,daemon=True);self.thread.start();self.base=f'http://127.0.0.1:{self.server.server_port}'
 def write(self):
  (self.root/MANIFEST).write_text(json.dumps(self.record))
 def tearDown(self):
  self.server.shutdown();self.server.server_close();self.thread.join();self.temp.cleanup()
 def read(self,path,**headers):
  with urlopen(Request(self.base+path,headers=headers),timeout=3) as r:return r.headers,r.read()
 def html(self):return self.read('/')[1].decode()
 def revision(self):return re.search(r'/startup-entry.js\?v=([a-f0-9]+)',self.html())[1]
 def test_startup_has_one_entry_and_ordered_css_with_lazy_chunks_excluded(self):
  html=self.html();revision=self.revision()
  self.assertEqual(len(re.findall(r'<script\b',html)),1)
  self.assertEqual(len(re.findall(r'rel="stylesheet"',html)),1)
  self.assertIn('/startup-shared.js?v='+revision,html);self.assertNotIn('/startup-lazy.js',html)
  self.assertEqual(self.read('/startup-style.css?v='+revision)[1],b'body{color:red}\nbody{color:green}')
 def test_nested_chunks_share_revision_and_gzip_preserves_bytes(self):
  revision=self.revision();headers,body=self.read('/startup-entry.js?v='+revision,**{'Accept-Encoding':'gzip'})
  self.assertEqual(headers['Content-Encoding'],'gzip');self.assertIn('immutable',headers['Cache-Control'])
  decoded=gzip.decompress(body).decode();self.assertIn("import './startup-shared.js?v="+revision+"'",decoded)
  self.assertIn("import('./startup-lazy.js?v="+revision+"')",decoded)
  self.assertEqual(self.read('/startup-lazy.js?v='+revision)[1],b'export const lazy=true;')
 def test_source_change_falls_back_without_serving_stale_bundle(self):
  old=self.revision();(self.root/'shared.mjs').write_text('export const value=2;');html=self.html()
  self.assertNotIn('src="/startup-entry.js',html);self.assertIn('/app.js?v=',html)
  with self.assertRaises(HTTPError) as error:self.read('/startup-entry.js?v='+old)
  self.assertEqual(error.exception.code,404);error.exception.close()
 def test_changed_bundle_never_serves_new_bytes_under_old_revision(self):
  old=self.revision();self.record['files']['startup-shared.js']='export const value=2;';self.write();new=self.revision();self.assertNotEqual(old,new)
  with self.assertRaises(HTTPError) as error:self.read('/startup-shared.js?v='+old)
  self.assertEqual(error.exception.code,409);error.exception.close()
  self.assertEqual(self.read('/startup-shared.js?v='+new)[1],b'export const value=2;')
 def test_removed_bundle_restores_original_entry(self):
  self.revision();(self.root/MANIFEST).unlink();html=self.html();self.assertIn('/app.js?v=',html);self.assertNotIn('src="/startup-entry.js',html)
 def test_malformed_or_unsafe_manifest_falls_back(self):
  sources={str(p.resolve()):p.read_text() for p in self.root.iterdir() if p.name!=MANIFEST}
  for record in [{}, {**self.record,'scripts':[None]}, {**self.record,'files':{'../escape.js':'bad'}}, {**self.record,'inputs':{'../outside.js':'bad'}}]:
   with self.subTest(record=record):
    (self.root/MANIFEST).write_text(json.dumps(record));self.assertIsNone(load_bundle(self.root,sources))
  (self.root/MANIFEST).write_text('{');self.assertIsNone(load_bundle(self.root,sources))
 def test_bundle_requests_do_not_repeat_full_source_walk(self):
  revision=self.revision()
  with patch('web_assets.cached_asset_revision',side_effect=AssertionError('Repeated source walk')):
   for _ in range(3):self.assertTrue(self.read('/startup-entry.js?v='+revision)[1])
 def test_html_contract_change_keeps_all_original_scripts(self):
  self.record['scripts']=['<script type="module" src="/unmatched.js"></script>'];self.write()
  html=self.html();self.assertIn('/app.js?v=',html);self.assertIn('window.inlineRan=true',html);self.assertNotIn('src="/startup-entry.js',html)

class RepositoryBundleTests(unittest.TestCase):
 def test_committed_bundle_matches_every_input_and_contains_worker_relative_url(self):
  root=Path(__file__).resolve().parents[1]/'web';sources={str(p.resolve()):p.read_text() for p in root.rglob('*') if p.suffix in ('.html','.js','.mjs','.css') and p.is_file()}
  bundle=load_bundle(root,sources);self.assertIsNotNone(bundle)
  self.assertTrue(any('sgp-playground-worker.mjs' in body and 'import.meta.url' in body for body in bundle['files'].values()))

if __name__=='__main__':unittest.main()
