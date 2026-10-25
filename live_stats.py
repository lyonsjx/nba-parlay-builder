"""Supplemental current-game context. History and settlement stay on NBA Stats."""
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
import json
import re
import threading
import time

import requests

from points import canonical_name

SOURCE = 'ESPN (live fallback)'
BASE = 'https://site.api.espn.com/apis/site/v2/sports/basketball/nba/'
ALIASES = {'GS':'GSW', 'UTAH':'UTA', 'WSH':'WAS', 'NO':'NOP', 'NY':'NYK', 'SA':'SAS'}
FIELDS = {'PTS':'PTS', 'REB':'REB', 'AST':'AST', 'STL':'STL', 'BLK':'BLK', 'TOV':'TO'}
COMBOS = {'PRA':('PTS','REB','AST'), 'PR':('PTS','REB'), 'PA':('PTS','AST'), 'RA':('REB','AST')}


def integer(value):
    text = str(value).strip()
    return int(text) if re.fullmatch(r'\d+', text) else None


def instant(value):
    parsed = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('Game start must include a timezone.')
    return parsed


def abbreviation(team):
    value = str(team.get('abbreviation') or '').upper()
    return ALIASES.get(value, value)


def matches_game(competition, game):
    try:
        if abs((instant(competition['date']) - instant(game['startsAt'])).total_seconds()) > 3600:
            return False
        competitors = competition['competitors']
        if len(competitors) != 2:
            return False
        return all(sum(c.get('homeAway') == side and abbreviation(c.get('team', {})) == game[side]['abbreviation']
                       for c in competitors) == 1 for side in ('away', 'home'))
    except (KeyError, TypeError, ValueError):
        return False


def find_event(payload, game):
    events = [event for event in payload.get('events', [])
              if len(event.get('competitions', [])) == 1 and matches_game(event['competitions'][0], game)]
    if len(events) != 1 or not str(events[0].get('id', '')).isdigit():
        raise ValueError('The current-game provider has no unique matching NBA matchup.')
    return str(events[0]['id'])


def normalize_summary(payload, game, roster, event_id):
    header = payload.get('header') or {}
    competitions = header.get('competitions') or []
    if str(header.get('id')) != event_id or len(competitions) != 1 or not matches_game(competitions[0], game):
        raise ValueError('The live box score does not match the selected NBA game.')
    competition = competitions[0]
    status = competition.get('status') or {}
    kind = status.get('type') or {}
    state = kind.get('state')
    if state not in ('pre', 'in', 'post'):
        raise ValueError('The live box score has no valid game status.')
    phase = 3 if state == 'post' and kind.get('completed') else 2 if state == 'in' else 1
    period = integer(status.get('period'))
    # Only an explicit provider halftime state is trusted; 0:00 in Q2 alone
    # can be a delayed end-of-period snapshot before halftime is confirmed.
    halftime = phase == 2 and (kind.get('name') == 'STATUS_HALFTIME' or
                              'halftime' in str(kind.get('description', '')).lower() or
                              'halftime' in str(kind.get('detail', '')).lower())
    context = {'status':phase, 'statusText':('Halftime' if halftime else kind.get('detail') or kind.get('description') or ''),
               'period':period, 'clock':str(status.get('displayClock') or ''), 'halftime':halftime,
               'providerStatus':str(kind.get('name') or ''), 'providerState':state, 'completed':kind.get('completed') is True}
    for side in ('away', 'home'):
        raw = next(c for c in competition['competitors'] if c['homeAway'] == side)
        context[side] = {'abbreviation':game[side]['abbreviation'], 'score':integer(raw.get('score'))}

    names = {}
    for side in roster.get('teams', []):
        team = side['team']['abbreviation']
        for member in side.get('players', []):
            names.setdefault((team, canonical_name(member['name'])), []).append(member)
    candidates = []
    for group in (payload.get('boxscore') or {}).get('players', []):
        team = abbreviation(group.get('team', {}))
        if team not in (game['away']['abbreviation'], game['home']['abbreviation']):
            continue
        for section in group.get('statistics', []):
            labels = section.get('labels') or section.get('names') or []
            if len(labels) != len(set(labels)):
                continue
            for raw in section.get('athletes', []):
                name = (raw.get('athlete') or {}).get('displayName') or ''
                matches = names.get((team, canonical_name(name)), [])
                # ESPN athlete IDs are unrelated to NBA player IDs. Ambiguous
                # or missing exact name/team matches deliberately stay unknown.
                if len(matches) != 1:
                    continue
                member = matches[0]
                cells = dict(zip(labels, raw.get('stats') or []))
                dnp = raw.get('didNotPlay') is True
                metrics = {metric:None if dnp else integer(cells.get(label)) for metric, label in FIELDS.items()}
                threes = re.fullmatch(r'(\d+)-(\d+)', str(cells.get('3PT', '')).strip())
                metrics['FG3M'] = int(threes[1]) if not dnp and threes and int(threes[1]) <= int(threes[2]) else None
                for metric, parts in COMBOS.items():
                    metrics[metric] = sum(metrics[p] for p in parts) if all(metrics[p] is not None for p in parts) else None
                minutes = str(cells.get('MIN') or '').strip()
                minutes = minutes if not dnp and re.fullmatch(r'\d+(?::[0-5]\d|\.\d+)?', minutes) else None
                candidates.append({'id':str(member['id']), 'name':member['name'], 'team':team, 'metrics':metrics,
                                   'minutes':minutes, 'fouls':None if dnp else integer(cells.get('PF')),
                                   'didNotPlay':dnp, 'reason':str(raw.get('reason') or '') if dnp else ''})
    counts = Counter(row['id'] for row in candidates)
    players = {row['id']:row for row in candidates if counts[row['id']] == 1}
    if phase != 1 and not any(row['metrics']['PTS'] is not None for row in players.values()):
        raise ValueError('Current player totals are not available yet.')
    return {'gameId':game['id'], 'eventId':event_id, 'source':SOURCE, 'game':context, 'players':players}


class LiveStats:
    """One shared snapshot per game for all prop tabs, with bounded retries."""
    def __init__(self, cache_dir, request=None, clock=time.time):
        self.cache = Path(cache_dir)
        self.request = request or self._request
        self.clock = clock
        self.guard = threading.Lock()
        self.locks = {}
        self.events = {}
        self.scoreboards = {}
        self.scoreboard_lock = threading.Lock()
        self.retry_at = {}

    @staticmethod
    def _request(resource, params):
        response = requests.get(BASE + resource, params=params, timeout=8)
        response.raise_for_status()
        return response.json()

    def _event(self, game):
        if game['id'] in self.events:
            return self.events[game['id']]
        day = instant(game['startsAt']).astimezone(ZoneInfo('America/Toronto')).strftime('%Y%m%d')
        with self.scoreboard_lock:
            saved = self.scoreboards.get(day)
            if not saved or self.clock() - saved[0] >= 60:
                saved = (self.clock(), self.request('scoreboard', {'dates':day}))
                self.scoreboards[day] = saved
            event = find_event(saved[1], game)
        self.events[game['id']] = event
        return event

    def get(self, game, roster, refresh=False):
        if not re.fullmatch(r'\d{10}', str(game.get('id', ''))):
            raise ValueError('Choose a valid NBA game.')
        with self.guard:
            lock = self.locks.setdefault(game['id'], threading.Lock())
        with lock:
            path = self.cache / ('live_' + game['id'] + '.json')
            saved = None
            try:
                candidate = json.loads(path.read_text())
                if candidate.get('gameId') == game['id'] and candidate.get('source') == SOURCE and candidate.get('version') == 1:
                    saved = candidate
            except (OSError, ValueError):
                pass
            now = self.clock()
            # Leave room for request latency so a 30s browser poll does not
            # repeatedly land just inside the cache and halve the update rate.
            ttl = 25 if not saved or saved['game']['status'] == 2 else 120 if saved['game']['status'] == 1 else 300
            failed = now < self.retry_at.get(game['id'], 0)
            if saved and (now - saved['cachedAt'] < (15 if refresh else ttl) or failed):
                return {**saved, 'cached':True, 'stale':failed}
            if failed:
                raise RuntimeError('Current-game totals are unavailable. Retry shortly.')
            try:
                event_id = self._event(game)
                result = normalize_summary(self.request('summary', {'event':event_id}), game, roster, event_id)
                checked = self.clock()
                result.update(version=1, fetchedAt=datetime.fromtimestamp(checked, timezone.utc).isoformat(), cachedAt=checked)
                self.cache.mkdir(parents=True, exist_ok=True)
                temporary = path.with_suffix('.tmp')
                temporary.write_text(json.dumps(result, allow_nan=False))
                temporary.replace(path)
                self.retry_at.pop(game['id'], None)
                return {**result, 'cached':False, 'stale':False}
            except Exception as error:
                self.retry_at[game['id']] = self.clock() + 30
                self.events.pop(game['id'], None)
                if saved:
                    return {**saved, 'cached':True, 'stale':True}
                raise RuntimeError('Current-game totals are unavailable. Odds and NBA history remain usable.') from error
