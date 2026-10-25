from datetime import datetime,timedelta
from pathlib import Path
import copy
import http.client
import json
import tempfile
import threading
import unittest
from unittest.mock import Mock,patch
import uuid

from historical_bets import JournalStore,historical_snapshot,TORONTO
from betlog import BetChecker

DAY=(datetime.now(TORONTO).date()-timedelta(days=1)).isoformat()

def request(**changes):
    return {'requestId':str(uuid.uuid4()),'placedOn':DAY,'book':'fanduel','stake':25,'boostPercent':70,
        'quotedAmerican':1778,'result':'won','returned':780,'legs':[{'book':'fanduel','gameId':'0022600088',
        'playerId':'202695','name':'Kawhi Leonard','gameLabel':'CHI @ TOR','startsAt':DAY+'T19:30:00-04:00',
        'metric':'PTS','threshold':20}],**changes}


class HistoricalTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.store=JournalStore(Path(self.temp.name)/'bets.sqlite3')
    def tearDown(self):self.temp.cleanup()
    def test_reported_return_is_preserved_separately_from_quoted_return(self):
        b=self.store.import_historical(request())
        self.assertEqual(b['potentialReturn'],780.65)
        self.assertEqual((b['settlement']['status'],b['settlement']['returned'],b['settlement']['profit']),('won',780,755))
        self.assertEqual(b['placedOn'],DAY);self.assertEqual(b['placementPrecision'],'day')
        self.assertNotEqual(b['createdAt'][:10],DAY)
        self.assertIsNone(b['legs'][0]['american']);self.assertEqual(b['legs'][0]['priceSource'],'unknown')
        self.assertEqual(b['settlement']['legs'][0]['status'],'unverified');self.assertIsNone(b['settlement']['legs'][0]['actual'])
    def test_import_is_idempotent_and_audited_and_not_a_forecast(self):
        data=request();first=self.store.import_historical(data)
        self.assertEqual(self.store.import_historical(data)['id'],first['id']);self.assertEqual(len(self.store.list()),1)
        with self.store.connect() as db:
            events=[r['kind'] for r in db.execute('SELECT * FROM bet_events')]
            self.assertEqual(events,['historical_import','manual_settlement'])
            tables=[r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
            self.assertNotIn('forecasts',tables)
        with self.assertRaises(ValueError):self.store.import_historical({**data,'returned':790})
    def test_bad_dates_quotes_and_duplicate_contracts_rejected(self):
        for changes in ({'placedOn':'not-a-date'},{'placedOn':'2999-01-01'},{'quotedAmerican':''},{'quotedAmerican':90},{'stake':25.001},{'returned':None},{'book':'other'}):
            with self.subTest(changes=changes),self.assertRaises(ValueError):historical_snapshot(request(**changes))
        d=request();d['legs']*=2
        with self.assertRaises(ValueError):historical_snapshot(d)
        d=request();d['legs'][0]['startsAt']='2999-01-01T00:00:00Z'
        with self.assertRaises(ValueError):historical_snapshot(d)
    def test_backdated_order_and_manual_settlement_survive_restart(self):
        older=self.store.import_historical(request(placedOn=(datetime.now(TORONTO).date()-timedelta(days=2)).isoformat()))
        yesterday=self.store.import_historical(request())
        restored=JournalStore(self.store.path)
        self.assertEqual([b['id'] for b in restored.list()],[yesterday['id'],older['id']])
        loader=Mock();BetChecker(restored,loader).run(True);loader.assert_not_called()
        self.assertEqual(restored.list()[0]['settlement']['returned'],780)
    def test_pending_import_can_be_graded_automatically(self):
        b=self.store.import_historical(request(result='pending',returned=None))
        self.assertFalse(b['settlement']['manual']);self.assertEqual(b['settlement']['status'],'pending')
        game={'id':'0022600088','status':3,'players':{'202695':{'played':True,'statistics':{'points':24}}}}
        BetChecker(self.store,lambda *_:game).run(True)
        self.assertEqual(self.store.list()[0]['settlement']['status'],'won')
        self.assertEqual(self.store.list()[0]['settlement']['returned'],780.65)
    def test_import_route_does_not_change_live_logging_contract(self):
        import server
        checker=Mock();checker.status.return_value={'running':False}
        with patch.object(server,'BET_STORE',self.store),patch.object(server,'BET_CHECKER',checker):
            class QuietHandler(server.Handler):
                def log_message(self,*args):pass
            webserver=server.ThreadingHTTPServer(('127.0.0.1',0),QuietHandler);thread=threading.Thread(target=webserver.serve_forever,daemon=True);thread.start()
            try:
                client=http.client.HTTPConnection('127.0.0.1',webserver.server_port)
                data=request();client.request('POST','/api/bets/import',json.dumps(data),{'Content-Type':'application/json'})
                response=client.getresponse();body=json.loads(response.read());self.assertEqual(response.status,201)
                self.assertEqual(body['bet']['placedOn'],DAY);client.close()
                client=http.client.HTTPConnection('127.0.0.1',webserver.server_port)
                client.request('POST','/api/bets',json.dumps(data),{'Content-Type':'application/json'})
                response=client.getresponse();response.read();self.assertEqual(response.status,400);client.close()
            finally:webserver.shutdown();webserver.server_close();thread.join()
