"""Read official open-data APIs; keep file-level license and identity evidence."""
from pathlib import Path
import requests,json,time,gzip,collections
from nba_api.stats.static import teams,players
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).parent
session=requests.Session();session.headers['User-Agent']='CourtsideAssetReview/1.0 (private noncommercial UI; file-license verification)'
def get(url,params):
 r=session.get(url,params=params,timeout=40)
 if r.status_code in (403,429):raise RuntimeError('Provider denied or rate limited; no bypass')
 r.raise_for_status();return r.json()
# Query labels are discovery only. NBA identifier properties are the identity join.
with gzip.open(ROOT/'data/backtests/nba_2025-26_Regular_Season.json.gz','rt') as f:raw=json.load(f)
print('archive keys',list(raw)[:5],flush=True)
active=players.get_active_players();ids=[str(p['id']) for p in active]
# Core subjects include fixture/live research surfaces; extra coverage from static IDs.
priority=['2544','201939','203999','203507','1629029','1628369','1628973','1626157','202331','1628401','201567','202710','1630567','1630162','1627783','1629028','1630202','1630178','1629632','1628978','201142','1626164','1626162','1628983','1631096','203081','1630224','202681','1630166','1629631','1641739','201950','1630590','201143','1629001','1641744','1642285']
query='SELECT ?player ?nba ?image ?playerLabel WHERE { VALUES ?nba { '+ ' '.join('"'+i+'"' for i in priority)+' } ?player wdt:P3647 ?nba; wdt:P18 ?image. SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }'
data=get('https://query.wikidata.org/sparql',{'query':query,'format':'json'})['results']['bindings'];(OUT/'wikidata-subjects.json').write_text(json.dumps(data,indent=2))
review={'teams':{},'players':{},'errors':[]}
for team in teams.get_teams():
 try:
  result=get('https://commons.wikimedia.org/w/api.php',{'action':'query','generator':'search','gsrsearch':'intitle:"'+team['full_name']+'" intitle:logo','gsrnamespace':6,'gsrlimit':4,'prop':'imageinfo','iiprop':'url|extmetadata','iiurlwidth':96,'format':'json'})
  review['teams'][str(team['id'])]={'team':team,'candidates':list(result.get('query',{}).get('pages',{}).values())};print('team',team['abbreviation'],len(review['teams'][str(team['id'])]['candidates']),flush=True)
 except Exception as e:review['errors'].append({'team':team['id'],'error':str(e)});break
 time.sleep(.25)
for subject in data:
 nba=subject['nba']['value'];title='File:'+requests.utils.unquote(subject['image']['value'].rsplit('/',1)[-1]).replace('_',' ')
 try:
  result=get('https://commons.wikimedia.org/w/api.php',{'action':'query','titles':title,'prop':'imageinfo','iiprop':'url|extmetadata','iiurlwidth':160,'format':'json'})
  review['players'][nba]={'subject':subject,'pages':list(result.get('query',{}).get('pages',{}).values())};print('player',nba,subject['playerLabel']['value'],flush=True)
 except Exception as e:review['errors'].append({'player':nba,'error':str(e)});break
 time.sleep(.25)
(OUT/'asset-review.json').write_text(json.dumps(review,indent=2)+'\n')
