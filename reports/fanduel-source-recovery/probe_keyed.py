import requests,json,collections
from pathlib import Path
key=next(s.split('=',1)[1].strip() for s in Path('/home/lyonsjx/.config/courtside/odds.env').read_text().splitlines() if s.startswith('FANLINEWIRE_API_KEY='))
for endpoint in ['me','nj/markets?league=nba&category=player_prop&period=game']:
 try:
  r=requests.get('https://api.fanlinewire.com/v1/'+endpoint,headers={'x-api-key':key},timeout=25);x=r.json()
  print('ENDPOINT',endpoint,'HTTP',r.status_code,'BYTES',len(r.content),'HEADERS',{k:v for k,v in r.headers.items() if any(t in k.lower() for t in ['ratelimit','requests','remaining'])})
  if endpoint=='me':print('ME',json.dumps({k:v for k,v in x.items() if k in ['plan','limits','usage','remaining','requests','ok','rate_limit','daily_limit']}))
  elif r.ok:
   Path('/home/lyonsjx/apps/courtside/.fanline-markets-probe-20261023.json').write_text(json.dumps(x));print('ROOT',list(x));markets=x.get('markets',[]);print('MARKETS',len(markets));print('TYPES',json.dumps(collections.Counter(m.get('market_type') for m in markets)));print('SAMPLE',json.dumps(markets[:3])[:9000])
  else:print('ERROR',str(x.get('error') or x.get('code') or 'unavailable')[:150])
 except requests.RequestException:print('Transport failure')
