import urllib.request,json,time
BASE='http://127.0.0.1:8766'
def request(path,data=None):
 req=urllib.request.Request(BASE+path,data=json.dumps(data).encode() if data is not None else None,headers={'Content-Type':'application/json'})
 with urllib.request.urlopen(req,timeout=30) as r:return json.load(r)
slate=request('/api/tonight');selected=next(g['id'] for g in slate['games'] if g['id']=='0022600008');job=request('/api/parlay/optimize',{'gameId':selected});print(json.dumps({'id':job['id'],'settings':job['settings']}),flush=True)
last=None
for i in range(220):
 job=request('/api/parlay/jobs/'+job['id']);progress=(job['phase'],job['progress']['completed'],job['progress']['verified'])
 if progress!=last:print(json.dumps({'phase':job['phase'],'progress':job['progress']}),flush=True);last=progress
 if job['status']!='loading':break
 time.sleep(1)
assert job['status']=='ready',job.get('error',job['status'])
r=job['result'];assert r['gameMode']=='same-game' and r['gameId']==selected;tickets=[t for t in [r['primary'],*r['alternatives']] if t]
for t in tickets:assert {l['gameId'] for l in t['legs']}=={selected}
assert r['primary'],'No same-game result available under the default constraints'
verified=request('/api/parlay/verify',{'jobId':job['id'],'ticketId':r['primary']['id']});assert {l['gameId'] for l in verified['legs']}=={selected}
summary={'jobId':job['id'],'settings':job['settings'],'status':r['status'],'coverage':job['progress'],'coverageComplete':job['coverageComplete'],'search':r['search'],'primary':{'gameId':r['primary']['legs'][0]['gameId'],'gameLabel':r['primary']['legs'][0]['gameLabel'],'legs':[{'name':l['name'],'metric':l['metric'],'threshold':l['threshold'],'gameId':l['gameId']} for l in r['primary']['legs']],'hypotheticalReturn':r['primary']['hypotheticalReturn'],'independentProbability':r['primary']['independentProbability']},'alternativesSingleGame':True,'copyVerification':True,'realBetslipModified':False}
print('RESULT '+json.dumps(summary),flush=True)
