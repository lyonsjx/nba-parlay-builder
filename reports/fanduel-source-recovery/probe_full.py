import requests,json,collections
from pathlib import Path
key=next(s.split('=',1)[1].strip() for s in Path('/home/lyonsjx/.config/courtside/odds.env').read_text().splitlines() if s.startswith('FANLINEWIRE_API_KEY='))
r=requests.get('https://api.fanlinewire.com/v1/nj/markets',params={'league':'nba'},headers={'x-api-key':key},timeout=25)
print('HTTP',r.status_code,'BYTES',len(r.content))
if r.ok:
 x=r.json();Path('/home/lyonsjx/apps/courtside/.fanline-all-probe-20261023.json').write_text(json.dumps(x));ms=x.get('markets',[])
 print('COUNT',len(ms),'EVENTS',len({m['event_id'] for m in ms}));print('TYPES',json.dumps(collections.Counter(m.get('market_type') for m in ms)))
