"""Derived live wager progress. Never writes a wager, grade, model or forecast.

The shared LiveStats client owns provider requests/cache locks. This observer
reads NBA schedule/roster/final caches and persists only its own pg_meta keys.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import copy
import json
import math
import re
import sqlite3
import threading
import time

from betlog import grade_leg
from bet_accounting import financial_record
from points import canonical_name

VERSION = 'live-sgp-tracker-v1'
METRICS = ('PTS', 'REB', 'AST', 'FG3M')
ET = ZoneInfo('America/Toronto')
PREFIX = 'live-tracker:v1:'


def epoch(value):
    try:
        value = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return value.timestamp() if value.tzinfo else None
    except (ValueError, TypeError, OverflowError):
        return None


def stamp(now):
    return datetime.fromtimestamp(now, timezone.utc).isoformat()


def count(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) and value >= 0 and value == int(value))


def read_json(path):
    try:
        value = json.loads(Path(path).read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def interrupted(game):
    text = ' '.join(str(game.get(k) or '') for k in ('statusText', 'providerStatus'))
    return bool(re.search(r'postpon|suspend|cancel|delay|abandon', text, re.I))


def valid_time(at, now, tip):
    value = epoch(at)
    return value is not None and value <= now + 5 and value >= tip - 3600


class TrackerInputs:
    """Cache-only NBA identities: no new NBA calls or collector ownership."""
    def __init__(self, root):
        self.cache = Path(root) / '.cache' / 'nba'

    def get(self, gid, legs, now):
        starts = [epoch(l.get('startsAt')) for l in legs]
        if not starts or any(t is None for t in starts):
            raise ValueError('The recorded game time needs verification.')
        days = {datetime.fromtimestamp(t, ET).date() for t in starts}
        days.add(datetime.fromtimestamp(now, ET).date())
        # Exact NBA game ID is required, including a rescheduled matchup.
        candidates = []
        for day in days:
            schedule = read_json(self.cache / f'schedule_{day}.json')
            at = epoch(schedule.get('fetchedAt'))
            if at is None or at > now + 5:
                continue
            for game in schedule.get('games', []):
                if str(game.get('id')) == gid:
                    candidates.append((at, game, schedule))
        if not candidates:
            raise ValueError('A verified NBA schedule entry is unavailable.')
        _, game, schedule = max(candidates, key=lambda item: item[0])
        if (epoch(game.get('startsAt')) is None or not game.get('away', {}).get('id')
                or not game.get('home', {}).get('id')):
            raise ValueError('The NBA matchup identity is incomplete.')
        expected = {game[s].get('abbreviation') for s in ('away', 'home')}
        if len(expected) != 2 or any(l.get('team') and l['team'] not in expected for l in legs):
            raise ValueError('The recorded team and NBA matchup conflict.')
        sides = []
        for side in ('away', 'home'):
            team = game[side]
            roster = read_json(self.cache / f'roster_{team["id"]}_{schedule.get("season")}.json')
            at = epoch(roster.get('fetchedAt'))
            if (at is None or not 0 <= now - at <= 172800 or roster.get('season') != schedule.get('season')
                    or not str(roster.get('source', '')).startswith('nba_api')):
                raise ValueError('A current verified NBA roster is unavailable; identities are not guessed.')
            sides.append({'team': team, 'players': roster.get('players', [])})
        return copy.deepcopy(game), {'teams': sides}

    def official(self, gid):
        value = read_json(self.cache / f'bet_result_{gid}.json')
        if (str(value.get('id')) == gid and value.get('status') == 3
                and str(value.get('source', '')).startswith('nba_api')):
            return value
        return None


class TrackerStore:
    """Existing backed-up derived DB, separate namespace; no schema change."""
    def __init__(self, root):
        self.path = Path(root) / 'data' / 'postgame_diagnostics.sqlite3'

    def get(self, gid):
        if not self.path.exists():
            return {}
        with sqlite3.connect(self.path.as_uri() + '?mode=ro', uri=True, timeout=.5) as db:
            row = db.execute('SELECT payload FROM pg_meta WHERE key=?', (PREFIX + gid,)).fetchone()
        return json.loads(row[0]) if row else {}

    def put(self, gid, value):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path, timeout=.5) as db:
            # pg_meta already belongs to the backed-up diagnostics database.
            db.execute('CREATE TABLE IF NOT EXISTS pg_meta(key TEXT PRIMARY KEY,payload TEXT NOT NULL)')
            db.execute('INSERT INTO pg_meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET payload=excluded.payload',
                       (PREFIX + gid, json.dumps(value, sort_keys=True, allow_nan=False)))


def observe(state, snapshot):
    """Retain first final/last in-game snapshots and append observable corrections."""
    state = copy.deepcopy(state)
    old = state.get('latest') or {}
    if old == snapshot:
        return state, False
    if (old.get('source') == snapshot.get('source') and epoch(old.get('fetchedAt')) is not None
            and epoch(snapshot.get('fetchedAt')) < epoch(old['fetchedAt'])):
        return state, False
    changes = []
    final = snapshot.get('game', {}).get('status') == 3
    for pid, player in snapshot.get('players', {}).items():
        previous = old.get('players', {}).get(pid, {})
        for metric in METRICS:
            before = previous.get('metrics', {}).get(metric)
            after = player.get('metrics', {}).get(metric)
            if count(before) and count(after) and before != after and (after < before or final):
                changes.append({'playerId': pid, 'metric': metric, 'before': before, 'after': after,
                                'previousAt': old.get('fetchedAt'), 'at': snapshot['fetchedAt'],
                                'previousSource': old.get('source'), 'source': snapshot['source'],
                                'kind': 'final reconciliation' if final else 'live correction'})
    state.setdefault('corrections', []).extend(changes)
    if final and not state.get('firstFinal'):
        state['firstFinal'] = copy.deepcopy(snapshot)
        state['lastInGame'] = copy.deepcopy(old) if old.get('game', {}).get('status') == 2 else state.get('lastInGame')
    if snapshot.get('game', {}).get('status') == 2:
        state['lastInGame'] = copy.deepcopy(snapshot)
    state['latest'] = copy.deepcopy(snapshot)
    return state, True


def compact(snapshot, ids):
    return {**{k: snapshot.get(k) for k in ('gameId', 'source', 'fetchedAt', 'game')},
            'players': {pid: p for pid, p in snapshot.get('players', {}).items() if pid in ids}}


def leg_progress(leg, live, official, now, game=None, identity_error=None):
    out = {k: leg.get(k) for k in ('id', 'gameId', 'playerId', 'name', 'team', 'metric', 'threshold')}
    out.update(status='unavailable', current=None, remaining=None, source=None, sourceAt=None, provisional=True)
    tip = epoch(leg.get('startsAt'))
    if (not re.fullmatch(r'\d{1,8}', str(leg.get('playerId', ''))) or not count(leg.get('threshold'))
            or leg['threshold'] <= 0):
        return {**out, 'status': 'review', 'reason': 'Player identity or recorded milestone needs verification.'}
    if leg.get('metric') not in METRICS:
        return {**out, 'status': 'review', 'reason': 'This tracker supports points, rebounds, assists and threes.'}
    if tip is None:
        return {**out, 'status': 'review', 'reason': 'Recorded game time needs verification.'}
    if official and valid_time(official.get('fetchedAt'), now, tip) and epoch(official['fetchedAt']) >= tip:
        prior = (live or {}).get('players', {}).get(str(leg['playerId']), {})
        if (str(prior.get('id')) == str(leg['playerId']) and prior.get('team')
                and canonical_name(prior.get('name', '')) == canonical_name(leg.get('name', ''))):
            out['team'] = prior['team']
        try:
            grade = grade_leg(leg, official, stamp(now))
        except (ValueError, KeyError, TypeError):
            grade = {'status': 'review', 'reason': 'Official identity or statistic requires verification.'}
        out.update(source='NBA Stats · final grading', sourceAt=official['fetchedAt'], provisional=False)
        if grade['status'] in ('won', 'lost'):
            out.update(status='hit' if grade['status'] == 'won' else 'miss', current=grade['actual'],
                       remaining=max(0, leg['threshold'] - grade['actual']), reason='Final official NBA statistic, including overtime.')
            return out
        return {**out, 'status': 'review', 'reason': grade.get('reason', 'Final result requires verification.')}
    if identity_error:
        return {**out, 'status': 'review', 'reason': identity_error}
    context = (live or {}).get('game') or game or {}
    if not live or live.get('gameId') != leg.get('gameId'):
        return {**out, 'reason': 'Awaiting tipoff.' if now < tip else 'Reliable live totals are unavailable; retrying automatically.'}
    if context.get('status') == 1:
        return {**out, 'reason': context.get('statusText') or 'Awaiting tipoff.'}
    player = live.get('players', {}).get(str(leg['playerId']))
    fetched = epoch(live.get('fetchedAt'))
    fresh = fetched is not None and 0 <= now - fetched <= (600 if context.get('status') == 3 else 90)
    if not player:
        return {**out, 'status': 'unavailable' if context.get('status') == 1 else 'review',
                'reason': 'Awaiting tipoff.' if context.get('status') == 1 else 'No unique verified NBA player/team match in the live feed.'}
    if (str(player.get('id')) != str(leg['playerId']) or (leg.get('team') and player.get('team') != leg['team'])
            or canonical_name(player.get('name', '')) != canonical_name(leg.get('name', ''))):
        return {**out, 'status': 'review', 'reason': 'The live player identity conflicts with the recorded selection.'}
    value = player.get('metrics', {}).get(leg['metric'])
    out.update(team=player.get('team'), source=live.get('source'), sourceAt=live.get('fetchedAt'))
    if count(value):
        out.update(current=value, remaining=max(0, leg['threshold'] - value))
    if not fresh or live.get('stale'):
        return {**out, 'reason': 'Saved statistic; live refresh is delayed. Retrying automatically.'}
    if context.get('status') == 1 or interrupted(context):
        return {**out, 'reason': context.get('statusText') or 'Awaiting tipoff or resumed play.'}
    if player.get('didNotPlay') or not count(value):
        return {**out, 'status': 'review' if context.get('status') == 3 else 'unavailable',
                'reason': 'Participation or required statistic is unconfirmed.'}
    if value >= leg['threshold']:
        return {**out, 'status': 'hit', 'reason': 'Reached in the live feed; subject to correction and final NBA grading.'}
    if context.get('status') == 3:
        return {**out, 'status': 'review', 'reason': 'Live feed reports final. Awaiting the official NBA grade.'}
    return {**out, 'status': 'progress', 'reason': 'Game in progress, including overtime.'}


class LiveTracker:
    def __init__(self, root, bets, live, clock=time.time, inputs=None, store=None):
        self.root = Path(root)
        self.bets, self.live, self.clock = bets, live, clock
        self.inputs, self.store = inputs or TrackerInputs(root), store or TrackerStore(root)
        self.stop_event, self.lock, self.tick_lock = threading.Event(), threading.Lock(), threading.Lock()
        self.states, self.due, self.failures = {}, {}, {}
        self.payload = {'version': VERSION, 'tickets': [], 'dates': [], 'loading': True}
        self.thread = None

    def _fetch(self, gid, legs, now, allow_poll=True):
        state = self.states.get(gid)
        if state is None:
            state = self.store.get(gid)
        state = copy.deepcopy(state)
        game = state.get('schedule') or {}
        error, identity_error = state.get('error'), state.get('identityError')
        official = self.inputs.official(gid)
        tip = min((epoch(l.get('startsAt')) or now) for l in legs)
        if official and (not valid_time(official.get('fetchedAt'), now, tip) or epoch(official['fetchedAt']) < tip):
            official = None
        roster = None
        if not official and now >= self.due.get(gid, 0):
            try:
                game, roster = self.inputs.get(gid, legs, now)
            except (ValueError, RuntimeError, OSError, KeyError, TypeError) as exc:
                error = str(exc)
                if isinstance(exc, ValueError):
                    identity_error = error
        effective_tip = epoch(game.get('startsAt')) or tip
        can_poll = allow_poll and effective_tip - 1800 <= now <= effective_tip + 259200 and not official
        if now >= self.due.get(gid, 0) and can_poll and not self.stop_event.is_set():
            try:
                if roster is None:
                    raise RuntimeError(error or 'Verified NBA roster is unavailable; retrying automatically.')
                snapshot = self.live.get(game, roster)
                if snapshot.get('gameId') != gid or not valid_time(snapshot.get('fetchedAt'), now, tip):
                    raise ValueError('Live game identity or timestamp requires verification.')
                if snapshot.get('stale'):
                    raise RuntimeError('Live statistics could not refresh; the saved snapshot is retained.')
                state, changed = observe(state, compact(snapshot, {str(l.get('playerId')) for l in legs}))
                error, identity_error = None, None
                self.failures[gid] = 0
                status = snapshot.get('game', {}).get('status')
                delay = 300 if interrupted(snapshot.get('game', {})) or status == 3 else 120 if status == 1 else 30
                self.due[gid] = now + delay
            except (ValueError, RuntimeError, OSError, KeyError, TypeError) as exc:
                error = str(exc)
                if isinstance(exc, ValueError):
                    identity_error = error
                self.failures[gid] = self.failures.get(gid, 0) + 1
                self.due[gid] = now + min(300, 30 * 2 ** min(self.failures[gid] - 1, 4))
        if official and valid_time(official.get('fetchedAt'), now, tip) and epoch(official['fetchedAt']) >= tip:
            error, identity_error = None, None
            players = {}
            for l in legs:
                try:
                    g = grade_leg(l, official, stamp(now))
                except (ValueError, KeyError, TypeError):
                    continue
                if g.get('actual') is not None:
                    prior = state.get('latest', {}).get('players', {}).get(str(l['playerId']), {})
                    sides = {game.get(s, {}).get('abbreviation') for s in ('away', 'home')}
                    verified_team = (prior.get('team') if prior.get('team') in sides
                                     and canonical_name(prior.get('name', '')) == canonical_name(l.get('name', '')) else None)
                    players.setdefault(str(l['playerId']), {'metrics': {}, 'id': str(l['playerId']), 'name': l['name'], 'team': verified_team or l.get('team')})['metrics'][l['metric']] = g['actual']
            snapshot = {'gameId': gid, 'source': 'NBA Stats · final grading', 'fetchedAt': official['fetchedAt'],
                        'game': {**game, 'status': 3, 'statusText': official.get('statusText') or 'Final'}, 'players': players}
            state, _ = observe(state, snapshot)
        state.update(schedule=game, error=error, identityError=identity_error, nextAttemptAt=stamp(self.due.get(gid, now + 30)))
        old = self.states.get(gid, {})
        # Avoid disk churn from changing poll/error clocks. Successful provider
        # vintages and first finals/corrections are durable, at most once/30s.
        if state.get('latest') != old.get('latest') and state.get('latest'):
            self.store.put(gid, state)
        self.states[gid] = state
        return gid, state, official

    def tick(self):
        if not self.tick_lock.acquire(blocking=False):
            return False
        try:
            now = self.clock()
            tickets = [t for t in self.bets() if not t.get('archived') and financial_record(t)['scope'] == 'wager']
            grouped = {}
            for ticket in tickets:
                for leg in ticket.get('legs', []):
                    gid = str(leg.get('gameId', ''))
                    if re.fullmatch(r'\d{10}', gid):
                        grouped.setdefault(gid, []).append(leg)
            # No provider requests for old settled history. Bound concurrency,
            # active games and memory independently of ticket count/browser tabs.
            active = [gid for gid, ls in grouped.items() if any(
                epoch(l.get('startsAt')) is not None and epoch(l['startsAt']) - 1800 <= now <= epoch(l['startsAt']) + 259200 for l in ls)
                or (epoch(self.states.get(gid, {}).get('schedule', {}).get('startsAt')) is not None
                    and abs(now - epoch(self.states[gid]['schedule']['startsAt'])) <= 259200)]
            allowed = set(sorted(active, key=lambda g: self.due.get(g, 0))[:16])
            games, errors = {}, []
            with ThreadPoolExecutor(max_workers=2, thread_name_prefix='live-observer') as pool:
                futures = [pool.submit(self._fetch, gid, grouped[gid], now, gid in allowed) for gid in grouped]
                for future in futures:
                    try:
                        gid, state, official = future.result()
                        games[gid] = (state, official)
                    except (OSError, ValueError, sqlite3.Error) as exc:
                        errors.append(type(exc).__name__)
            rows = []
            for ticket in tickets:
                legs, views = [], {}
                for leg in ticket.get('legs', []):
                    state, official = games.get(str(leg.get('gameId')), ({}, None))
                    latest = copy.deepcopy(state.get('latest'))
                    if latest and state.get('error'):
                        latest['stale'] = True
                    item = leg_progress(leg, latest, official, now, state.get('schedule'), state.get('identityError'))
                    legs.append(item)
                    gid = str(leg.get('gameId'))
                    context = (latest or {}).get('game') or state.get('schedule') or {}
                    views[gid] = {'id': gid, 'label': leg.get('gameLabel') or 'Matchup needs verification',
                                  **context, 'source': (latest or {}).get('source'),
                                  'lastSuccessAt': (latest or {}).get('fetchedAt'), 'error': state.get('error'),
                                  'nextAttemptAt': state.get('nextAttemptAt'), 'corrections': state.get('corrections', []),
                                  'finalLiveSaved': bool(state.get('firstFinal')), 'startsAt': leg.get('startsAt')}
                hit = sum(l['status'] == 'hit' for l in legs)
                miss = sum(l['status'] == 'miss' for l in legs)
                all_final = bool(legs) and all(not l['provisional'] and l['status'] in ('hit', 'miss') for l in legs)
                tips = [epoch(l.get('startsAt')) for l in ticket.get('legs', [])]
                status = ('nba-lost' if miss and all_final else 'nba-won' if all_final and hit == len(legs)
                          else 'pregame' if tips and all(t is not None and t > now for t in tips)
                          else 'review' if any(l['status'] == 'review' for l in legs)
                          else 'reached' if hit == len(legs) and legs else 'unavailable' if all(l['status'] == 'unavailable' for l in legs)
                          else 'live')
                date = datetime.fromtimestamp(max(t for t in tips if t is not None), ET).date().isoformat() if any(t is not None for t in tips) else 'unknown'
                accounting = financial_record(ticket, datetime.fromtimestamp(now, timezone.utc))
                rows.append({'id': ticket['id'], 'date': date, 'book': accounting['book'], 'stake': ticket.get('stake'),
                             'funding': ticket.get('funding', 'cash'), 'status': status, 'total': len(legs), 'hit': hit,
                             'remaining': len(legs) - hit - miss, 'miss': miss, 'legs': legs, 'games': list(views.values()),
                             'cashConfirmed': accounting['confirmed'], 'bookmakerStatus': ticket.get('settlement', {}).get('status') if accounting['confirmed'] else None})
            with self.lock:
                self.payload = {'version': VERSION, 'loading': False, 'generatedAt': stamp(now), 'pollSeconds': 30,
                                'tickets': rows, 'dates': sorted({t['date'] for t in rows}, reverse=True),
                                'today': datetime.fromtimestamp(now, ET).date().isoformat(),
                                'errors': errors, 'trackedGames': len(grouped), 'source': 'Existing ESPN live fallback + final NBA Stats grading',
                                'readOnlyWagers': True}
            return True
        except Exception as exc:
            with self.lock:
                self.payload = {**self.payload, 'error': 'Live observer unavailable; automatic retry continues.', 'stage': type(exc).__name__}
            return False
        finally:
            self.tick_lock.release()

    def report(self):
        with self.lock:
            return copy.deepcopy(self.payload)

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        def loop():
            while not self.stop_event.is_set():
                began = time.monotonic()
                self.tick()
                self.stop_event.wait(max(1, 30 - (time.monotonic() - began)))
        self.thread = threading.Thread(target=loop, name='live-sgp-tracker', daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
