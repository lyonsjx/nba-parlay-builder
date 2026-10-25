"""Run bounded existing gated oneshots for first-install catch-up, never offline."""
import json,subprocess,time
from pathlib import Path
root=Path('/home/lyonsjx/apps/courtside');status=root/'web/postgame-data/worker-status.json'
subprocess.run(['systemctl','--user','set-property','--runtime','courtside-postgame.service','CPUQuota=40%'],check=True)
try:
 for n in range(80):
  subprocess.run(['systemctl','--user','start','courtside-postgame.service'],check=True)
  d=json.loads(status.read_text());print(json.dumps({'pass':n+1,**d}),flush=True)
  if d['status']=='deferred':break
  if not d.get('pending') and not d.get('discoveredEvents') and not d.get('revisedRecords'):break
 else:raise RuntimeError('Catch-up remains queued; normal timer will continue')
finally:
 subprocess.run(['systemctl','--user','set-property','--runtime','courtside-postgame.service','CPUQuota=15%'],check=True)
