import json,time,urllib.request
base='http://127.0.0.1:8766'
def get(path,data=None):
 q=urllib.request.Request(base+path,headers={'Content-Type':'application/json'},data=json.dumps(data).encode() if data is not None else None)
 with urllib.request.urlopen(q,timeout=25) as r:return json.load(r)
def run(data):
 job=get('/api/parlay/optimize',data)
 for _ in range(130):
  if job['status']!='loading':return job
  time.sleep(1);job=get('/api/parlay/jobs/'+job['id'])
 raise RuntimeError('Verification timed out')
cutoff=run({'book':'fanduel','gameId':'0022600099'})
assert cutoff['status']=='error' and '4:00 PM ET' in cutoff['error'] and 'current totals' in cutoff['error'],cutoff
print(json.dumps({'cutoffVerified':True,'message':cutoff['error']}),flush=True)
job=run({'book':'fanduel','gameId':'0022600008'})
assert job['status']=='ready',job.get('error')
r=job['result'];assert r['optimizerVersion']=='evidence-group-branch-bound-v3';assert r['evidencePolicy']=='interactive-effective-10-lower-score-v1'
primary=r.get('primary')
if primary:
 assert len(primary['legs'])==6 and {l['gameId'] for l in primary['legs']}=={'0022600008'}
 assert all(l['recommendation']['effectiveGames']>=10 and l.get('sourceProvider')=='fanlinewire' for l in primary['legs'])
 assert abs(primary['conservativeJointHeuristic']-r['search']['objectiveValue'])<1e-12
 verified=get('/api/parlay/verify',{'jobId':job['id'],'ticketId':primary['id']});assert len(verified['legs'])==6
print('RESULT '+json.dumps({'status':job['status'],'jobId':job['id'],'coverageComplete':job['coverageComplete'],'coverage':job['coverage'],'optimizerStatus':r['status'],'diagnostics':r['diagnostics'],'search':r['search'],'primary':{'mean':primary['independentProbability'],'uncertaintyScore':primary['conservativeJointHeuristic'],'hypotheticalReturn':primary['hypotheticalReturn'],'legs':[{'name':l['name'],'metric':l['metric'],'threshold':l['threshold'],'effectiveGames':l['recommendation']['effectiveGames']} for l in primary['legs']]} if primary else None,'betSlipModified':False,'cutoffMessage':cutoff['error']}),flush=True)
