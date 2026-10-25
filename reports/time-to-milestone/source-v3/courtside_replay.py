"""Read-only recorded-ticket replay. Derived NBA evidence never settles wagers."""
import copy
from contextlib import closing
import hashlib
import json
import math
import re
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from bet_accounting import financial_record
from live_tracker import METRICS, count, epoch, leg_progress, read_json, stamp
from points import canonical_name

VERSION = 'courtside-replay-v1'
PREFIX = 'game-replay:v1:'
FIELDS = {'PTS': 'points', 'REB': 'reboundsTotal', 'AST': 'assists', 'FG3M': 'threePointersMade'}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def period_label(period):
    return f'Q{period}' if period <= 4 else f'{period-4}OT'


def clock_seconds(value, period):
    m = re.fullmatch(r'PT(\d{1,2})M(\d{2}(?:\.\d+)?)S', str(value))
    if not m:
        raise ValueError('An NBA event has an unsupported game clock.')
    seconds = int(m[1])*60 + float(m[2])
    if not 0 <= seconds <= (720 if period <= 4 else 300) or float(m[2]) >= 60:
        raise ValueError('An NBA event has an invalid game clock.')
    return seconds


def clock_label(seconds):
    tail = f'{seconds%60:04.1f}' if seconds != int(seconds) else f'{int(seconds%60):02}'
    return f'{int(seconds//60)}:{tail}'


def box_players(payload, gid):
    box = payload.get('boxScoreTraditional', {})
    if box.get('gameId') != gid:
        raise ValueError('The NBA box score belongs to another game.')
    players, teams = {}, []
    for side in ('awayTeam', 'homeTeam'):
        team = box.get(side, {})
        if not team.get('teamTricode') or not isinstance(team.get('players'), list):
            raise ValueError('NBA team identities are incomplete.')
        teams.append({'abbreviation': team['teamTricode'], 'id': team.get('teamId'),
                      'score': team.get('statistics', {}).get('points')})
        for p in team['players']:
            pid = str(p.get('personId', ''))
            if not re.fullmatch(r'\d{1,8}', pid) or pid in players:
                raise ValueError('NBA player identities are duplicated or invalid.')
            players[pid] = {'id': pid, 'team': team['teamTricode'],
                            'name': ' '.join([p.get('firstName', ''), p.get('familyName', '')]).strip(),
                            'aliases': [p.get('familyName'), p.get('nameI')],
                            'played': bool(re.fullmatch(r'\d+:\d+(?:\.\d+)?', str(p.get('statistics', {}).get('minutes', ''))) and float(str(p['statistics']['minutes']).split(':')[0])*60+float(str(p['statistics']['minutes']).split(':')[1]) > 0),
                            'metrics': {m: p.get('statistics', {}).get(f) for m, f in FIELDS.items()}}
    if len({t['abbreviation'] for t in teams}) != 2:
        raise ValueError('NBA matchup teams conflict.')
    return players, teams


def normalize_actions(raw, gid):
    game = raw.get('game', {})
    if str(game.get('gameId')) != gid or not isinstance(game.get('actions'), list):
        raise ValueError('NBA play-by-play game identity is unavailable.')
    rows = game['actions']
    if not 8 <= len(rows) <= 2500:
        raise ValueError('NBA play-by-play is empty or exceeds the replay bound.')
    unique, revisions = {}, []
    for row in rows:
        n, period = row.get('actionId'), row.get('period')
        if type(n) is not int or type(period) is not int or not 1 <= period <= 12:
            raise ValueError('An NBA event has invalid ordering metadata.')
        seconds = clock_seconds(row.get('clock'), period)
        if n in unique and unique[n] != row:
            # Conflicting duplicate events have no trustworthy revision order.
            raise ValueError('Conflicting duplicate NBA events require review.')
        unique[n] = row
    rows = sorted(unique.values(), key=lambda r: r['actionId'])
    last = (1, 720)
    for row in rows:
        at = (row['period'], clock_seconds(row['clock'], row['period']))
        if at[0] < last[0] or (at[0] == last[0] and at[1] > last[1]):
            raise ValueError('NBA event order and game clocks conflict.')
        last = at
    periods = max(r['period'] for r in rows)
    for period in range(1, periods+1):
        markers = {(str(r.get('actionType')).lower(), str(r.get('subType')).lower())
                   for r in rows if r['period'] == period}
        if ('period', 'start') not in markers or ('period', 'end') not in markers:
            raise ValueError('Play-by-play does not cover every complete game period.')
    if periods < 4:
        raise ValueError('A completed NBA game needs at least four periods.')
    return rows, periods


def event_frames(raw, box, gid):
    """Use NBA counters/IDs. Assist text needs a unique same-team box identity."""
    players, teams = box_players(box, gid)
    rows, periods = normalize_actions(raw, gid)
    aliases = {}
    for pid, p in players.items():
        for alias in p['aliases']:
            if alias:
                aliases.setdefault((p['team'], canonical_name(alias)), set()).add(pid)
    for r in rows:
        pid = str(r.get('personId'))
        if pid in players and r.get('teamTricode') == players[pid]['team']:
            for alias in (r.get('playerName'), r.get('playerNameI')):
                if alias:
                    aliases.setdefault((players[pid]['team'], canonical_name(alias)), set()).add(pid)
    totals = {pid: dict.fromkeys(METRICS, 0) for pid in players}
    unavailable, changes, frames, score = set(), [], [], [0, 0]
    frames.append({'label': 'Tipoff', 'kind': 'start', 'period': 0, 'clock': None,
                   'values': copy.deepcopy(totals), 'score': [0, 0], 'precision': 'event'})
    for r in rows:
        pid, kind, desc = str(r.get('personId')), str(r.get('actionType', '')).lower(), str(r.get('description', ''))
        delta, increments = {}, {}
        if pid in players and r.get('teamTricode') and players[pid]['team'] != r['teamTricode']:
            raise ValueError('Play-by-play player/team identity conflicts with the box score.')
        if pid in totals:
            if (kind == 'made shot' and str(r.get('shotResult', '')).lower() == 'made') or (kind == 'free throw' and not desc.upper().startswith('MISS ') and re.search(r'\(\d+ PTS\)', desc)):
                # NBA description PTS counters can already include a later
                # same-clock and-one free throw. Accumulate explicit made
                # shots instead, then reconcile to the final player total.
                value = 1 if kind == 'free throw' else r.get('shotValue')
                if value in (1, 2, 3):
                    delta[(pid, 'PTS')] = totals[pid]['PTS']+value
                    increments[(pid, 'PTS')] = value
                else:
                    unavailable.add((pid, 'PTS'))
                if kind == 'made shot' and r.get('shotValue') == 3:
                    delta[(pid, 'FG3M')] = totals[pid]['FG3M']+1
                elif kind == 'made shot' and r.get('shotValue') != 2:
                    unavailable.add((pid, 'FG3M'))
            elif kind == 'rebound':
                reb = re.search(r'\(Off:(\d+) Def:(\d+)\)', desc, re.I)
                if reb:
                    delta[(pid, 'REB')] = int(reb[1])+int(reb[2])
                    increments[(pid, 'REB')] = 1
                else:
                    unavailable.add((pid, 'REB'))
        ast = re.search(r'\(([^()]+?) (\d+) AST\)', desc)
        if ast:
            ids = aliases.get((r.get('teamTricode'), canonical_name(ast[1])), set())
            if len(ids) == 1:
                delta[(next(iter(ids)), 'AST')] = int(ast[2])
                increments[(next(iter(ids)), 'AST')] = 1
            else:
                # An unresolved assist can belong to any player on that team.
                unavailable.update((p, 'AST') for p in totals if players[p]['team'] == r.get('teamTricode'))
        corrected = []
        for (p, metric), value in delta.items():
            before = totals[p][metric]
            step = increments.get((p, metric), 1)
            if value > before and (step not in (1, 2, 3) or value-before != step):
                unavailable.add((p, metric))
            if value < before:
                corrected.append({'playerId': p, 'metric': metric, 'before': before, 'after': value})
            totals[p][metric] = value
        for i, field in enumerate(('scoreAway', 'scoreHome')):
            if str(r.get(field, '')).isdigit():
                score[i] = int(r[field])
        end = kind == 'period' and str(r.get('subType')).lower() == 'end'
        if delta or end:
            seconds = clock_seconds(r['clock'], r['period'])
            frame = {'label': f'End {period_label(r["period"])}' if end else f'{period_label(r["period"])} · {clock_label(seconds)}',
                     'kind': 'period' if end else 'event', 'period': r['period'],
                     'clock': r['clock'], 'actionNumber': r['actionNumber'], 'description': desc[:300],
                     'values': copy.deepcopy(totals), 'score': score.copy(), 'precision': 'event', 'corrections': corrected}
            frames.append(frame)
    for pid, p in players.items():
        for metric in METRICS:
            if not count(p['metrics'][metric]) or totals[pid][metric] != p['metrics'][metric]:
                unavailable.add((pid, metric))
    if any(not count(t['score']) for t in teams) or score != [t['score'] for t in teams]:
        raise ValueError('Play-by-play final score disagrees with the NBA box score.')
    for frame in frames:
        for pid, metric in unavailable:
            frame['values'][pid][metric] = None
    return frames, players, teams, unavailable


def quarter_frames(payload, box, gid):
    """Only independently fetched, reconciled cumulative NBA period boxes qualify."""
    players, teams = box_players(box, gid)
    if payload.get('gameId') != gid or payload.get('source') != 'nba_api BoxScoreTraditionalV3 periods':
        raise ValueError('Verified period boxes are unavailable.')
    periods = payload.get('periods', [])
    if not 4 <= len(periods) <= 12 or [p.get('period') for p in periods] != list(range(1, len(periods)+1)):
        raise ValueError('Period coverage is incomplete.')
    frames = [{'label': 'Tipoff', 'kind': 'start', 'period': 0, 'clock': None,
               'precision': 'period', 'values': {pid: dict.fromkeys(METRICS, 0) for pid in players}, 'score': [0, 0]}]
    for p in periods:
        values = p.get('values', {})
        for pid in players:
            for m in METRICS:
                if values.get(pid, {}).get(m) is not None and not count(values[pid][m]):
                    raise ValueError('Period totals are incomplete.')
        if not isinstance(p.get('score'), list) or len(p['score']) != 2 or not all(count(v) for v in p['score']):
            raise ValueError('Period scores are unavailable.')
        frames.append({'label': 'End '+period_label(p['period']), 'kind': 'period', 'period': p['period'],
                       'clock': None, 'precision': 'period', 'values': copy.deepcopy(values), 'score': p['score']})
    if any(frames[-1]['values'].get(pid) != p['metrics'] for pid, p in players.items() if p['played']) or frames[-1]['score'] != [t['score'] for t in teams]:
        raise ValueError('Period totals disagree with the final NBA box score.')
    return frames, players, teams, set()


def build_replay(ticket, official, evidence, now=None):
    now = time.time() if now is None else now
    legs = ticket.get('legs', [])
    gids = {l.get('gameId') for l in legs}
    if not legs or len(legs) > 25 or len(gids) != 1 or not re.fullmatch(r'\d{10}', str(next(iter(gids)))):
        raise ValueError('Replay requires one recorded NBA game with one to 25 selections.')
    gid = next(iter(gids)); accounting = financial_record(ticket)
    if not official or official.get('id') != gid or official.get('status') != 3 or not str(official.get('source', '')).startswith('nba_api'):
        raise ValueError('Replay is available after the final NBA box score is saved. Live tracking remains available.')
    final = [leg_progress(l, None, official, now) for l in legs]
    frames, players, teams, invalid = [], {}, [], set()
    issues, mode = [], 'final-only'
    if evidence.get('box'):
        for key, maker, name in [('pbp', event_frames, 'play-by-play'), ('quarters', quarter_frames, 'period-only')]:
            if not evidence.get(key):
                continue
            try:
                frames, players, teams, invalid = maker(evidence[key], evidence['box'], gid)
                # Exact recorded NBA player identity and authoritative final values.
                expected_teams = set(re.split(r'\s*@\s*', legs[0].get('gameLabel', '')))
                if expected_teams != {t['abbreviation'] for t in teams}:
                    raise ValueError('Recorded matchup conflicts with NBA teams.')
                for l, f in zip(legs, final):
                    p = players.get(str(l.get('playerId')))
                    if (not p or canonical_name(p['name']) != canonical_name(l.get('name', ''))
                            or f.get('current') != p['metrics'].get(l.get('metric')) or f.get('status') == 'review'):
                        invalid.add((str(l.get('playerId')), l.get('metric')))
                mode = name
                if any((str(l.get('playerId')), l.get('metric')) in invalid for l in legs):
                    issues.append('Some recorded selections cannot be reconciled with historical events. Their earlier totals and achievement times are withheld.')
                break
            except (ValueError, KeyError, TypeError) as exc:
                issues.append(str(exc)); frames, players, teams, invalid = [], {}, [], set()
    if not frames and evidence.get('box'):
        try:
            _, candidate_teams = box_players(evidence['box'], gid)
            if set(re.split(r'\s*@\s*', legs[0].get('gameLabel', ''))) == {t['abbreviation'] for t in candidate_teams}:
                teams = candidate_teams
        except (ValueError, KeyError, TypeError):
            pass
    if not frames:
        issues.append(evidence.get('error') or 'Historical play-by-play and verified period checkpoints are unavailable.')
    slim = []
    for frame in frames:
        snapshot = {'gameId': gid, 'fetchedAt': stamp(now), 'source': 'NBA historical '+mode,
                    'game': {'status': 2}, 'players': {}}
        for l in legs:
            pid = str(l.get('playerId'))
            snapshot['players'][pid] = {'id': pid, 'name': l.get('name'), 'team': players.get(pid, {}).get('team'),
                                       'metrics': frame['values'].get(pid, {})}
        progress = []
        for l in legs:
            item = leg_progress(l, snapshot, None, max(now, (epoch(l.get('startsAt')) or now)+1))
            if (str(l.get('playerId')), l.get('metric')) in invalid:
                item.update(status='review', current=None, remaining=None, reason='Historical accumulation cannot be reconciled; final NBA result shown separately.')
            if item['status'] != 'review':
                item['reason'] = 'Historical NBA checkpoint; separate final grading applies.'
            item['sourceAt'] = evidence.get('fetchedAt')
            item['provisional'] = True
            progress.append(item)
        slim.append({k: v for k, v in frame.items() if k != 'values'} | {'legs': progress})
    final_frame = {'label': 'NBA final', 'kind': 'final', 'period': frames[-1]['period'] if frames else None,
                   'clock': None, 'precision': 'final', 'legs': final,
                   'score': [t['score'] for t in teams] if teams else None}
    slim.append(final_frame)
    important, ever = [], set()
    marks = [('First milestone', 1), ('Half completed', math.ceil(len(legs)/2)),
             ('All but one', max(1, len(legs)-1)), ('All milestones', len(legs))]
    for index, frame in enumerate(slim):
        hit = sum(l['status'] == 'hit' for l in frame['legs'])
        frame.update(hit=hit, total=len(legs), outstanding=len(legs)-hit,
                     miss=sum(l['status'] == 'miss' for l in frame['legs']))
        if frame['kind'] == 'final':
            continue
        for title, target in marks:
            if title not in ever and hit >= target:
                important.append({'label': title, 'index': index, 'at': frame['label'], 'precision': frame['precision']})
                ever.add(title)
    if final_frame['miss']:
        important.append({'label': 'Final misses', 'index': len(slim)-1, 'at': 'NBA final', 'precision': 'final'})
    achievements = []
    for i, l in enumerate(legs):
        hits = [j for j, f in enumerate(slim[:-1]) if f['legs'][i]['status'] == 'hit']
        first = hits[0] if hits else None
        revoked = any(slim[j]['legs'][i]['status'] != 'hit' for j in range(first or 0, len(slim)-1)) if first is not None else False
        achievements.append({'id': l.get('id'), 'index': first, 'at': slim[first]['label'] if first is not None else None,
                             'precision': mode, 'laterRevised': revoked or bool(hits and final[i]['status'] != 'hit')})
    scope = accounting['scope']
    return {'version': VERSION, 'ticket': {'id': ticket['id'], 'book': accounting['book'], 'scope': scope,
            'stake': ticket.get('stake'), 'funding': ticket.get('funding', 'cash'), 'quotedAmerican': ticket.get('quotedAmerican'),
            'boostPercent': ticket.get('boostPercent'), 'originalLegs': copy.deepcopy(legs), 'baseDecimal': ticket.get('baseDecimal'), 'priceSource': ticket.get('priceSource'),
            'settlement': copy.deepcopy(ticket.get('settlement')), 'cashConfirmed': accounting['confirmed']},
            'gameId': gid, 'label': legs[0].get('gameLabel'), 'mode': mode, 'frames': slim,
            'important': important, 'achievements': achievements, 'issues': list(dict.fromkeys(issues)),
            'sourceAt': evidence.get('fetchedAt'), 'sourceHash': evidence.get('hash'), 'finalSourceAt': official.get('fetchedAt'),
            'nbaOutcome': 'lost' if final_frame['miss'] else 'won' if final_frame['hit'] == len(legs) else 'review',
            'readOnlyWagers': True, 'eventHistory': 'Retrospective NBA event revision, not the live feed as seen that night.',
            'corrections': evidence.get('trackerCorrections', [])}


class ReplayStore:
    def __init__(self, root):
        self.path = Path(root)/'data/postgame_diagnostics.sqlite3'

    def get(self, gid):
        if not self.path.exists():
            return {}
        with closing(sqlite3.connect(self.path.as_uri()+'?mode=ro', uri=True, timeout=.5)) as db:
            row = db.execute('SELECT payload FROM pg_meta WHERE key=?', (PREFIX+gid,)).fetchone()
        return json.loads(row[0]) if row else {}

    def put(self, gid, value):
        with closing(sqlite3.connect(self.path, timeout=.5)) as db, db:
            # Existing derived diagnostics table; retain each successful raw vintage.
            if value.get('hash'):
                db.execute('INSERT OR IGNORE INTO pg_meta VALUES(?,?)', (PREFIX+gid+':'+value['hash'], json.dumps(value, allow_nan=False)))
            db.execute('INSERT INTO pg_meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET payload=excluded.payload',
                       (PREFIX+gid, json.dumps(value, allow_nan=False)))


def nba_evidence(gid):
    from nba_api.stats.endpoints import boxscoretraditionalv3, boxscoresummaryv3, playbyplayv3
    began = time.monotonic()
    box = boxscoretraditionalv3.BoxScoreTraditionalV3(gid, timeout=8).get_dict()
    pbp = None
    try:
        pbp = playbyplayv3.PlayByPlayV3(gid, timeout=8).get_dict()
        event_frames(pbp, box, gid)
        return {'box': box, 'pbp': pbp}
    except Exception:
        # Ordinary documented NBA Stats fallback, not a proxy or restriction bypass.
        summary = boxscoresummaryv3.BoxScoreSummaryV3(gid, timeout=8).get_dict().get('boxScoreSummary', {})
        n = summary.get('period')
        if summary.get('gameId') != gid or summary.get('gameStatus') != 3 or type(n) is not int or not 4 <= n <= 12:
            return {'box': box, 'pbp': pbp, 'error': 'Complete historical NBA periods are unavailable.'}
        full_players, _ = box_players(box, gid)
        periods = []
        for p in range(1, n+1):
            if time.monotonic()-began > 30:
                return {'box': box, 'pbp': pbp, 'error': 'Historical period retrieval reached its bounded time budget.'}
            # Period parameters alone are ignored by this endpoint. Explicit
            # elapsed tenths-of-seconds ranges are verified against line scores.
            end = 7200*min(p, 4)+3000*max(0, p-4)
            raw = boxscoretraditionalv3.BoxScoreTraditionalV3(gid, start_range=0, end_range=end, range_type=2, timeout=8).get_dict()
            ps, teams = box_players(raw, gid)
            if any(pid not in full_players or p['team'] != full_players[pid]['team'] for pid, p in ps.items()):
                return {'box': box, 'pbp': pbp, 'error': 'Period player/team identities conflict with the full game.'}
            expected = [sum(q['score'] for q in summary[side]['periods'] if q['period'] <= p) for side in ('awayTeam', 'homeTeam')]
            if [t['score'] for t in teams] != expected:
                return {'box': box, 'pbp': pbp, 'error': 'NBA period ranges did not match verified quarter scores.'}
            periods.append({'period': p, 'score': expected, 'values': {pid: v['metrics'] for pid, v in ps.items()}, 'raw': raw})
        quarters = {'gameId': gid, 'source': 'nba_api BoxScoreTraditionalV3 periods', 'periods': periods}
        try:
            quarter_frames(quarters, box, gid)
        except (ValueError, KeyError, TypeError):
            return {'box': box, 'pbp': pbp, 'error': 'NBA period checkpoints could not be reconciled with the final box score.'}
        return {'box': box, 'pbp': pbp, 'quarters': quarters}


class GameReplay:
    """One bounded background fetch, shared by every ticket/tab in a game."""
    def __init__(self, root, bets, loader=nba_evidence, clock=time.time, store=None):
        self.root, self.bets, self.loader, self.clock = Path(root), bets, loader, clock
        self.store = store or ReplayStore(root)
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='game-replay')
        self.lock, self.pending, self.errors = threading.Lock(), set(), {}

    def tickets(self):
        return [t for t in self.bets() if not t.get('archived')]

    def final(self, gid):
        if not re.fullmatch(r'\d{10}', str(gid)):
            return {}
        return read_json(self.root/'.cache/nba'/f'bet_result_{gid}.json')

    def directory(self):
        rows = []
        for t in self.tickets():
            gids = {l.get('gameId') for l in t.get('legs', [])}
            if len(gids) != 1:
                continue
            gid = next(iter(gids)); f = self.final(gid)
            if f.get('status') == 3 and f.get('id') == gid and str(f.get('source', '')).startswith('nba_api'):
                rows.append({'id': t['id'], 'gameId': gid, 'label': t['legs'][0].get('gameLabel'),
                             'date': t['legs'][0].get('startsAt'), 'book': financial_record(t)['book'],
                             'scope': financial_record(t)['scope'], 'legs': len(t['legs'])})
        return {'version': VERSION, 'tickets': rows, 'readOnlyWagers': True}

    def load(self, gid):
        try:
            value = self.loader(gid)
            if len(json.dumps(value)) > 4000000:
                raise ValueError('NBA replay response exceeds the storage bound.')
            value.update(fetchedAt=stamp(self.clock()))
            value['hash'] = digest({k: v for k, v in value.items() if k != 'fetchedAt'})
            self.store.put(gid, value)
            self.errors.pop(gid, None)
        except Exception:
            # Provider/network/storage failure is visible; never replace a good vintage.
            self.errors[gid] = self.clock()
            try:
                prior = self.store.get(gid)
                self.store.put(gid, {**prior, 'failureAt': stamp(self.clock())})
            except (OSError, sqlite3.Error, AttributeError):
                pass
        finally:
            with self.lock:
                self.pending.discard(gid)

    def report(self, ticket_id):
        ticket = next((t for t in self.tickets() if t['id'] == ticket_id), None)
        if not ticket:
            raise ValueError('Recorded ticket not found.')
        gids = {l.get('gameId') for l in ticket.get('legs', [])}
        if len(gids) != 1 or not re.fullmatch(r'\d{10}', str(next(iter(gids)))):
            raise ValueError('Replay supports recorded same-game tickets only.')
        gid = next(iter(gids)); final = self.final(gid)
        if final.get('status') != 3 or final.get('id') != gid:
            raise ValueError('The final NBA result is not available yet. Follow this ticket in Live.')
        value = self.store.get(gid)
        age = self.clock()-(epoch(value.get('fetchedAt')) or 0)
        last_failure = max(self.errors.get(gid, -1e12), epoch(value.get('failureAt')) or -1e12)
        retry = self.clock()-last_failure >= 21600
        with self.lock:
            if retry and age >= (86400 if (value.get('pbp') or value.get('quarters')) and not value.get('error') else 21600) and gid not in self.pending and len(self.pending) < 4:
                self.pending.add(gid); self.pool.submit(self.load, gid)
            loading = gid in self.pending
        tracker = {}
        try:
            from live_tracker import TrackerStore
            tracker = TrackerStore(self.root).get(gid)
        except (OSError, sqlite3.Error, ValueError):
            pass
        result = build_replay(ticket, final, {**value, 'trackerCorrections': tracker.get('corrections', [])}, self.clock())
        result.update(loading=loading, retryAfterSeconds=3 if loading else None,
                      collectionError='NBA replay retrieval failed; automatic retry is bounded to six hours.' if gid in self.errors or value.get('failureAt') else None)
        return result
