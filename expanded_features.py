"""Research C: explicit, pregame-only core-stat and player-history transforms.

The same profile builder consumes historical logs and saved live context. No
shooting-opportunity, lineup, injury or current-game inputs are required.
"""
from datetime import date
import math
from statistics import mean
import numpy as np
from joint_data import METRICS,independence
from joint_models import FEATURE_NAMES as ORIGINAL_NAMES,features as original_features,logit
from recommendations import role_context,posterior_parameters,_completed_games
from joint_data import probability_at
from betlog import instant

VERSION='expanded-pregame-core-role-v1'
STRUCTURE_NAMES=tuple(n for n in ORIGINAL_NAMES if n not in ('opportunitiesPerMinute','missingOpportunities'))
CONTINUOUS=('currentN','priorN','priorMinutes','currentSeasonMinutes','recent5Minutes','recent10Minutes',
            'minutesDelta','relativeMinutesDelta','currentTeamN','consecutiveTeamN','effectivePrior','historyAgeDays')
FLAGS=('teamChanged','latestTeamChanged','multipleCurrentTeams','minutesChanged','roleChanged','limitedHistory',
       'lowMinutes','limitedPrior','earlyCurrent','missingPrior','missingCurrent','absenceOver30')
ROLE_NAMES=tuple('mean_'+n for n in CONTINUOUS)+tuple('players_'+n for n in FLAGS)+(
    'players_priorMinutesMissing','players_currentSeasonMinutesMissing',
    'latestTeamChangeXLogit','lowMinutesXLogit','roleChangeXLogit')
FEATURE_NAMES=STRUCTURE_NAMES+ROLE_NAMES


def earlier(current,prior,day):
    if current is None or prior is None:raise ValueError('history_source_missing')
    current=_completed_games(current,day);prior=_completed_games(prior,day,[g['id'] for g in current])
    return current,prior


def profile(current,prior,team,day):
    """All list members must strictly predate day; zero appearances are known."""
    if any(g['date']>=day for g in current+prior):raise ValueError('history_not_strictly_earlier')
    recent=(current+prior)[:10]
    if not recent:raise ValueError('no_earlier_appearances')
    if any(not isinstance(g.get('MIN'),(int,float)) or not math.isfinite(g['MIN']) or g['MIN']<=0 for g in current+prior):
        raise ValueError('invalid_earlier_minutes')
    role=role_context(current,prior,team)
    prior_minutes=role['priorMinutes'];recent5=mean(g['MIN'] for g in recent[:5]);recent10=mean(g['MIN'] for g in recent)
    current_mean=mean(g['MIN'] for g in current) if current else None
    # Change signal uses exactly the production role detector's last-five
    # current-season estimate, rather than a future/current-game minutes total.
    delta=role['currentMinutes']-prior_minutes if role['currentMinutes'] is not None and prior_minutes is not None else 0.
    relative=delta/prior_minutes if prior_minutes else 0.
    consecutive=0
    for g in recent:
        if g['team']!=team:break
        consecutive+=1
    _,_,strength=posterior_parameters(0,len(current),0,len(prior),role['roleChanged'])
    age=(date.fromisoformat(day)-date.fromisoformat(recent[0]['date'])).days
    return {'currentN':len(current),'priorN':len(prior),'priorMinutes':prior_minutes,'currentSeasonMinutes':current_mean,
        'recent5Minutes':recent5,'recent10Minutes':recent10,'minutesDelta':delta,'relativeMinutesDelta':relative,
        'currentTeamN':sum(g['team']==team for g in current),'consecutiveTeamN':consecutive,'effectivePrior':strength,
        'historyAgeDays':age,'teamChanged':int(role['teamChanged']),'latestTeamChanged':int(recent[0]['team']!=team),
        'multipleCurrentTeams':int(len({g['team'] for g in current})>1),'minutesChanged':int(role['minutesChanged']),
        'roleChanged':int(role['roleChanged']),'limitedHistory':int(len(current)+len(prior)<10),'lowMinutes':int(recent10<20),
        'limitedPrior':int(len(prior)<10),'earlyCurrent':int(len(current)<5),'missingPrior':int(not prior),
        'missingCurrent':int(not current),'absenceOver30':int(age>30)}


def historical_leg(player,fixture,team,metric,target,probability,current,prior):
    recent=(current+prior)[:10];avg=mean(g[metric] for g in recent);minutes=mean(g['MIN'] for g in recent)
    return {'gameId':str(fixture['id']),'playerId':str(player),'team':team,'metric':metric,'threshold':target,
        'probability':probability,'relativeDifficulty':target/max(.5,avg),'recentMinutes':minutes,
        'opportunitiesPerMinute':None,'latestHistoryDate':recent[0]['date'],'role':profile(current,prior,team,fixture['date'])}


def context_leg(row,current_data,prior_data,captured_at):
    """Dormant live adapter for full, timestamped normal Courtside log inputs."""
    if current_data is None or prior_data is None:raise ValueError('history_source_missing')
    if any('fetchedAt' not in d or instant(d['fetchedAt'])>captured_at for d in (current_data,prior_data)):raise ValueError('history_not_available_at_capture')
    rec=row['recommendation'];day=rec['asOfDate'];cur,prior=earlier(current_data['games'],prior_data['games'],day)
    role=profile(cur,prior,row['team'],day)
    p=probability_at(cur,prior,row['metric'],row['threshold'],bool(role['roleChanged']))
    if abs(p-rec['estimatedHit']/100)>1e-12:raise ValueError('original_marginal_mismatch')
    return historical_leg(row['playerId'],{'id':row['gameId'],'date':day},row['team'],row['metric'],row['threshold'],p,cur,prior)


def live_leg(row,reference):
    """Use only fields actually saved before prediction; never refresh history.

    The archive retains ten earlier appearances and production summaries. Full
    current-team counts are recoverable only when all current games fit there.
    Missing summaries/counts are explicit unavailability, not estimated values.
    """
    rec=row.get('recommendation') or {};games=reference.get('earlier') if reference else None
    required=('current','prior','priorMinutes','currentMinutes','roleChanged','priorGames','estimatedHit','asOfDate','currentSeason')
    if not games or any(k not in rec for k in required):raise ValueError('saved_pregame_features_missing')
    day=rec['asOfDate'];boundary=rec['currentSeason'][:4]+'-10-01'
    if any(g['date']>=day for g in games):raise ValueError('saved_history_not_strictly_earlier')
    current=[g for g in games if g['date']>=boundary];prior=[g for g in games if g['date']<boundary]
    nc,npast=rec['current']['n'],rec['prior']['n']
    if len(current)!=nc:raise ValueError('full_current_history_not_saved')
    if not isinstance(npast,int) or not isinstance(nc,int) or npast<0 or nc<0:raise ValueError('saved_history_counts_invalid')
    if len(games)!=min(10,nc+npast):raise ValueError('saved_recent_history_incomplete')
    team=row['team'];prior_mean=rec['priorMinutes'];current5=rec['currentMinutes']
    if (npast>0 and prior_mean is None) or (nc>0 and current5 is None):raise ValueError('saved_minutes_summary_missing')
    # Build recent-derived fields through the shared function. Replace only
    # full-season summaries/counts with their exact original archived values.
    result=profile(current,prior,team,day)
    latest_prior=prior[0] if prior else None
    if npast and not latest_prior:raise ValueError('latest_prior_team_not_saved')
    team_changed=bool(npast and latest_prior['team']!=team)
    minutes_changed=bool(nc>=3 and npast>=3 and current5 is not None and prior_mean is not None
        and abs(current5-prior_mean)>=5 and abs(current5-prior_mean)/prior_mean>=.2)
    current_team_changed=any(g['team']!=team for g in current)
    if bool(rec['roleChanged'])!=(team_changed or current_team_changed or minutes_changed):raise ValueError('saved_role_indicator_mismatch')
    delta=current5-prior_mean if current5 is not None and prior_mean is not None else 0.
    result.update(currentN=nc,priorN=npast,priorMinutes=prior_mean,currentSeasonMinutes=mean(g['MIN'] for g in current) if current else None,
        minutesDelta=delta,relativeMinutesDelta=delta/prior_mean if prior_mean else 0.,effectivePrior=rec['priorGames'],
        teamChanged=int(team_changed),minutesChanged=int(minutes_changed),roleChanged=int(rec['roleChanged']),
        limitedHistory=int(nc+npast<10),limitedPrior=int(npast<10),missingPrior=int(npast==0),missingCurrent=int(nc==0))
    p=rec['estimatedHit']/100
    mean_stat=mean(g[row['metric']] for g in games)
    return {**{k:row[k] for k in ('gameId','playerId','team','metric','threshold')},'probability':p,
        'relativeDifficulty':row['threshold']/max(.5,mean_stat),'recentMinutes':mean(g['MIN'] for g in games),
        'opportunitiesPerMinute':None,'latestHistoryDate':games[0]['date'],'role':result}


def features(legs):
    if not legs:raise ValueError('empty_ticket')
    values=original_features([{**l,'opportunitiesPerMinute':None} for l in legs])[[ORIGINAL_NAMES.index(n) for n in STRUCTURE_NAMES]].tolist()
    # Role summaries count each player once even when several stats are used.
    unique={}
    for leg in legs:
        key=str(leg['playerId'])
        if key in unique and unique[key]!=leg['role']:raise ValueError('inconsistent_player_role')
        unique[key]=leg['role']
    profiles=list(unique.values())
    for name in CONTINUOUS:
        observed=[p[name] for p in profiles if p[name] is not None]
        # Zero is a declared neutral code accompanied by a missing indicator,
        # only for the two legitimate absent-season means.
        if not observed and name not in ('priorMinutes','currentSeasonMinutes'):raise ValueError('required_role_feature_missing')
        values.append(mean(observed) if observed else 0.)
    values += [sum(p[name] for p in profiles) for name in FLAGS]
    values += [sum(p['priorMinutes'] is None for p in profiles),sum(p['currentSeasonMinutes'] is None for p in profiles)]
    base=logit(independence(legs))
    values += [sum(p[n] for p in profiles)*base for n in ('latestTeamChanged','lowMinutes','roleChanged')]
    x=np.asarray(values,dtype=float)
    if len(x)!=len(FEATURE_NAMES) or not np.isfinite(x).all():raise ValueError('nonfinite_or_wrong_feature_schema')
    return x


def support(legs,targets):
    reasons=[]
    if not 2<=len(legs)<=8:reasons.append('ticket_size_outside_2_8')
    seen=set()
    for l in legs:
        if l.get('metric') not in METRICS or l.get('threshold') not in targets.get(l.get('metric'),[]):reasons.append('unsupported_milestone')
        identity=(str(l.get('gameId')),str(l.get('playerId')),l.get('metric'))
        if identity in seen:reasons.append('duplicate_player_stat')
        seen.add(identity);r=l.get('role',{})
        if not l.get('team'):reasons.append('pregame_team_missing')
        if not .6<=l.get('probability',-1)<=.95:reasons.append('marginal_outside_060_095')
        if r.get('currentN',0)+r.get('priorN',0)<5:reasons.append('fewer_than_five_earlier_appearances')
        if r.get('recent10Minutes',0)<5:reasons.append('recent_minutes_below_five')
        if r.get('historyAgeDays',9999)>365:reasons.append('history_older_than_365_days')
    try:features(legs)
    except (KeyError,ValueError,TypeError):reasons.append('required_feature_unavailable')
    return sorted(set(reasons))
