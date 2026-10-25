"""Private automatic Lab endpoints; GET serves completed cache, never starts work."""
import json,subprocess,time,sqlite3
from datetime import datetime,timezone
from urllib.parse import urlsplit,parse_qs
from access_policy import allowed_request
from betlog import instant
from automatic_parlay import AutomaticParlay,IdleMaintenance
from selected_game_lab import SelectedGameLab
from sgp_pricing_intelligence import quick_quote,safe_context

def attach_automatic(base,parlay,root,research):
 backup_check={'at':0,'reason':None}
 def guard():
  if parlay.active or getattr(base,'advisor',None) and base.advisor.active or getattr(base,'boost',None) and base.boost.active:return 'Interactive analysis is running'
  if not research:return 'Automatic research scheduler unavailable'
  if research.active_id or research.health.get('error') or not research.state.owns(research.owner):return 'Scheduled collection is running or recovering'
  if hasattr(research.state,'store'):
   with research.state.store.connect() as db:
    if db.execute("SELECT 1 FROM research_runs WHERE status IN ('planned','retry','running') LIMIT 1").fetchone():return 'Scheduled market collection has priority'
  nxt=research.health.get('nextWindow')
  if nxt and (instant(nxt)-datetime.now(timezone.utc)).total_seconds()<180:return 'Collection window is due shortly'
  if any(checker.status().get('running') for checker in getattr(base,'settlement_checkers',[])):return 'Automatic settlement is running'
  shadow=getattr(research.pipeline,'shadow',None)
  settler=getattr(shadow,'settler',None)
  if getattr(settler,'state',{}).get('running'):return 'Settlement is running'
  # Backups own priority. A failed status lookup is fail-closed on Linux.
  if __import__('sys').platform.startswith('linux'):
   try:
    if time.monotonic()-backup_check['at']<.5:return backup_check['reason']
    backup_check['at']=time.monotonic()
    p=subprocess.run(['systemctl','--user','is-active','courtside-backup.service','courtside-postgame.service'],capture_output=True,text=True,timeout=1)
    backup_check['reason']='Backup or postgame maintenance is running' if any(s in ('active','activating') for s in p.stdout.splitlines()) else None
    if backup_check['reason']:return backup_check['reason']
   except (OSError,subprocess.TimeoutExpired):return 'Waiting to verify higher-priority maintenance'
  return None
 from sgp_feedback import CompatibilityStore
 service=SelectedGameLab(parlay,root/'data/automatic_parlay.sqlite3',lambda:research.schedule if research else None,CompatibilityStore(root/'data/sgp_compatibility.sqlite3'),boost=getattr(getattr(base,'boost',None),'store',None),guard=guard,dispatch=getattr(getattr(research,'pool',None),'submit',None))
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
     t,c=service.generated(data.get('jobId'),data.get('ticketId'));record=service.compatibility.record(data,t['legs'],c);safe_context(service.compatibility,record,t);service.next_tick=0
     return self.send_json({'observation':record,'evidence':service.parlay.evidence(record['book'],record['gameId'])},201)
    raise ValueError('Unknown automatic Lab action')
   except (ValueError,TypeError,KeyError) as e:return self.send_json({'error':str(e)},400)
   except (OSError,RuntimeError,sqlite3.Error,subprocess.TimeoutExpired) as e:return self.send_json({'error':str(e)},503)
 AutomaticHandler.automatic=service
 return AutomaticHandler
