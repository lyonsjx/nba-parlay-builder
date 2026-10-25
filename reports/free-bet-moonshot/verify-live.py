import urllib.request,json,time,uuid,sys
sys.path.insert(0,'/home/lyonsjx/apps/courtside')
from betlog import ticket_snapshot
base='http://127.0.0.1:8766'
def api(path,data=None):
 req=urllib.request.Request(base+path,headers={'Content-Type':'application/json'},data=json.dumps(data).encode() if data is not None else None)
 with urllib.request.urlopen(req,timeout=25) as r:return json.load(r)
job=api('/api/parlay/optimize',{'book':'fanduel','gameId':'0022600008','strategy':'moonshot','stake':5})
for _ in range(160):
 if job['status']!='loading':break
 time.sleep(1);job=api('/api/parlay/jobs/'+job['id'])
assert job['status']=='ready',job.get('error',job['status'])
r=job['result'];assert r['strategy']=='moonshot' and r['goal']['funding']=='bonus' and r['goal']['requiredDecimal']==101 and r['goal']['returnGoal']==500
p=r['primary'];assert p and len(p['legs'])==6
assert all(l['gameId']=='0022600008' and l['recommendation']['effectiveGames']>=10 for l in p['legs'])
assert abs(p['hypotheticalReturn']-5*(p['boostedDecimal']-1))<1e-7
assert p['hypotheticalReturn']+1e-8>=500 and p['cashOutlay']==0
assert len(api('/api/parlay/verify',{'jobId':job['id'],'ticketId':p['id']})['legs'])==6
_,snapshot=ticket_snapshot({'requestId':str(uuid.uuid4()),'funding':'bonus','stake':5,'boostPercent':0,'quotedAmerican':'+10000','legs':p['legs']})
assert snapshot['potentialReturn']==500 and snapshot['cashOutlay']==0
print(json.dumps({'jobId':job['id'],'strategy':r['strategy'],'goal':r['goal'],'coverageComplete':job['coverageComplete'],'eligible':r['diagnostics']['eligible'],'status':r['status'],'provenOptimal':r['search']['provenOptimal'],'primary':{'cashWinnings':p['hypotheticalReturn'],'meanIndependence':p['independentProbability'],'uncertaintyScore':p['conservativeJointHeuristic'],'legs':[{'name':l['name'],'metric':l['metric'],'threshold':l['threshold'],'effectiveGames':l['recommendation']['effectiveGames']} for l in p['legs']]},'pureSnapshotMathVerified':True,'realBetLogged':False,'realWagerPlaced':False}))
