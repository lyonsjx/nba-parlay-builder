"""Offline date-lagged player-role data. No runtime imports this module."""
from collections import defaultdict
from datetime import date
from pathlib import Path
import gzip,json
import numpy as np
from backtest import load_season
from recommendations import role_context,posterior_parameters
from contextual_data import team_games,logical_hash

VERSION='expected-minutes-features-v1'
FEATURES=('prior_mean','prior_sd','current_mean','current_sd','last5_mean','last10_mean','last10_sd','last10_cv',
 'last5_minus_previous5','last5_minus_prior','last5_minus_current','team_changed','current_team_games',
 'consecutive_team_games','current_team_recent_mean','current_team_recent_support','current_n','prior_n',
 'player_rest_days','team_rest_days','appearances_last7','appearances_last14','share_last10_28plus',
 'share_last10_under15','same_team_share10','role_changed','prior_missing','current_missing','current_team_missing','blended_minutes')
ROLES=('new_team','minutes_up','minutes_down','stable','variable')
BASELINES=('previous_season','current_season','last5','last10','season_blend','ewma10')

def player_features(current,prior,day,team,team_previous_day):
    """No game-final object is accepted by this feature function."""
    current=sorted(current,key=lambda g:(g['date'],g['id']),reverse=True)
    prior=sorted(prior,key=lambda g:(g['date'],g['id']),reverse=True)
    history=current+prior
    if len(history)<10:raise ValueError('insufficient_history')
    if any(g['date']>=day for g in history):raise ValueError('same_date_or_future_player_history')
    if team_previous_day and team_previous_day>=day:raise ValueError('same_date_or_future_team_rest')
    if any(not np.isfinite(g['MIN']) or g['MIN']<=0 for g in history):raise ValueError('invalid_earlier_minutes')
    rec=history[:10];five=rec[:5];previous=rec[5:10]
    mean=lambda gs:float(np.mean([g['MIN'] for g in gs]))
    sd=lambda gs:float(np.std([g['MIN'] for g in gs])) if gs else 0.
    r10=mean(rec);r5=mean(five);pm=mean(prior) if prior else r10;cm=mean(current) if current else pm
    role=role_context(current,prior,team)
    _,_,strength=posterior_parameters(0,len(current),0,len(prior),role['roleChanged'])
    blended=(sum(g['MIN'] for g in current)+strength*pm)/(len(current)+strength) if len(current)+strength else r10
    team_history=[]
    for g in history:
        if g['team']!=team:break
        team_history.append(g)
    current_team=[g for g in current if g['team']==team]
    changed=role['teamChanged'] or role['currentTeamChanged'] or bool(history and history[0]['team']!=team)
    recent_team=team_history[:10];tm=mean(recent_team) if recent_team else r10
    delta=r5-pm
    if changed and len(team_history)<10:category='new_team'
    elif delta>=5 and delta/max(pm,1)>=.2:category='minutes_up'
    elif delta<=-5 and -delta/max(pm,1)>=.2:category='minutes_down'
    elif sd(rec)/max(r10,1)<=.2:category='stable'
    else:category='variable'
    elapsed=lambda d:min(14,(date.fromisoformat(day)-date.fromisoformat(d)).days)
    gaps=[(date.fromisoformat(day)-date.fromisoformat(g['date'])).days for g in history]
    weights=.85**np.arange(len(rec));ewma=float(np.dot(weights,[g['MIN'] for g in rec])/weights.sum())
    x=[pm,sd(prior),cm,sd(current),r5,r10,sd(rec),sd(rec)/max(r10,1),r5-mean(previous),delta,r5-cm,
       float(changed),len(current_team),len(team_history),tm,len(recent_team),len(current),len(prior),
       elapsed(history[0]['date']),elapsed(team_previous_day) if team_previous_day else 14,
       sum(g<=7 for g in gaps),sum(g<=14 for g in gaps),sum(g['MIN']>=28 for g in rec)/10,
       sum(g['MIN']<15 for g in rec)/10,sum(g['team']==team for g in rec)/10,float(role['roleChanged']),
       float(not prior),float(not current),float(not recent_team),blended]
    if not np.isfinite(x).all():raise ValueError('nonfinite_features')
    return np.array(x),{'previous_season':pm,'current_season':cm,'last5':r5,'last10':r10,'season_blend':blended,'ewma10':ewma},category,max(g['date'] for g in history)


def build(root,output):
    root=Path(root);output=Path(output);output.mkdir(parents=True,exist_ok=True);logs={};teams={};inputs={}
    for season in ('2023-24','2024-25','2025-26'):
        path=root/'data/backtests'/f'nba_{season}_Regular_Season.json.gz'
        if not path.is_file():raise ValueError('offline_archive_required')
        logs[season],inputs[season]=load_season(season,root/'data/backtests')
        with gzip.open(path,'rt') as f:payload=json.load(f)
        teams[season],_=team_games(payload)
    metadata={'featureVersion':VERSION,'features':FEATURES,'inputs':inputs,'seasons':{}}
    for idx,season in enumerate(logs):
        prior=logs[list(logs)[idx-1]] if idx else {};team_prior=teams[list(logs)[idx-1]] if idx else []
        timeline=defaultdict(list);team_timeline=defaultdict(list);past=defaultdict(list);team_latest={}
        for g in team_prior:team_latest[g['team']]=max(team_latest.get(g['team'],g['date']),g['date'])
        for p,gs in logs[season].items():
            for g in gs:timeline[g['date']].append((p,g))
        for g in teams[season]:team_timeline[g['date']].append(g)
        rows=defaultdict(list);excluded=defaultdict(int)
        for day,appearances in sorted(timeline.items()):
            for player,g in sorted(appearances,key=lambda v:(v[1]['id'],v[0])):
                cur=past[player];pr=prior.get(player,[]);history=cur+pr
                if len(history)<10:excluded['insufficientHistory']+=1;continue
                if np.mean([h['MIN'] for h in history[:10]])<20:excluded['lowHistoricalMinutes']+=1;continue
                x,baselines,role,through=player_features(cur,pr,day,g['team'],team_latest.get(g['team']))
                for k,v in [('player',player),('game',g['id']),('date',day),('X',x),('role',role),('through',through),('teamThrough',team_latest.get(g['team'],'0000-00-00'))]:rows[k].append(v)
                for k,v in baselines.items():rows[k].append(v)
                # This is a label only, read after every feature and role decision.
                rows['actual'].append(g['MIN'])
            for player,g in appearances:past[player].insert(0,g)
            for g in team_timeline[day]:team_latest[g['team']]=day
        data={k:np.asarray(v,dtype=float if k in ('X','actual',*BASELINES) else str) for k,v in rows.items()}
        if np.any(data['through']>=data['date']) or np.any(data['teamThrough']>=data['date']):raise ValueError('leakage_audit_failed')
        np.savez_compressed(output/f'{season}.npz',**data)
        metadata['seasons'][season]={'appearances':len(data['actual']),'players':len(set(data['player'])),'games':len(set(data['game'])),'firstDate':min(data['date']),
          'lastDate':max(data['date']),'excluded':dict(excluded),'roleCounts':{r:int(np.sum(data['role']==r)) for r in ROLES},'logicalHash':logical_hash(data),'dateViolations':0}
        print('Data',season,metadata['seasons'][season]['appearances'],flush=True)
    (output/'dataset.json').write_text(json.dumps(metadata,indent=2)+'\n');return metadata
