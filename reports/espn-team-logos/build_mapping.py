from pathlib import Path
import json,re,urllib.request,concurrent.futures,hashlib
OUT=Path(__file__).parent;ROOT=OUT.parents[1]
teams=json.loads(re.search(r'export const TEAMS=(.*);',(ROOT/'web/team-catalog.mjs').read_text()).group(1));feed=json.loads((OUT/'espn-teams.json').read_text());rows=[x['team'] for x in feed['sports'][0]['leagues'][0]['teams']];aliases={'GS':'GSW','NO':'NOP','NY':'NYK','SA':'SAS','UTAH':'UTA','WSH':'WAS'};mapping={};audit=[]
for t in rows:
 abbr=aliases.get(t['abbreviation'],t['abbreviation']);matches=[v for v in teams.values() if v['abbreviation']==abbr];assert len(matches)==1
 target=matches[0];assert target['name']==t['displayName'] or (abbr=='LAC' and t['displayName']=='LA Clippers')
 src=next(x['href'] for x in t['logos'] if 'default' in x.get('rel',[]));assert re.fullmatch(r'https://a\.espncdn\.com/i/teamlogos/nba/500/[a-z]+\.png',src)
 source=src;src='https://a.espncdn.com/combiner/i?img='+source.removeprefix('https://a.espncdn.com')+'&w=128&h=128'
 mapping[target['id']]={'src':src,'sourceImageUrl':source,'provider':'ESPN','espnTeamId':str(t['id']),'source':'https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams'}
 audit.append({'nbaTeamId':target['id'],'nbaAbbreviation':abbr,'nbaTeamName':target['name'],'espnTeamId':str(t['id']),'espnAbbreviation':t['abbreviation'],'espnTeamName':t['displayName'],'url':src,'sourceImageUrl':source})
assert len(mapping)==30 and set(mapping)==set(teams)
def probe(row):
 with urllib.request.urlopen(row['url'],timeout=25) as r:
  b=r.read();assert b.startswith(b'\x89PNG\r\n\x1a\n');return{**row,'status':r.status,'bytes':len(b),'width':int.from_bytes(b[16:20],'big'),'height':int.from_bytes(b[20:24],'big'),'cacheControl':r.headers.get('Cache-Control'),'sha256':hashlib.sha256(b).hexdigest()}
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:checked=list(pool.map(probe,audit))
assert all(r['width']==128 and r['height']==128 for r in checked)
(OUT/'logo-checks.json').write_text(json.dumps(checked,indent=2)+'\n')
(ROOT/'web/espn-team-logos.mjs').write_text('// ESPN-hosted NBA logos selected by the user. Stable NBA team IDs; provenance in reports/espn-team-logos/.\n// Hosted media, not represented as openly licensed or bundled for redistribution.\nexport const ESPN_TEAM_LOGOS='+json.dumps(mapping,separators=(',',':'))+';\n')
print(json.dumps({'teams':len(mapping),'successes':len(checked),'bytesAllTeams':sum(r['bytes'] for r in checked)}))
