"""An ordinary module/asset burst must fit before a busy accept loop resumes."""
from http.server import BaseHTTPRequestHandler
import socket,threading,unittest
from web_assets import CourtsideHTTPServer

class BurstTests(unittest.TestCase):
 def test_browser_burst_waits_without_connection_retries(self):
  body=b'fixture module bytes preserved'
  class Handler(BaseHTTPRequestHandler):
   def log_message(self,*args):pass
   def do_GET(self):
    self.send_response(200);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
  server=CourtsideHTTPServer(('127.0.0.1',0),Handler);clients=[];thread=None
  try:
   # Live pages request about 100 resources. Queue 96 connections while the
   # application is busy elsewhere, without changing the host's socket limits.
   for _ in range(96):clients.append(socket.create_connection(server.server_address,timeout=2))
   thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
   for client in clients:client.sendall(b'GET /fixture HTTP/1.0\r\nHost: localhost\r\n\r\n')
   for client in clients:
    response=b''
    while chunk:=client.recv(4096):response+=chunk
    self.assertEqual(response.split(b'\r\n\r\n',1)[1],body)
  finally:
   for client in clients:client.close()
   if thread:server.shutdown();thread.join()
   server.server_close()

if __name__=='__main__':unittest.main()
