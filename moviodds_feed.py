"""Read-only bet365 full-game milestone feed. Never places or prices a bet."""
from datetime import datetime, timezone
from pathlib import Path
import json
import math
import re
import threading
import time

import requests
from nba_api.stats.static import teams
from points import canonical_name, milestone_allowed
from market_coverage import source_coverage,retry_delay

CACHE = Path(__file__).resolve().parent / '.cache' / 'bet365'
LOCK = threading.Lock()
GROUPS = {'PTS':('181446','Points'), 'AST':('181447','Assists'), 'REB':('181448','Rebounds'),
          'FG3M':('181449','Threes Made'), 'PRA':('182003','Points, Assists & Rebounds'),
          'PR':('182004','Points & Rebounds'), 'PA':('182005','Points & Assists'),
          'RA':('182006','Assists & Rebounds'), 'BLK':('182008','Blocks'), 'STL':('182009','Steals')}
TEAM_NAMES = {}
for team in teams.get_teams():
    for name in (team['full_name'], team['abbreviation']+' '+team['nickname']):
        TEAM_NAMES[canonical_name(name)] = team['abbreviation']
TEAM_NAMES.update({canonical_name(name):abbr for name,abbr in
                   [('LA Clippers','LAC'),('LA Lakers','LAL'),('GS Warriors','GSW'),('NY Knicks','NYK'),('SA Spurs','SAS'),('NO Pelicans','NOP')]})


def instant(value):
    result = datetime.fromisoformat(str(value).replace('Z','+00:00'))
    if result.tzinfo is None:
        raise ValueError('Missing timezone.')
    return result


def matching_fixture(payload, game):
    matches = []
    for match in payload.get('matches',[]):
        if match.get('league') != 'NBA' or not str(match.get('id','')).isdigit():
            continue
        if any(TEAM_NAMES.get(canonical_name(match.get(side))) != game[side]['abbreviation'] for side in ('home','away')):
            continue
        try:
            if abs((instant(match['kickoff_utc'])-instant(game['startsAt'])).total_seconds()) <= 3600:
                matches.append(match)
        except (KeyError,ValueError,TypeError):
            continue
    if len(matches) != 1:
        # A match can change fixture IDs at tip-off. Prefer its unique live
        # record when the source briefly lists both pregame and live records.
        live = [match for match in matches if match.get('in_play') is True]
        try:
            started = game.get('status') == 2 or instant(game['startsAt']) <= instant(payload.get('server_time'))
        except (KeyError,ValueError,TypeError):
            started = game.get('status') == 2
        if started and len(live) == 1:
            return live[0]
        raise RuntimeError('MoviOdds has no unique matching NBA matchup. Retry when its board updates.')
    return matches[0]


def normalize_milestones(match, metric, server_time=None):
    if metric not in GROUPS:
        return []
    group_id,group_name = GROUPS[metric]
    status = (match.get('group_status') or {}).get(group_id) or {}
    checked = status.get('polled_at')
    stale = bool(status.get('stale'))
    try:
        age = (instant(server_time)-instant(checked)).total_seconds()
        stale = stale or not -120 <= age <= (120 if match.get('in_play') else 900)
    except (ValueError,TypeError):
        stale = True
    rows = {}
    duplicates = set()
    for quote in match.get('quotes',[]):
        # Exact full-game group IDs + names prevent quarter / half / O/U
        # markets from being mistaken for inclusive X+ milestones.
        if str(quote.get('group_id')) != group_id or quote.get('group_name') != group_name or quote.get('period') not in (None,'','0',0):
            continue
        if str(quote.get('fixture_id',match['id'])) != str(match['id']):
            continue
        target_text = str(quote.get('side','')).strip()
        name = str(quote.get('line') or '').strip()
        team = TEAM_NAMES.get(canonical_name(quote.get('n2')))
        if not re.fullmatch(r'\d+\+?',target_text) or not name or not team:
            continue
        target = int(target_text.rstrip('+'))
        if not milestone_allowed(metric,target,'bet365'):
            continue
        try:
            decimal = float(quote['odds_dec'])
            if isinstance(quote['odds_dec'],bool) or not math.isfinite(decimal) or not 1 < decimal <= 100001:
                continue
            american = (decimal-1)*100 if decimal >= 2 else -100/(decimal-1)
            if abs(american) > 10000000:
                continue
        except (KeyError,ValueError,TypeError,ZeroDivisionError):
            continue
        identity = (team,canonical_name(name),target)
        if identity in rows:
            old=rows[identity]
            if old['sourceSelectionId']==str(quote.get('sel_id') or '') and old['sourceMarketId']==str(quote.get('market_id') or '') and old['decimal']==decimal and old['offerUnavailable']==bool(quote.get('suspended')):continue
            duplicates.add(identity)
            continue
        rows[identity] = {'name':name, 'feedTeam':team, 'metric':metric, 'threshold':target,
                          'american':math.floor(american+0.5), 'decimal':decimal, 'breakEven':100/decimal,
                          'updatedAt':quote.get('ts'), 'checkedAt':checked, 'priceStale':stale,
                          'offerUnavailable':bool(quote.get('suspended')), 'book':'bet365',
                          'sourceFixtureId':str(match['id']), 'sourceSelectionId':str(quote.get('sel_id') or ''),
                          'sourceMarketId':str(quote.get('market_id') or ''), 'sourceGroupId':group_id}
    return [row for identity,row in rows.items() if identity not in duplicates]


def coverage_for(match,metric,server_time,rows,metadata=None):
 group_id,group_name=GROUPS[metric];raw=[]
 for q in match.get('quotes',[]):
  if str(q.get('group_id'))!=group_id or q.get('group_name')!=group_name or q.get('period') not in (None,'','0',0) or str(q.get('fixture_id',match['id']))!=str(match['id']):continue
  target=str(q.get('side','')).strip()
  if not re.fullmatch(r'\d+\+?',target):continue
  try:v=float(q['odds_dec']);valid=not isinstance(q['odds_dec'],bool) and math.isfinite(v) and 1<v<=100001
  except (KeyError,TypeError,ValueError):v=None;valid=False
  raw.append({'name':str(q.get('line') or '').strip(),'feedTeam':TEAM_NAMES.get(canonical_name(q.get('n2'))),'threshold':int(target.rstrip('+')),'sourceSelectionId':str(q.get('sel_id') or ''),'sourceMarketId':str(q.get('market_id') or ''),'validPrice':valid,'validIdentity':bool(TEAM_NAMES.get(canonical_name(q.get('n2')))),'decimal':v if valid else None,'active':not q.get('suspended')})
 checked=((match.get('group_status') or {}).get(group_id) or {}).get('polled_at')
 return source_coverage('moviodds','bet365',{'id':str(match.get('nbaGameId','unknown'))},metric,match['id'],raw,rows,checked,metadata)

def _read(path):
    try:
        return json.loads(path.read_text())
    except (OSError,ValueError):
        return None


def _write(path, value):
    path.parent.mkdir(parents=True,exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value,allow_nan=False))
    temporary.replace(path)


def _payload(refresh, live):
    path = CACHE/'board_v1.json'
    saved = _read(path)
    if saved and time.time()-saved['cachedAt'] < (15 if refresh else 30 if live else 120):
        return saved
    state=_read(CACHE/'retry_status.json') or {}
    if time.time()<state.get('retryAt',0):raise RuntimeError('MoviOdds is backing off after a failed request; saved prices are references only.')
    try:
        response = requests.get('https://moviodds.com/odds',params={'sport':'basketball','groups':','.join(group[0] for group in GROUPS.values())},timeout=15)
        if isinstance(response.status_code,int) and response.status_code in (429,503):
            delay=retry_delay(response,60)
            _write(CACHE/'retry_status.json',{'retryAt':time.time()+delay,'reason':'rate-or-capacity-limit'})
            raise RuntimeError('MoviOdds requested a bounded retry delay.')
        response.raise_for_status()
        data = response.json()
        if not isinstance(data,dict) or not isinstance(data.get('matches'),list) or data.get('warming'):
            raise ValueError('Board is not ready.')
        instant(data.get('server_time'))
        if saved and instant(data['server_time'])<instant(saved['server_time']):raise RuntimeError('MoviOdds returned an older board; newer cached prices are preserved.')
        data.update(cachedAt=time.time())
        _write(path,data)
        _write(CACHE/'retry_status.json',{'retryAt':0})
        return data
    except (requests.RequestException,ValueError,TypeError,RuntimeError) as error:
        state=_read(CACHE/'retry_status.json') or {}
        if state.get('retryAt',0)<=time.time():_write(CACHE/'retry_status.json',{'retryAt':time.time()+60,'reason':'request-failed'})
        # Raw error URLs are not useful to the UI; credentials are never used.
        raise RuntimeError('MoviOdds could not refresh bet365 prices. Retry shortly.') from error


def load_prices(game, day, metric='PTS', refresh=False):
    if metric not in GROUPS:
        return {'rows':[], 'metric':metric, 'fetchedAt':None, 'warning':'MoviOdds does not currently supply a mapped bet365 turnovers milestone market.'}
    with LOCK:
        path = CACHE/f'{day}_{game["id"]}_{metric}_v1.json'
        saved = _read(path)
        live = game.get('status') == 2 or instant(game['startsAt']) <= datetime.now(timezone.utc)
        if saved and (game.get('status') == 3 or time.time()-saved['cachedAt'] < (15 if refresh else 30 if live else 120)):
            return saved
        try:
            payload = _payload(refresh,live)
            fixture = matching_fixture(payload,game)
            rows = normalize_milestones(fixture,metric,payload['server_time'])
            coverage=coverage_for({**fixture,'nbaGameId':game['id']},metric,payload['server_time'],rows,payload)
            if not rows and saved and saved.get('rows'):
                return {**saved,'coverage':coverage,'stale':True,'marketUnavailable':True,'warning':'bet365 has no offered prices in this market right now. Saved prices remain available.'}
            checked = ((fixture.get('group_status') or {}).get(GROUPS[metric][0]) or {}).get('polled_at')
            result = {'rows':rows, 'metric':metric, 'eventId':str(fixture['id']),
                      'fetchedAt':checked, 'cachedAt':time.time(), 'source':'bet365 via MoviOdds', 'coverage':coverage}
            if rows and all(row['priceStale'] for row in rows):
                result.update(stale=True,warning='MoviOdds has not recently confirmed these bet365 market prices. Showing saved references.')
            _write(path,result)
            return result
        except RuntimeError:
            if saved:
                return {**saved,'stale':True,'warning':'MoviOdds could not refresh. Showing saved bet365 prices.'}
            raise
