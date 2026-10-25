"""Offline pregame-only synthetic NBA tickets. Never imported by the live app."""
from collections import defaultdict
from datetime import date
import gzip
import hashlib
import itertools
import json
import math
import random
from statistics import NormalDist

from backtest import TARGETS
from recommendations import posterior_parameters, role_context

METRICS=('PTS','REB','AST','FG3M')
CATEGORIES=('same_player','teammates','opponents','cross_game','mixed_slate')
DEFAULT_SETTINGS={
    'seed':20261022,'minimumFloors':[.6,.7,.8],'maximumIndividualProbability':.95,
    'ticketSizes':list(range(2,9)),'replicates':2,'sixSevenReplicates':6,
    'minimumEarlierAppearances':10,'minimumRecentMinutes':20,'recentWindow':10,
    'maximumHistoryAgeDays':240,'maximumInSeasonInactiveDays':30,
    'developmentSeason':'2024-25','holdoutSeason':'2025-26','developmentSplit':'2025-01-15',
    'ridgeGrid':[.0001,.001,.01,.1],'simulationShrinkageGrid':[.25,.5,1.0],
    'simulationDraws':8192,'bootstrapRepetitions':1000,'bootstrapBlockWeeks':2,
    'targets':{metric:TARGETS[metric] for metric in METRICS},
    'contracts':'hypothetical; no historical sportsbook offerings or prices',
}

def stable_seed(*values):
    return int(hashlib.sha256(json.dumps(values,separators=(',',':'),sort_keys=True).encode()).hexdigest()[:16],16)


def contract(leg):
    return (str(leg['gameId']),str(leg['playerId']),leg['metric'],int(leg['threshold']))


def ticket_id(legs):
    return hashlib.sha256(json.dumps(sorted(contract(l) for l in legs),separators=(',',':')).encode()).hexdigest()[:24]


def relationship(a,b):
    if a['gameId']!=b['gameId']:return 'cross_game'
    if a['playerId']==b['playerId']:return 'same_player'
    return 'teammates' if a['team']==b['team'] else 'opponents'


def independence(legs):
    if not 1<=len(legs)<=8:raise ValueError('Expected one to eight legs')
    values=[l['probability'] for l in legs]
    if any(not isinstance(p,(int,float)) or not math.isfinite(p) or not 0<=p<=1 for p in values):raise ValueError('Invalid probability')
    return math.prod(values)


def grade_ticket(legs,observations):
    """All must appear with known required stats, even if another leg missed."""
    outcomes=[]
    for leg in legs:
        game=observations.get((str(leg['gameId']),str(leg['playerId'])))
        if not game or not isinstance(game.get('MIN'),(int,float)) or not math.isfinite(game['MIN']) or game['MIN']<=0:return None
        value=game.get(leg['metric'])
        if not isinstance(value,(int,float)) or not math.isfinite(value):return None
        outcomes.append(value>=leg['threshold'])
    return int(all(outcomes))


def schedule_from_logs(logs):
    """Only fixture identity/date/team assignment; no performance selects fixtures."""
    schedule={}
    for games in logs.values():
        for g in games:
            entry={'id':g['id'],'date':g['date'],'teams':tuple(sorted((g['team'],g['opponent'])))}
            old=schedule.setdefault(g['id'],entry)
            if old!=entry:raise ValueError('Conflicting fixture metadata')
    return sorted(schedule.values(),key=lambda g:(g['date'],g['id']))


def augment_opportunities(logs,archive):
    """Past shooting opportunities are a proxy, never official USG% or a lineup."""
    with gzip.open(archive,'rt') as f:raw=json.load(f)['rows']
    lookup={(str(r['GAME_ID']),str(r['PLAYER_ID'])):r for r in raw}
    for player,games in logs.items():
        for g in games:
            r=lookup.get((g['id'],player),{})
            if all(isinstance(r.get(k),(int,float)) and math.isfinite(r[k]) for k in ('FGA','FTA','TOV')):
                g['opportunities']=r['FGA']+.44*r['FTA']+r['TOV']


def probability_at(current,prior,metric,target,changed):
    if target<=0:return 1.0
    a,b,_=posterior_parameters(sum(g[metric]>=target for g in current),len(current),sum(g[metric]>=target for g in prior),len(prior),changed)
    return a/(a+b)


def pregame_legs(player,fixture,current,prior,settings):
    """No current-game record is accepted here; caller supplies earlier history."""
    day=fixture['date'];history=current+prior
    if any(g['date']>=day for g in history):raise ValueError('History must strictly precede the forecast date')
    recent=history[:settings['recentWindow']]
    if len(history)<settings['minimumEarlierAppearances'] or not recent:return []
    minutes=sum(g['MIN'] for g in recent)/len(recent)
    if minutes<settings['minimumRecentMinutes']:return []
    latest=history[0];team=latest['team']
    if team not in fixture['teams']:return []
    role=role_context(current,prior,team)
    opportunities=[g['opportunities']/g['MIN'] for g in recent if g.get('opportunities') is not None and g['MIN']>0]
    usage=sum(opportunities)/len(opportunities) if len(opportunities)==len(recent) else None
    output=[]
    for metric in METRICS:
        mean=sum(g[metric] for g in recent)/len(recent)
        for target in settings['targets'][metric]:
            p=probability_at(current,prior,metric,target,role['roleChanged'])
            if min(settings['minimumFloors'])<=p<=settings['maximumIndividualProbability']:
                output.append({'gameId':fixture['id'],'playerId':player,'team':team,'metric':metric,'threshold':target,
                    'probability':p,'recentMean':mean,'relativeDifficulty':target/max(.5,mean),'recentMinutes':minutes,
                    'opportunitiesPerMinute':usage,'currentN':len(current),'priorN':len(prior),
                    'latestHistoryDate':latest['date'],'roleChanged':role['roleChanged']})
    return output


def floor_candidates(legs,floor):
    chosen={}
    for leg in legs:
        if leg['probability']<floor:continue
        key=(leg['gameId'],leg['playerId'],leg['metric'])
        if key not in chosen or leg['threshold']>chosen[key]['threshold']:chosen[key]=leg
    return sorted(chosen.values(),key=contract)


def sample_ticket(pool,size,category,rng):
    by_player=defaultdict(list);by_team=defaultdict(dict);by_game=defaultdict(dict)
    for leg in pool:
        player=leg['playerId'];by_player[player].append(leg)
        by_team[(leg['gameId'],leg['team'])][player]=by_player[player]
        by_game[leg['gameId']][player]=by_player[player]
    def pick_players(group,n):return [rng.choice(group[p]) for p in rng.sample(sorted(group),n)]
    if category=='same_player':
        players=sorted(p for p,rows in by_player.items() if len(rows)>=size)
        return rng.sample(by_player[rng.choice(players)],size) if players else None
    if category=='teammates':
        groups=sorted(k for k,group in by_team.items() if len(group)>=size)
        return pick_players(by_team[rng.choice(groups)],size) if groups else None
    if category=='opponents':
        groups=sorted(g for g,players in by_game.items() if len(players)>=size and len({rows[0]['team'] for rows in players.values()})==2)
        if not groups:return None
        players=by_game[rng.choice(groups)]
        for _ in range(30):
            selected=pick_players(players,size)
            if len({l['team'] for l in selected})==2:return selected
        return None
    if category=='cross_game':
        games=sorted(by_game)
        if len(games)<size:return None
        return [rng.choice(by_game[g][rng.choice(sorted(by_game[g]))]) for g in rng.sample(games,size)]
    if category!='mixed_slate':raise ValueError('Unknown ticket category')
    if len(by_game)<2:return None
    for _ in range(50):
        if size>=3:
            anchors=sorted(p for p,rows in by_player.items() if len(rows)>=2)
            if not anchors:return None
            selected=rng.sample(by_player[rng.choice(anchors)],2)
        else:selected=[]
        missing=[m for m in METRICS if m not in {l['metric'] for l in selected}]
        rng.shuffle(missing)
        for metric in missing[:max(0,min(size,4)-len(selected))]:
            available=[l for l in pool if l['metric']==metric and (l['playerId'],l['metric']) not in {(r['playerId'],r['metric']) for r in selected}]
            if available:selected.append(rng.choice(available))
        available=[l for l in pool if (l['playerId'],l['metric']) not in {(r['playerId'],r['metric']) for r in selected}]
        if len(available)<size-len(selected):continue
        selected+=rng.sample(available,size-len(selected))
        if len({l['gameId'] for l in selected})>=2 and len({l['metric'] for l in selected})==min(size,4):return selected
    return None


def residual_for(player,game,current,prior,settings):
    history=current+prior;recent=history[:settings['recentWindow']]
    if len(history)<settings['minimumEarlierAppearances'] or sum(g['MIN'] for g in recent)/len(recent)<settings['minimumRecentMinutes']:return None
    # The forecast distribution is computed from earlier games; the realized
    # value enters ONLY this training residual, never ticket eligibility.
    role=role_context(current,prior,history[0]['team']);z=[]
    for metric in METRICS:
        value=game[metric]
        low=1-probability_at(current,prior,metric,value,role['roleChanged'])
        high=1-probability_at(current,prior,metric,value+1,role['roleChanged'])
        u=random.Random(stable_seed(settings['seed'],'pit',game['id'],player,metric)).random()
        z.append(NormalDist().inv_cdf(min(1-1e-6,max(1e-6,low+u*(high-low)))))
    return {'gameId':game['id'],'date':game['date'],'playerId':player,'team':game['team'],'z':z}


def generate_season(current_logs,prior_logs,settings=None,progress=None):
    settings={**DEFAULT_SETTINGS,**(settings or {})}
    fixtures=schedule_from_logs(current_logs)
    if not fixtures:raise ValueError('Empty season')
    first=fixtures[0]['date']
    prior={p:sorted({g['id']:g for g in rows}.values(),key=lambda g:(g['date'],g['id']),reverse=True) for p,rows in prior_logs.items()}
    if any(g['date']>=first for rows in prior.values() for g in rows):raise ValueError('Prior season overlaps forecast dates')
    dates=defaultdict(list);actual=defaultdict(dict)
    for fixture in fixtures:dates[fixture['date']].append(fixture)
    for player,rows in current_logs.items():
        for g in rows:actual[g['date']][(str(g['id']),str(player))]=g
    histories=defaultdict(list);last={p:rows[0] for p,rows in prior.items() if rows}
    tickets=[];residuals=[];counts=defaultdict(int)
    for index,day in enumerate(sorted(dates)):
        pool=[];teams={team:g for g in dates[day] for team in g['teams']}
        for player,latest in sorted(last.items()):
            if latest['team'] not in teams:continue
            age=(date.fromisoformat(day)-date.fromisoformat(latest['date'])).days
            season_elapsed=(date.fromisoformat(day)-date.fromisoformat(first)).days
            if age>settings['maximumHistoryAgeDays'] or min(age,season_elapsed)>settings['maximumInSeasonInactiveDays']:continue
            pool.extend(pregame_legs(player,teams[latest['team']],histories[player],prior.get(player,[]),settings))
        daily={}
        for floor in settings['minimumFloors']:
            candidates=floor_candidates(pool,floor)
            for size in settings['ticketSizes']:
                for category in CATEGORIES:
                    repeats=settings['sixSevenReplicates'] if size in (6,7) else settings['replicates']
                    for rep in range(repeats):
                        counts['requested']+=1;counts['requested:'+category+':'+str(size)]+=1
                        rng=random.Random(stable_seed(settings['seed'],day,floor,size,category,rep))
                        chosen=sample_ticket(candidates,size,category,rng)
                        if chosen is None:counts['structurallyUnavailable']+=1;continue
                        chosen=sorted(chosen,key=contract);identity=ticket_id(chosen)
                        if identity in daily:
                            row=daily[identity]
                            if floor not in row['selectionFloors']:row['selectionFloors'].append(floor)
                            if category not in row['samplingCategories']:row['samplingCategories'].append(category)
                            counts['duplicateDraws']+=1;continue
                        daily[identity]={'id':identity,'date':day,'legs':chosen,'selectionFloors':[floor],
                            'samplingCategories':[category],'independence':independence(chosen)}
        # Selection has finished for the ENTIRE date. Only now attach outcomes.
        observations=actual[day]
        for row in daily.values():
            row['outcome']=grade_ticket(row['legs'],observations)
            row['legOutcomes']=[grade_ticket([l],observations) for l in row['legs']]
            counts['generated']+=1;counts['ungradable' if row['outcome'] is None else 'graded']+=1
            tickets.append(row)
        for (game_id,player),g in sorted(observations.items()):
            residual=residual_for(player,g,histories[player],prior.get(player,[]),settings)
            if residual:residuals.append(residual)
        # No result on the forecast date can enter another forecast that day.
        for (game_id,player),g in sorted(observations.items()):
            histories[player].insert(0,g);last[player]=g
        if progress and index%30==0:progress(day,len(tickets),counts['graded'])
    return tickets,residuals,dict(counts)


def write_jsonl(path,rows):
    # Fixed gzip metadata makes archives byte-reproducible for identical rows.
    with open(path,'wb') as raw:
        with gzip.GzipFile(filename='',mode='wb',fileobj=raw,mtime=0) as stream:
            for row in rows:stream.write((json.dumps(row,separators=(',',':'),sort_keys=True,allow_nan=False)+'\n').encode())


def read_jsonl(path):
    with gzip.open(path,'rt') as f:return [json.loads(line) for line in f]
