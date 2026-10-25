"""Offline pregame team context and unchanged Bayesian milestone replay.

No runtime imports this module. Date-wide lagging intentionally ignores games
on the prediction date because archives do not contain final timestamps.
"""
from collections import defaultdict
from datetime import date
from pathlib import Path
import gzip, hashlib, json, math
import numpy as np
from backtest import load_season, TARGETS
from recommendations import posterior_parameters, role_context

VERSION='contextual-features-v1'
METRICS=('PTS','REB','AST','FG3M')
TEAM_KEYS=('defRating','pace','pointsAllowed','reboundsAllowed','assistsAllowed',
           'threesAttemptedAllowed','threesMadeAllowed','netRating','win')
FEATURE_NAMES=('opponent_def_rating_relative','opponent_pace_relative',
 'opponent_points_allowed_relative','opponent_rebounds_allowed_relative',
 'opponent_assists_allowed_relative','opponent_3pa_allowed_relative',
 'opponent_3pm_allowed_relative','team_pace_relative','team_recent_net',
 'team_recent_win','opponent_recent_net','opponent_recent_win','home',
 'team_rest','opponent_rest','team_current_support','opponent_current_support')
CONTEXT_COLUMNS=tuple(range(len(FEATURE_NAMES)))
OPPONENT_COLUMNS=(0,1,2,3,4,5,6,10,11,14,16)
GAME_COLUMNS=(7,8,9,12,13,15)


def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def team_games(payload):
    """Reconstruct complete paired box-score proxies, rejecting malformed games.

    Possessions are a box-score proxy, not official NBA possessions. Player
    rebound totals omit credited team rebounds. Duration rounds summed player
    minutes to the nearest legal regulation/overtime length.
    """
    grouped=defaultdict(lambda:defaultdict(dict))
    for r in payload['rows']:
        identity=str(r['PLAYER_ID']);game=str(r['GAME_ID']);team=r['TEAM_ABBREVIATION']
        if identity in grouped[game][team]:raise ValueError('duplicate_player_team_game')
        grouped[game][team][identity]=r
    out=[];errors=[];duration_errors=[]
    fields=('PTS','REB','AST','FG3M','FG3A','FGA','FTA','OREB','TOV','MIN')
    for gid,teams in sorted(grouped.items()):
        if len(teams)!=2:raise ValueError('incomplete_team_pair')
        sums={team:{k:sum(float(r[k]) for r in players.values()) for k in fields} for team,players in teams.items()}
        names=sorted(teams)
        ds={str(r['GAME_DATE'])[:10] for players in teams.values() for r in players.values()}
        if len(ds)!=1:raise ValueError('inconsistent_game_dates')
        durations=[]
        for team in names:
            raw=sums[team]['MIN']/5;duration=48+5*max(0,round((raw-48)/5))
            duration_errors.append(abs(raw-duration));durations.append(duration)
            if len(teams[team])<5 or abs(raw-duration)>2:raise ValueError('incomplete_team_minutes')
        if len(set(durations))!=1:raise ValueError('inconsistent_game_duration')
        duration=durations[0]
        poss=sum(s['FGA']+.44*s['FTA']-s['OREB']+s['TOV'] for s in sums.values())/2
        if not 60<poss<160:raise ValueError('implausible_possessions')
        for team,opp in (names,names[::-1]):
            a,b=sums[team],sums[opp];rows=list(teams[team].values())
            if any(not (f' @ {opp}' in r['MATCHUP'] or f' vs. {opp}' in r['MATCHUP']) for r in rows):raise ValueError('matchup_team_mismatch')
            if any(r['WL']!=('W' if a['PTS']>b['PTS'] else 'L') for r in rows):raise ValueError('incomplete_score_or_result')
            v=(100*b['PTS']/poss,48*poss/duration,48*b['PTS']/duration,
               48*b['REB']/duration,48*b['AST']/duration,48*b['FG3A']/duration,
               48*b['FG3M']/duration,100*(a['PTS']-b['PTS'])/poss,float(a['PTS']>b['PTS']))
            out.append({'id':gid,'date':next(iter(ds)),'team':team,'opponent':opp,
                        'values':v,'duration':duration,'possessionsProxy':poss})
    return out,{'games':len(grouped),'teamGames':len(out),'teams':len({g['team'] for g in out}),
                'maxDurationRoundingErrorMinutes':max(duration_errors),'rejectedGames':len(errors)}


class Context:
    """Only already-committed dates can be read by a prediction."""
    def __init__(self,prior):
        self.prior=defaultdict(list);self.current=defaultdict(list);self.latest=None
        for g in prior:self.prior[g['team']].append(g)
        for gs in self.prior.values():gs.sort(key=lambda g:(g['date'],g['id']))
        self.prior_league=np.mean([g['values'] for g in prior],axis=0)
        self.prior_latest=max(g['date'] for g in prior)
    def commit(self,games):
        for g in games:
            self.current[g['team']].append(g)
            self.latest=max(self.latest or g['date'],g['date'])
    def features(self,day,team,opponent,venue):
        if venue not in ('home','away'):raise ValueError('invalid_venue')
        latest=max(self.prior_latest,self.latest or self.prior_latest)
        if latest>=day:raise ValueError('same_date_or_future_context')
        current=[g for gs in self.current.values() for g in gs]
        weight=20
        league=(sum((np.array(g['values']) for g in current),np.zeros(len(TEAM_KEYS)))+weight*self.prior_league)/(len(current)+weight)
        def state(t):
            c=self.current.get(t,[]);p=self.prior.get(t,[])
            pm=np.mean([g['values'] for g in p],axis=0) if p else self.prior_league
            strength=min(10,len(p)) if p else 10
            blended=(sum((np.array(g['values']) for g in c),np.zeros(len(TEAM_KEYS)))+strength*pm)/(len(c)+strength)
            recent=(p+c)[-10:]
            # Five neutral pseudo-games stabilize recent net rating / win rate.
            net=sum(g['values'][7] for g in recent)/(len(recent)+5)
            win=(sum(g['values'][8] for g in recent)+2.5)/(len(recent)+5)
            rest=min(7,(date.fromisoformat(day)-date.fromisoformat(recent[-1]['date'])).days) if recent else 7
            return blended,net,win,rest,min(1,len(c)/20)
        own,on,ow,ot,oc=state(team);opp,dn,dw,dt,dc=state(opponent)
        relative=opp[:7]/league[:7]-1
        values=[*relative,own[1]/league[1]-1,on/10,ow-.5,dn/10,dw-.5,
                float(venue=='home'),ot/7,dt/7,oc,dc]
        if len(values)!=len(FEATURE_NAMES) or not np.isfinite(values).all():raise ValueError('invalid_context_vector')
        return values,latest


def build_season(current,prior,team_current,team_prior):
    timeline=defaultdict(list);team_timeline=defaultdict(list)
    for player,gs in current.items():
        for g in gs:timeline[g['date']].append((player,g))
    for g in team_current:team_timeline[g['date']].append(g)
    prior={p:sorted({g['id']:g for g in gs}.values(),key=lambda g:(g['date'],g['id']),reverse=True) for p,gs in prior.items()}
    if max(g['date'] for gs in prior.values() for g in gs)>=min(timeline):raise ValueError('prior_overlaps_current')
    contexts=Context(team_prior);history=defaultdict(list);counts=defaultdict(lambda:defaultdict(int))
    prior_counts={p:{(m,t):sum(g[m]>=t for g in gs) for m in METRICS for t in TARGETS[m]} for p,gs in prior.items()}
    rows={m:defaultdict(list) for m in METRICS};excluded={'insufficientHistory':0,'lowHistoricalMinutes':0}
    feature_cache={};appearance_count=0
    for day,appearances in sorted(timeline.items()):
        for player,g in sorted(appearances,key=lambda v:(v[1]['id'],v[0])):
            hist=history[player];pr=prior.get(player,[]);recent=(hist+pr)[:10]
            if len(hist)+len(pr)<10:excluded['insufficientHistory']+=1;continue
            if sum(r['MIN'] for r in recent)/len(recent)<20:excluded['lowHistoricalMinutes']+=1;continue
            appearance_count+=1
            key=(day,g['team'],g['opponent'],g['venue'])
            if key not in feature_cache:feature_cache[key]=contexts.features(*key)
            x,latest=feature_cache[key]
            role=role_context(hist,pr,g['team'])
            for m in METRICS:
                probabilities=[]
                for t in TARGETS[m]:
                    a,b,_=posterior_parameters(counts[player][(m,t)],len(hist),prior_counts.get(player,{}).get((m,t),0),len(pr),role['roleChanged'])
                    probabilities.append(a/(a+b))
                representative=min(range(len(probabilities)),key=lambda i:(abs(probabilities[i]-.8),TARGETS[m][i]))
                for i,(t,p) in enumerate(zip(TARGETS[m],probabilities)):
                    row=rows[m]
                    for name,val in [('date',day),('player',player),('game',g['id']),('target',t),('p',p),('X',x),('contextThrough',latest),('representative',i==representative),('currentN',len(hist))]:row[name].append(val)
                    # Outcome is read only after features and contract selection.
                    row['y'].append(int(g[m]>=t))
        # No result from this entire date enters another forecast on that date.
        for player,g in appearances:
            history[player].insert(0,g)
            for m in METRICS:
                for t in TARGETS[m]:counts[player][(m,t)]+=int(g[m]>=t)
        contexts.commit(team_timeline[day])
    datasets={m:{k:np.asarray(v,dtype=float if k in ('p','X') else bool if k=='representative' else int if k in ('target','y','currentN') else str) for k,v in d.items()} for m,d in rows.items()}
    return datasets,{'evaluatedAppearances':appearance_count,'excluded':excluded,'contracts':{m:len(d['p']) for m,d in datasets.items()},'uniqueContextVectors':len(feature_cache),'sameDateContextViolations':sum(int(np.sum(d['contextThrough']>=d['date'])) for d in datasets.values())}


def logical_hash(data):
    h=hashlib.sha256()
    for key,array in sorted(data.items()):
        h.update(key.encode());h.update(str(array.dtype).encode());h.update(str(array.shape).encode());h.update(array.tobytes())
    return h.hexdigest()


def build(root,output):
    root=Path(root);output=Path(output);output.mkdir(parents=True,exist_ok=True)
    logs={};team={};metadata={};quality={}
    for season in ('2023-24','2024-25','2025-26'):
        logs[season],metadata[season]=load_season(season,root/'data/backtests')
        with gzip.open(root/'data/backtests'/f'nba_{season}_Regular_Season.json.gz','rt') as f:payload=json.load(f)
        team[season],quality[season]=team_games(payload)
    info={'featureVersion':VERSION,'featureNames':FEATURE_NAMES,'inputs':metadata,'teamValidation':quality,'seasons':{}}
    for season,prev in (('2024-25','2023-24'),('2025-26','2024-25')):
        data,counts=build_season(logs[season],logs[prev],team[season],team[prev]);hashes={}
        for m,d in data.items():
            path=output/f'{season}-{m}.npz';np.savez_compressed(path,**d);hashes[m]=logical_hash(d)
        info['seasons'][season]={**counts,'logicalDatasetHashes':hashes}
        print('Built',season,counts,flush=True)
    (output/'dataset.json').write_text(json.dumps(info,indent=2)+'\n')
    return info
