"""Offline GET replay. Private payloads stay outside Git; no provider/writer services."""
import argparse,json,sys
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl,urlsplit,urlencode
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from web_assets import AppAssetHandler
from http_payload import compressed
p=argparse.ArgumentParser();p.add_argument('--capture',type=Path,required=True);p.add_argument('--port',type=int,default=8767);p.add_argument('--queue',type=int,default=5);p.add_argument('--web-root',type=Path);a=p.parse_args()
def key(url):
 u=urlsplit(url);return u.path+'?'+urlencode(sorted((k,v) for k,v in parse_qsl(u.query) if k not in ('priority','refresh')))
index=json.loads((a.capture/'index.json').read_text())['responses'];responses={key(k):v for k,v in index.items()}
class Handler(AppAssetHandler):
 def do_GET(self):
  u=urlsplit(self.path)
  if u.path=='/api/version' or not u.path.startswith('/api/'):return super().do_GET()
  item=responses.get(key(self.path))
  if not item and u.path=='/api/bootstrap':
   # Derive identical metadata from the captured directory, without live reads.
   item=responses.get('/api/players?')
   if item:
    data=json.loads((a.capture/item['file']).read_bytes());data.pop('players',None)
    raw=json.dumps(data).encode();status=item['status'];item=None
   else:raw=b'{"error":"Replay has no bootstrap metadata"}';status=503
  elif not item:
   print('MISSING',key(self.path),flush=True);raw=json.dumps({'error':'Replay has no captured response','status':'unavailable'}).encode();status=503
  else:raw=(a.capture/item['file']).read_bytes();status=item['status']
  data,enc=compressed(raw,self.headers.get('Accept-Encoding',''));self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(data)))
  if enc:self.send_header('Content-Encoding',enc)
  self.end_headers();self.wfile.write(data)
 def do_POST(self):
  # Only the isolated selection signal used to open captured Lab output.
  if urlsplit(self.path).path=='/api/parlay/automatic/select':
   self.rfile.read(int(self.headers.get('Content-Length',0)));raw=b'{}';self.send_response(200);self.send_header('Content-Length','2');self.end_headers();self.wfile.write(raw)
  else:self.send_error(405,'Replay is read only')
 def log_message(self,*args):pass
class Server(ThreadingHTTPServer):request_queue_size=a.queue
print('Replay listening',a.port,'queue',a.queue,flush=True)
Server(('127.0.0.1',a.port),partial(Handler,directory=str(a.web_root or Path(__file__).resolve().parents[2]/'web'))).serve_forever()
