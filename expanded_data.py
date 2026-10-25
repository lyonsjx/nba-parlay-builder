"""Deterministic broader candidate population, strictly earlier team evidence."""
from collections import Counter,defaultdict
from datetime import date
import json
import random
from statistics import mean
from pathlib import Path
from joint_data import (METRICS,CATEGORIES,contract,ticket_id,independence,grade_ticket,
                       schedule_from_logs,floor_candidates,sample_ticket,stable_seed,probability_at)
from shadow_support import families
from expanded_features import profile,historical_leg,support
from expanded_settings import SETTINGS

METHODS=(*CATEGORIES,'free_mix','live_like','first_team_anchor','low_minutes_anchor','limited_history_anchor','role_change_anchor','absence_anchor')


def known_team(player,history,day,events):
    latest=history[0]
    known=[e for e in events if e['playerId']==str(player) and e['announcedOn']<day]
    event=max(known,key=lambda e:e['announcedOn']) if known else None
    if event and event['announcedOn']>=latest['date']:
        return event['team'],{'kind':'dated_official_transaction','announcedOn':event['announcedOn'],'source':event['source']}
    return latest['team'],{'kind':'strictly_earlier_appearance','date':latest['date'],'gameId':latest['id']}


def original_supported(legs,day,first,earlier_by_player):
    if not 2<=len(legs)<=8 or not families(legs):return False
    for l in legs:
        p=l['role'];earlier=earlier_by_player[str(l['playerId'])]
        age=p['historyAgeDays'];elapsed=(date.fromisoformat(day)-date.fromisoformat(first)).days
        if p['currentN']+p['priorN']<10 or p['recent10Minutes']<20 or p['latestTeamChanged'] or age>240 or min(age,elapsed)>30:return False
        if l.get('opportunitiesPerMinute') is None:return False
    return True


def categories(legs):
    flags={name for l in legs for name in ('teamChanged','latestTeamChanged','multipleCurrentTeams','minutesChanged','roleChanged',
            'limitedHistory','lowMinutes','limitedPrior','earlyCurrent','missingPrior','missingCurrent','absenceOver30') if l['role'][name]}
    return sorted(flags) or ['established']


def mix_ticket(pool,size,rng,anchor=None,live_like=False):
    selected=[rng.choice(anchor)] if anchor else []
    if live_like and size>=3:
        # Blend lower-minute/unstable and established players where available.
        risky=[l for l in pool if l['role']['lowMinutes'] or l['role']['roleChanged']]
        stable=[l for l in pool if not l['role']['lowMinutes'] and not l['role']['roleChanged']]
        selected=([rng.choice(risky)] if risky else [])
        stable=[l for l in stable if not selected or l['playerId']!=selected[0]['playerId']]
        if stable:selected.append(rng.choice(stable))
    games=sorted({l['gameId'] for l in pool});metrics=list(METRICS)
    # No forced repeated player or four-category quota: this deliberately
    # covers the previously unsampled six-leg/two-game/two-or-three-stat shapes.
    if live_like:
        selected_games={l['gameId'] for l in selected}
        take=min(len(games),max(len(selected_games),2 if size>=3 else 1))
        rest=[g for g in games if g not in selected_games]
        selected_games.update(rng.sample(rest,take-len(selected_games)))
        selected_metrics={l['metric'] for l in selected}
        take=min(4,max(len(selected_metrics),rng.choice([2,3,4])))
        selected_metrics.update(rng.sample([m for m in metrics if m not in selected_metrics],take-len(selected_metrics)))
        available=[l for l in pool if l['gameId'] in selected_games and l['metric'] in selected_metrics and contract(l) not in {contract(x) for x in selected}]
    else:available=[l for l in pool if contract(l) not in {contract(x) for x in selected}]
    if len(available)<size-len(selected):return None
    return selected+rng.sample(available,size-len(selected))


def choose(pool,size,method,rng):
    if method in CATEGORIES:return sample_ticket(pool,size,method,rng)
    if method=='free_mix':return mix_ticket(pool,size,rng)
    if method=='live_like':return mix_ticket(pool,size,rng,live_like=True)
    flag={'first_team_anchor':'latestTeamChanged','low_minutes_anchor':'lowMinutes','limited_history_anchor':'limitedHistory',
          'role_change_anchor':'roleChanged','absence_anchor':'absenceOver30'}[method]
    anchors=[l for l in pool if l['role'][flag]]
    return mix_ticket(pool,size,rng,anchors) if anchors else None


def generate(current_logs,prior_logs,events,settings=None,progress=None):
    settings=settings or SETTINGS;fixtures=schedule_from_logs(current_logs)
    if not fixtures:raise ValueError('empty_fixture_schedule')
    first=fixtures[0]['date'];prior={p:sorted({g['id']:g for g in rows}.values(),key=lambda g:(g['date'],g['id']),reverse=True) for p,rows in prior_logs.items()}
    if any(g['date']>=first for rows in prior.values() for g in rows):raise ValueError('prior_season_overlaps_forecast')
    days=defaultdict(list);actual=defaultdict(dict)
    for g in fixtures:days[g['date']].append(g)
    for p,rows in current_logs.items():
        for g in rows:actual[g['date']][(str(g['id']),str(p))]=g
    histories=defaultdict(list);last={p:rows[0] for p,rows in prior.items() if rows}
    tickets=[];counts=Counter();population=Counter();profiles_sample={}
    for index,day in enumerate(sorted(days)):
        teams={t:g for g in days[day] for t in g['teams']};pool=[];earlier_by_player={}
        for player,latest in sorted(last.items()):
            cur=histories[player];old=prior.get(player,[]);history=cur+old
            team,evidence=known_team(player,history,day,events)
            if team not in teams:continue
            r=profile(cur,old,team,day);population['candidatePlayerDates']+=1
            for key in categories([{'role':r}]):population['all:'+key]+=1
            strict=(len(history)>=10 and r['recent10Minutes']>=20 and not r['latestTeamChanged'] and r['historyAgeDays']<=240
                    and min(r['historyAgeDays'],(date.fromisoformat(day)-date.fromisoformat(first)).days)<=30)
            expanded_eligible=(len(history)>=settings['minimumEarlierAppearances'] and r['recent10Minutes']>=settings['minimumRecentMinutes'] and r['historyAgeDays']<=settings['maximumHistoryAgeDays'])
            profiles_sample[(day,player)]={**r,'originalIncluded':strict,'expandedEligible':expanded_eligible}
            population['originalIncludedPlayerDates' if strict else 'originalExcludedPlayerDates']+=1
            for key in categories([{'role':r}]):population[('included:' if strict else 'excluded:')+key]+=1
            if not expanded_eligible:
                population['expandedRejectedPlayerDates']+=1;continue
            recent=history[:10];earlier_by_player[player]=recent
            usage=[g['opportunities']/g['MIN'] for g in recent if g.get('opportunities') is not None]
            for metric in METRICS:
                avg=mean(g[metric] for g in recent)
                for target in settings['targets'][metric]:
                    p=probability_at(cur,old,metric,target,bool(r['roleChanged']))
                    if min(settings['minimumFloors'])<=p<=settings['maximumIndividualProbability']:
                        l={'gameId':str(teams[team]['id']),'playerId':str(player),'team':team,'metric':metric,'threshold':target,'probability':p,
                           'relativeDifficulty':target/max(.5,avg),'recentMinutes':r['recent10Minutes'],'latestHistoryDate':recent[0]['date'],'role':r,
                           'opportunitiesPerMinute':mean(usage) if len(usage)==len(recent) else None,'teamEvidence':evidence}
                        pool.append(l)
            # Population summaries are pregame, not conditioned on appearance.
        daily={}
        for floor in settings['minimumFloors']:
            candidates=floor_candidates(pool,floor)
            for size in settings['ticketSizes']:
                for method in METHODS:
                    repeats=settings['sixSevenReplicates'] if size in (6,7) else settings['replicates']
                    for rep in range(repeats):
                        counts['requested']+=1
                        selected=choose(candidates,size,method,random.Random(stable_seed(settings['seed'],'expanded',day,floor,size,method,rep)))
                        if selected is None:counts['structurallyUnavailable']+=1;continue
                        selected=sorted(selected,key=contract);key=ticket_id(selected)
                        if key in daily:
                            row=daily[key]
                            if floor not in row['selectionFloors']:row['selectionFloors'].append(floor)
                            if method not in row['samplingCategories']:row['samplingCategories'].append(method)
                            counts['duplicateDraws']+=1;continue
                        if support(selected,settings['targets']):raise AssertionError('generator_outside_declared_expanded_support')
                        daily[key]={'id':key,'date':day,'legs':selected,'selectionFloors':[floor],'samplingCategories':[method],
                            'historyCategories':categories(selected),'originalSupported':original_supported(selected,day,first,earlier_by_player),
                            'independence':independence(selected),'liveLike':'live_like'==method}
        # Nothing on this date influenced the pool or any selection above.
        for row in daily.values():
            row['liveLike']='live_like' in row['samplingCategories']
            observations={}
            for l in row['legs']:
                k=(str(l['gameId']),str(l['playerId']));g=actual[day].get(k)
                if g and g['team']==l['team']:observations[k]=g
            row['outcome']=grade_ticket(row['legs'],observations)
            counts['generated']+=1;counts['graded' if row['outcome'] is not None else 'ungradable']+=1;tickets.append(row)
        for (_,player),g in sorted(actual[day].items()):histories[player].insert(0,g);last[player]=g
        if progress and index%30==0:progress(day,len(tickets),counts['graded'])
    distributions={}
    for group,predicate in [('originalIncluded',lambda r:r['originalIncluded']),('originalExcluded',lambda r:not r['originalIncluded']),('expandedCandidates',lambda r:r['expandedEligible'])]:
        rs=[r for r in profiles_sample.values() if predicate(r)]
        distributions[group]={'playerDates':len(rs),'means':{k:mean(r[k] for r in rs if r[k] is not None) if any(r[k] is not None for r in rs) else None
            for k in ('currentN','priorN','recent10Minutes','priorMinutes','historyAgeDays')},
            'categories':{k:sum(r[k] for r in rs) for k in ('teamChanged','latestTeamChanged','lowMinutes','limitedPrior','earlyCurrent','multipleCurrentTeams','minutesChanged','absenceOver30')}}
    return tickets,{'counts':dict(counts),'populationCounts':dict(population),'populationDistributions':distributions,
        'firstDate':first,'lastDate':max(days),'teamAssignment':'Latest strictly earlier appearance, overridden only by selected officially dated transactions after announcement day.',
        'startingStatus':'Not available; historical minutes changes are proxies, never inferred starts or injuries.'}
