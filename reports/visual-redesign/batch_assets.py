from pathlib import Path
import requests,json,time
from nba_api.stats.static import teams
OUT=Path(__file__).parent;s=requests.Session();s.headers['User-Agent']='CourtsideAssetReview/1.0 (private noncommercial file-license review; bounded API calls)'
def query(titles,name):
 r=s.get('https://commons.wikimedia.org/w/api.php',params={'action':'query','titles':'|'.join(titles),'prop':'imageinfo','iiprop':'url|extmetadata|size','iiurlwidth':160,'format':'json'},timeout=40)
 if r.status_code!=200:raise RuntimeError('Stop: HTTP '+str(r.status_code)+' Retry-After '+str(r.headers.get('Retry-After')))
 d=r.json();(OUT/name).write_text(json.dumps(d,indent=2));print(name,len(d.get('query',{}).get('pages',{})),flush=True)
subjects=json.loads((OUT/'wikidata-subjects.json').read_text());titles=['File:'+requests.utils.unquote(x['image']['value'].rsplit('/',1)[-1]).replace('_',' ') for x in subjects];query(titles,'player-file-metadata.json');time.sleep(8)
review=json.loads((OUT/'asset-review.json').read_text());titles=[f'File:{t["full_name"]} logo.svg' for t in teams.get_teams()]
for t in review['teams'].values():
 for p in t['candidates']:
  if not any(y in p['title'] for y in ('1979','1982','1983','1984','2010','2015-2024','building','sketch')) and p['title'] not in titles:titles.append(p['title'])
titles.append('File:Brooklyn Nets logo primario 2024.png');query(titles[:50],'team-file-metadata.json')
