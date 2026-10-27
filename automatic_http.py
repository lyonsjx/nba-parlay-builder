"""Private automatic Lab endpoints; GET serves completed cache, never starts work."""
import json,subprocess,time,sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
from urllib.parse import urlsplit,parse_qs
from access_policy import allowed_request
from betlog import instant
from automatic_parlay import AutomaticParlay,IdleMaintenance
from selected_game_lab import SelectedGameLab
from sgp_pricing_intelligence import quick_quote,safe_context

def attach_automatic(base,parlay,root,research):
 def guard():
  if parlay.active or getattr(base,'advisor',None) and base.advisor.active:return 'Another interactive analysis is running. This request is deferred, not still loading.'
  if not research:return 'Automatic research scheduler unavailable'
  if research.health.get('error') or not research.state.owns(research.owner):return 'Scheduler health is unavailable or recovering; cached analysis is deferred.'
  # Cache-only market reads; new validated Lab runs may capture the existing
  # minutes challenger in its separate archive, without settlement or feed I/O.
  # Its existing nice/taskset/192-MiB child limits protect collection while
  # avoiding the circular wait on the collector's own one-thread executor.
  return None
 from sgp_feedback import CompatibilityStore
 executor=ThreadPoolExecutor(max_workers=1,thread_name_prefix='selected-game-interactive')
 # Use the same current, nonblocking schedule cache as the interactive UI.
 # The research snapshot can lag a completed refresh until its next tick.
 service=SelectedGameLab(parlay,root/'data/automatic_parlay.sqlite3',parlay.schedule,CompatibilityStore(root/'data/sgp_compatibility.sqlite3'),boost=getattr(getattr(base,'boost',None),'store',None),guard=guard,dispatch=executor.submit,cache_only=True)
 if research:research.maintenance=IdleMaintenance(research.maintenance,service)
 prefix='/api/parlay/automatic'
 class AutomaticHandler(base):
  def do_GET(self):
   u=urlsplit(self.path)
   if u.path not in (prefix,prefix+'/compatibility'):return super().do_GET()
   if not allowed_request(self.headers.get('Host','')):return self.send_json({'error':'Open the private app'},403)
   q=parse_qs(u.query);book=q.get('book',['fanduel'])[0]
   try:
    service.check_book(book)
    if u.path.endswith('/compatibility'):return self.send_json({'evidence':service.parlay.evidence(book,q.get('game',[''])[0])})
    return self.send_json(service.report(book,q.get('game',[None])[0]))
   except (ValueError,KeyError) as e:return self.send_json({'error':str(e)},400)
   except (OSError,RuntimeError,sqlite3.Error) as e:return self.send_json({'error':str(e)},503)
  def do_POST(self):
   u=urlsplit(self.path)
   if not u.path.startswith(prefix+'/'):return super().do_POST()
   if not allowed_request(self.headers.get('Host',''),self.headers.get('Origin'),mutation=True):return self.send_json({'error':'Use the private Courtside app'},403)
   if self.headers.get('Content-Type','').split(';')[0].strip()!='application/json':return self.send_json({'error':'Send JSON strategy data'},415)
   try:
    length=int(self.headers.get('Content-Length','0'))
    if not 0<length<=65536:raise ValueError('Request empty or too large')
    data=json.loads(self.rfile.read(length))
    if not isinstance(data,dict):raise ValueError('Send an object')
    action=u.path[len(prefix)+1:]
    if action in ('select','refresh') and set(data)=={'book','game'}:return self.send_json(service.select(data['book'],data['game']))
    if action=='settings' and set(data)=={'book','settings'}:return self.send_json(service.save(data['book'],data['settings']))
    if action=='verify' and set(data)=={'jobId','ticketId'}:return self.send_json(service.verify(data['jobId'],data['ticketId']))
    if action=='quote':return self.send_json(quick_quote(data,service.compatibility,service,clock=service.clock),201)
    if action=='feedback':
     t,c=service.generated(data.get('jobId'),data.get('ticketId'));record=service.compatibility.record(data,t['legs'],c);safe_context(service.compatibility,record,t);service.select(record['book'],record['gameId'])
     return self.send_json({'observation':record,'evidence':service.parlay.evidence(record['book'],record['gameId'])},201)
    raise ValueError('Unknown automatic Lab action')
   except (ValueError,TypeError,KeyError) as e:return self.send_json({'error':str(e)},400)
   except (OSError,RuntimeError,sqlite3.Error,subprocess.TimeoutExpired) as e:return self.send_json({'error':str(e)},503)
 AutomaticHandler.automatic=service
 AutomaticHandler.automatic_executor=executor
 return AutomaticHandler
