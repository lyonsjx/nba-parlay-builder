"""Private descriptive timing routes. No model promotion or wager mutation."""
from urllib.parse import urlsplit,parse_qs
from access_policy import allowed_request
from timing_service import TimingService
import sqlite3

def attach_timing(base,root):
 service=TimingService(root,base.game_replay)
 class TimingHandler(base):
  def do_GET(self):
   u=urlsplit(self.path)
   if u.path!='/api/milestone-timing':return super().do_GET()
   if not allowed_request(self.headers.get('Host','')):return self.send_json({'error':'Open timing from private Courtside.'},403)
   try:
    q=parse_qs(u.query);get=lambda k:q.get(k,[''])[0]
    return self.send_json(service.report(get('player'),get('metric') or 'PTS',get('cutoff'),get('ticket')))
   except ValueError as e:return self.send_json({'error':str(e)},422)
   except (OSError,sqlite3.Error,KeyError,TypeError):return self.send_json({'error':'Timing evidence unavailable. Original records are unchanged.'},503)
  def do_POST(self):
   if urlsplit(self.path).path!='/api/milestone-timing/collect':return super().do_POST()
   # Maintenance is local-only and requires a non-browser JSON request.
   if self.client_address[0] not in ('127.0.0.1','::1') or self.headers.get('Origin') or self.headers.get('Content-Type')!='application/json':return self.send_json({'error':'Local maintenance only.'},403)
   from postgame_runner import idle_guard
   if not idle_guard(root)['allowed']:return self.send_json({'status':'deferred','reason':'Collection reserved for a healthy idle window.'})
   try:return self.send_json(service.collect())
   except (OSError,sqlite3.Error,ValueError,KeyError):return self.send_json({'status':'unavailable'},503)
 TimingHandler.timing_service=service
 return TimingHandler
