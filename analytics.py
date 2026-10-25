"""NBA game-log normalization and sample-based prop statistics."""
from datetime import datetime
import math

METRICS = {
    'PTS': 'Points', 'REB': 'Rebounds', 'AST': 'Assists', 'FG3M': 'Threes made',
    'PRA': 'Points + rebounds + assists', 'PR': 'Points + rebounds',
    'PA': 'Points + assists', 'RA': 'Rebounds + assists',
    'STL': 'Steals', 'BLK': 'Blocks', 'TOV': 'Turnovers', 'MIN': 'Minutes',
}
BASE = ('PTS', 'REB', 'AST', 'FG3M', 'STL', 'BLK', 'TOV', 'MIN')


def number(value):
    if isinstance(value, str) and ':' in value:
        minutes, seconds = value.split(':', 1)
        return float(minutes) + float(seconds) / 60
    result = float(value)
    if not math.isfinite(result):
        raise ValueError('Non-finite statistic')
    return result


def normalize(rows):
    games, seen = [], set()
    for row in rows:
        game_id = str(row.get('Game_ID') or row.get('GAME_ID') or '')
        if not game_id or game_id in seen:
            continue
        try:
            stats = {key: number(row[key]) for key in BASE}
            if stats['MIN'] <= 0:
                continue
            raw_date = str(row['GAME_DATE'])
            date = None
            for fmt in ('%b %d, %Y', '%Y-%m-%d', '%Y-%m-%dT%H:%M:%S'):
                try:
                    date = datetime.strptime(raw_date, fmt).date().isoformat()
                    break
                except ValueError:
                    pass
            if date is None:
                raise ValueError('Unknown game date')
            matchup = str(row['MATCHUP'])
            if ' @ ' in matchup:
                venue, team, opponent = 'away', *matchup.split(' @ ', 1)
            elif ' vs. ' in matchup:
                venue, team, opponent = 'home', *matchup.split(' vs. ', 1)
            else:
                raise ValueError('Unknown venue')
        except (KeyError, TypeError, ValueError):
            continue
        stats.update(PRA=stats['PTS']+stats['REB']+stats['AST'], PR=stats['PTS']+stats['REB'], PA=stats['PTS']+stats['AST'], RA=stats['REB']+stats['AST'])
        games.append({'id':game_id, 'date':date, 'matchup':matchup, 'team':team, 'opponent':opponent, 'venue':venue, 'result':row.get('WL'), **stats})
        seen.add(game_id)
    return sorted(games, key=lambda g: (g['date'], g['id']), reverse=True)


def select(games, venue='all', opponent='', window=0):
    subset = [g for g in games if (venue == 'all' or g['venue'] == venue) and (not opponent or g['opponent'] == opponent)]
    return subset[:window] if window else subset


def summarize(games, metric='PTS', line=None):
    values = sorted(g[metric] for g in games)
    count = len(values)
    if not count:
        return {'n':0, 'averages':{m:None for m in METRICS}, 'mean':None, 'median':None, 'low':None, 'high':None, 'over':0, 'under':0, 'push':0, 'overPct':None, 'underPct':None}
    over = sum(v > line for v in values) if line is not None else 0
    under = sum(v < line for v in values) if line is not None else 0
    push = sum(v == line for v in values) if line is not None else 0
    return {
        'n':count, 'averages':{m:sum(g[m] for g in games)/count for m in METRICS},
        'mean':sum(values)/count, 'median':(values[(count-1)//2]+values[count//2])/2,
        'low':values[0], 'high':values[-1], 'over':over, 'under':under, 'push':push,
        'overPct':100*over/count if line is not None else None,
        'underPct':100*under/count if line is not None else None,
    }


def analyze(games, metric='PTS', line=None, venue='all', opponent='', window=10, comparison_opponent=''):
    selected = select(games, venue, opponent, window)
    contextual = select(games, venue, opponent)
    segments = []
    for label, subset in [('Last 5', contextual[:5]), ('Last 10', contextual[:10]), ('Last 20', contextual[:20]), ('Season', games), ('Home', select(games,'home')), ('Away',select(games,'away'))]:
        segments.append({'label':label, **summarize(subset,metric,line)})
    if opponent:
        segments.append({'label':f'vs {opponent}', **summarize(select(games,opponent=opponent),metric,line)})
    if comparison_opponent and comparison_opponent != opponent:
        segments.append({'label':f'Tonight vs {comparison_opponent}', **summarize(select(games,opponent=comparison_opponent),metric,line)})
    return {'summary':summarize(selected,metric,line), 'segments':segments, 'games':selected, 'seasonGames':len(games)}
