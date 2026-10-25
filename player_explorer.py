"""Read-only player research from existing NBA caches and market observations.

No model fitting, probability adjustment, market retrieval, wager or forecast
writes. Existing Bayesian estimates are displayed verbatim, never recomputed.
"""
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
import copy
import json
import math
import re
import statistics
import threading

from points import quote_is_fresh
from recommendations import role_context
from pregame_intelligence import role_summary
from nba_api.stats.static.teams import get_teams

METRICS = ('PTS', 'REB', 'AST', 'FG3M')
ET = ZoneInfo('America/Toronto')
VERSION = 'player-matchup-explorer-v1'
TEAM_ABBRS = {str(t['id']): t['abbreviation'] for t in get_teams()}


def read(path, limit=1_500_000):
    try:
        if path.stat().st_size > limit:
            return {}
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def epoch(value):
    try:
        d = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return d.timestamp() if d.tzinfo else None
    except (ValueError, TypeError, OverflowError):
        return None


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def history(data, player, season, cutoff):
    """Unique positive-minute completed appearances strictly before slate date."""
    if str(data.get('player', {}).get('id')) != player or data.get('season') != season:
        return [], 'Missing or conflicting player/season identity'
    rows, seen, conflicts = [], {}, set()
    for g in data.get('games', []):
        gid = str(g.get('id', ''))
        if (not re.fullmatch(r'\d{10}', gid) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(g.get('date', '')))
                or g['date'] >= cutoff or g.get('result') not in ('W', 'L')
                or g.get('venue') not in ('home', 'away') or not g.get('team') or not g.get('opponent')
                or not all(finite(g.get(k)) and g[k] >= 0 for k in (*METRICS, 'MIN'))
                or not 0 < g['MIN'] <= 80 or any(g[k] != int(g[k]) for k in METRICS)
                or g['PTS'] < 3 * g['FG3M']):
            continue
        row = {k: g[k] for k in ('id', 'date', 'team', 'opponent', 'venue', 'result', *METRICS, 'MIN')}
        if gid in seen and seen[gid] != row:
            conflicts.add(gid)
        seen[gid] = row
    rows = [g for gid, g in seen.items() if gid not in conflicts]
    return sorted(rows, key=lambda g: (g['date'], g['id']), reverse=True), 'Conflicting game duplicates excluded' if conflicts else None


def market_view(row, book, game, player, team, now):
    if (row.get('book') != book or str(row.get('gameId')) != game['id']
            or str(row.get('playerId')) != player or row.get('metric') not in METRICS
            or not finite(row.get('threshold')) or row['threshold'] <= 0 or row['threshold'] != int(row['threshold'])):
        return None
    american = row.get('american')
    valid_price = finite(american) and abs(american) >= 100 and american == int(american)
    identity = bool(team in {game[s].get('abbreviation') for s in ('away','home')} and row.get('team') == team)
    at = row.get('checkedAt') or row.get('updatedAt')
    tip = epoch(game.get('startsAt'))
    pregame = game.get('status') == 1 and tip is not None and now.timestamp() < tip
    state = ('unavailable' if row.get('offerUnavailable') else 'invalid' if not valid_price
             else 'identity-review' if not identity else 'saved' if row.get('priceStale') or not quote_is_fresh(at, now)
             else 'saved' if game.get('status') == 3 or (not pregame and (epoch(at) or 0) < (tip or 0))
             else 'in-play' if not pregame else 'current')
    rec = copy.deepcopy(row.get('recommendation') or {})
    cutoff = datetime.fromtimestamp(tip, ET).date().isoformat() if tip else ''
    estimate_valid = (rec.get('version') == 'season-blend-v1' and rec.get('asOfDate') == cutoff
                      and rec.get('status') in ('ready', 'stale') and finite(rec.get('estimatedHit'))
                      and 0 <= rec['estimatedHit'] <= 100 and identity)
    return {**{k: row.get(k) for k in ('id', 'playerId', 'name', 'team', 'metric', 'threshold', 'american', 'decimal', 'checkedAt', 'updatedAt')},
            'book': book, 'gameId': game['id'], 'priceState': state, 'priceAt': at,
            'productionEstimate': rec if estimate_valid else None,
            'estimateNote': 'Existing cached pregame Bayesian estimate; no live-game adjustment.' if estimate_valid else 'No comparable cached production estimate.',
            'pregame': copy.deepcopy(row.get('pregame'))}


class PlayerExplorer:
    def __init__(self, root, players, markets=lambda *a: [], annotate=None, clock=lambda: datetime.now(timezone.utc)):
        self.root, self.players, self.markets, self.annotate, self.clock = Path(root), players, markets, annotate, clock
        self.context_lock, self.context_key, self.context_data = threading.Lock(), None, {}

    def team_context(self, opponent, cutoff):
        p = self.root / 'web/player-explorer-context-v1.json'
        try:
            key = p.stat().st_mtime_ns
        except OSError:
            key = None
        with self.context_lock:
            if key != self.context_key:
                self.context_data = read(p, 3_000_000)
                self.context_key = key
            data = self.context_data
        eligible = [g for g in data.get('games', []) if g.get('team') == opponent and g.get('date', '9999') < cutoff]
        season = max((g['season'] for g in eligible), default=None)
        eligible = [g for g in eligible if g['season'] == season]
        eligible.sort(key=lambda g: (g['date'], g['id']), reverse=True)
        rows, seen = [], set()
        for g in eligible:
            if g['id'] not in seen:
                rows.append(g); seen.add(g['id'])
        def summary(gs):
            return {'n': len(gs), 'through': max((g['date'] for g in gs), default=None),
                    'values': {k: statistics.mean([g['values'][i] for g in gs]) if gs else None for i, k in enumerate(data.get('fields', []))}}
        return {'opponent': opponent, 'season': season, 'last20': summary(rows[:20]), 'seasonSummary': summary(rows),
                'definition': data.get('definition'), 'sourceHashes': data.get('sourceHashes', {}),
                'currentSeasonAvailable': season == f'{int(cutoff[:4]) if int(cutoff[5:7]) >= 10 else int(cutoff[:4])-1}-{(int(cutoff[:4])+1 if int(cutoff[5:7]) >= 10 else int(cutoff[:4]))%100:02d}',
                'predictiveAdjustmentApplied': False}

    def get(self, ids, gid='', book='fanduel'):
        if book not in ('fanduel', 'bet365') or not 1 <= len(ids) <= 2 or len(set(ids)) != len(ids) or any(not re.fullmatch(r'\d{1,8}', p) for p in ids):
            raise ValueError('Choose one or two distinct NBA players and a supported sportsbook.')
        if gid and not re.fullmatch(r'\d{10}', gid):
            raise ValueError('Choose a valid NBA game.')
        now = self.clock(); today = now.astimezone(ET).date(); year = today.year if today.month >= 10 else today.year - 1
        season, prior = f'{year}-{(year+1)%100:02d}', f'{year-1}-{year%100:02d}'
        directory = {str(p['id']): p.get('full_name') or p.get('name') for p in self.players}
        cache, game, game_warning = self.root / '.cache/nba', None, None
        if gid:
            # Bounded retained schedule lookup, no NBA/provider request.
            candidates = []
            for path in sorted(cache.glob('schedule_*.json'), reverse=True)[:40]:
                s = read(path);at = epoch(s.get('fetchedAt'))
                if at is None or at > now.timestamp() + 5:
                    continue
                for g in s.get('games', []):
                    if str(g.get('id')) == gid and epoch(g.get('startsAt')) is not None:
                        candidates.append((at, g, s.get('season')))
            if candidates:
                _, game, game_season = max(candidates, key=lambda x: x[0])
                if re.fullmatch(r'20\d{2}-\d{2}', str(game_season)):
                    season = game_season; y = int(season[:4]); prior = f'{y-1}-{y%100:02d}'
            else:
                game_warning = 'Selected game is not in the retained NBA schedule cache. Matchup and market association are unavailable.'
        cutoff = datetime.fromtimestamp(epoch(game['startsAt']), ET).date().isoformat() if game else today.isoformat()
        roster, conflicts = {}, set()
        if game:
            for side in ('away', 'home'):
                team = game.get(side, {}); tid = str(team.get('id', ''))
                if not tid.isdigit():
                    continue
                d = read(cache / f'roster_{tid}_{season}.json');at = epoch(d.get('fetchedAt'))
                if (d.get('season') != season or at is None or not 0 <= now.timestamp() - at <= 172800
                        or not str(d.get('source', '')).startswith('nba_api')):
                    continue
                for member in d.get('players', []):
                    pid = str(member.get('id', ''))
                    if not re.fullmatch(r'\d{1,8}', pid):
                        continue
                    if pid in roster:conflicts.add(pid)
                    roster[pid] = {'id': pid, 'name': member.get('name') or directory.get(pid), 'team': team.get('abbreviation')}
                    directory.setdefault(pid, member.get('name'))
        for pid in conflicts:roster.pop(pid, None)
        # An outside-game comparison can use a timestamped cached NBA roster,
        # but never inherits an opponent merely from the selected matchup.
        outside = [pid for pid in ids if pid not in roster and pid not in conflicts]
        found = {}
        for path in sorted(cache.glob(f'roster_*_{season}.json'))[:30] if outside else []:
            d = read(path); at = epoch(d.get('fetchedAt'))
            if (d.get('season') != season or at is None or not 0 <= now.timestamp()-at <= 172800
                    or not str(d.get('source', '')).startswith('nba_api')):continue
            match = re.fullmatch(r'roster_(\d+)_20\d{2}-\d{2}\.json', path.name)
            abbr = TEAM_ABBRS.get(match[1]) if match else None
            if not abbr:continue
            for member in d.get('players', []):
                if str(member.get('id')) in outside:found.setdefault(str(member['id']), []).append({'id':str(member['id']),'name':member.get('name') or directory.get(str(member['id'])),'team':abbr})
        for pid, matches in found.items():
            if len(matches)==1:
                roster[pid]=matches[0];directory.setdefault(pid,matches[0]['name'])
            else:conflicts.add(pid)
        if any(pid not in directory or not directory[pid] for pid in ids):
            raise ValueError('An NBA player identity could not be verified.')
        markets = self.markets(gid, book, ids) if game else []
        profiles = []
        for pid in ids:
            person = roster.get(pid, {'id': pid, 'name': directory[pid], 'team': None})
            data = [read(cache / f'{pid}_{s}_Regular_Season.json') for s in (season, prior)]
            histories, warnings, sources = [], [], []
            for s, d in zip((season, prior), data):
                at = epoch(d.get('fetchedAt'))
                valid_source = (at is not None and at <= now.timestamp() + 5 and d.get('source') in ('NBA Stats via nba_api', 'nba_api / NBA Stats', 'nba_api'))
                gs, error = history(d, pid, s, cutoff) if valid_source else ([], 'Missing or unverifiable NBA history source')
                histories.append(gs)
                if error:warnings.append(s + ': ' + error)
                sources.append({'season': s, 'fetchedAt': d.get('fetchedAt'), 'available': valid_source and not (error and not gs),
                                'stale': bool(d.get('stale')) or at is None or now.timestamp() - at > (172800 if s == season else 31536000)})
            # Duplicates spanning season files are not two independent games.
            current, previous = histories; current_ids = {g['id'] for g in current}; previous = [g for g in previous if g['id'] not in current_ids]
            if not person['team']:warnings.append('Current team is unverified; historical team labels are not current roster assignments.')
            team = person['team']
            opp = next((game[s]['abbreviation'] for s in ('away', 'home') if game[s]['abbreviation'] != team), None) if game and team in {game[s]['abbreviation'] for s in ('away','home')} else None
            offered = []
            for row in markets:
                item = market_view(row, book, game, pid, team, now)
                if item:offered.append(item)
            dedup = {}
            for row in offered:
                key = (row['metric'], row['threshold'])
                if key not in dedup or (epoch(row['priceAt']) or 0) > (epoch(dedup[key]['priceAt']) or 0):dedup[key] = row
            offered = sorted(dedup.values(), key=lambda r: (METRICS.index(r['metric']), r['threshold']))
            role = role_summary(current, previous, cutoff, team or (current + previous or [{'team': ''}])[0]['team'])
            if not team:
                role['currentTeamAppearances'] = None
                role['roleIndicators'].update(teamChanged=None, currentTeamChanged=None,
                                               roleChanged=role['roleIndicators']['minutesChanged'])
                role['warnings'] = ['Current team-based role context is unverified.'] + [w for w in role['warnings'] if 'team' not in w.lower()]
            pregame = None
            if game and team and self.annotate:
                pregame = self.annotate({'gameId': gid, 'playerId': pid, 'team': team, 'name': person['name']}, game).get('pregame')
            profiles.append({**person, 'identityStatus': 'conflict' if pid in conflicts else 'verified' if team else 'team-unverified',
                             'current': current, 'previous': previous, 'historySources': sources, 'historyWarnings': warnings,
                             'role': role, 'pregame': pregame, 'markets': offered, 'opponent': opp,
                             'opponentContext': self.team_context(opp, cutoff) if opp else None})
        evidence = read(self.root / 'docs/courtside-insights-evidence.json', 1_000_000)
        research = {}
        for name in ('contextual-milestones', 'expected-minutes'):
            study = evidence.get('studies', {}).get(name, {})
            research[name] = {k: study.get(k) for k in ('modelVersion', 'period', 'population', 'source', 'sha256')}
            research[name]['categories'] = {k: {n: c.get(n) for n in ('label', 'model', 'n')} for k, c in study.get('categories', {}).items()}
            if name == 'expected-minutes':
                m = study.get('minutes', {}); research[name]['minutes'] = {'selected': m.get('selected'), 'error': m.get('scores', {}).get('all', {}).get(m.get('selected'), {}), 'participationWarning': m.get('participationWarning')}
        return {'version': VERSION, 'game': game, 'gameId': gid, 'book': book, 'season': season, 'priorSeason': prior,
                'cutoff': cutoff, 'generatedAt': now.isoformat(), 'profiles': profiles, 'options': sorted(roster.values(), key=lambda p: p['name'] or ''),
                'directory': [{'id':pid,'name':name} for pid,name in directory.items() if name],
                'gameWarning': game_warning, 'research': research, 'historicalWarning': evidence.get('historicalWarning'),
                'probabilitiesAdjusted': False, 'experimentalModelsActive': False, 'readOnly': True,
                'marketNote': 'Only existing cached observations for this exact game/book; no new odds request, missing offer inference or executable ticket quote.'}
