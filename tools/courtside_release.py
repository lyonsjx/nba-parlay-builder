"""Black-Box entry point: audit, test, prepare, deploy, verify and code rollback.
Uses SSH and an exact-path tar, never directory rsync/delete or production fixtures.
"""
from pathlib import Path
from datetime import datetime,timezone
import argparse,hashlib,json,os,shlex,subprocess,sys,tarfile,tempfile,shutil
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from tools.deployment_remote import safe_path,backend_hash,digest,validate_plan
HOST='lyonsjx@hoxbox';REMOTE='/home/lyonsjx/apps/courtside';STATE=ROOT/'.deploy-state'
def run(args,**kw):return subprocess.run(args,check=True,text=True,capture_output=True,**kw)
def git(*args):return run(['git','-C',str(ROOT),*args]).stdout.strip()
def source_digest():return hashlib.sha256(json.dumps({f:digest(ROOT/f) for f in git('ls-files','-z').split('\0') if f and (ROOT/f).is_file()},sort_keys=True,separators=(',',':')).encode()).hexdigest()
def rpc(value):
 script=ROOT/'tools/deployment_remote.py';target='/tmp/courtside-deploy-'+digest(script)[:16]+'.py'
 run(['scp','-q',str(script),HOST+':'+target])
 result=run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10',HOST,'python3 '+shlex.quote(target)],input=json.dumps(value));return json.loads(result.stdout)
def audit(paths=()):
 baseline=json.loads((ROOT/'deploy/bootstrap.json').read_text());v=rpc({'operation':'inspect','baseline':baseline,'paths':list(paths)})
 expected=(v['installed'] or baseline)['runtimeHashes'];drift=[f for f,h in expected.items() if v['runtimeHashes'].get(f)!=h]
 if v['installed'] and not (v.get('version') or {}).get('complete'):raise RuntimeError('Current deployment is incomplete or the backend has not loaded its source revision')
 if drift:raise RuntimeError('Production source drift requires reconciliation: '+', '.join(drift))
 return v

def test():
 from tools.verify_artifacts import verify
 verify();STATE.mkdir(exist_ok=True);start=source_digest();outputs={}
 artifacts=json.loads((ROOT/'deploy/artifacts.json').read_text())
 files=set(f for f in git('ls-files','-z').split('\0') if f)
 files.update(artifacts.get('testSupport',{}));files.update(artifacts.get('historicalDatasets',{}))
 environment={k:v for k,v in os.environ.items() if not k.endswith('_API_KEY') and k not in ('COURTSIDE_BET_DB','COURTSIDE_SHADOW_DB','COURTSIDE_FORECAST_DB','COURTSIDE_EXACT_SHADOW_DB','COURTSIDE_COMPATIBILITY_DB')}
 with tempfile.TemporaryDirectory(prefix='courtside-regression-') as folder:
  isolated=Path(folder)
  for f in files:
   source=ROOT/f
   if source.is_file():dest=isolated/f;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,dest)
  environment['NBA_ODDS_ENV_PATH']=str(isolated/'missing-test-credentials.env')
  commands=[('python',[str(ROOT/'.venv/bin/python'),str(isolated/'tools/test_runner.py')]),('javascript',['node','--test',*map(str,sorted((isolated/'tests').glob('test_*.mjs')))])]
  for name,args in commands:
   with (STATE/(name+'-tests.txt')).open('w') as log:subprocess.run(args,cwd=isolated,env=environment,stdout=log,stderr=subprocess.STDOUT,check=True)
   outputs[name]={'log':str(STATE/(name+'-tests.txt')),'sha256':digest(STATE/(name+'-tests.txt'))}
  reads=isolated/'.deploy-state/research-reads.json'
  if reads.exists():shutil.copy2(reads,STATE/'research-reads.json')
 if start!=source_digest():raise RuntimeError('Source changed while tests ran; rerun against final files')
 value={'sourceDigest':start,'passedAt':datetime.now(timezone.utc).isoformat(),'results':outputs,'machine':os.uname().nodename,'isolatedSourceAndDatabases':True};(STATE/'tests.json').write_text(json.dumps(value,indent=2)+'\n');return value

def prepare(files,backup=None):
 if os.uname().sysname!='Darwin':raise RuntimeError('Build/test on Black-Box; production is not a build host')
 if git('status','--porcelain=v1','--untracked-files=all'):raise RuntimeError('Commit/review local changes before preparing a release')
 attested=json.loads((STATE/'tests.json').read_text())
 if attested['sourceDigest']!=source_digest():raise RuntimeError('Tests do not describe current source')
 commit=git('rev-parse','HEAD');frozen=json.loads((ROOT/'deploy/artifacts.json').read_text())['frozenFiles']
 for f,h in frozen.items():
  if digest(ROOT/f)!=h:raise RuntimeError('Frozen artifact/source changed: '+f)
 files=list(dict.fromkeys(files))
 for f in files:safe_path(ROOT,f,True,frozen);git('ls-files','--error-unmatch','--',f)
 before=audit(files);expected=before['runtimeHashes'];changes={}
 for f in files:
  h=digest(ROOT/f);old=before['selectedHashes'].get(f)
  if old==h:continue
  if old is not None and f not in expected:raise RuntimeError('Production-only file requires explicit source reconciliation: '+f)
  changes[f]={'sha256':h,'before':old,'size':(ROOT/f).stat().st_size}
 if not changes:raise RuntimeError('No changed source files selected')
 rid='r-'+datetime.now(timezone.utc).strftime('%Y%m%dt%H%M%Sz').lower()+'-'+commit[:12]
 from web_assets import asset_revision
 hashes={**expected,**{f:v['sha256'] for f,v in changes.items()}}
 plan={'schema':1,'releaseId':rid,'commit':commit,'sourceDigest':source_digest(),'testAttestation':attested,'requiresRestart':any('/' not in f and f.endswith('.py') for f in changes),'migrations':[],'files':changes,'expectedRuntime':expected,'frozenHashes':frozen,'assetRevision':asset_revision(ROOT/'web'),'backendHash':backend_hash(hashes),'versionEndpoint':True,'backup':{'manifest':backup} if backup else {},'baseRelease':before['installed']}
 if plan['requiresRestart'] and not backup:raise RuntimeError('Supply the completed, off-host-verified backup manifest for a backend release')
 directory=STATE/rid;directory.mkdir(parents=True);(directory/'manifest.json').write_text(json.dumps(plan,indent=2)+'\n')
 with tarfile.open(directory/'source.tar.gz','w:gz') as tar:
  for f in changes:tar.add(ROOT/f,arcname=f,recursive=False)
 return {'manifest':str(directory/'manifest.json'),'bundle':str(directory/'source.tar.gz'),'releaseId':rid,'files':list(changes),'requiresRestart':plan['requiresRestart']}

def deploy(manifest):
 path=Path(manifest);plan=json.loads(path.read_text())
 if git('status','--porcelain=v1','--untracked-files=all') or git('rev-parse','HEAD')!=plan['commit'] or source_digest()!=plan['sourceDigest']:raise RuntimeError('Local source changed since preparation')
 bundle=path.with_name('source.tar.gz');remote='/tmp/courtside-'+plan['releaseId']+'.tar.gz';run(['scp','-q',str(bundle),HOST+':'+remote]);receipt=rpc({'operation':'apply','archive':remote,'plan':plan});(path.parent/'receipt.json').write_text(json.dumps(receipt,indent=2)+'\n');return receipt

def main():
 p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True)
 sub.add_parser('audit');sub.add_parser('test');a=sub.add_parser('prepare');a.add_argument('--files',nargs='+',required=True);a.add_argument('--backup-manifest');a=sub.add_parser('deploy');a.add_argument('manifest');a=sub.add_parser('rollback');a.add_argument('release_id');a.add_argument('--backup-manifest');sub.add_parser('verify');a=p.parse_args()
 if a.command=='test':value=test()
 elif a.command=='prepare':value=prepare(a.files,a.backup_manifest)
 elif a.command=='deploy':value=deploy(a.manifest)
 elif a.command=='rollback':value=rpc({'operation':'rollback','releaseId':a.release_id,'backup':{'manifest':a.backup_manifest} if a.backup_manifest else None})
 else:value=audit()
 print(json.dumps(value,indent=2,allow_nan=False))
if __name__=='__main__':main()
