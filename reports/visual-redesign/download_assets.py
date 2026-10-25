"""Download only explicitly licensed file thumbnails; never NBA CDN assets."""
from pathlib import Path
import json,requests,hashlib,time,re
from nba_api.stats.static import players
OUT=Path(__file__).parent;ROOT=OUT.parents[1];media=ROOT/'web/media';media.mkdir(exist_ok=True);s=requests.Session();s.headers['User-Agent']='CourtsideAssetReview/1.0 (licensed Commons thumbnail delivery)'
subjects=json.loads((OUT/'wikidata-subjects.json').read_text());pages=json.loads((OUT/'player-file-metadata.json').read_text())['query']['pages'];players_by_id={str(p['id']):p['full_name'] for p in players.get_players()}
clean=lambda value:re.sub('<[^>]*>','',value or '').strip()
accepted=[];rejected=[]
def fetch(page,identity,kind,name,subject=None):
 info=page.get('imageinfo',[{}])[0];meta=info.get('extmetadata',{});get=lambda k:clean(meta.get(k,{}).get('value',''));license=get('LicenseShortName');source=info.get('descriptionurl')
 if not source or license not in ('CC BY 2.0','CC BY-SA 2.0','CC BY-SA 3.0','CC BY-SA 4.0','CC BY 4.0','Public domain') or not info.get('thumburl'):
  rejected.append({'id':identity,'title':page.get('title'),'reason':'Missing permitted license or thumbnail'});return
 url=info['thumburl'];r=s.get(url,timeout=30)
 if r.status_code in (403,429):raise RuntimeError('Thumbnail provider denied/rate limited; stopping without bypass: '+str(r.status_code))
 r.raise_for_status();content=r.content;mime=r.headers.get('Content-Type','').split(';')[0];ext={'image/png':'png','image/jpeg':'jpg','image/webp':'webp'}.get(mime)
 if not ext or len(content)>500000:raise ValueError('Unsupported/oversize thumbnail')
 digest=hashlib.sha256(content).hexdigest();filename=digest[:16]+'.'+ext;(media/filename).write_bytes(content)
 record={'id':identity,'name':name,'kind':kind,'src':'/media/'+filename,'reviewed':True,'license':license,'licenseUrl':get('LicenseUrl'),'source':source,'title':page['title'],'artist':get('Artist'),'credit':get('Credit'),'description':get('ImageDescription'),'sha256':digest,'bytes':len(content),'subject':subject,'rightsNote':'Copyright license only; no endorsement, trademark or personality-rights grant. Source file is unchanged.'};accepted.append(record);print(kind,identity,name,license,len(content),flush=True);time.sleep(.7)
try:
 for subject in subjects:
  identity=subject['nba']['value'];title='File:'+requests.utils.unquote(subject['image']['value'].rsplit('/',1)[-1]).replace('_',' ');page=next((p for p in pages.values() if p['title']==title),None)
  if page and identity in players_by_id:fetch(page,identity,'player',players_by_id[identity],subject['player']['value'])
 teams=json.loads((OUT/'team-file-metadata.json').read_text())['query']['pages']
 for identity,title,name in [('1610612739','File:Cleveland Cavaliers logo.svg','Cleveland Cavaliers'),('1610612741','File:Chicago Bulls logo.svg','Chicago Bulls'),('1610612747','File:Los Angeles Lakers logo.svg','Los Angeles Lakers'),('1610612751','File:Brooklyn Nets logo primario 2024.png','Brooklyn Nets')]:
  page=next((p for p in teams.values() if p['title']==title),None)
  if page:fetch(page,identity,'team',name)
except Exception as e:rejected.append({'reason':str(e),'action':'Stopped network acquisition; use existing reviewed assets/fallbacks'})
(OUT/'downloaded-assets.json').write_text(json.dumps({'accepted':accepted,'rejected':rejected},indent=2)+'\n')
