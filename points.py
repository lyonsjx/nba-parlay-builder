"""FanDuel stat milestones and transparent historical price screening."""
import math
import re
import unicodedata
from datetime import datetime, timezone, date

PROP_CATEGORIES = {
    'PTS': {'label':'Points', 'short':'PTS', 'market':'player_points_alternate', 'step':5},
    'REB': {'label':'Rebounds', 'short':'REB', 'market':'player_rebounds_alternate', 'targets':[2,4,6,8,10,12,14,16]},
    'AST': {'label':'Assists', 'short':'AST', 'market':'player_assists_alternate', 'targets':[2,4,6,8,10,12,14]},
    'FG3M': {'label':'Threes made', 'short':'3PM', 'market':'player_threes_alternate', 'targets':[1,2,3,4,5,6,7,8]},
    'PRA': {'label':'Points + rebounds + assists', 'short':'PRA', 'market':'player_points_rebounds_assists_alternate'},
    'PR': {'label':'Points + rebounds', 'short':'PR', 'market':'player_points_rebounds_alternate'},
    'PA': {'label':'Points + assists', 'short':'PA', 'market':'player_points_assists_alternate'},
    'RA': {'label':'Rebounds + assists', 'short':'RA', 'market':'player_rebounds_assists_alternate'},
    'STL': {'label':'Steals', 'short':'STL', 'market':'player_steals_alternate'},
    'BLK': {'label':'Blocks', 'short':'BLK', 'market':'player_blocks_alternate'},
    'TOV': {'label':'Turnovers', 'short':'TOV', 'market':'player_turnovers_alternate'},
}
BOOKS = {
    'fanduel': {'label':'FanDuel', 'source':'FanDuel US via The Odds API'},
    'bet365': {'label':'bet365', 'source':'bet365 via MoviOdds'},
}
BET365_TARGETS = [3,5,7,10,13,15,17,20]


def categories_for_book(book='fanduel'):
    if book not in BOOKS:
        raise ValueError('Choose FanDuel or bet365.')
    result = {metric:dict(category) for metric,category in PROP_CATEGORIES.items()}
    if book == 'bet365':
        for metric in ('REB','AST'):
            result[metric]['targets'] = list(BET365_TARGETS)
        result['FG3M'].pop('targets',None)
    return result


def milestone_allowed(metric,target,book='fanduel'):
    category=categories_for_book(book).get(metric)
    if not category or not isinstance(target,(int,float)) or not math.isfinite(target) or target<=0 or target!=int(target):
        return False
    return target in category['targets'] if 'targets' in category else target%category.get('step',1)==0


def canonical_name(value):
    value=unicodedata.normalize('NFKD',str(value)).encode('ascii','ignore').decode().lower()
    words=re.sub(r'[^a-z0-9 ]','',value).split()
    while words and words[-1] in ('jr','sr','ii','iii','iv','v'):
        words.pop()
    return ''.join(words)


def decimal_odds(american):
    odds=float(american)
    if not math.isfinite(odds) or not odds.is_integer() or abs(odds)<100:
        raise ValueError('Invalid American odds')
    return 1+odds/100 if odds>0 else 1+100/abs(odds)


def normalize_milestones(payload,metric='PTS'):
    category=PROP_CATEGORIES[metric]
    rows={}
    for book in payload.get('bookmakers',[]):
        if book.get('key')!='fanduel':
            continue
        for market in book.get('markets',[]):
            if market.get('key')!=category['market']:
                continue
            updated=market.get('last_update') or book.get('last_update')
            for outcome in market.get('outcomes',[]):
                if outcome.get('name')!='Over' or not outcome.get('description'):
                    continue
                try:
                    point=float(outcome['point']);price=float(outcome['price'])
                    # Only half-point over contracts are identical to integer X+
                    # milestones. Integer lines can push and are not equivalent.
                    if not math.isfinite(point) or point<0 or point>199 or not math.isclose(point%1,0.5):
                        continue
                    decimal=decimal_odds(price)
                except (KeyError,TypeError,ValueError):
                    continue
                target=math.floor(point)+1
                if not milestone_allowed(metric,target):
                    continue
                name=str(outcome['description']).strip()
                key=(canonical_name(name),target)
                rows[key]={'name':name,'metric':metric,'statLabel':category['label'],'statShort':category['short'],'threshold':target,'american':int(price),'decimal':decimal,'breakEven':100/decimal,'updatedAt':updated,'book':'fanduel'}
    return list(rows.values())


def match_players(rows, teams):
    names={}
    for side in teams:
        for member in side['players']:
            names.setdefault(canonical_name(member['name']),[]).append((member,side['team']))
    result=[]
    for row in rows:
        matches=names.get(canonical_name(row['name']),[])
        if row.get('feedTeam'):
            matches=[match for match in matches if match[1]['abbreviation']==row['feedTeam']]
        match=matches[0] if len(matches)==1 else None
        result.append({**row,'playerId':match[0]['id'] if match else None,'name':match[0]['name'] if match else row['name'],'team':match[1]['abbreviation'] if match else '', 'teamId':match[1]['id'] if match else None})
    return result


def hit_sample(games,target,metric='PTS'):
    n=len(games);hits=sum(game[metric]>=target for game in games)
    return {'hits':hits,'n':n,'pct':100*hits/n if n else None}


def wilson_lower(hits,n,z=1.959963984540054):
    if not n:return None
    p=hits/n
    return (p+z*z/(2*n)-z*math.sqrt(p*(1-p)/n+z*z/(4*n*n)))/(1+z*z/n)


def quote_is_fresh(updated,now=None):
    try:
        timestamp=datetime.fromisoformat(str(updated).replace('Z','+00:00'))
        age=((now or datetime.now(timezone.utc))-timestamp).total_seconds()
        return -120<=age<=900
    except (ValueError,TypeError):return False


def screen_milestone(row,games,opponent,venue,now=None):
    target=row['threshold']
    metric=row.get('metric','PTS')
    season=hit_sample(games,target,metric)
    recent=hit_sample(games[:20],target,metric)
    lower=wilson_lower(season['hits'],season['n'])
    edge=season['pct']-row['breakEven'] if season['n'] else None
    cushion=100*lower-row['breakEven'] if lower is not None else None
    fresh=not row.get('priceStale') and quote_is_fresh(row.get('checkedAt') or row.get('updatedAt'),now)
    flags=[]
    if not fresh:flags.append('Price needs refresh')
    if season['n']<20:flags.append('Fewer than 20 games')
    if games and games[0]['team']!=row['team']:flags.append('Team changed since sample')
    if games:
        sample_age=((now or datetime.now(timezone.utc)).date()-date.fromisoformat(games[0]['date'])).days
        if sample_age>90:flags.append(f'Last sample {sample_age} days ago')
    else:sample_age=None
    stable_team=not games or games[0]['team']==row['team']
    if not season['n']:tier='No history'
    elif not fresh:tier='Stale price'
    elif season['n']<20:tier='Small sample'
    elif cushion>0 and recent['pct']>=row['breakEven'] and stable_team:tier='Historical signal'
    elif edge>0:tier='Review'
    else:tier='Below price'
    return {**row,'historyStatus':'ready','season':season,'l5':hit_sample(games[:5],target,metric),'l10':hit_sample(games[:10],target,metric),'l20':recent,
            'venue':hit_sample([g for g in games if g['venue']==venue],target,metric),'opponent':hit_sample([g for g in games if g['opponent']==opponent],target,metric),
            'historicalEdge':edge,'lowerBound':100*lower if lower is not None else None,'conservativeEdge':cushion,
            'historicalROI':(season['pct']/100*row['decimal']-1)*100 if season['n'] else None,
            'tier':tier,'flags':flags,'lastPlayed':games[0]['date'] if games else None,'sampleAgeDays':sample_age}
