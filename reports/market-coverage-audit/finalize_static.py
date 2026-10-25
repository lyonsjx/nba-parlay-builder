"""Atomic coverage-label clarification; no backend restart or database writes."""
from pathlib import Path
import hashlib,json,os,shutil,subprocess
root=Path('/home/lyonsjx/apps/courtside');stage=Path('/tmp/coverage-static');plan=json.loads((stage/'static-plan.json').read_text());sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for f,h in plan['expectedRuntime'].items():
 if sha(root/f)!=h:raise RuntimeError('Unexpected runtime change: '+f)
pid=subprocess.check_output(['systemctl','--user','show','courtside.service','-p','MainPID','--value'],text=True).strip();rollback=root/'.coverage-static-20261024/rollback'
for f,h in plan['newHashes'].items():
 source=stage/Path(f).name
 if sha(source)!=h:raise RuntimeError('Staged hash mismatch')
 old=rollback/f;old.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/f,old)
 temp=(root/f).with_suffix('.coverage-final');shutil.copy2(source,temp);os.replace(temp,root/f)
 if sha(root/f)!=h:raise RuntimeError('Static replacement mismatch')
if subprocess.check_output(['systemctl','--user','show','courtside.service','-p','MainPID','--value'],text=True).strip()!=pid:raise RuntimeError('Unexpected restart')
Path('/tmp/deployment-plan.json').write_text(json.dumps(plan));print(json.dumps({'status':'deployed','files':plan['newHashes'],'restart':False,'pid':pid,'databaseWrites':0,'reason':'Count received priced categories as loaded independently of pending NBA model-history work'}))
