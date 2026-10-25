"""Read-only deployment smoke checks, run from Black-Box over Tailscale."""
import json,time,urllib.request,urllib.parse,urllib.error
from pathlib import Path
base='https://hoxbox.tail2f7cb5.ts.net:9443';out=Path(__file__).resolve().parent

def request(path,data=None,origin=None):
 headers={}
 if origin:headers['Origin']=origin
 if data is not None:headers['Content-Type']='application/json'
 r=urllib.request.Request(base+path,data=None if data is None else json.dumps(data).encode(),headers=headers)
 try:
  with urllib.request.urlopen(r,timeout=45) as response:return response.status,response.read()
 except urllib.error.HTTPError as e:return e.code,e.read()
checks={}
for path in ('/','/app.js','/style.css','/parlay-lab.js','/parlay-worker.mjs','/parlay-optimizer.mjs','/shadow-validation.html','/shadow-validation.js','/shadow-validation.css','/bet-log.js','/api/health','/api/players','/api/bets','/api/shadow/research','/api/shadow/report'):
 status,body=request(path);checks[path]={'httpStatus':status,'bytes':len(body)};assert status==200,(path,status,body[:100])
s,p=request('/api/analyze?'+urllib.parse.urlencode({'player':'1629029','season':'2025-26','metric':'PRA','window':'10','type':'Regular Season'}));j=json.loads(p);checks['playerResearch']={'httpStatus':s,'games':len(j.get('games',[])),'source':j.get('source'),'stale':j.get('stale',False)};assert s==200 and j.get('games')
s,p=request('/api/tonight');schedule=json.loads(p);checks['schedule']={'httpStatus':s,'date':schedule.get('date'),'games':len(schedule.get('games',[])),'fetchedAt':schedule.get('fetchedAt'),'stale':schedule.get('stale',False)};assert s==200 and schedule.get('games') and not schedule.get('stale')
# Reject an invalid payload without changing a bet or scheduler state. HTTP 415
# demonstrates the private origin passed the access guard; no mutation occurs.
r=urllib.request.Request(base+'/api/bets',data=b'{}',headers={'Origin':base,'Content-Type':'text/plain'})
try:urllib.request.urlopen(r,timeout=10);raise AssertionError('Invalid content type accepted')
except urllib.error.HTTPError as e:assert e.code==415,e.code
status,_=request('/api/bets',{},'https://untrusted.example');assert status==403
checks['sameOriginSecurity']={'privateOriginReachesValidation':True,'crossOriginDenied':True,'realBetsWritten':0}
result={'status':'VERIFIED','privateURL':base,'checkedAt':time.time(),'checks':checks}
(out/'http-verification.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
