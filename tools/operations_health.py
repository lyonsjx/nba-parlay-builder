"""Ten-minute read-only Courtside health audit; change-only journald diagnostics."""
from pathlib import Path
from datetime import datetime,timezone,timedelta
import argparse,hashlib,json,os,re,shutil,sqlite3,subprocess,sys,time,urllib.request
ROOT=Path('/home/lyonsjx/apps/courtside');STATE=Path('/home/lyonsjx/.local/state/courtside-ops');BACKUPS=Path('/home/lyonsjx/backups/courtside')
CORE=('bets.sqlite3','forecasts.sqlite3','shadow_forecasts.sqlite3')
PINS={'reports/joint-probability-2025-26/historical-dependency-v1.json':'5204f8a98715f90b4d6d5bf3b00f6566a4884b7ed6e9cbd32e7936cc2356cf18','reports/joint-probability-expanded/historical-dependency-expanded-v1.json':'3bf9713c2a2d0f808d76eb4d2a40d7c29f190e5702c2efc330226fa55e8318e0','reports/shadow-validation/three-model-pilot/hybrid-policy.json':'005f442025358e51d7471c618bf5a5c8f33f18d6737e3b7b591911cfe68a4d50'}
def instant(s):return datetime.fromisoformat(s.replace('Z','+00:00'))
def age(s,now):return (now-instant(s)).total_seconds() if s else float('inf')
def command(args):return subprocess.run(args,capture_output=True,text=True,timeout=15)
def get(path):
 with urllib.request.urlopen('http://127.0.0.1:8766'+path,timeout=20) as r:return json.load(r)
def collect(previous,now):
 out={'serviceActive':False,'databases':{},'frozenArtifacts':{},'collectedAt':now.isoformat()}
 s=command(['systemctl','--user','is-active','courtside.service']);out['serviceActive']=s.stdout.strip()=='active'
 for key,path in [('research','/api/shadow/research'),('journal','/api/bets')]:
  try:out[key]=get(path)
  except Exception as e:out[key+'Error']=type(e).__name__
 try:out['settlement']=get('/api/shadow/report').get('settlementService')
 except Exception as e:out['settlementError']=type(e).__name__
 for name in CORE:
  db=None
  try:
   db=sqlite3.connect('file:'+str(ROOT/'data'/name)+'?mode=ro',uri=True,timeout=5);db.execute('PRAGMA query_only=ON')
   table='bets' if name=='bets.sqlite3' else 'forecasts';out['databases'][name]={'accessible':True,'rows':db.execute('SELECT count(*) FROM '+table).fetchone()[0]}
  except Exception as e:out['databases'][name]={'accessible':False,'errorType':type(e).__name__}
  finally:
   if db:db.close()
 for relative,expected in PINS.items():
  try:out['frozenArtifacts'][relative]=hashlib.sha256((ROOT/relative).read_bytes()).hexdigest()==expected
  except OSError:out['frozenArtifacts'][relative]=False
 usage=shutil.disk_usage(ROOT);out['disk']={'free':usage.free,'fractionFree':usage.free/usage.total}
 generations=sorted(p for p in BACKUPS.glob('daily-*') if (p/'COMPLETE').is_file())
 if generations:
  latest=generations[-1]
  try:
   m=json.loads((latest/'manifest.json').read_text());out['backup']={'generation':latest.name,'createdAt':m['createdAt'],'integrityVerified':set(CORE)<=set(m['databases']) and all(v.get('integrity')=='ok' for v in m['databases'].values())}
  except Exception as e:out['backup']={'errorType':type(e).__name__}
 try:out['offhost']=json.loads((STATE/'offhost.json').read_text())
 except (OSError,ValueError):out['offhost']=None
 since=previous.get('collectedAt') or (now-timedelta(minutes=15)).isoformat()
 try:logs=command(['journalctl','--user','-u','courtside.service','--since',since,'-n','500','-o','json','--no-pager'])
 except (subprocess.TimeoutExpired,OSError) as e:out['journalReadError']=type(e).__name__;logs=subprocess.CompletedProcess([],1,stdout='')
 errors=[]
 for line in logs.stdout.splitlines():
  try:
   row=json.loads(line);message=row.get('MESSAGE','')
   if re.search(r'Traceback \(most recent call last\)|disk I/O error|database disk image is malformed|No space left on device|Out of memory|segfault',message,re.I):errors.append(message[:350])
  except (ValueError,TypeError):continue
 out['recentApplicationErrors']=errors
 smartlogs=sorted(Path('/var/lib/smartmontools').glob('attrlog.*.ata.csv'))
 if smartlogs:
  try:
   log=smartlogs[-1];parts=[x.strip() for x in log.read_text().splitlines()[-1].split(';')];values={int(parts[i]):int(parts[i+2]) for i in range(1,len(parts)-2,3)}
   out['smart']={'sampleMtime':datetime.fromtimestamp(log.stat().st_mtime,timezone.utc).isoformat(),'reallocated':values.get(5),'pending':values.get(197),'uncorrectable':values.get(198),'powerOnHours':values.get(9),'daemonActive':command(['systemctl','is-active','smartmontools.service']).stdout.strip()=='active'}
  except Exception as e:out['smart']={'errorType':type(e).__name__}
 return out

def assess(data,now):
 critical=[];warnings=[]
 if data.get('journalReadError'):warnings.append('Application log coverage unavailable: '+data['journalReadError'])
 if not data.get('serviceActive'):critical.append('Courtside systemd service is not active')
 r=data.get('research')
 if not r:critical.append('Research health API is unavailable: '+data.get('researchError','unknown'))
 else:
  if not r.get('config',{}).get('enabled'):critical.append('Research collection is disabled')
  if not r.get('leaseOwned'):critical.append('Research scheduler does not own a valid lease')
  if r.get('status') in ('stopped','standby','unavailable'):critical.append('Research scheduler status: '+str(r.get('status')))
  elif r.get('status')!='running':warnings.append('Research scheduler status: '+str(r.get('status'))+'; '+str(r.get('error')))
  if age(r.get('lastScheduleSuccess'),now)>1800:critical.append('No successful NBA schedule discovery for over 30 minutes')
  elif age(r.get('lastScheduleSuccess'),now)>900:warnings.append('NBA schedule discovery is over 15 minutes old')
  if (r.get('startupChecks') or {}).get('modelErrors'):critical.append('Frozen model startup check failed')
  runs=r.get('recent',[])
  for run in runs:
   if run['status']=='failed' and age(run.get('finished_at'),now)<86400:warnings.append('Research scan exhausted retries: '+run['book']+' '+run['id'][:12])
   if run['status']=='running' and age(run.get('started_at'),now)>3600:critical.append('Research run has been running for more than one hour: '+run['id'][:12])
  # A quiet night/off-day is valid. Never classify last collection as stale just
  # because its timestamp is old; actual pending/failed windows supply context.
  for run in runs:
   if run['status'] in ('planned','retry'):
    due=run.get('next_retry') or run['request'].get('dueAt')
    if due and age(due,now)>600:critical.append('Research work is overdue by over 10 minutes: '+run['id'][:12])
 for name in CORE:
  if not data.get('databases',{}).get(name,{}).get('accessible'):critical.append('SQLite unavailable: '+name)
 if not data.get('frozenArtifacts') or not all(data['frozenArtifacts'].values()):critical.append('Frozen artifact hash mismatch or missing file')
 disk=data.get('disk',{})
 if disk.get('free',0)<2*1024**3 or disk.get('fractionFree',0)<.05:critical.append('Disk space below 2 GiB or 5%')
 elif disk['free']<5*1024**3 or disk['fractionFree']<.10:warnings.append('Disk space below 5 GiB or 10%')
 backup=data.get('backup',{})
 if not backup.get('integrityVerified'):critical.append('No complete integrity-verified local backup')
 elif age(backup.get('createdAt'),now)>30*3600:critical.append('Local verified backup is over 30 hours old')
 off=data.get('offhost')
 if not off:warnings.append('No verified off-host backup acknowledgement')
 elif age(off.get('backupCreatedAt'),now)>30*3600:warnings.append('Off-host backup is over 30 hours old; Black-Box may be asleep or offline')
 settlement=data.get('settlement')
 if not settlement:critical.append('Shadow settlement health unavailable')
 elif settlement.get('error'):critical.append('Shadow settlement error: '+str(settlement['error'])[:200])
 elif age(settlement.get('lastFinishedAt'),now)>1800:critical.append('Shadow settlement has not completed a pass in over 30 minutes')
 j=data.get('journal',{}).get('check')
 if not j:critical.append('Bet settlement health unavailable')
 elif age(j.get('lastFinishedAt'),now)>1800:critical.append('Bet settlement has not completed a pass in over 30 minutes')
 elif j.get('unavailableGames'):warnings.append('Bet settlement could not obtain '+str(j['unavailableGames'])+' game box scores on its last pass')
 if data.get('recentApplicationErrors'):critical.append('Recent application error: '+data['recentApplicationErrors'][-1])
 smart=data.get('smart')
 if smart:
  if smart.get('pending',0) or smart.get('uncorrectable',0):critical.append('SMART reports pending or uncorrectable sectors; protect data and replace disk')
  elif smart.get('reallocated',0):warnings.append('SMART reports reallocated sectors; compare trend and plan disk replacement')
  if not smart.get('daemonActive'):warnings.append('SMART monitoring daemon is not active')
  if age(smart.get('sampleMtime'),now)>6*3600:warnings.append('SMART attribute log is over six hours old or unavailable')
 return {'status':'CRITICAL' if critical else 'WARNING' if warnings else 'READY','critical':sorted(set(critical)),'warnings':sorted(set(warnings))}

def main():
 os.umask(0o077);STATE.mkdir(parents=True,exist_ok=True);statefile=STATE/'health.json'
 try:previous=json.loads(statefile.read_text())
 except (OSError,ValueError):previous={}
 now=datetime.now(timezone.utc)
 try:data=collect(previous,now);result=assess(data,now)
 except Exception as e:data={'collectedAt':now.isoformat()};result={'status':'CRITICAL','critical':['Health check itself failed: '+type(e).__name__+': '+str(e)[:200]],'warnings':[]}
 research=data.get('research') or {};summary={**result,'collectedAt':data['collectedAt'],'lastCompletedResearch':research.get('lastCompletedRun'),'lastScheduleSuccess':research.get('lastScheduleSuccess'),'nextWindow':research.get('nextWindow'),'activeResearchJob':research.get('activeJob'),'collection':research.get('collection'),'databases':data.get('databases'),'disk':data.get('disk'),'backup':data.get('backup'),'offhost':data.get('offhost'),'settlement':data.get('settlement'),'betChecker':data.get('journal',{}).get('check'),'frozenArtifacts':data.get('frozenArtifacts'),'smart':data.get('smart'),'journalReadError':data.get('journalReadError')}
 changed=any(summary.get(k)!=previous.get(k) for k in ('status','critical','warnings'))
 if changed or age(previous.get('lastLoggedAt'),now)>=6*3600:
  priority={'READY':6,'WARNING':4,'CRITICAL':3}[summary['status']];print('<'+str(priority)+'>COURTSIDE '+summary['status']+': '+('; '.join(summary['critical']+summary['warnings']) or 'service, scheduler, databases, settlement, backups and disk space healthy'),flush=True);summary['lastLoggedAt']=now.isoformat()
 else:summary['lastLoggedAt']=previous.get('lastLoggedAt')
 tmp=statefile.with_suffix('.tmp');tmp.write_text(json.dumps(summary,indent=2)+'\n');tmp.replace(statefile)
 return 1 if summary['status']=='CRITICAL' else 0
if __name__=='__main__':sys.exit(main())
