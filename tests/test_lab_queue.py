"""Independent viewers share a bounded worker, never a mutable selection."""
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import selected_game_worker
import test_selected_game_lab as fixtures


class LabQueueTests(unittest.TestCase):
    setUp = fixtures.SelectedLabTests.setUp

    def test_two_http_viewers_receive_scoped_results_and_readonly_polling(self):
        import json
        from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
        from types import SimpleNamespace
        from urllib.request import Request,urlopen
        from automatic_http import attach_automatic
        class Base(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def send_json(self,data,status=200):
                self.send_response(status);self.end_headers();self.wfile.write(json.dumps(data).encode())
        research=SimpleNamespace(maintenance=None,health={},state=SimpleNamespace(owns=lambda _:True),owner='fixture')
        handler=attach_automatic(Base,self.parlay,self.root,research);handler.automatic.clock=lambda:self.now
        self.addCleanup(handler.automatic_executor.shutdown)
        server=ThreadingHTTPServer(('127.0.0.1',0),handler);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        base='http://127.0.0.1:'+str(server.server_port)+'/api/parlay/automatic'
        scopes=[('fanduel',self.games[0]['id']),('bet365',self.games[1]['id'])]
        for book,game in scopes:
            with urlopen(Request(base+'/select',data=json.dumps({'book':book,'game':game}).encode(),headers={'Content-Type':'application/json'}),timeout=3) as response:
                self.assertEqual(json.load(response)['gameId'],game)
        handler.automatic.future.result(8)
        for book,game in scopes:
            with urlopen(base+'?book='+book+'&game='+game,timeout=3) as response:report=json.load(response)
            self.assertEqual((report['run']['book'],report['run']['gameId']),(book,game))
            self.assertEqual(report['progress']['outcome'],'ready');self.assertFalse(report['stale'])
        self.assertFalse(handler.automatic.pending);self.assertFalse(handler.automatic.active);self.assertEqual(self.scans,[])

    def test_two_viewers_keep_their_own_search_and_progress(self):
        pool = ThreadPoolExecutor(1)
        self.addCleanup(pool.shutdown)
        entered, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)
        original = selected_game_worker.solve
        calls = []

        def solve(rows, settings, node, remaining, cancel):
            calls.append((settings['book'], settings['gameId']))
            if len(calls) == 1:
                entered.set()
                self.assertTrue(release.wait(3))
                self.assertFalse(cancel(), 'Another viewer must not cancel this game')
            return original(rows, settings, node, remaining, cancel)

        self.lab.dispatch = pool.submit
        a, b = self.games
        with patch('selected_game_worker.solve', side_effect=solve):
            self.lab.select('fanduel', a['id'])
            future = self.lab.future
            self.assertTrue(entered.wait(2))
            self.lab.select('bet365', b['id'])
            first = self.lab.report('fanduel', a['id'])
            second = self.lab.report('bet365', b['id'])
            self.assertEqual(first['progress']['status'], 'searching')
            self.assertEqual(second['progress']['status'], 'queued')
            release.set()
            future.result(8)
        for book, game in [('fanduel', a), ('bet365', b)]:
            report = self.lab.report(book, game['id'])
            self.assertEqual(report['progress']['outcome'], 'ready', report)
            self.assertEqual(report['run']['gameId'], game['id'])
            self.assertFalse(report['stale'])
        self.assertEqual(len(calls), 2)

    def test_duplicates_keep_fifo_position_identity_and_deadline(self):
        a, b = self.games
        first = self.lab.select('fanduel', a['id'])
        queued = self.lab.requests[('fanduel', a['id'])]['queuedAt']
        self.lab.select('bet365', b['id'])
        for _ in range(10):
            duplicate = self.lab.select('fanduel', a['id'])
            self.assertEqual(duplicate['requestId'], first['requestId'])
        self.assertEqual(self.lab.requests[('fanduel', a['id'])]['queuedAt'], queued)
        self.lab.maintain()
        self.assertEqual(self.lab.report('fanduel', a['id'])['progress']['outcome'], 'ready')
        self.assertEqual(self.lab.report('bet365', b['id'])['progress']['status'], 'queued')

    def test_expired_request_does_not_lend_its_deadline_to_another_game(self):
        a, b = self.games
        self.lab.select('fanduel', a['id'])
        self.lab.requests[('fanduel', a['id'])]['queuedAt'] = time.monotonic() - 46
        self.lab.select('bet365', b['id'])
        self.lab.maintain()
        self.assertEqual(self.lab.report('fanduel', a['id'])['progress']['status'], 'timed-out')
        self.assertEqual(self.lab.report('bet365', b['id'])['progress']['status'], 'queued')
        self.lab.maintain()
        self.assertEqual(self.lab.report('bet365', b['id'])['progress']['outcome'], 'ready')

    def test_capacity_rejects_extra_work_without_dropping_existing_jobs(self):
        self.lab.max_pending = 2
        a, b = self.games
        self.lab.select('fanduel', a['id'])
        self.lab.select('fanduel', b['id'])
        with self.assertRaisesRegex(RuntimeError, 'busy'):
            self.lab.select('bet365', a['id'])
        self.lab.maintain()
        self.lab.maintain()
        self.assertTrue(self.lab.report('fanduel', a['id'])['run'])
        self.assertTrue(self.lab.report('fanduel', b['id'])['run'])
        self.assertFalse(self.lab.report('bet365', a['id'])['run'])

    def test_guard_failure_is_terminal_and_does_not_strand_next_viewer(self):
        a,b=self.games
        self.lab.select('fanduel',a['id']);self.lab.select('bet365',b['id'])
        self.lab.guard=lambda:(_ for _ in ()).throw(RuntimeError('fixture health read failed'))
        self.lab.maintain()
        self.assertEqual(self.lab.report('fanduel',a['id'])['progress']['status'],'failed')
        self.lab.guard=lambda:None
        self.lab.maintain()
        self.assertEqual(self.lab.report('bet365',b['id'])['progress']['outcome'],'ready')

    def test_settings_change_discards_old_work_and_requeues_only_that_book(self):
        original = selected_game_worker.solve
        first = True

        def changed(rows, settings, node, remaining, cancel):
            nonlocal first
            if first:
                first = False
                self.lab.save('fanduel', {'returnGoal': 250})
                self.assertTrue(cancel())
                # A late, uncancellable result still must not publish.
                return original(rows, settings, node, remaining, lambda: False)
            return original(rows, settings, node, remaining, cancel)

        a, b = self.games
        self.lab.select('fanduel', a['id'])
        other = self.lab.select('bet365', b['id'])
        with patch('selected_game_worker.solve', side_effect=changed):
            self.lab.maintain()
            self.assertIsNone(self.lab.report('fanduel', a['id'])['run'])
            self.assertEqual(self.lab.report('bet365', b['id'])['progress']['requestId'], other['requestId'])
            self.lab.maintain()
            self.lab.maintain()
        self.assertEqual(self.lab.report('fanduel', a['id'])['run']['settings']['returnGoal'], 250)
        self.assertEqual(self.lab.report('bet365', b['id'])['run']['settings']['returnGoal'], 200)

    def test_shutdown_cancels_publication_and_does_not_start_queued_work(self):
        original = selected_game_worker.solve

        def stopped(rows, settings, node, remaining, cancel):
            self.lab.stop()
            self.assertTrue(cancel())
            return original(rows, settings, node, remaining, lambda: False)

        a, b = self.games
        self.lab.select('fanduel', a['id'])
        self.lab.select('bet365', b['id'])
        with patch('selected_game_worker.solve', side_effect=stopped):
            self.lab.maintain()
        self.assertFalse(self.lab.due())
        self.assertIsNone(self.lab.report('fanduel', a['id'])['run'])
        self.assertIsNone(self.lab.report('bet365', b['id'])['run'])
        with self.assertRaisesRegex(RuntimeError, 'shutting down'):
            self.lab.select('fanduel', a['id'])

    def test_one_failed_game_cannot_poison_another_view(self):
        first, second = self.games
        first['status'] = 2
        self.lab.select('fanduel', first['id'])
        self.lab.select('bet365', second['id'])
        self.lab.maintain()
        self.lab.maintain()
        failed = self.lab.report('fanduel', first['id'])
        ready = self.lab.report('bet365', second['id'])
        self.assertEqual(failed['progress']['status'], 'failed')
        self.assertIn('pregame', failed['error'])
        self.assertEqual(ready['progress']['outcome'], 'ready')
        self.assertIsNone(ready['error'])


if __name__ == '__main__':
    unittest.main()
