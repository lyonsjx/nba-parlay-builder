from playground_audit import before_playground
import unittest,tempfile,sqlite3,json,copy,math,hashlib,uuid,threading
from pathlib import Path
from datetime import datetime,timezone,timedelta
from pricing_dataset import normalize,features,recover_preboost,readiness,POLICY,digest,stamp
from pricing_store import PricingStore
from pricing_archive import PricingArchive,compatibility_rows
from pricing_research import run,chronological
from pricing_models import fit,predict,metrics,grouped_difference
from pricing_shadow import record_prediction,evaluate
NOW='2026-10-25T12:00:00+00:00'
def fixture(book='fanduel',game='0022600001',at=NOW):
    tip=(datetime.fromisoformat(at)+timedelta(hours=4)).isoformat()
    return {'book':book,'american':300,'observedAt':at,'recordedAt':at,'allLegsAccepted':True,'status':'accepted','sourceType':'user-observation','sampleOrigin':'user-selected','quoteBasis':'pre-boost','terms':{'stake':25,'boost':30,'funding':'cash','bonusStakeReturned':False},'legs':[{'book':book,'gameId':game,'playerId':str(100+i),'name':'Synthetic '+str(i),'metric':m,'threshold':t,'american':-200,'decimal':1.5,'checkedAt':at,'startsAt':tip,'team':'AAA' if i<2 else 'BBB','identityStatus':'verified'} for i,(m,t) in enumerate([('PTS',20),('REB',6),('AST',4),('FG3M',2)])]}
class PricingTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.store=PricingStore(self.root/'pricing.sqlite3',clock=lambda:NOW)
    def tearDown(self):self.tmp.cleanup()
    def test_recovery_batch_commits_once_and_failure_rolls_back_all(self):
        with self.store.batch():
            self.store.append(fixture(),'a');self.store.append(fixture('bet365'),'b');self.store.checkpoint('test',2,error=None,more=False)
        self.assertEqual(self.store.report()['counts']['observations'],2);self.assertEqual(self.store.source('test'),2)
        with self.assertRaises(ValueError):
            with self.store.batch():
                self.store.append(fixture(),'c');self.store.checkpoint('test',3,error=None,more=False);raw=fixture();raw['american']=400;self.store.append(raw,'c')
        self.assertEqual(self.store.report()['counts']['observations'],2);self.assertEqual(self.store.source('test'),2)
    def test_canonical_ratio_and_american_decimal(self):
        r=normalize(fixture(),NOW);self.assertTrue(r['trainingEligible']);self.assertAlmostEqual(r['ratio'],4/1.5**4);self.assertAlmostEqual(r['logDiscrepancy'],math.log(4)-4*math.log(1.5));self.assertEqual(r['terms']['boost'],30);self.assertEqual(r['actualPreBoostDecimal'],4)
    def test_performance_monitor_scores_actual_quotes_only(self):
        self.store.append(fixture(),'a');r=self.store.report();self.assertEqual(r['performance']['independence']['n'],1);self.assertEqual(r['performance']['pricingShadow']['n'],0);self.assertEqual(r['shadow']['awaitingActualQuote'],0)
    def test_fanduel_and_bet365_are_separate(self):
        a=self.store.append(fixture(),'a');b=self.store.append(fixture('bet365'),'b');self.assertNotEqual(a['ticketId'],b['ticketId']);self.assertEqual(len(self.store.report()['byBook']),2)
    def test_every_correction_is_immutable_and_parent_inactive(self):
        a=self.store.append(fixture(),'a');raw=fixture();raw.update(american=400,supersedesSourceKey='a');b=self.store.append(raw,'b');rows,_=self.store.rows();self.assertEqual(len(rows),2);self.assertFalse(next(r for r in rows if r['id']==a['id'])['active']);self.assertEqual(b['supersedesSourceKey'],'a');self.assertEqual(self.store.report()['counts']['corrections'],1)
        with self.assertRaises(sqlite3.IntegrityError):
            with self.store.db() as db:db.execute('UPDATE pricing_observations SET book="bet365"')
    def test_multiple_corrections_same_time_and_reverted_price(self):
        self.store.append(fixture(),'a')
        for key,parent,odds in [('b','a',400),('c','b',500),('d','c',300)]:
            raw=fixture();raw.update(american=odds,supersedesSourceKey=parent);self.store.append(raw,key)
        rows,_=self.store.rows();active=[r for r in rows if r['active']];self.assertEqual(len(active),1);self.assertEqual(active[0]['sourceKey'],'d');self.assertTrue(active[0]['trainingEligible'])
    def test_idempotency_and_changed_request_rejection(self):
        a=self.store.append(fixture(),'a');self.assertEqual(self.store.append(fixture(),'a')['id'],a['id']);raw=fixture();raw['american']=500
        with self.assertRaises(ValueError):self.store.append(raw,'a')
    def test_correction_cannot_cross_book_or_contracts(self):
        self.store.append(fixture(),'a');raw=fixture('bet365');raw['supersedesSourceKey']='a'
        with self.assertRaises(ValueError):self.store.append(raw,'b')
    def test_late_parent_recovery(self):
        raw=fixture();raw.update(american=500,supersedesSourceKey='parent');self.store.append(raw,'child');self.assertEqual(self.store.report()['counts']['trainable'],0);self.store.append(fixture(),'parent');rows,_=self.store.rows();self.assertEqual(sum(r['active'] and r['trainingEligible'] for r in rows),1)
    def test_duplicate_source_references_not_independent(self):
        self.store.append(fixture(),'a');self.store.append(fixture(),'b');r=self.store.report();self.assertEqual(r['counts']['observations'],2);self.assertEqual(r['counts']['comparisons'],1);self.assertEqual(r['readiness']['games'],1)
    def test_conflicting_same_timestamp_not_training_evidence(self):
        self.store.append(fixture(),'a');r=fixture();r['american']=500;self.store.append(r,'b');self.assertEqual(self.store.report()['counts']['trainable'],0);self.assertTrue(all(x['referenceConflict'] for x in self.store.rows()[0]))
    def test_missing_stale_future_individual_prices_are_preserved(self):
        for key,value in [('checkedAt',None),('checkedAt','2026-10-25T11:00:00+00:00'),('checkedAt','2026-10-25T12:01:00+00:00'),('decimal',0),('offerUnavailable',True)]:
            raw=fixture();raw['legs'][0][key]=value;r=normalize(raw,NOW);self.assertFalse(r['pricingComparable'],(key,value));self.assertIsNotNone(r['actualPreBoostDecimal'])
    def test_rejected_or_unconfirmed_quote_is_not_numerical_ground_truth(self):
        raw=fixture();raw.update(status='rejected',allLegsAccepted=False);r=normalize(raw,NOW);self.assertIsNone(r['actualPreBoostDecimal']);self.assertIsNone(r['ratio']);self.assertIsNotNone(r['originalQuotedDecimal']);self.assertFalse(r['validQuote'])
    def test_unknown_identity_prevents_training_but_not_comparison(self):
        raw=fixture();raw['legs'][0].pop('identityStatus');r=normalize(raw,NOW);self.assertTrue(r['pricingComparable']);self.assertFalse(r['trainingEligible']);self.assertIsNone(r['features']['uniqueTeams'])
    def test_duplicate_contracts_flagged(self):
        raw=fixture();raw['legs'][1]=copy.deepcopy(raw['legs'][0]);r=normalize(raw,NOW);self.assertFalse(r['trainingEligible'])
    def test_invalid_odds_mixed_game_book_or_unknown_metric(self):
        for key,value in [('american',20),('american',float('nan'))]:
            raw=fixture();raw[key]=value;self.assertFalse(normalize(raw,NOW)['validQuote'])
        for key,value in [('gameId','0022600002'),('book','bet365'),('metric','MONEY')]:
            raw=fixture();raw['legs'][0][key]=value;self.assertFalse(normalize(raw,NOW)['validQuote'])
    def test_nonpregame_actual_is_preserved_and_not_trainable(self):
        raw=fixture();raw['legs']=[{**l,'startsAt':'2026-10-25T11:00:00+00:00'} for l in raw['legs']];r=normalize(raw,NOW);self.assertEqual(r['actualPreBoostDecimal'],4);self.assertFalse(r['trainingEligible']);self.assertIn('not-pregame',r['issues'])
    def test_boost_preboost_and_verified_inverse_with_cap(self):
        self.assertEqual(recover_preboost(4,{},'pre-boost',False),(4,'original-pre-boost'))
        for cap in (None,10):
            terms={'stake':25,'boost':30,'funding':'cash','bonusCap':cap};boosted=4+min(75*.3,cap if cap is not None else 1e9)/25
            self.assertAlmostEqual(recover_preboost(boosted,terms,'post-boost',True)[0],4)
        with self.assertRaises(ValueError):recover_preboost(4,{},'post-boost',False)
    def test_bonus_preboost_supported_postboost_inverse_deferred(self):
        r=fixture();r['terms']['funding']='bonus';self.assertTrue(normalize(r,NOW)['trainingEligible']);r['quoteBasis']='post-boost';r['promotionTermsConfirmed']=True;self.assertFalse(normalize(r,NOW)['validQuote'])
    def test_no_outcomes_or_future_model_evidence_in_features(self):
        raw=fixture();a=normalize(raw,NOW);raw.update(settlement='won',actualMinutes=48,finalScore=150);raw['legs'][0]['recommendation']={'effectiveGames':100,'asOfDate':'2026-10-26'};raw['context']={'capturedAt':'2026-10-26T00:00:00+00:00','coverageComplete':True};b=normalize(raw,NOW);self.assertEqual(a['features'],b['features']);self.assertNotIn('settlement',b)
    def test_same_player_pairs_and_logical_redundancy(self):
        raw=fixture();raw['legs'][3].update(playerId='100',threshold=8);r=normalize(raw,NOW);self.assertEqual(r['features']['samePlayer_PTS_FG3M'],1);self.assertEqual(r['features']['logicalPointsThrees'],1)
    def test_small_sample_deferred_no_artifact_or_registry(self):
        r=self.store.append(fixture(),'a');v=run([r],NOW,'tiny',self.root/'models');self.assertEqual(v['status'],'deferred');self.assertFalse((self.root/'models/tiny/model.json').exists());self.assertFalse(v['registered'])
    def test_future_conflict_cannot_change_earlier_frozen_training_cohort(self):
        a=self.store.append(fixture(),'a');a['referenceConflict']=True
        raw=fixture();raw.update(american=500,recordedAt='2026-10-26T12:00:00+00:00');b={**normalize(raw,'2026-10-26T12:00:00+00:00'),'id':'b','sourceKey':'b','sourceHash':digest(raw),'ingestedAt':'2026-10-26T12:00:00+00:00'}
        result=run([a,b],NOW,'freeze-test',self.root);self.assertEqual(result['readiness']['quotes'],1)
    def test_version_cannot_be_overwritten(self):
        run([],NOW,'v1',self.root)
        with self.assertRaises(ValueError):run([],NOW,'v1',self.root)
    def test_missing_correction_or_duplicate_not_new_game(self):
        a=[{**normalize(fixture(),NOW),'active':True} for _ in range(500)];self.assertFalse(readiness(a)['trainingEligible']);self.assertEqual(readiness(a)['games'],1)
    def test_reserved_future_not_training(self):
        raw=fixture(at='2026-11-26T12:00:00+00:00');r=normalize(raw,'2026-12-01T00:00:00+00:00');self.assertEqual(readiness([r])['quotes'],0)
    def test_archive_is_incremental_and_errors_isolated(self):
        (self.root/'data').mkdir()
        with sqlite3.connect(self.root/'data/shadow_forecasts.sqlite3') as db:
            db.execute('CREATE TABLE quotes(id TEXT,payload TEXT)');db.execute('INSERT INTO quotes VALUES(?,?)',('x',json.dumps({'book':'fanduel','american':300,'receivedAt':NOW,'contracts':fixture()['legs']})))
        archive=PricingArchive(self.root,self.store);archive.maintain();n=self.store.report()['counts']['observations'];archive.maintain();self.assertEqual(n,1);self.assertEqual(self.store.report()['counts']['observations'],1);self.assertEqual(self.store.source('legacy-shadow'),1);self.assertEqual(self.store.report()['health'],'degraded')
    def test_compatibility_parent_versions_and_base_quote(self):
        e={'id':'new','book':'fanduel','gameId':'0022600001','supersedes':'old','status':'accepted','legs':fixture()['legs'],'observedAt':NOW,'quote':{'american':300,'allLegsAccepted':True},'baseQuote':{'american':200,'allLegsAccepted':True,'termsConfirmed':True,'legs':fixture()['legs'][:3]}}
        rows=compatibility_rows(e);self.assertEqual(len(rows),2);self.assertEqual(rows[0][1]['supersedesSourceKey'],'compatibility:old:full')
    def test_shadow_approval_matching_and_corrections(self):
        raw=fixture();r=normalize(raw,NOW);m=fit([r],'independence');m.update(version='test-only',intervalHalfWidthLog=.2);path=self.root/'model.json';path.write_text(json.dumps(m));approval={'decision':'approved-pricing-shadow','version':'test-only','artifactSha256':hashlib.sha256(path.read_bytes()).hexdigest(),'approvedBy':'Synthetic test fixture','approvedAt':NOW}
        with self.assertRaises(ValueError):record_prediction(self.store,path,{},raw['legs'],NOW)
        with self.assertRaises(ValueError):record_prediction(self.store,path,approval,raw['legs'],'2026-10-24T12:00:00+00:00')
        p=record_prediction(self.store,path,approval,raw['legs'],NOW);self.assertEqual(evaluate(self.store,p['id'],'missing')['status'],'awaiting-actual-quote');a=self.store.append(raw,'a');ev=evaluate(self.store,p['id'],a['id']);raw.update(american=400,supersedesSourceKey='a');b=self.store.append(raw,'b');evaluate(self.store,p['id'],b['id']);self.assertEqual(evaluate(self.store,p['id'],a['id']),ev)
        with self.assertRaises(sqlite3.IntegrityError):
            with self.store.db() as db:db.execute('DELETE FROM pricing_shadow')
    def test_shadow_wrong_ticket_rejected(self):
        raw=fixture();m=fit([normalize(raw,NOW)],'independence');m['version']='test';path=self.root/'model.json';path.write_text(json.dumps(m));a={'decision':'approved-pricing-shadow','version':'test','artifactSha256':hashlib.sha256(path.read_bytes()).hexdigest(),'approvedBy':'test','approvedAt':NOW};p=record_prediction(self.store,path,a,raw['legs'],NOW);q=self.store.append(fixture('bet365'),'other')
        with self.assertRaises(ValueError):evaluate(self.store,p['id'],q['id'])
    def test_models_reproducible_missing_features_and_structure_support(self):
        rows=[normalize(fixture(),NOW) for _ in range(12)];rows[0]['features']['maxPriceAgeSeconds']=None
        for kind in ('independence','book-mean','book-leg-mean','ridge','tree'):
            a=fit(rows,kind);self.assertEqual(a,fit(rows,kind));self.assertTrue(math.isfinite(predict(a,rows[0])));bad={**rows[0],'legCount':9}
            with self.assertRaises(ValueError):predict(a,bad)
    def test_chronology_no_game_or_date_leak_and_grouped_ci(self):
        rows=[]
        for i in range(70):
            at=(datetime(2026,1,1,12,tzinfo=timezone.utc)+timedelta(days=i)).isoformat()
            for book in ('fanduel','bet365'):
                r=normalize(fixture(book,'00225'+str(i).zfill(5),at),NOW);r.update(id=str(uuid.uuid4()),ingestedAt=NOW,sourceKey=book+str(i),sourceHash=digest([book,i]));rows.append(r)
        train,v,t=chronological(rows);self.assertLess(max(r['gameDate'] for r in train),min(r['gameDate'] for r in v));report=run(rows,NOW,'synthetic-only',self.root);self.assertEqual(report['status'],'research-candidate');self.assertTrue(report['registered']);self.assertFalse(report['productionActive']);self.assertEqual(report['comparisons'][0]['evaluation']['n'],len(t));self.assertEqual(grouped_difference(t,[0]*len(t),[0]*len(t))['ci95'],[0,0])
    def test_book_without_minimum_support_is_excluded_from_fitted_candidate(self):
        rows=[]
        for i in range(120):
            at=(datetime(2026,1,1,12,tzinfo=timezone.utc)+timedelta(days=i)).isoformat();raw=fixture('fanduel','00225'+str(i).zfill(5),at);r=normalize(raw,NOW);r.update(id=str(i),ingestedAt=NOW,sourceKey='f'+str(i),sourceHash=digest(raw));rows.append(r)
        raw=fixture('bet365','0022500000','2026-01-01T12:00:00+00:00');b=normalize(raw,NOW);b.update(id='b',ingestedAt=NOW,sourceKey='b',sourceHash=digest(raw));rows.append(b)
        result=run(rows,NOW,'book-scope',self.root);self.assertEqual(result['excludedUnsupportedBooks'],['bet365']);model=json.loads((self.root/'book-scope/model.json').read_text());self.assertEqual(model['support']['books'],['fanduel'])
    def test_frozen_production_code_preserved(self):
        root=Path(__file__).resolve().parents[1];audit=json.loads((root/'docs/adaptive-pricing-source-hashes.json').read_text())
        for p,h in audit['preserved'].items():
            approved=json.loads((root/'docs/betlog-financial-source-hashes.json').read_text())['sourceHashes'].get(p,h)
            raw=before_playground(p,(root/p).read_bytes())
            explorer=json.loads((root/'docs/player-explorer-source-hashes.json').read_text())
            if p in explorer['sourceReversals']:
                self.assertEqual(hashlib.sha256(raw).hexdigest(),explorer['sourceHashes'][p])
                text=raw.decode()
                for patch in explorer['sourceReversals'][p]:
                    self.assertEqual(text.count(patch['addedText']),patch['count']);text=text.replace(patch['addedText'],patch['priorText'])
                raw=text.encode()
            self.assertEqual(hashlib.sha256(raw).hexdigest(),approved,p)
if __name__=='__main__':unittest.main()

class PricingHttpTests(unittest.TestCase):
    def setUp(self):
        from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
        from adaptive_pricing_http import attach_pricing
        self.tmp=tempfile.TemporaryDirectory()
        class Base(BaseHTTPRequestHandler):
            def log_message(self,*a):pass
            def send_json(self,data,status=200):
                body=json.dumps(data).encode();self.send_response(status);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(body)
            def do_GET(self):self.send_json({'error':'missing'},404)
            def do_POST(self):self.send_json({'error':'missing'},404)
        self.handler=attach_pricing(Base,Path(self.tmp.name),None);self.http=ThreadingHTTPServer(('127.0.0.1',0),self.handler);self.thread=threading.Thread(target=self.http.serve_forever);self.thread.start();self.url='http://127.0.0.1:'+str(self.http.server_port)
    def tearDown(self):self.http.shutdown();self.http.server_close();self.thread.join();self.tmp.cleanup()
    def request(self,path,data=None,headers=None):
        from urllib.request import Request,urlopen
        from urllib.error import HTTPError
        request=Request(self.url+path,data=json.dumps(data).encode() if data is not None else None,headers={'Content-Type':'application/json',**(headers or {})})
        try:
            with urlopen(request) as r:return r.status,json.load(r)
        except HTTPError as e:
            code=e.code
            try:body=json.load(e)
            except (ConnectionResetError,ValueError):body={}
            finally:e.close()
            return code,body
    def test_auth_readonly_summary_and_no_training_route(self):
        self.assertEqual(self.request('/api/pricing/research')[0],200);self.assertEqual(self.request('/api/pricing/research',headers={'Host':'evil.example'})[0],403);self.assertEqual(self.request('/api/pricing/train',{})[0],404);self.assertEqual(self.request('/api/pricing/observations',{},headers={'Origin':'https://evil.example'})[0],403)
    def test_manual_quote_corrections_and_idempotent_retry(self):
        from unittest.mock import patch
        raw=fixture();body={'requestId':str(uuid.uuid4()),'book':'fanduel','legs':raw['legs'],'american':300,'allLegsAccepted':True,'terms':raw['terms']}
        with patch('adaptive_pricing_http.stamp',return_value=NOW):
            code,a=self.request('/api/pricing/observations',body);self.assertEqual(code,201,a);code,b=self.request('/api/pricing/observations',body);self.assertEqual(code,200);self.assertEqual(a['observation']['id'],b['observation']['id']);self.assertFalse(a['observation']['trainingEligible']);body.update(requestId=str(uuid.uuid4()),american=400,supersedes=a['observation']['id']);self.assertEqual(self.request('/api/pricing/observations',body)[0],201)
        self.assertEqual(self.handler.pricing.report()['counts']['corrections'],1)
    def test_unconfirmed_and_invalid_quotes_do_not_save(self):
        self.assertEqual(self.request('/api/pricing/observations',{'requestId':str(uuid.uuid4()),'allLegsAccepted':False})[0],400);self.assertEqual(self.handler.pricing.report()['counts']['observations'],0)
    def test_research_quote_requires_fresh_existing_ticket(self):self.assertEqual(self.request('/api/pricing/checks/quote',{'jobId':'missing','ticketId':'missing'})[0],400)
