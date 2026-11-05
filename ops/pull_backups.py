"""Pull only completed generations over authenticated Tailscale SSH; retry on wake."""
from pathlib import Path
from datetime import datetime,timezone
import fcntl,json,os,re,shlex,subprocess,sys
from verify_backup import verify
from backup_retention import clean_transfers, clean_transfer_files, rotate, verified
os.umask(0o077)
HOME=Path('/Users/jameslyons');OPS=HOME/'courtside-operations';DEST=HOME/'courtside-offhost-backups'/'hoxbox';DEST.mkdir(parents=True,exist_ok=True,mode=0o700)
SSH=['/usr/bin/ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-o','ServerAliveInterval=15','-o','ServerAliveCountMax=2','-o','HostName=100.110.83.107','-o','HostKeyAlias=10.0.0.79']
def now():return datetime.now(timezone.utc).isoformat()
def run(args,**kw):return subprocess.run(args,check=True,capture_output=True,text=True,timeout=kw.pop("timeout",300),**kw)
statefile=OPS/'offhost-state.json';lock=(OPS/'offhost.lock').open('w')
try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
except BlockingIOError:sys.exit(0)
state=json.loads(statefile.read_text()) if statefile.exists() else {};state['lastAttemptAt']=now();copied=[]
try:
 remote="python3 -c 'from pathlib import Path;import json;print(json.dumps(sorted(p.name for p in Path(\"/home/lyonsjx/backups/courtside\").glob(\"daily-*\") if (p/\"COMPLETE\").is_file())))'"
 names=json.loads(run(SSH+['hoxbox',remote]).stdout);assert names,'No completed backups available'
 # Bound backfill and retained copies to the two newest production generations.
 targets=names[-2:]
 clean_transfers(DEST,preserve={'.incoming-'+name for name in targets})
 for name in targets:
  assert re.fullmatch(r'daily-[0-9TZ.]+',name), 'Unexpected generation name'
  dest=DEST/name
  if not verified(dest,offhost=True):
   assert not dest.exists(),'Existing unverified generation needs inspection; never overwrite'
   incoming=DEST/('.incoming-'+name);incoming.mkdir(exist_ok=True,mode=0o700)
   assert not incoming.is_symlink(),'Linked transfer directory refused'
   run(['/usr/bin/rsync','-az','--partial-dir=.rsync-partial','-e',' '.join(shlex.quote(x) for x in SSH),'hoxbox:/home/lyonsjx/backups/courtside/'+name+'/',str(incoming)+'/'],timeout=1800)
   clean_transfer_files(incoming)
   result=verify(incoming);result.update(generation=name,verifiedAt=now(),physicallySeparateHost='Black-Box')
   (incoming/'OFFHOST-VERIFIED.json').write_text(json.dumps(result,indent=2)+'\n')
   assert not dest.exists(),'Existing generation needs inspection; never overwrite'
   incoming.rename(dest);copied.append(name)
 rotation=rotate(DEST,offhost=True)
 clean_transfers(DEST)
 latest=DEST/names[-1];receipt=json.loads((latest/'OFFHOST-VERIFIED.json').read_text())
 ack={'destination':'Black-Box','generation':names[-1],'backupCreatedAt':receipt['createdAt'],'verifiedAt':receipt['verifiedAt'],'lastSuccessfulPullAt':now(),'retention':'Two newest verified generations','requiresMacAwakeForNewCopies':True}
 run(SSH+['hoxbox','umask 077; mkdir -p /home/lyonsjx/.local/state/courtside-ops; cat > /home/lyonsjx/.local/state/courtside-ops/offhost.json.tmp; mv /home/lyonsjx/.local/state/courtside-ops/offhost.json.tmp /home/lyonsjx/.local/state/courtside-ops/offhost.json'],input=json.dumps(ack)+'\n')
 state.update(status='VERIFIED',lastSuccessAt=now(),lastError=None,copied=copied,generations=len(rotation['kept']),rotation=rotation,latest=ack)
 if copied:print('OFFHOST VERIFIED: copied and integrity-checked '+str(len(copied))+' generations to '+str(DEST),flush=True)
except Exception as e:
 state.update(status='WARNING',lastError=type(e).__name__+': '+str(e)[:500]);print('OFFHOST BACKUP WARNING: '+state['lastError'],file=sys.stderr,flush=True)
finally:
 temp=statefile.with_suffix('.tmp');temp.write_text(json.dumps(state,indent=2)+'\n');temp.replace(statefile)
sys.exit(0 if state['status']=='VERIFIED' else 1)
