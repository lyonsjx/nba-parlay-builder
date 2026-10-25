from pathlib import Path
import urllib.request,json,time,datetime,sqlite3,hashlib,subprocess
ROOT=Path('/home/lyonsjx/apps/courtside');OUT=ROOT/'.model-health-stage-20261023/reports/model-health'
def get(path):
 with urllib.request.urlopen('http://127.0.0.1:8766'+path,timeout=20) as r:return json.load(r)
start=time.monotonic();polls=0;data=None
while time.monotonic()-start<1800:
 data=get('/api/model-health');polls+=1
 if data.get('report',{}).get('complete') and data['report'].get('evaluationVersion')=='model-health-v2' and not data['service']['backlog']:break
 print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'backlog':data.get('service',{}).get('backlog'),'processed':data.get('service',{}).get('ingestion',{}).get('read'),'error':data.get('service',{}).get('error')}),flush=True)
 time.sleep(30)
assert data and data['report']['complete'] and not data['service']['error'],data.get('service')
r=data['report'];assert r['evaluationVersion']=='model-health-v2';assert all(m['integrity']['ok'] for m in r['registry']);assert len(r['registry'])==8
assert r['policy']['noAutomaticRetraining'] and r['policy']['noProductionReplacement']
assert all(not v['automaticallyRetrained'] for v in r['readiness'])
with sqlite3.connect('file:'+str(ROOT/'data/forecasts.sqlite3')+'?mode=ro',uri=True) as db:
 source=db.execute('SELECT count(*) FROM forecasts').fetchone()[0];cursor=json.loads(db.execute("SELECT payload FROM mh_meta WHERE key='cursor'").fetchone()[0]);schema=json.loads(db.execute("SELECT payload FROM mh_meta WHERE key='schema'").fetchone()[0]);tables={name:db.execute('SELECT count(*) FROM '+name).fetchone()[0] for name in ['forecasts','mh_contracts','model_registry','mh_report_runs','mh_events']}
assert schema==1
# Existing verified online backup service; new model metadata and reports included.
subprocess.run(['systemctl','--user','start','courtside-backup.service'],check=True,timeout=55)
latest=max((p for p in Path('/home/lyonsjx/backups/courtside').glob('daily-*') if (p/'COMPLETE').exists()),key=lambda p:p.name);manifest=json.loads((latest/'manifest.json').read_text())
assert manifest['databases']['forecasts.sqlite3']['integrity']=='ok'
assert 'docs/model-health-models.json' in manifest['files']
audit=[p for p in manifest['files'] if p.startswith('reports/model-health/')];assert len(audit)>=2
for name in audit:assert hashlib.sha256((latest/'artifacts'/name).read_bytes()).hexdigest()==manifest['files'][name]
release=json.loads((OUT/'release-runtime.json').read_text());assert all(hashlib.sha256((ROOT/p).read_bytes()).hexdigest()==want for p,want in release.items())
health=get('/api/health');scheduler=data['service']['scheduler'];assert scheduler['leaseOwned'] and not scheduler['error']
value={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'health':health,'registryModels':len(r['registry']),'modelIntegrityAllVerified':True,'sourceSnapshots':source,'ingestionCursor':cursor,'tables':tables,'individual':r['individual']['overall'],'joint':{'primary':r['joint']['primary'],'settled':r['joint']['settled'],'coverage':r['joint']['coverage'],'hybridSelections':r['joint']['hybridSelections']},'manualExact':r['manualExact'],'overallDrift':r['overview']['drift'],'readiness':r['overview']['retraining'],'sportsbook':{k:r['sportsbook'][k] for k in ['observationCount','quoteEntryEvents','validExactQuotes','freshExactQuotes','pricingRatio','journal']},'scheduler':scheduler,'evaluationComplete':True,'reportGeneratedAt':r['generatedAt'],'backlogDrained':True,'auditReports':data['reports'],'backup':{'path':str(latest),'integrity':'ok','registryIncluded':True,'immutableHealthReportsIncluded':audit},'sourceHashesMatch':True,'automaticRetraining':False,'modelPromotion':False,'wagersPlaced':False,'diskTestsRun':False,'productionJournalWritten':False,'polls':polls}
(OUT/'live-verification.json').write_text(json.dumps(value,indent=2));(OUT/'live-dashboard.json').write_text(json.dumps(data))
print(json.dumps({'verified':True,'summaryFile':str(OUT/'live-verification.json'),'sourceSnapshots':source,'scoredIndividual':r['individual']['overall']['n'],'settledJoint':r['joint']['settled'],'drift':r['overview']['drift'],'backup':str(latest)}),flush=True)
