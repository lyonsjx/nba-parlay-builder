import requests,json,collections
from pathlib import Path
r=requests.get('https://fanlinewire.com/odds.json',timeout=25);print('HTTP',r.status_code,'bytes',len(r.content))
if r.ok:
 d=r.json();Path('/home/lyonsjx/apps/courtside/.fanline-probe-20261023.json').write_text(json.dumps(d))
 print('root',list(d) if isinstance(d,dict) else type(d).__name__)
 for k,v in d.items():
  print(k, 'list '+str(len(v)) if isinstance(v,list) else 'dict '+str(list(v)[:18]) if isinstance(v,dict) else str(v)[:140])
