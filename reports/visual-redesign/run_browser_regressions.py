from pathlib import Path
import subprocess,json
OUT=Path(__file__).parent;results=[]
for name,path in [('visual','verify_browser.cjs'),('pricing','browser-pricing.cjs'),('compatibility','regression-artifacts/compatibility-browser.cjs'),('slip','regression-artifacts/slip-browser.cjs'),('health','regression-artifacts/health-browser.cjs')]:
 with (OUT/(name+'-browser.txt')).open('w') as f:r=subprocess.run(['node',str(OUT/path)],stdout=f,stderr=subprocess.STDOUT)
 results.append({'suite':name,'exitCode':r.returncode});print(name,r.returncode,flush=True)
 if r.returncode:break
(OUT/'browser-suite-status.json').write_text(json.dumps(results,indent=2)+'\n')
raise SystemExit(any(r['exitCode'] for r in results))
