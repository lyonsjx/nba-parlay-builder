import json,pathlib
from cpsat import solve
here=pathlib.Path(__file__).resolve().parent;out=[]
for c in json.loads((here/'integer-correctness-cases.json').read_text()):
 r=solve(c['problem']);ref=c['reference'];gap=ref['logScore']-r['logScore'];out.append({'case':c['name'],'originalLogScoreGap':gap,'withinScalingRegretBound':gap<=9e-8,'contractsMatch':ref['keys']==r['selectedKeys'],'selectedLegCount':len(r['selectedKeys']),'referenceLegCount':ref['legCount'],'status':r['status'],'originalFloatOptimalityClaim':False})
(here/'integer-correctness-results.json').write_text(json.dumps(out,indent=2));print(json.dumps(out))
