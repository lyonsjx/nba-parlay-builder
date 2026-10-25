import copy
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import threading
import time
import unittest
import urllib.request
import urllib.error

from live_stats import LiveStats, normalize_summary
from live_tracker import (LiveTracker, TrackerInputs, TrackerStore, leg_progress,
                          observe, compact, stamp, epoch, PREFIX)
from test_live_stats import GAME, ROSTER, payload, competition

NOW = epoch('2026-10-22T03:00:00Z')
LEG = dict(id='leg-a', gameId=GAME['id'], gameLabel='GSW @ LAL', startsAt=GAME['startsAt'],
           playerId='201939', name='Stephen Curry', team='GSW', metric='PTS', threshold=20, book='fanduel')


def live(value=12, **kwargs):
    s = normalize_summary(payload(), GAME, ROSTER, '123')
    s['players']['201939']['metrics']['PTS'] = value
    return {**s, 'fetchedAt': stamp(NOW), **kwargs}


def official(value=19, **kwargs):
    return dict(id=GAME['id'], status=3, fetchedAt=stamp(NOW), source='nba_api / NBA Stats',
                players={'201939': {'played': True, 'statistics': {'points': value}}}, **kwargs)


def wager(id='wager', **kwargs):
    return dict(id=id, book='fanduel', legs=[copy.deepcopy(LEG)], stake=25, currency='CAD',
                settlement={'manual': False, 'status': 'pending'}, **kwargs)


class Inputs:
    def __init__(self):
        self.final = None
    def get(self, *args):
        return GAME, ROSTER
    def official(self, gid):
        return self.final


class LiveTrackerTests(unittest.TestCase):
    def progress(self, s=None, final=None, leg=None, **kw):
        return leg_progress(leg or LEG, s, final, NOW, **kw)

    def test_pregame_is_not_zero_or_lost(self):
        leg = {**LEG, 'startsAt': stamp(NOW + 7200)}
        p = self.progress(leg=leg)
        self.assertEqual(p['status'], 'unavailable'); self.assertIsNone(p['current'])
        s = live(99); s['game']['status'] = 1
        self.assertIsNone(self.progress(s)['current'])

    def test_unfinished_live_leg_is_never_lost(self):
        p = self.progress(live(19)); self.assertEqual((p['status'], p['current'], p['remaining']), ('progress', 19, 1))

    def test_milestone_hit_is_provisional(self):
        p = self.progress(live(20)); self.assertEqual(p['status'], 'hit'); self.assertTrue(p['provisional'])

    def test_overtime_remains_in_progress(self):
        s = live(); s['game'].update(period=6, clock='1:30', halftime=False)
        self.assertEqual(self.progress(s)['status'], 'progress')

    def test_all_four_metrics_zero_is_reliable(self):
        s = live()
        for metric in ('PTS', 'REB', 'AST', 'FG3M'):
            s['players']['201939']['metrics'][metric] = 0
            p = self.progress(s, leg={**LEG, 'metric': metric, 'threshold': 1})
            self.assertEqual((p['current'], p['remaining'], p['status']), (0, 1, 'progress'))

    def test_missing_and_invalid_statistics_never_become_zero(self):
        for value in (None, -1, True, float('nan'), 1.2):
            p = self.progress(live(value)); self.assertEqual(p['status'], 'unavailable'); self.assertIsNone(p['current'])

    def test_stale_failed_and_future_updates_cannot_claim_hit(self):
        for kw in ({'stale': True}, {'fetchedAt': stamp(NOW - 91)}, {'fetchedAt': stamp(NOW + 10)}):
            p = self.progress(live(25, **kw)); self.assertEqual(p['status'], 'unavailable')

    def test_identity_and_team_mismatches_are_reviewed(self):
        for leg in ({**LEG, 'team': 'BOS'}, {**LEG, 'name': 'Someone Else'}, {**LEG, 'playerId': ''}):
            self.assertEqual(self.progress(live(), leg=leg)['status'], 'review')
        s = live(); s['players'] = {}; self.assertEqual(self.progress(s)['status'], 'review')

    def test_official_final_grade_has_authority_not_espn(self):
        p = self.progress(live(25), official(19))
        self.assertEqual((p['status'], p['current'], p['remaining']), ('miss', 19, 1)); self.assertFalse(p['provisional'])
        self.assertEqual(self.progress(None, official(21))['status'], 'hit')

    def test_future_pregame_and_missing_official_values_not_final_grades(self):
        for at in (stamp(NOW + 60), stamp(epoch(GAME['startsAt']) - 60)):
            s = official(); s['fetchedAt'] = at
            self.assertEqual(self.progress(live(), s)['status'], 'progress')
        s = official(); s['players']['201939']['played'] = False
        self.assertEqual(self.progress(live(), s)['status'], 'review')

    def test_live_final_miss_awaits_authority(self):
        s = live(); s['game']['status'] = 3
        p = self.progress(s); self.assertEqual(p['status'], 'review'); self.assertTrue(p['provisional'])

    def test_postponement_suspension_and_delay_not_losses(self):
        for name in ('STATUS_POSTPONED', 'STATUS_SUSPENDED', 'STATUS_DELAYED', 'STATUS_CANCELED'):
            raw = payload(); raw['header']['competitions'][0]['status']['type']['name'] = name
            s = normalize_summary(raw, GAME, ROSTER, '123'); s['fetchedAt'] = stamp(NOW)
            self.assertEqual(s['game']['providerStatus'], name)
            self.assertEqual(self.progress(s)['status'], 'unavailable')

    def test_corrections_and_first_final_are_durable_without_wager_writes(self):
        with TemporaryDirectory() as td:
            store = TrackerStore(td); ids = {'201939'}
            a = compact(live(20), ids); state, changed = observe({}, a)
            b = compact(live(19, fetchedAt=stamp(NOW + 30)), ids); state, _ = observe(state, b)
            self.assertEqual(state['corrections'][0]['before'], 20)
            c = compact(live(19, fetchedAt=stamp(NOW + 60)), ids); c['game']['status'] = 3
            state, _ = observe(state, c); first = copy.deepcopy(state['firstFinal'])
            d = compact(live(18, fetchedAt=stamp(NOW + 90)), ids); d['game']['status'] = 3
            state, _ = observe(state, d); store.put(GAME['id'], state)
            loaded = store.get(GAME['id']); self.assertEqual(loaded['firstFinal'], first)
            self.assertEqual(loaded['latest']['players']['201939']['metrics']['PTS'], 18)
            self.assertEqual(len(loaded['corrections']), 2)
            same, changed = observe(loaded, d); self.assertFalse(changed)
            extra = copy.deepcopy(d); extra['players']['201939']['metrics']['AST'] = 5
            same, changed = observe(loaded, extra); self.assertTrue(changed)
            self.assertEqual(same['firstFinal'], first)
            with sqlite3.connect(store.path) as db:
                self.assertEqual(db.execute('SELECT key FROM pg_meta').fetchall(), [(PREFIX + GAME['id'],)])
                self.assertEqual(db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall(), [('pg_meta',)])

    def test_multiple_tickets_share_provider_calls_and_cooldown(self):
        with TemporaryDirectory() as td:
            now = [NOW]; calls = []
            def request(resource, params):
                calls.append(resource)
                return {'events': [{'id': '123', 'competitions': [competition()]}]} if resource == 'scoreboard' else payload()
            feed = LiveStats(Path(td) / 'live', request=request, clock=lambda: now[0])
            tickets = [wager('one'), wager('two')]; before = copy.deepcopy(tickets)
            tracker = LiveTracker(td, lambda: tickets, feed, clock=lambda: now[0], inputs=Inputs())
            self.assertTrue(tracker.tick()); self.assertEqual(calls, ['scoreboard', 'summary'])
            self.assertEqual(len(tracker.report()['tickets']), 2)
            now[0] += 10; tracker.tick(); self.assertEqual(len(calls), 2)
            now[0] += 20; tracker.tick(); self.assertEqual(calls, ['scoreboard', 'summary', 'summary'])
            self.assertEqual(tickets, before)

    def test_feed_failure_backoff_and_recovery(self):
        class Feed:
            calls = 0
            def get(self, *args):
                self.calls += 1
                if self.calls < 3: raise RuntimeError('Offline')
                return live(20, fetchedAt=stamp(now[0]))
        with TemporaryDirectory() as td:
            now = [NOW]; feed = Feed(); tracker = LiveTracker(td, lambda: [wager()], feed, clock=lambda: now[0], inputs=Inputs())
            tracker.tick(); self.assertEqual(tracker.report()['tickets'][0]['status'], 'unavailable')
            now[0] += 30; tracker.tick(); self.assertEqual(feed.calls, 2)
            now[0] += 30; tracker.tick(); self.assertEqual(feed.calls, 2)
            now[0] += 30; tracker.tick(); self.assertEqual(tracker.report()['tickets'][0]['status'], 'reached')
            self.assertEqual(tracker.report()['tickets'][0]['hit'], 1)

    def test_all_live_hits_do_not_declare_ticket_won_or_cash_settled(self):
        class Feed:
            def get(self, *args): return live(25)
        with TemporaryDirectory() as td:
            tracker = LiveTracker(td, lambda: [wager()], Feed(), clock=lambda: NOW, inputs=Inputs()); tracker.tick()
            t = tracker.report()['tickets'][0]
            self.assertEqual(t['status'], 'reached'); self.assertFalse(t['cashConfirmed']); self.assertIsNone(t['bookmakerStatus'])

    def test_failed_refresh_cannot_reappear_as_hit_during_backoff(self):
        class Feed:
            calls = 0
            def get(self, *args):
                self.calls += 1
                if self.calls > 1: raise RuntimeError('Offline')
                return live(25)
        with TemporaryDirectory() as td:
            now = [NOW]; feed = Feed()
            tracker = LiveTracker(td, lambda: [wager()], feed, clock=lambda: now[0], inputs=Inputs()); tracker.tick()
            self.assertEqual(tracker.report()['tickets'][0]['status'], 'reached')
            for delta in (30, 30, 30):
                now[0] += delta; tracker.tick()
                self.assertEqual(tracker.report()['tickets'][0]['legs'][0]['status'], 'unavailable')
            self.assertEqual(feed.calls, 3)

    def test_final_cache_reconciles_without_calling_settlement_or_provider(self):
        class Feed:
            def get(self, *args): raise AssertionError('No new source request expected')
        with TemporaryDirectory() as td:
            inputs = Inputs(); inputs.final = official(21)
            tracker = LiveTracker(td, lambda: [wager()], Feed(), clock=lambda: NOW, inputs=inputs); tracker.tick()
            t = tracker.report()['tickets'][0]; self.assertEqual(t['status'], 'nba-won'); self.assertFalse(t['cashConfirmed'])
            self.assertTrue(t['games'][0]['finalLiveSaved'])

    def test_verified_live_team_survives_final_reconciliation_and_restart(self):
        class Feed:
            def get(self, *args): return live(25)
        with TemporaryDirectory() as td:
            ticket = wager(); ticket['legs'][0].pop('team')
            inputs = Inputs(); now = [NOW]
            tracker = LiveTracker(td, lambda: [ticket], Feed(), clock=lambda: now[0], inputs=inputs); tracker.tick()
            self.assertEqual(tracker.report()['tickets'][0]['legs'][0]['team'], 'GSW')
            now[0] += 60; inputs.final = official(19); inputs.final['fetchedAt'] = stamp(now[0]); tracker.tick()
            self.assertEqual(tracker.report()['tickets'][0]['legs'][0]['team'], 'GSW')
            tracker = LiveTracker(td, lambda: [ticket], Feed(), clock=lambda: now[0], inputs=inputs); tracker.tick()
            t = tracker.report()['tickets'][0]; self.assertEqual(t['legs'][0]['team'], 'GSW')
            self.assertEqual(t['legs'][0]['status'], 'miss'); self.assertEqual(t['games'][0]['corrections'][0]['kind'], 'final reconciliation')

    def test_archived_research_tickets_excluded(self):
        with TemporaryDirectory() as td:
            tickets = [wager(archived=True), wager(researchOnly=True), wager(hypothetical=True), wager(kind='pilot')]
            tracker = LiveTracker(td, lambda: tickets, None, clock=lambda: NOW, inputs=Inputs()); tracker.tick()
            self.assertEqual(tracker.report()['tickets'], [])

    def test_old_history_does_not_starve_active_games(self):
        class Feed:
            calls = 0
            def get(self, *args): self.calls += 1; return live()
        with TemporaryDirectory() as td:
            feed = Feed(); tickets = [wager(str(i)) for i in range(20)]
            for i, t in enumerate(tickets):
                t['legs'][0].update(gameId=f'{i:010}', startsAt=stamp(NOW - 500000))
            tickets.append(wager('current'))
            tracker = LiveTracker(td, lambda: tickets, feed, clock=lambda: NOW, inputs=Inputs()); tracker.tick()
            self.assertEqual(feed.calls, 1)
            self.assertEqual(next(t for t in tracker.report()['tickets'] if t['id'] == 'current')['legs'][0]['status'], 'progress')

    def test_unknown_data_and_mixed_ticket_identity_not_fabricated(self):
        with TemporaryDirectory() as td:
            inputs = TrackerInputs(td)
            with self.assertRaises(ValueError): inputs.get(GAME['id'], [LEG], NOW)
            self.assertIsNone(inputs.official(GAME['id']))
            self.assertEqual(self.progress(live(), leg={**LEG, 'metric': 'PRA'})['status'], 'review')

    def test_verified_cache_identity_and_roster_freshness(self):
        with TemporaryDirectory() as td:
            cache = Path(td) / '.cache/nba'; cache.mkdir(parents=True)
            game = copy.deepcopy(GAME); game['away']['id'] = 1; game['home']['id'] = 2
            def write(p, value): (cache / p).write_text(json.dumps(value))
            write('schedule_2026-10-21.json', dict(games=[game], season='2026-27', fetchedAt=stamp(NOW)))
            for side in ROSTER['teams']:
                tid = 1 if side['team']['abbreviation'] == 'GSW' else 2
                write(f'roster_{tid}_2026-27.json', dict(players=side['players'], season='2026-27', fetchedAt=stamp(NOW), source='nba_api / NBA Stats'))
            inputs = TrackerInputs(td); self.assertEqual(inputs.get(GAME['id'], [LEG], NOW)[0]['id'], GAME['id'])
            with self.assertRaises(ValueError): inputs.get(GAME['id'], [{**LEG, 'team': 'BOS'}], NOW)
            write('roster_1_2026-27.json', dict(players=[], season='2026-27', fetchedAt=stamp(NOW - 172801), source='nba_api'))
            with self.assertRaises(ValueError): inputs.get(GAME['id'], [LEG], NOW)

    def test_http_get_never_fetches_or_writes_and_rejects_public_host(self):
        from live_tracker_http import attach_live_tracker
        class Base(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_GET(self): self.send_json({'delegated': True})
            def send_json(self, v, status=200):
                raw = json.dumps(v).encode(); self.send_response(status); self.end_headers(); self.wfile.write(raw)
        with TemporaryDirectory() as td:
            handler = attach_live_tracker(Base, Path(td), lambda: (_ for _ in ()).throw(AssertionError('No journal GET work')), None)
            server = ThreadingHTTPServer(('127.0.0.1', 0), handler); threading.Thread(target=server.serve_forever, daemon=True).start()
            url = 'http://127.0.0.1:' + str(server.server_port)
            try:
                with urllib.request.urlopen(url + '/api/live-tracker') as r: self.assertTrue(json.load(r)['loading'])
                with urllib.request.urlopen(url + '/else') as r: self.assertTrue(json.load(r)['delegated'])
                with self.assertRaises(urllib.error.HTTPError) as e:
                    urllib.request.urlopen(urllib.request.Request(url + '/api/live-tracker', headers={'Host': 'public.example'}))
                self.assertEqual(e.exception.code, 403); e.exception.close()
                self.assertFalse(any(Path(td).iterdir()))
            finally: server.shutdown(); server.server_close()


if __name__ == '__main__': unittest.main()
