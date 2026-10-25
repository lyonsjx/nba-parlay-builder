import urllib.request,json,time
base='http://127.0.0.1:8766'
def request(path,data=None):
 req=urllib.request.Request(base+path,data=json.dumps(data).encode() if data is not None else None,headers={'Content-Type':'application/json'})
 with urllib.request.urlopen(req,timeout=30) as r:return json.load(r)
x=request('/api/parlay/optimize',{'gameId':'0022600099','returnGoal':250})
for _ in range(160):
 x=request('/api/parlay/jobs/'+x['id']);print(json.dumps({'status':x['status'],'progress':x['progress']}),flush=True)
 if x['status']!='loading':break
 time.sleep(1)
assert x['status']=='ready',x.get('error',x['status']);assert x['coverageComplete'],x['coverage'];assert x['progress']['verified']==4
r=x['result'];assert r['primary'],r['status'];assert len(r['primary']['legs'])==6;assert {l['gameId'] for l in r['primary']['legs']}=={'0022600099'};assert all(l.get('sourceProvider')=='fanlinewire' for l in r['primary']['legs'])
verified=request('/api/parlay/verify',{'jobId':x['id'],'ticketId':r['primary']['id']});assert len(verified['legs'])==6
boards={}
for metric in ['PTS','REB','AST','FG3M']:
 b=request('/api/prop-board?game=0022600099&season=2026-27&type=Regular+Season&metric='+metric+'&book=fanduel');assert b.get('sourceProvider')=='fanlinewire';boards[metric]={'status':b['status'],'source':b['source'],'pricesAt':b.get('pricesAt'),'rows':len(b['rows']),'feedUsage':b.get('feedUsage')}
print('RESULT '+json.dumps({'jobId':x['id'],'coverageComplete':True,'coverage':x['coverage'],'progress':x['progress'],'boards':boards,'primary':{'gameId':r['primary']['legs'][0]['gameId'],'gameLabel':r['primary']['legs'][0]['gameLabel'],'totalReturn':r['primary']['hypotheticalReturn'],'independentProbability':r['primary']['independentProbability'],'legs':[{'name':l['name'],'metric':l['metric'],'threshold':l['threshold'],'american':l['american'],'sourceProvider':l['sourceProvider']} for l in r['primary']['legs']]},'search':r['search'],'copyVerified':True,'betSlipModified':False}),flush=True)
