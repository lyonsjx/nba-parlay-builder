"""Bounded sequential normal GET timings; no refresh flags or user mutations."""
import argparse,gzip,json,statistics,time,urllib.request
from pathlib import Path

def main():
 p=argparse.ArgumentParser();p.add_argument('--base',default='http://127.0.0.1:8766');p.add_argument('--out',type=Path,required=True);p.add_argument('--samples',type=int,default=3);a=p.parse_args();assert 1<=a.samples<=20
 paths=['/api/health','/api/players','/api/tonight','/api/bets','/api/insights','/api/model-health','/api/slate-boost','/api/market-coverage?book=fanduel&game=0022600121','/api/prop-board?book=fanduel&game=0022600121&metric=PTS&season=2025-26&type=Regular%20Season','/api/shadow/report']
 rows=[]
 for path in paths:
  values=[]
  for i in range(a.samples):
   start=time.perf_counter()
   try:
    with urllib.request.urlopen(urllib.request.Request(a.base+path,headers={'Accept-Encoding':'gzip'}),timeout=35) as r:
     ttfb=(time.perf_counter()-start)*1000;body=r.read();status=r.status;encoding=r.headers.get('Content-Encoding')
    elapsed=(time.perf_counter()-start)*1000;decode=time.perf_counter();data=json.loads(gzip.decompress(body) if encoding=='gzip' else body)
    values.append({'ms':elapsed,'ttfbMs':ttfb,'decodeClientMs':(time.perf_counter()-decode)*1000,'bytes':len(body),'status':status,'error':bool(data.get('error'))})
   except Exception as e:values.append({'ms':(time.perf_counter()-start)*1000,'failed':type(e).__name__})
   time.sleep(.2)
  times=sorted(v['ms'] for v in values);entry={'path':path.split('?')[0],'samples':values,'p50Ms':statistics.median(times),'maxMs':max(times),'p95Ms':times[min(len(times)-1,int(len(times)*.95))] if len(times)>=20 else None};rows.append(entry)
  a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps({'base':a.base,'at':time.time(),'concurrency':1,'p95Policy':'Not reported with fewer than 20 observations','rows':rows},indent=2));print(json.dumps({k:v for k,v in entry.items() if k!='samples'}),flush=True)
if __name__=='__main__':main()
