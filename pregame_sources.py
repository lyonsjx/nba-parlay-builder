"""Public pregame sources. No credentials, paywall evasion, odds calls or news inference."""
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from pathlib import Path
import hashlib,html,json,re,shutil,subprocess,tempfile
import requests
from nba_api.stats.static import teams
from points import canonical_name
ET=ZoneInfo('America/Toronto')
NBA_STATIC='https://ak-static.cms.nba.com/referee/injury/'
ESPN='https://site.api.espn.com/apis/site/v2/sports/basketball/nba/'
SCHEDULE='https://cdn.nba.com/static/json/staticData/scheduleLeagueV2.json'
STATUSES={'out':'Out','doubtful':'Doubtful','questionable':'Questionable','probable':'Probable','available':'Available'}
TEAM_NAMES={canonical_name(t['full_name']):t['abbreviation'] for t in teams.get_teams()}
TEAM_NAMES.update({'laclippers':'LAC','portlandtrailblazers':'POR'})
def instant(v):
 d=datetime.fromisoformat(str(v).replace('Z','+00:00'))
 if d.tzinfo is None:raise ValueError('Timezone required')
 return d.astimezone(timezone.utc)
def official_url(now):
 # Published on quarter-hour intervals. One prior complete interval avoids probing.
 d=now.astimezone(ET)-timedelta(minutes=2);d=d.replace(minute=d.minute//15*15,second=0,microsecond=0)
 return NBA_STATIC+'Injury-Report_'+d.strftime('%Y-%m-%d_%I_%M%p')+'.pdf'
def pdf_text(raw,executable=None):
 exe=executable or shutil.which('pdftotext')
 if not exe:raise RuntimeError('Official report text reader unavailable (pdftotext)')
 if len(raw)>5*1024*1024 or not raw.startswith(b'%PDF-'):raise ValueError('Unexpected official report payload')
 with tempfile.TemporaryDirectory(prefix='courtside-injury-') as folder:
  p=Path(folder)/'report.pdf';p.write_bytes(raw)
  r=subprocess.run([exe,'-layout',str(p),'-'],capture_output=True,timeout=12,check=True)
  if len(r.stdout)>2*1024*1024:raise ValueError('Report text exceeds limit')
  return r.stdout.decode('utf-8')
def official_records(text,url,retrieved):
 header=re.search(r'Injury Report:\s*(\d{2}/\d{2}/\d{2})\s+(\d{2}:\d{2}\s*[AP]M)',text)
 if not header:raise ValueError('Official report publication time missing')
 published=datetime.strptime(' '.join(header.groups()),'%m/%d/%y %I:%M %p').replace(tzinfo=ET).astimezone(timezone.utc).isoformat()
 rows=[];day=matchup=team=None
 for line in text.splitlines():
  if 'Injury Report:' in line or 'Player Name' in line or re.search(r'Page\s+\d+\s+of',line):continue
  cells=re.split(r'\s{2,}',line.strip())
  for cell in cells:
   if re.fullmatch(r'\d{2}/\d{2}/\d{4}',cell):day=datetime.strptime(cell,'%m/%d/%Y').date().isoformat()
   if re.fullmatch(r'[A-Z]{3}@[A-Z]{3}',cell):matchup=cell;team=None
   if canonical_name(cell) in TEAM_NAMES:team=TEAM_NAMES[canonical_name(cell)]
  positions=[i for i,c in enumerate(cells) if c.lower() in STATUSES]
  if len(positions)!=1:continue
  i=positions[0]
  if i<1 or not day or not matchup or team not in matchup.split('@'):continue
  name=cells[i-1]
  if ',' not in name:continue
  parts=name.rsplit(',',1);display=parts[1].strip()+' '+parts[0].strip()
  rows.append({'name':display,'team':team,'gameDate':day,'matchup':matchup,'status':STATUSES[cells[i].lower()],'source':'NBA official injury report','sourceUrl':url,'reportedAt':published,'retrievedAt':retrieved,'confirmed':True,'gameScoped':True,'reason':' '.join(cells[i+1:])[:200]})
 if not rows:raise ValueError('Official report has no parseable player status rows')
 return {'source':'NBA official injury report','sourceUrl':url,'reportedAt':published,'retrievedAt':retrieved,'records':rows,'sha256':hashlib.sha256(text.encode()).hexdigest()}
def espn_records(payload,retrieved):
 rows=[]
 for side in payload.get('injuries',[]):
  team=TEAM_NAMES.get(canonical_name(side.get('displayName','')))
  if not team:continue
  for item in side.get('injuries',[]):
   status=STATUSES.get(str(item.get('status','')).lower())
   if not status:continue # Day-To-Day is not a verified Questionable designation.
   a=item.get('athlete') or {}
   rows.append({'name':a.get('displayName',''),'team':team,'status':status,'source':'ESPN injury cross-check','sourceUrl':ESPN+'injuries','reportedAt':item.get('date'),'retrievedAt':retrieved,'confirmed':False,'gameScoped':False})
 return {'source':'ESPN injury cross-check','sourceUrl':ESPN+'injuries','reportedAt':payload.get('timestamp'),'retrievedAt':retrieved,'records':rows}
def schedule_games(payload):
 result=[]
 for group in payload.get('leagueSchedule',{}).get('gameDates',[]):
  for g in group.get('games',[]):
   try:at=instant(g['gameDateTimeUTC']).isoformat()
   except (KeyError,ValueError,TypeError):continue
   result.append({'id':str(g.get('gameId','')),'startsAt':at,'teams':[str(g.get(s,{}).get('teamId','')) for s in ('awayTeam','homeTeam')],'status':g.get('gameStatus')})
 return result
class PublicSources:
 def __init__(self,reader=None):self.reader=reader;self.schedule_cache=None;self.schedule_at=None;self.schedule_attempt=None;self.official_cache=None
 def get(self,url,pdf=False):
  r=requests.get(url,timeout=(4,12));r.raise_for_status()
  if len(r.content)>(5*1024*1024 if pdf else 8*1024*1024):raise ValueError('Public feed exceeds payload limit')
  return r.content if pdf else r.json()
 def fetch(self,now):
  at=now.isoformat();sources=[];errors=[]
  for name,fetch in [('official',lambda:self.official(now)),('espn',lambda:espn_records(self.get(ESPN+'injuries'),at))]:
   try:sources.append(fetch())
   except Exception as e:errors.append({'source':name,'error':type(e).__name__,'retrievedAt':at})
  if self.schedule_attempt is None or (now-self.schedule_attempt).total_seconds()>=21600:
   self.schedule_attempt=now
   try:self.schedule_cache=schedule_games(self.get(SCHEDULE));self.schedule_at=now
   except Exception as e:
    errors.append({'source':'NBA league schedule','error':type(e).__name__,'retrievedAt':at})
    try:
     from nba_api.stats.endpoints import scoreboardv3
     from matchups import normalize_scoreboard
     day=(now.astimezone(ET)-timedelta(days=1)).date().isoformat()
     raw=scoreboardv3.ScoreboardV3(game_date=day,timeout=12).get_dict()
     self.schedule_cache=[{'id':g['id'],'startsAt':g['startsAt'],'teams':[g[s]['id'] for s in ('away','home')],'status':g['status']} for g in normalize_scoreboard(raw,day)]
     self.schedule_at=now
    except Exception as e:errors.append({'source':'NBA previous-day scoreboard','error':type(e).__name__,'retrievedAt':at})
  lineups={};lineup_url='https://stats.nba.com/js/data/leaders/00_daily_lineups_'+now.astimezone(ET).strftime('%Y%m%d')+'.json'
  try:lineups=self.get(lineup_url)
  except Exception as e:errors.append({'source':'NBA daily lineups','error':type(e).__name__,'retrievedAt':at})
  return {'lineups':lineups,'lineupUrl':lineup_url,'sources':sources,'errors':errors,'teamSchedule':self.schedule_cache or [],'scheduleRetrievedAt':self.schedule_at.isoformat() if self.schedule_at else None,'retrievedAt':at}

 def official(self,now):
  url=official_url(now)
  if self.official_cache and self.official_cache['sourceUrl']==url:return self.official_cache
  data=official_records(pdf_text(self.get(url,True),self.reader),url,now.isoformat());self.official_cache=data;return data
