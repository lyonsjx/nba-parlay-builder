"""Bounded normal API reads; records responses without changing offers/models."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import json,urllib.request,time,tarfile
root=Path('/home/lyonsjx/apps/courtside');out=Path('/tmp/coverage-api-before');out.mkdir(exist_ok=True)
tasks=[(g,b,m) for g in ('0022600104','0022600106') for b in ('fanduel','bet365') for m in ('PTS','REB','AST','FG3M')]
def load(t):
 g,b,m=t;path='/api/prop-board?game='+g+'&season=2025-26&type=Regular+Season&metric='+m+'&book='+b;end=time.monotonic()+90
 while True:
  try:
   with urllib.request.urlopen('http://127.0.0.1:8766'+path,timeout=20) as r:v=json.load(r)
  except Exception as e:v={'status':'error','error':str(e),'gameId':g,'book':b,'metric':m}
  if v.get('status')!='loading' or time.monotonic()>end:break
  time.sleep(.5)
 (out/(g+'_'+b+'_'+m+'.json')).write_text(json.dumps(v,separators=(',',':'))+'\n');return {'gameId':g,'book':b,'metric':m,'status':v.get('status'),'rows':len(v.get('rows',[]))}
with ThreadPoolExecutor(max_workers=2) as pool:result=list(pool.map(load,tasks))
for folder,file,target in [('fanlinewire','board.json','raw-fanlinewire.json'),('bet365','board_v1.json','raw-moviodds.json')]:
 p=root/'.cache'/folder/file;v=json.loads(p.read_text());v.pop('keyId',None);(out/target).write_text(json.dumps(v,separators=(',',':'))+'\n')
with tarfile.open('/tmp/coverage-api-before.tgz','w:gz') as tar:
 for p in out.glob('*.json'):tar.add(p,arcname=p.name)
print(json.dumps(result))
