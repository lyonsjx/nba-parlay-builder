import gzip,io,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from http_payload import compressed,accepts_gzip,send_json
from web_assets import asset_graph,version_asset,_GRAPH_CACHE,_REVISION_CACHE
class TransportTests(unittest.TestCase):
 def test_compression_preserves_exact_bytes_and_negotiation(self):
  raw=('NBA probabilities remain unchanged. '*100).encode()
  encoded,kind=compressed(raw,'br, gzip');self.assertEqual(kind,'gzip');self.assertEqual(gzip.decompress(encoded),raw)
  self.assertEqual(compressed(raw,'gzip;q=0'),(raw,None));self.assertFalse(accepts_gzip('gzip;q=invalid'));self.assertEqual(compressed(b'small','gzip'),(b'small',None))
 def test_graph_does_not_walk_every_dependency_per_module(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);a=root/'a.js';b=root/'b.mjs';a.write_text("import './b.mjs';");b.write_text('export const x=1;');first=asset_graph(root,a,True)
   with patch('web_assets.cached_asset_revision',side_effect=AssertionError('Repeated graph scan')):
    for _ in range(10):self.assertIs(asset_graph(root,a),first)
   b.write_text('export const x=2;');second=asset_graph(root,b);self.assertNotEqual(first['revision'],second['revision']);self.assertEqual(first['sources'][str(b.resolve())],'export const x=1;')
 def test_dynamic_imports_share_static_revision(self):
  self.assertEqual(version_asset("const m=import('./tool.js');",'.js','abc'),"const m=import('./tool.js?v=abc');")
 def test_json_compression_does_not_cache_financial_or_price_responses(self):
  class Handler:
   headers={'Accept-Encoding':'gzip'}
   def __init__(self):self.values={};self.wfile=io.BytesIO()
   def send_response(self,s):self.status=s
   def send_header(self,k,v):self.values[k]=v
   def end_headers(self):pass
  h=Handler();value={'odds':-140,'actualReturn':None,'rows':['verified source']*200};send_json(h,value)
  self.assertEqual(h.values['Cache-Control'],'no-store');self.assertEqual(json.loads(gzip.decompress(h.wfile.getvalue())),value);self.assertEqual(h.values['Vary'],'Accept-Encoding')
if __name__=='__main__':unittest.main()
