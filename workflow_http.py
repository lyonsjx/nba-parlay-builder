"""Bounded in-memory workflow diagnostics; no ticket payloads or database writes."""
import json,re,threading,time,uuid
from collections import deque
from datetime import datetime,timezone
from urllib.parse import urlsplit
from access_policy import allowed_request

class WorkflowDiagnostics:
 def __init__(self):self.lock=threading.Lock();self.events=deque(maxlen=100);self.counts={};self.clients={}
 def record(self,path,status,duration,request_id,error=None,source='api'):
  path=urlsplit(path).path[:100]
  with self.lock:
   key=path if path in self.counts or len(self.counts)<100 else 'other'
   c=self.counts.setdefault(key,{'requests':0,'failures':0,'slow':0,'lastMs':0});c['requests']+=1;c['failures']+=int(status>=400);c['slow']+=int(duration>=2000);c['lastMs']=round(duration)
   if status>=400 or duration>=2000:
    e={'at':datetime.now(timezone.utc).isoformat(),'source':source,'path':path,'status':status,'durationMs':round(duration),'requestId':request_id,'error':str(error or '')[:240]};self.events.append(e)
    if source=='api' and status>=500:print(json.dumps({'courtsideWorkflow':e}),flush=True)
 def report(self):
  with self.lock:return {'retention':'Last 100 failures/slow requests in process memory; resets on restart. No ticket payloads.','endpoints':{k:dict(v) for k,v in self.counts.items()},'events':list(self.events)}

def advisor_state(service):
 if not service:return None
 with service.lock:
  return {'active':service.active,'jobs':[{k:j.get(k) for k in ('id','status','phase','error')} for j in list(service.jobs.values())[-8:]]}

def attach_workflows(base):
 diagnostics=WorkflowDiagnostics()
 class WorkflowHandler(base):
  def _workflow(self,method):
   self.workflow_started=time.monotonic();candidate=self.headers.get('X-Courtside-Request-ID','')
   self.workflow_id=candidate if re.fullmatch(r'[0-9a-f-]{36}',candidate) else str(uuid.uuid4());self.workflow_status=200;self.workflow_error=None
   try:
    path=urlsplit(self.path).path
    if path=='/api/workflows':
     if not allowed_request(self.headers.get('Host',''),self.headers.get('Origin'),mutation=method=='POST'):return self.send_json({'error':'Use the private Courtside app'},403)
     if method=='GET':
      lab=getattr(self,'automatic',None);advisor=getattr(self,'advisor',None);boost=getattr(self,'boost',None)
      return self.send_json({**diagnostics.report(),'lab':dict(lab.progress) if lab else None,'advisor':advisor_state(advisor),'boost':dict(boost.health) if boost else None})
     if self.headers.get('Content-Type','').split(';')[0]!='application/json':return self.send_json({'error':'Send JSON diagnostics'},415)
     length=int(self.headers.get('Content-Length','0'))
     if not 0<length<=2048:return self.send_json({'error':'Diagnostic request is too large'},400)
     data=json.loads(self.rfile.read(length));kind=data.get('kind')
     if kind not in ('error','unhandledrejection'):return self.send_json({'error':'Invalid diagnostic type'},400)
     # Only a type + pathname is accepted. Do not ingest error messages, stack
     # traces, query strings, financial values or user-entered ticket data.
     page=urlsplit(str(data.get('path','/'))).path[:100];key=(page,kind)
     with diagnostics.lock:
      previous=diagnostics.clients.get(key,0)
      if len(diagnostics.clients)>=100:diagnostics.clients.clear()
      diagnostics.clients[key]=time.monotonic()
     if time.monotonic()-previous>=60:diagnostics.record(page,500,0,self.workflow_id,kind,'browser')
     return self.send_json({'recorded':True})
    return getattr(super(),method=='GET' and 'do_GET' or 'do_POST')()
   except (BrokenPipeError,ConnectionResetError):self.workflow_status=499
   except (ValueError,TypeError) as error:
    self.send_json({'error':'Invalid workflow request.','errorType':type(error).__name__},400)
   except Exception as error:
    self.workflow_error=type(error).__name__;self.workflow_status=503
    try:self.send_json({'error':'Application request failed. Retry once or inspect workflow diagnostics.','stage':urlsplit(self.path).path,'errorType':type(error).__name__},503)
    except (BrokenPipeError,ConnectionResetError):pass
   finally:
    if urlsplit(self.path).path.startswith('/api/') and urlsplit(self.path).path!='/api/workflows':diagnostics.record(self.path,self.workflow_status,(time.monotonic()-self.workflow_started)*1000,self.workflow_id,self.workflow_error)
  def do_GET(self):return self._workflow('GET')
  def do_POST(self):return self._workflow('POST')
  def send_json(self,payload,status=200):
   self.workflow_status=status
   if status>=400 and isinstance(payload,dict):payload={**payload,'requestId':getattr(self,'workflow_id',None)};self.workflow_error=payload.get('error')
   return super().send_json(payload,status)
 WorkflowHandler.workflows=diagnostics
 return WorkflowHandler
