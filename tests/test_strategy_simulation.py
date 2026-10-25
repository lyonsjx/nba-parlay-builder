import json, math, sqlite3, tempfile, unittest
from pathlib import Path
from strategy_simulation import (ROOT, audit, authorization, connect, drawdown, evaluate, evaluation_allowed,
                                 exact_quote, final_games, generate, grade, sha, summarize)

def leg(**extra):
    return {'id':'one','book':'fanduel','gameId':'0022400100','playerId':'101','metric':'PTS','threshold':10,'american':-200,'decimal':1.5,'startsAt':'2025-01-03T23:00:00Z','checkedAt':'2025-01-03T18:00:00Z',**extra}
def record(**extra):
    return {'caseId':'case','policyId':'flex-balanced','slate':'2025-01-03','book':'fanduel','gameId':'0022400100','informationCutoff':'2025-01-03T18:00:00Z','selected':[leg()],'stake':25,'boost':0,'estimatedProbability':.8,'hypotheticalPayout':200,'legCount':1,'thresholdSearchProven':True,'actualQuote':None,'outcomeStatus':'graded','completeTicketOutcome':1,**extra}
def box(value=12,played=True):
    return {'id':'0022400100','status':3,'players':{'101':{'played':played,'statistics':{'points':value}}}}

class StrategySimulationTests(unittest.TestCase):
    def test_reserved_labels_never_accessed(self):
        class Forbidden(dict):
            def get(self,*a):raise AssertionError('Reserved outcome accessed')
        r=record(slate='2026-10-24',informationCutoff='2026-10-24T18:00:00Z',selected=[leg(startsAt='2026-10-24T23:00:00Z')])
        self.assertEqual(grade(r,Forbidden())['outcomeStatus'],'withheld-reserved-period')
        self.assertEqual(final_games('/does/not/exist',[r]),({},[]))

    def test_exact_user_release_is_evaluation_only(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'approval.json';p.write_text(json.dumps({'scope':'strategy-simulation-only','permission':'outcome-evaluation-only','authority':'explicit-user-request','evidence':'Synthetic unit fixture, not a real release','from':'2026-10-22','through':'2026-10-24'}))
            a=authorization(p);r=record(slate='2026-10-24',informationCutoff='2026-10-24T18:00:00Z',selected=[leg(startsAt='2026-10-24T23:00:00Z')]);self.assertTrue(evaluation_allowed(r,a))
            self.assertFalse(evaluation_allowed({**r,'slate':'2026-10-25'},a));self.assertIsNone(authorization())
            v=json.loads(p.read_text());v['permission']='train';p.write_text(json.dumps(v))
            with self.assertRaisesRegex(ValueError,'evaluation-only'):authorization(p)

    def test_date_aliasing_scope_and_postgame_decision_cannot_bypass_gate(self):
        for r in [record(informationCutoff='2026-10-24T18:00:00Z'),record(selected=[leg(startsAt='2026-10-24T23:00:00Z')]),record(informationCutoff='2025-01-04T00:00:00Z'),record(selected=[leg(gameId='0022409999')]),record(selected=[leg(book='bet365')])]:self.assertFalse(evaluation_allowed(r))

    def test_final_count_including_exact_threshold(self):
        self.assertEqual(grade(record(),{'0022400100':box(10)})['completeTicketOutcome'],1)
        self.assertEqual(grade(record(),{'0022400100':box(9)})['completeTicketOutcome'],0)
        self.assertEqual(grade(record(),{'0022400100':box(9)})['legsHit'],0)

    def test_missing_DNP_conflicting_or_incomplete_finals_not_losses(self):
        for games in [{},{'0022400100':box(0,False)},{'0022400100':{**box(),'_conflict':True}},{'0022400100':{**box(),'status':2}},{'0022400100':box(None)},{'0022400100':box(True)},{'0022400100':box(-1)},{'0022400100':box(2.5)}]:
            r=grade(record(),games);self.assertIsNone(r['completeTicketOutcome']);self.assertEqual(r['outcomeStatus'],'ungradable')

    def test_all_selected_players_required_for_conditional_ticket_grade(self):
        r=record(selected=[leg(),leg(id='two',playerId='102')]);self.assertEqual(grade(r,{'0022400100':box(0)})['outcomeStatus'],'ungradable')

    def test_no_selection_has_no_loss(self):
        r=grade(record(selected=[]),{});self.assertEqual(r['outcomeStatus'],'no-ticket');self.assertIsNone(r['completeTicketOutcome'])

    def test_database_label_boundary_read_only_and_no_cash_records(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'s.db'
            with sqlite3.connect(p) as db:
                db.executescript("create table final_games(game_id text,payload text);insert into final_games values ('a','{}');create table bets(payload text);insert into bets values ('{}');")
            db.close()
            with connect(p) as db:
                self.assertEqual(db.execute('select game_id from final_games').fetchone()[0],'a')
                for sql in ('select payload from final_games','select payload from bets','delete from final_games'):
                    with self.assertRaises(sqlite3.DatabaseError):db.execute(sql)
            with connect(p,labels=True) as db:self.assertEqual(db.execute('select payload from final_games').fetchone()[0],'{}')

    def test_quote_exact_time_contract_price_and_terms(self):
        q={'id':'quote','pricingComparable':True,'book':'fanduel','legs':[leg()],'terms':{'funding':'cash','stake':25,'boost':0},'observedAt':'2025-01-03T18:00:00Z','actualPreBoostDecimal':8}
        self.assertEqual(exact_quote(record(),[q])['quotedReturn'],200)
        for change in [{'book':'bet365'},{'legs':[leg(threshold=15)]},{'observedAt':'2025-01-03T18:01:00Z'},{'observedAt':'2025-01-03T17:44:59Z'},{'terms':{'funding':'cash','stake':25,'boost':30}},{'legs':[leg(american=-210)]},{'actualPreBoostDecimal':None}]:self.assertIsNone(exact_quote(record(),[{**q,**change}]))
        self.assertFalse(exact_quote(record(),[q])['executionVerified'])

    def test_drawdown_synthetic_scenario_and_slate_aggregation(self):
        a=record(slate='2025-01-01',hypotheticalPayout=200);b=record(slate='2025-01-02',completeTicketOutcome=0);c=record(slate='2025-01-02',completeTicketOutcome=0)
        r=drawdown([a,b,c]);self.assertEqual(r['net'],125);self.assertEqual(r['maximumDrawdown'],50);self.assertEqual(r['virtualStake'],75);self.assertEqual(r['maximumSlateExposure'],50);self.assertEqual(len(r['series']),2);self.assertFalse(r['actualWagers'])

    def test_unknown_outcomes_or_prices_prevent_whole_horizon_drawdown(self):
        for r in [record(completeTicketOutcome=None),record(hypotheticalPayout=None)]:self.assertIsNone(drawdown([r])['maximumDrawdown'])
        self.assertEqual(drawdown([])['status'],'no-tickets')

    def test_calibration_and_overlap_intervals(self):
        rows=[]
        for n in range(8):
            for policy in ('flex-balanced','fixed-six'):
                rows.append(record(caseId=str(n),policyId=policy,slate='2025-01-'+str(n+1).zfill(2),completeTicketOutcome=n%2,estimatedProbability=.8))
        s=summarize(rows);p=s['policies'][0]
        self.assertEqual(p['accuracy']['n'],8);self.assertAlmostEqual(p['accuracy']['brier'],.34)
        self.assertEqual(p['hitRateInterval']['dateGroups'],8);self.assertIsNotNone(p['hitRateInterval']['lower']);self.assertEqual(p['strictOverlapInterval']['dateGroups'],1);self.assertIsNone(p['strictOverlapInterval']['lower'])
        self.assertEqual(s['pairedComparisons'][0]['bothGradable'],8);self.assertFalse(s['profitabilityEstablished'])

    def test_sparse_dates_and_failed_selections_remain_visible(self):
        rows=[record(),record(caseId='no',selected=[],completeTicketOutcome=None,outcomeStatus='no-ticket')]
        p=summarize(rows)['policies'][0];self.assertEqual(p['inputCases'],2);self.assertEqual(p['noTicket'],1);self.assertEqual(p['accuracy']['n'],1);self.assertIsNone(p['hitRateInterval']['lower'])

    def test_complete_synthetic_pipeline_uses_final_labels_only_after_selection_lock(self):
        # This is explicitly synthetic pre-reservation data, not released real outcomes.
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);snapshot=root/'snapshot';out=root/'output';snapshot.mkdir();out.mkdir()
            rows={};features={}
            for i in range(9):
                l=leg(id='p'+str(i),playerId=str(100+i),recommendation={'status':'ready','eligible':True,'asOfDate':'2025-01-03','estimatedHit':80,'lower':60,'current':{'n':2,'hits':2},'prior':{'n':40,'hits':32},'priorGames':20,'effectiveGames':22},gameStatus=1)
                rows[str(i)]=l;features[str(i)]={'valid':True,'earlier':[{'date':'2025-01-02'}],'provenance':[{'fetchedAt':'2025-01-03T17:00:00Z'}]}
            game={'id':'0022400100','status':3,'players':{str(100+i):{'played':True,'statistics':{'points':20}} for i in range(9)}}
            for name in ('shadow_forecasts.sqlite3','exact_shadow.sqlite3'):
                with sqlite3.connect(snapshot/name) as db:
                    db.execute('create table final_games(game_id text,checked_at text,payload text)');db.execute('insert into final_games values (?,?,?)',('0022400100','2025-01-04T03:00:00Z',json.dumps(game)))
                    if name.startswith('shadow'):
                        db.execute('create table contexts(id text,created_at text,payload text)');db.execute('insert into contexts values (?,?,?)',('synthetic','2025-01-03T18:00:00Z',json.dumps({'book':'fanduel','slate':'2025-01-03','rows':rows,'features':features})))
                db.close()
            with sqlite3.connect(snapshot/'sgp_pricing_research.sqlite3') as db:db.executescript('create table pricing_observations(id text,payload text);create table pricing_samples(id text,active int,comparable int);')
            db.close()
            hashes={p.name:{'sha256':sha(p)} for p in snapshot.iterdir()}
            (snapshot/'OFFHOST-VERIFIED.json').write_text(json.dumps({'status':'VERIFIED','generation':'synthetic','createdAt':'2025-01-04T04:00:00Z','verifiedAt':'2025-01-04T04:00:01Z','databases':hashes}))
            (out/'protocol.json').write_bytes((ROOT/'reports/strategy-simulation/protocol.json').read_bytes())
            cases,meta=audit(snapshot,out);self.assertFalse(meta['outcomePayloadsRead']);generate(cases,out)
            locked=(out/'selections.json').read_bytes();result=evaluate(snapshot,out)
            self.assertGreater(result['scoredTickets'],0);self.assertGreater(result['outcomePayloadsRead'],0)
            self.assertEqual((out/'selections.json').read_bytes(),locked)
            self.assertTrue(all(sha(snapshot/name)==v['sha256'] for name,v in hashes.items()))
            self.assertFalse(result['profitabilityEstablished']);self.assertFalse(result['productionChanges'])

if __name__=='__main__':unittest.main()
