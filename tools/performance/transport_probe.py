"""Local-only comparison of production's small accept queue and a bounded queue."""
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from threading import Thread,Barrier
import json,statistics,time,urllib.request
from pathlib import Path
class Handler(BaseHTTPRequestHandler):
 def do_GET(self):
  body=b'export const ready=true;'*50
  self.send_response(200);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
 def log_message(self,*args):pass

def trial(backlog):
 class Server(ThreadingHTTPServer):request_queue_size=backlog
 server=Server(('127.0.0.1',0),Handler);thread=Thread(target=server.serve_forever,daemon=True);thread.start();barrier=Barrier(12)
 def get(i):
  barrier.wait();at=time.perf_counter()
  with urllib.request.urlopen('http://127.0.0.1:'+str(server.server_port)+'/'+str(i),timeout=6) as r:assert r.read().startswith(b'export')
  return (time.perf_counter()-at)*1000
 try:
  with ThreadPoolExecutor(max_workers=12) as pool:return list(pool.map(get,range(12)))
 finally:server.shutdown();server.server_close();thread.join()
if __name__=='__main__':
 result={'location':'Black-Box localhost','workload':'12 simultaneous tiny static requests, 5 bursts, explicit backlog; no database or feed','rows':{}}
 for backlog in (5,64):
  bursts=[trial(backlog) for _ in range(5)];values=sorted(x for b in bursts for x in b)
  result['rows'][str(backlog)]={'samplesMs':bursts,'n':len(values),'p50Ms':statistics.median(values),'p95Ms':values[int(len(values)*.95)],'maxMs':max(values)}
 Path('reports/full-stack-performance/raw/transport-baseline-candidate.json').write_text(json.dumps(result,indent=2));print(json.dumps({k:{n:v for n,v in r.items() if n!='samplesMs'} for k,r in result['rows'].items()}))
