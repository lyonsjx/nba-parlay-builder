"""Two documented public provider API reads, no bookmaker scraping or wagers."""
from pathlib import Path
import urllib.request,json,time
out=Path('/tmp/coverage-movi-full');out.mkdir(exist_ok=True)
result=[]
for gid,fi in [('0022600104','203362010'),('0022600106','203362016')]:
 try:
  req=urllib.request.Request('https://moviodds.com/snapshot?fi='+fi,headers={'User-Agent':'Courtside-coverage-audit'})
  with urllib.request.urlopen(req,timeout=25) as r:v=json.load(r)
  (out/(gid+'.json')).write_text(json.dumps(v,separators=(',',':'))+'\n');result.append({'gameId':gid,'fixture':fi,'keys':list(v),'quotes':len(v.get('quotes',[]))})
 except Exception as e:result.append({'gameId':gid,'fixture':fi,'error':str(e)[:200]})
print(json.dumps(result))
