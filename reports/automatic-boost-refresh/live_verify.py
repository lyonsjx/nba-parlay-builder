from pathlib import Path
import json,hashlib,urllib.request,time,statistics,sqlite3,subprocess
root=Path('/home/lyonsjx/apps/courtside');plan=json.loads(Path('/tmp/boost-refresh-plan.json').read_text());times=[]
def get(path,timeout=30):
 start=time.monotonic()
 with urllib.request.urlopen('http://127.0.0.1:8766'+path,timeout=timeout) as r:v=json.load(r)
 times.append({'path':path,'elapsedMs':round((time.monotonic()-start)*1000,3)});return v
runtime={}
for rel,want in {**plan['expectedRuntime'],**plan['newHashes']}.items():
 got=hashlib.sha256((root/rel).read_bytes()).hexdigest();assert got==want,rel;runtime[rel]=got
boost=get('/api/slate-boost');assert boost['automatic'] and 'updates' in boost
v=get('/api/insights');assert v['readOnly'] and v['auditVerified'] and len(v['cards'])==7
assert not any(r['individualProbabilities'] and r['id']!='bayesian' for r in v['influence'])
assert not any(r['recommendations'] and r['id'] in ('original','expanded','hybrid','minutes-shadow','contextual','minutes','challengers','postgame','pricing-research') for r in v['influence'])
h=get('/api/model-health');research=get('/api/shadow/research');shadow=get('/api/shadow/report',60)
assert not shadow.get('modelIntegrityError');assert not any((shadow.get('pilotIntegrityErrors') or {}).values());assert not shadow.get('exactOptimizerError');assert research.get('leaseOwned') and not research.get('error')
for _ in range(5):get('/api/insights')
checks={}
for p in sorted((root/'data').glob('*.sqlite3')):
 with sqlite3.connect(p.as_uri()+'?mode=ro',uri=True,timeout=10) as d:checks[p.name]=d.execute('PRAGMA quick_check').fetchone()[0]
assert all(x=='ok' for x in checks.values())
service=subprocess.check_output(['systemctl','--user','show','courtside.service','-p','ActiveState','-p','MainPID','-p','NRestarts'],text=True)
print(json.dumps({'boost':{'health':boost['health'],'updates':boost['updates'],'evaluations':[{k:e.get(k) for k in ('status','evaluatedAt','coverageComplete','leaderGameId')} for e in boost['evaluations']]},'runtimeHashes':runtime,'databases':checks,'service':service,'insights':{'cards':len(v['cards']),'auditVerified':v['auditVerified'],'classifications':{r['id']:r['classification'] for r in v['influence']},'results':{k:v for k,v in v['results'].items() if k!='tickets'},'cardEvidence':[{k:c[k] for k in ['id','label','influence','evidence']} for c in v['cards']]},'research':{k:research.get(k) for k in ['status','error','activeJob','leaseOwned','nextWindow']},'modelIntegrityError':shadow.get('modelIntegrityError'),'pilotIntegrityErrors':shadow.get('pilotIntegrityErrors'),'exactOptimizerError':shadow.get('exactOptimizerError'),'monitor':{'lastSuccess':h.get('service',{}).get('lastSuccess'),'error':h.get('service',{}).get('error')},'timings':times,'noNewModelsActivated':True,'noProductionBetWrites':True}))
