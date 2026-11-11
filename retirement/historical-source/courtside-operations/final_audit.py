from pathlib import Path
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from tempfile import TemporaryDirectory
import hashlib,json,os,sqlite3,subprocess,sys,urllib.request
ROOT=Path('/home/lyonsjx/apps/courtside');OUT=ROOT/'reports/hoxbox-migration/unattended-audit';now=datetime.now(timezone.utc);et=ZoneInfo('America/Toronto');sys.path.insert(0,str(ROOT))
def stamp(s):return datetime.fromisoformat(s.replace('Z','+00:00'))
def readapi(path):
 with urllib.request.urlopen('http://127.0.0.1:8766'+path,timeout=30) as r:return json.load(r)
def query(name,sql):
 db=sqlite3.connect('file:'+str(ROOT/'data'/name)+'?mode=ro',uri=True,timeout=10)
 try:return db.execute(sql).fetchall()
 finally:db.close()
r=readapi('/api/shadow/research');shadow=readapi('/api/shadow/report');bets=readapi('/api/bets');schedule=readapi('/api/tonight')
assert r['status']=='running' and r['config']['enabled'] and r['leaseOwned'] and not r['startupChecks']['modelErrors']
from research_state import config
assert config(r['config']['config'])==r['config']['config']
before=json.loads((OUT/'before.json').read_text());source={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in before['sourceHashes']};assert source==before['sourceHashes']
immutable={}
for name,table,columns in [('bets.sqlite3','bets','id,payload,created_at,request_id'),('shadow_forecasts.sqlite3','forecasts','id,payload,predicted_at,is_primary'),('forecasts.sqlite3','forecasts','*')]:
 rows=query(name,'SELECT '+columns+' FROM '+table+' ORDER BY id');immutable[name]={'rows':len(rows),'sha256':hashlib.sha256(repr(rows).encode()).hexdigest()};assert immutable[name]==before['immutableRows'][name],name
 assert query(name,'PRAGMA integrity_check')==[('ok',)]
commits=query('shadow_forecasts.sqlite3','SELECT committed_at,earliest_tipoff FROM pilot_commits WHERE eligible=1');assert all(stamp(a)<stamp(b) for a,b in commits)
model_payloads=[json.loads(x[0]) for x in query('shadow_forecasts.sqlite3',"SELECT payload FROM forecasts WHERE json_extract(payload,'$.collection.origin')='automated'")];assert all(set(p['models'])=={'A','B','C','H'} for p in model_payloads)
with TemporaryDirectory(prefix='courtside-adapter-audit-',dir='/dev/shm') as temp:
 os.environ['COURTSIDE_FORECAST_DB']=temp+'/forecasts.sqlite3'
 import points_feed,moviodds_feed
 for line in (Path.home()/'.config/courtside/odds.env').read_text().splitlines():
  if line.startswith('THE_ODDS_API_KEY='):os.environ['THE_ODDS_API_KEY']=line.split('=',1)[1]
 assert points_feed.api_key() and set(moviodds_feed.GROUPS)>={'PTS','REB','AST','FG3M'}
 from shadow_pilot import ProspectiveModels
 models=ProspectiveModels();assert not models.errors
from nba_api.stats.endpoints import scoreboardv3
from matchups import normalize_scoreboard
from research_scheduler import windows
nextday=(now.astimezone(et).date()+timedelta(days=1)).isoformat();raw=scoreboardv3.ScoreboardV3(game_date=nextday,league_id='00',timeout=15).get_dict();tomorrow={'date':nextday,'games':normalize_scoreboard(raw,nextday)}
midnight=datetime.fromisoformat(nextday).replace(tzinfo=et);planned=windows(tomorrow,r['config']['config'],midnight+timedelta(seconds=1));future=[x for x in planned if x['initialStatus']=='future'];first=min(future,key=lambda x:x['dueAt']) if future else None
logs=sorted(Path('/var/lib/smartmontools').glob('attrlog.*.ata.csv'));parts=[p.strip() for p in logs[-1].read_text().splitlines()[-1].split(';')];values={int(parts[i]):int(parts[i+2]) for i in range(1,len(parts)-2,3)}
service=subprocess.check_output(['systemctl','--user','show','courtside.service','-p','MainPID','-p','NRestarts','-p','ActiveState','-p','ExecMainStartTimestamp'],text=True);assert 'MainPID=993965' in service and 'ActiveState=active' in service
proc=subprocess.check_output(['ps','-u','lyonsjx','-o','pid=,comm=,args='],text=True).splitlines();app=[p.strip() for p in proc if len(p.split(None,2))==3 and p.split(None,2)[1].startswith('python') and 'server.py --port 8766' in p];assert len(app)==1
cached=[]
for path in (ROOT/'.cache/nba').glob('bet_result_*.json'):
 data=json.loads(path.read_text());cached.append({k:data.get(k) for k in ('id','status','statusText','source','fetchedAt')})
result={'checkedAt':now.isoformat(),'overallStatus':'WARNING','applicationStatus':'READY','service':service,'applicationProcess':app,'productionRestartedDuringAudit':False,'configuration':r['config'],'schedulerStatus':r['status'],'leaseOwned':r['leaseOwned'],'lastScheduleSuccess':r['lastScheduleSuccess'],'lastCompletedResearch':r['lastCompletedRun'],'currentNextWindow':r['nextWindow'],'tonight':{'date':schedule['date'],'games':schedule['games'],'eligiblePregameGames':sum(x['eligibleGames'] for x in r['books'].values())//2},'nextExpectedRunET':stamp(first['dueAt']).astimezone(et).isoformat() if first else None,'nextRunStatus':'Expected from official next-day NBA schedule and unchanged windows; not yet enqueued before Eastern date rollover','nextDayGames':tomorrow['games'],'nextExpectedWindow':first,'collection':r['collection'],'allFourModelEntriesArchived':len(model_payloads),'eligibleCommitReceiptsBeforeTipoff':len(commits),'immutableRowsUnchanged':immutable,'protectedSourceHashesUnchanged':source,'liveDatabaseIntegrity':'ok for all three','frozenModelsLoad':True,'bothAdaptersInitialize':True,'shadowSettlement':shadow['settlementService'],'betSettlement':bets['check'],'NBASettlementCache':cached,'SMART':{'source':str(logs[-1]),'sampleMtime':datetime.fromtimestamp(logs[-1].stat().st_mtime,timezone.utc).isoformat(),'drive':'FUJITSU MHZ2160BH FFS G1','rotatingHDD':True,'reallocated':values[5],'pending':values[197],'uncorrectable':values[198],'powerOnHours':values[9],'staleUDisksBadSectorValueNotUsed':True},'health':json.loads((Path.home()/'.local/state/courtside-ops/health.json').read_text()),'offhost':json.loads((Path.home()/'.local/state/courtside-ops/offhost.json').read_text()),'externalNotificationsConfigured':False,'rebootTested':False,'futureCollectionClaimedSuccessful':False}
(OUT/'verification.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps({k:result[k] for k in ('applicationStatus','nextExpectedRunET','currentNextWindow','eligibleCommitReceiptsBeforeTipoff','allFourModelEntriesArchived','liveDatabaseIntegrity','frozenModelsLoad','bothAdaptersInitialize','SMART')}))
