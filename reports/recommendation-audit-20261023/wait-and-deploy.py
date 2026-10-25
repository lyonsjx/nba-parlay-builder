"""Bounded waits for an idle scanner; never disable the scheduler or interrupt a scan."""
import json,time,subprocess,datetime
from pathlib import Path
r=Path('/Users/jameslyons/projects/courtside-fanduel-source-staging-20261023/reports/recommendation-audit-20261023')
command=['ssh','hoxbox','python3 /home/lyonsjx/apps/courtside/.recommendation-audit-stage-20261023/deploy.py']
for attempt in range(20):
 p=subprocess.run(command,capture_output=True,text=True)
 if p.returncode==0:
  data=json.loads(p.stdout);assert data['deployed'];(r/'deployment.json').write_text(p.stdout);print(json.dumps({'status':'deployed','attempt':attempt+1,'at':datetime.datetime.now(datetime.timezone.utc).isoformat()}),flush=True);break
 if 'Research busy or unhealthy' not in p.stderr:raise RuntimeError(p.stderr)
 print(json.dumps({'status':'waiting-for-idle','attempt':attempt+1,'at':datetime.datetime.now(datetime.timezone.utc).isoformat()}),flush=True)
 time.sleep(20)
else:raise RuntimeError('Scanner did not reach an idle release window')
