import json,tempfile,threading,unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from unittest.mock import patch
from release_state import RuntimeVersion
from web_assets import AppAssetHandler,asset_revision
from tools.deployment_remote import write_json,digest
class VersionHTTPTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);(self.root/'web').mkdir();(self.root/'deploy').mkdir();(self.root/'web/index.html').write_text('<html><head></head><body>Unchanged UI</body></html>');(self.root/'web/release-version.mjs').write_text('export const noop=true;')
  self.manifest={'releaseId':'r-http-1','commit':'a'*40,'backendHash':'b'*64,'runtimeHashes':{'web/index.html':digest(self.root/'web/index.html')},'status':'complete'};write_json(self.root/'deploy/release.json',self.manifest);self.patch=patch('web_assets.RUNTIME',RuntimeVersion(self.root));self.patch.start();self.addCleanup(self.patch.stop)
  class Quiet(AppAssetHandler):
   def log_message(self,*args):pass
  self.server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,directory=str(self.root/'web')));self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start();self.url='http://127.0.0.1:'+str(self.server.server_port)
 def tearDown(self):self.server.shutdown();self.server.server_close();self.thread.join()
 def test_html_has_versioned_hidden_metadata_and_matching_graph(self):
  with urlopen(self.url) as r:
   html=r.read().decode();self.assertIn('name="courtside-release" content="r-http-1"',html);self.assertIn('/release-version.mjs?v='+asset_revision(self.root/'web'),html);self.assertEqual(r.headers['X-Courtside-Release'],'r-http-1');self.assertEqual(r.headers['Cache-Control'],'no-store');self.assertIn('Unchanged UI',html)
 def test_api_explains_stale_browser_and_refuses_external_host(self):
  with urlopen(self.url+'/api/version?assets=old&release=r-old') as r:v=json.load(r)
  self.assertTrue(v['complete']);self.assertFalse(v['frontend']['browserMatches'])
  with self.assertRaises(HTTPError) as ctx:urlopen(Request(self.url+'/api/version',headers={'Host':'public.invalid'}))
  self.assertEqual(ctx.exception.code,403);ctx.exception.close()
 def test_activation_temporarily_stops_mixed_static_graph(self):
  write_json(self.root/'deploy/release.json',{**self.manifest,'status':'activating'})
  with self.assertRaises(HTTPError) as ctx:urlopen(self.url)
  self.assertEqual(ctx.exception.code,503);self.assertEqual(ctx.exception.headers['Retry-After'],'2');ctx.exception.close()
  with urlopen(self.url+'/api/version') as r:self.assertFalse(json.load(r)['complete'])
if __name__=='__main__':unittest.main()
