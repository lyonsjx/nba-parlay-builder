from pathlib import Path
import json,hashlib,subprocess
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).parent
release='visual-redesign-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
expected=json.loads((ROOT/'reports/model-challengers/live-after.json').read_text())['runtimeHashes']
for rel,want in json.loads((OUT/'before/manifest.json').read_text()).items():
 if rel.startswith('web/'):expected[rel]=want
spec={'expectedRuntime':expected}
(OUT/'release-spec.json').write_text(json.dumps({'releaseId':release,**spec},indent=2)+'\n')
subprocess.run(['scp',str(ROOT/'reports/sgp-pricing-intelligence/live_audit.py'),'hoxbox:/tmp/courtside-visual-audit.py'],check=True,capture_output=True)
audit=f'/home/lyonsjx/apps/courtside/.{release}/before.json'
r=subprocess.run(['ssh','hoxbox','python3','/tmp/courtside-visual-audit.py','before',audit],input=json.dumps(spec),text=True,capture_output=True,check=True)
(OUT/'live-before.json').write_text(r.stdout)
script='''import json,urllib.request,subprocess
r={k:subprocess.check_output(['systemctl','--user','show','courtside.service','-p',k,'--value'],text=True).strip() for k in ('MainPID','ActiveState','NRestarts','ActiveEnterTimestamp')}
r['research']=json.load(urllib.request.urlopen('http://127.0.0.1:8766/api/shadow/research',timeout=40))
print(json.dumps(r))'''
r=subprocess.run(['ssh','hoxbox','python3','-'],input=script,text=True,capture_output=True,check=True);(OUT/'service-before.json').write_text(r.stdout)
print(json.dumps({'releaseId':release,'runtimeFilesChecked':len(expected),'service':json.loads(r.stdout)['ActiveState'],'researchStatus':json.loads(r.stdout)['research'].get('status')}))
