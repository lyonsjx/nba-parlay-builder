import copy
import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
import uuid

from betlog import BetStore, BetChecker, ticket_snapshot, normalize_final_box, grade_leg, grade_ticket

GAME='0022501116'
NOW='2026-10-21T23:00:00+00:00'

def leg(**changes):
    return {'id':GAME+':1629029:PTS:10','gameId':GAME,'playerId':'1629029','name':'Luka Dončić',
            'gameLabel':'LAL @ OKC','startsAt':'2026-04-03T01:30:00Z','metric':'PTS','threshold':10,
            'american':200,'book':'fanduel',**changes}

def draft(**changes):
    return {'requestId':str(uuid.uuid4()),'stake':20,'boostPercent':25,'quotedAmerican':'+400','legs':[leg()],**changes}

def final_game(game_id=GAME, **statistics):
    stats={'points':10,'reboundsTotal':4,'assists':7,'threePointersMade':1,'steals':0,'blocks':1,'turnovers':2,**statistics}
    return {'id':game_id,'status':3,'statusText':'Final','players':{'1629029':{'played':True,'statistics':stats}}}

class TicketTests(unittest.TestCase):
    def test_quote_and_boost_snapshot_uses_profit_once(self):
        _,ticket=ticket_snapshot(draft())
        self.assertEqual(ticket['baseDecimal'],5)
        self.assertEqual(ticket['decimal'],6)
        self.assertEqual(ticket['potentialReturn'],120)
        self.assertEqual(ticket['priceSource'],'quote')

    def test_seven_leg_boosted_quote_and_eight_leg_cap(self):
        selections=[leg(playerId=str(100+i),name='Player '+str(i)) for i in range(8)]
        _,ticket=ticket_snapshot(draft(stake=25,boostPercent=70,quotedAmerican='+1778',legs=selections[:7]))
        self.assertEqual(len(ticket['legs']),7)
        self.assertEqual(ticket['potentialReturn'],780.65)
        _,eight=ticket_snapshot(draft(legs=selections))
        self.assertEqual(len(eight['legs']),8)
        with self.assertRaisesRegex(ValueError,'eight'):
            ticket_snapshot(draft(legs=selections+[leg(playerId='200',name='Ninth player')]))

    def test_no_quote_keeps_price_basis_and_full_precision(self):
        _,ticket=ticket_snapshot(draft(quotedAmerican='',boostPercent=0,legs=[leg(american=-110),leg(playerId='203110',name='Draymond Green',metric='AST',threshold=4,american=-110)]))
        self.assertEqual(ticket['priceSource'],'estimate')
        self.assertAlmostEqual(ticket['decimal'],(21/11)**2)
        self.assertEqual(ticket['potentialReturn'],72.89)
        _,separate=ticket_snapshot(draft(quotedAmerican='',legs=[leg(),leg(gameId='0022501117')]))
        self.assertEqual(separate['priceSource'],'independent')

    def test_invalid_money_or_selection_is_rejected(self):
        for change in [{'stake':0},{'stake':'NaN'},{'stake':20.001},{'boostPercent':-1},{'boostPercent':'Infinity'},{'legs':[]},{'quotedAmerican':'+90'}]:
            with self.subTest(change=change), self.assertRaises(ValueError):ticket_snapshot(draft(**change))
        for change in [{'gameId':'bad'},{'playerId':'not an id'},{'metric':'MIN'},{'threshold':11},{'threshold':True},{'startsAt':'2026-04-03'},{'american':None},{'book':'other'}]:
            with self.subTest(change=change), self.assertRaises(ValueError):ticket_snapshot(draft(legs=[leg(**change)]))
        with self.assertRaises(ValueError):ticket_snapshot(draft(legs=[leg(),leg(threshold=15)]))

    def test_all_categories_use_inclusive_final_totals(self):
        actuals={'PTS':10,'REB':4,'AST':7,'FG3M':1,'STL':0,'BLK':1,'TOV':2,'PRA':21,'PR':14,'PA':17,'RA':11}
        for metric,actual in actuals.items():
            with self.subTest(metric=metric):
                result=grade_leg(leg(metric=metric,threshold=max(1,actual)),final_game(),NOW)
                self.assertEqual(result['actual'],actual)
                self.assertEqual(result['status'],'won' if actual else 'lost')

    def test_live_totals_are_not_settled(self):
        result=grade_leg(leg(),{**final_game(),'status':2,'statusText':'Q4'},NOW)
        self.assertEqual(result['status'],'pending')
        self.assertIsNone(result['actual'])

    def test_missing_players_dnp_and_incomplete_stats_require_review(self):
        variants=[{**final_game(),'players':{}},final_game(),final_game()]
        variants[1]['players']['1629029']['played']=False
        variants[2]['players']['1629029']['statistics']['points']=None
        for game in variants:
            self.assertEqual(grade_leg(leg(),game,NOW)['status'],'review')
        with self.assertRaises(ValueError):grade_leg(leg(),final_game('0022501117'),NOW)

    def test_game_unavailable_and_future_games_stay_pending(self):
        self.assertIn('unavailable',grade_leg(leg(),None,NOW)['reason'])
        self.assertIn('not started',grade_leg(leg(startsAt='2030-01-01T00:00:00Z'),None,NOW)['reason'])

    def test_all_games_must_finish_before_ticket_is_graded(self):
        _,ticket=ticket_snapshot(draft(legs=[leg(threshold=15),leg(gameId='0022501117')]))
        self.assertEqual(grade_ticket(ticket,{GAME:final_game()},NOW)['status'],'pending')
        result=grade_ticket(ticket,{GAME:final_game(),'0022501117':final_game('0022501117')},NOW)
        self.assertEqual(result['status'],'lost')
        self.assertEqual(result['returned'],0)
        self.assertEqual(result['profit'],-20)

    def test_wins_use_saved_ticket_price_and_missing_data_does_not_lose(self):
        _,ticket=ticket_snapshot(draft())
        result=grade_ticket(ticket,{GAME:final_game()},NOW)
        self.assertEqual((result['status'],result['returned'],result['profit']),('won',120,100))
        no_player={**final_game(),'players':{}}
        self.assertEqual(grade_ticket(ticket,{GAME:no_player},NOW)['status'],'review')

    def test_final_box_score_requires_both_teams_and_matching_game(self):
        summary={'boxScoreSummary':{'gameId':GAME,'gameStatus':3,'gameStatusText':'Final/OT'}}
        player={'personId':1629029,'comment':'','statistics':{'minutes':'0:01','points':0}}
        box={'boxScoreTraditional':{'gameId':GAME,'homeTeam':{'players':[player]},'awayTeam':{'players':[{'personId':1,'comment':'DNP - Coach decision','statistics':{'minutes':'','points':0}}]}}}
        game=normalize_final_box(summary,box)
        self.assertTrue(game['players']['1629029']['played'])
        self.assertFalse(game['players']['1']['played'])
        with self.assertRaises(ValueError):normalize_final_box(summary,{})
        wrong=copy.deepcopy(box);wrong['boxScoreTraditional']['gameId']='0022501117'
        with self.assertRaises(ValueError):normalize_final_box(summary,wrong)
        self.assertEqual(normalize_final_box({'boxScoreSummary':{'gameId':GAME,'gameStatus':2}})['status'],2)

class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/'bets.sqlite3'
        self.store=BetStore(self.path)
    def tearDown(self):self.temp.cleanup()

    def test_durable_idempotent_snapshots_and_audit_history(self):
        request=draft()
        first=self.store.create(request)
        self.assertEqual(self.store.create(request)['id'],first['id'])
        request['stake']=25
        with self.assertRaises(ValueError):self.store.create(request)
        reloaded=BetStore(self.path).list()
        self.assertEqual(len(reloaded),1)
        self.assertEqual(reloaded[0]['stake'],20)
        with self.store.connect() as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM bet_events').fetchone()[0],1)

    def test_automatic_grades_leave_original_prices_unchanged_and_can_correct(self):
        ticket=self.store.create(draft())
        self.store.save_result(ticket['id'],grade_ticket(ticket,{GAME:final_game()},NOW))
        saved=self.store.list()[0]
        self.assertEqual(saved['settlement']['status'],'won')
        self.assertEqual(saved['decimal'],ticket['decimal'])
        self.store.save_result(ticket['id'],grade_ticket(ticket,{GAME:final_game(points=9)},NOW))
        self.assertEqual(self.store.list()[0]['settlement']['status'],'lost')

    def test_manual_bookmaker_results_are_not_overwritten(self):
        ticket=self.store.create(draft())
        self.store.settle_manually(ticket['id'],{'status':'void'})
        self.store.save_result(ticket['id'],grade_ticket(ticket,{GAME:final_game()},NOW))
        saved=self.store.list()[0]['settlement']
        self.assertEqual((saved['status'],saved['returned'],saved['profit']),('void',20,0))
        self.store.settle_manually(ticket['id'],{'status':'won','returned':135})
        self.assertEqual(self.store.list()[0]['settlement']['profit'],115)
        self.store.settle_manually(ticket['id'],{'status':'auto'})
        self.assertFalse(self.store.list()[0]['settlement']['manual'])

    def test_archive_is_reversible_and_skips_auto_checks(self):
        ticket=self.store.create(draft())
        self.store.archive(ticket['id'],True)
        loader=Mock(return_value=final_game())
        BetChecker(self.store,loader).run(True)
        loader.assert_not_called()
        self.store.archive(ticket['id'],False)
        BetChecker(self.store,loader).run(True)
        self.assertEqual(self.store.list()[0]['settlement']['status'],'won')

    def test_resuming_old_manual_ticket_restarts_automatic_grading(self):
        ticket=self.store.create(draft())
        self.store.save_result(ticket['id'],grade_ticket(ticket,{GAME:final_game()},NOW))
        self.store.settle_manually(ticket['id'],{'status':'void'})
        with self.store.connect() as db:
            db.execute('UPDATE bets SET created_at=? WHERE id=?',('2020-01-01T00:00:00Z',ticket['id']))
        self.store.settle_manually(ticket['id'],{'status':'auto'})
        BetChecker(self.store,Mock(return_value=final_game())).run(True)
        self.assertEqual(self.store.list()[0]['settlement']['status'],'won')

    def test_checker_deduplicates_games_and_resumes_pending_tickets(self):
        self.store.create(draft())
        self.store.create(draft(legs=[leg(metric='AST',threshold=4)]))
        loader=Mock(return_value=final_game())
        checker=BetChecker(BetStore(self.path),loader)
        checker.run()
        self.assertEqual(loader.call_count,1)
        self.assertTrue(all(b['settlement']['status']=='won' for b in self.store.list()))
        checker.run()
        self.assertEqual(loader.call_count,1)
        self.assertFalse(checker.status()['running'])

    def test_empty_or_future_log_never_calls_the_nba(self):
        loader=Mock()
        checker=BetChecker(self.store,loader)
        checker.run()
        self.store.create(draft(legs=[leg(startsAt='2030-01-01T00:00:00Z')]))
        checker.run(True)
        loader.assert_not_called()

    def test_failed_provider_preserves_pending_without_fabricated_stats(self):
        self.store.create(draft())
        checker=BetChecker(self.store,Mock(side_effect=RuntimeError('offline')))
        checker.run()
        result=self.store.list()[0]['settlement']
        self.assertEqual(result['status'],'pending')
        self.assertIsNone(result['returned'])
        self.assertIsNone(result['legs'][0]['actual'])
        self.assertEqual(checker.status()['unavailableGames'],1)

class ApiTests(unittest.TestCase):
    def setUp(self):
        import server
        self.temp=tempfile.TemporaryDirectory()
        self.store=BetStore(Path(self.temp.name)/'test.sqlite3')
        self.checker=Mock();self.checker.status.return_value={'running':False}
        self.patches=[patch.object(server,'BET_STORE',self.store),patch.object(server,'BET_CHECKER',self.checker)]
        for item in self.patches:item.start()
        class QuietHandler(server.Handler):
            def log_message(self,*args):pass
        self.http=server.ThreadingHTTPServer(('127.0.0.1',0),QuietHandler)
        self.thread=threading.Thread(target=self.http.serve_forever,daemon=True);self.thread.start()
    def tearDown(self):
        self.http.shutdown();self.http.server_close();self.thread.join()
        for item in self.patches:item.stop()
        self.temp.cleanup()
    def request(self,path,body=None,origin=None,content_type='application/json'):
        client=http.client.HTTPConnection('127.0.0.1',self.http.server_port)
        headers={'Content-Type':content_type}
        if origin:headers['Origin']=origin
        client.request('GET' if body is None else 'POST',path,None if body is None else json.dumps(body),headers)
        response=client.getresponse();data=json.loads(response.read());client.close()
        return response.status,data
    def test_log_list_archive_restore_and_settlement_api(self):
        status,data=self.request('/api/bets',draft())
        self.assertEqual(status,201)
        bet_id=data['bet']['id']
        self.assertEqual(len(self.request('/api/bets')[1]['bets']),1)
        self.assertEqual(self.request(f'/api/bets/{bet_id}/settlement',{'status':'lost'})[0],200)
        self.assertEqual(self.request('/api/bets')[1]['bets'][0]['settlement']['profit'],-20)
        self.assertEqual(self.request(f'/api/bets/{bet_id}/archive',{'archived':True})[0],200)
        self.assertTrue(self.request('/api/bets')[1]['bets'][0]['archived'])
        self.assertEqual(self.request('/api/bets/check',{})[0],202)
    def test_mutations_reject_cross_site_and_invalid_payloads(self):
        self.assertEqual(self.request('/api/bets',draft(),origin='https://example.com')[0],403)
        self.assertEqual(self.request('/api/bets',draft(),content_type='text/plain')[0],415)
        self.assertEqual(self.request('/api/bets',draft(stake=-20))[0],400)
        self.assertEqual(self.store.list(),[])
        client=http.client.HTTPConnection('127.0.0.1',self.http.server_port)
        client.request('GET','/api/bets',headers={'Host':'example.com'})
        response=client.getresponse();response.read();client.close()
        self.assertEqual(response.status,403)

if __name__=='__main__':unittest.main()
