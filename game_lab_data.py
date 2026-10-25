"""Cache-only Game Lab inputs; no feed calls, simulation, inference or DB writes."""
from pathlib import Path
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
from collections import OrderedDict
import hashlib,json,math,re,threading
from recommendations import role_context,posterior_parameters
VERSION='game-lab-count-copula-v1'
FIELDS=('MIN','PTS','REB','AST','FG3M')

def valid(g):
    return all(isinstance(g.get(k),(int,float)) and not isinstance(g[k],bool) and math.isfinite(g[k]) and g[k]>=0 for k in FIELDS) and 0<g['MIN']<=80 and all(int(g[k])==g[k] for k in FIELDS[1:]) and g['PTS']>=3*g['FG3M']

def prepare_history(current,prior,day,team):
    groups=[];seen=set()
    for source in (current,prior):
        out=[]
        for g in sorted(source,key=lambda g:(str(g.get('date','')),str(g.get('id',''))),reverse=True):
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',str(g.get('date',''))) or g['date']>=day or not re.fullmatch(r'\d{10}',str(g.get('id',''))) or g['id'] in seen or not valid(g):continue
            seen.add(g['id']);out.append({k:g[k] for k in ('id','date','team',*FIELDS)})
        groups.append(out)
    c,p=groups;role=role_context(c,p,team);_,_,strength=posterior_parameters(0,len(c),0,len(p),role['roleChanged']);den=len(c)+strength
    if den<=0 or len(c)+len(p)<10:raise ValueError('Fewer than ten earlier complete appearances')
    weights=[1/den]*len(c)+([strength/len(p)/den]*len(p) if p else [])
    return c+p,weights,{'currentN':len(c),'priorN':len(p),'priorStrength':strength,'roleChanged':role['roleChanged']}

class GameLabInputs:
    def __init__(self,root,clock=lambda:datetime.now(timezone.utc)):
        self.root=Path(root);self.clock=clock;self.lock=threading.Lock();self.cache=OrderedDict()
    def read(self,path,limit=1_000_000):
        try:
            if path.stat().st_size>limit:return None
            return json.loads(path.read_text())
        except (OSError,ValueError):return None
    def get(self,gid,ids=()):
        if not re.fullmatch(r'\d{10}',gid):raise ValueError('Choose a selected NBA game')
        if len(ids)>16 or any(not re.fullmatch(r'\d{1,8}',p) for p in ids):raise ValueError('Use at most 16 valid NBA player IDs')
        now=self.clock();day=now.astimezone(ZoneInfo('America/Toronto')).date().isoformat();cache=self.root/'.cache/nba';schedule=self.read(cache/('schedule_'+day+'.json'))
        if not schedule or schedule.get('date')!=day:raise ValueError('The saved current NBA schedule is unavailable')
        game=next((g for g in schedule.get('games',[]) if g.get('id')==gid),None)
        if not game:raise ValueError('The selected matchup is not on the saved current slate')
        season=schedule['season'];year=int(season[:4]);prior=f'{year-1}-{year%100:02d}';roster={};sources=[];excluded=[]
        for side in ('away','home'):
            team=game[side];p=cache/f'roster_{team["id"]}_{season}.json';data=self.read(p)
            if not data or data.get('season')!=season:continue
            sources.append({'kind':'roster','team':team['abbreviation'],'at':data.get('fetchedAt')})
            for member in data.get('players',[]):
                pid=str(member.get('id',''))
                if re.fullmatch(r'\d{1,8}',pid):
                    if pid in roster:raise ValueError('Conflicting saved team assignments')
                    roster[pid]={'id':pid,'name':member.get('name',pid),'team':team['abbreviation']}
        if not roster:raise ValueError('No verified cached rosters for this matchup')
        if any(p not in roster for p in ids):raise ValueError('A selected player is missing from the cached matchup roster; the ticket was not changed')
        paths=[cache/f'{pid}_{s}_Regular_Season.json' for pid in roster for s in (season,prior)]
        signature=hashlib.sha256(json.dumps([gid,day,ids,game,sources,[(p.name,p.stat().st_mtime_ns if p.exists() else None) for p in paths]],sort_keys=True).encode()).hexdigest()
        with self.lock:
            if signature in self.cache:return self.cache[signature]
        players=[]
        for pid,person in sorted(roster.items()):
            data=[self.read(cache/f'{pid}_{s}_Regular_Season.json') for s in (season,prior)]
            if any(not d or d.get('season')!=s or str(d.get('player',{}).get('id'))!=pid for d,s in zip(data,(season,prior))):excluded.append({**person,'reason':'One or both saved season histories missing'});continue
            try:games,weights,meta=prepare_history(data[0].get('games',[]),data[1].get('games',[]),day,person['team'])
            except ValueError as e:excluded.append({**person,'reason':str(e)});continue
            if len(games)>200:excluded.append({**person,'reason':'History exceeds bounded two-season input'});continue
            players.append({**person,'games':games,'weights':weights,'meta':meta,'sourceTimes':[d.get('fetchedAt') for d in data],
                'expectedMinutes':sum(g['MIN']*w for g,w in zip(games,weights))})
        players.sort(key=lambda p:(p['id'] not in ids,-p['expectedMinutes'],p['id']));players=players[:16]
        missing=[p for p in ids if p not in {r['id'] for r in players}]
        model=self.root/'web/game-lab-model-v1.json';raw=model.read_bytes();artifact=json.loads(raw)
        if artifact.get('version')!=VERSION or artifact.get('trainedThrough','9999')>=day:raise ValueError('Simulation artifact is unsupported or overlaps the prediction cutoff')
        result={'version':VERSION,'game':game,'cutoff':day,'season':season,'priorSeason':prior,'players':players,'excluded':excluded,'unsupportedRequestedPlayers':missing,'sources':sources,
            'modelSha256':hashlib.sha256(raw).hexdigest(),'model':artifact,'inputKey':signature,'cachedOnly':True,'simulationRunsOn':'Browser Web Worker; no hoxbox simulation job',
            'warnings':['Experimental, conditional on each player appearing. No injury, starting-lineup or DNP forecast.','Earlier appearances only; no live totals or remaining-game forecasts.','Historical minutes average is descriptive; the expected-minutes challenger remains inactive.','Cached histories/rosters may lag. Their source times are shown; no provider quota is spent by Game Lab.','No executable sportsbook quote or payout calculation.']}
        with self.lock:
            self.cache[signature]=result
            while len(self.cache)>8:self.cache.popitem(last=False)
        return result
