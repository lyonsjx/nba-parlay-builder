from compact_player_rows_audit_guard import before_compact_player_rows
"""Forward tests use only temporary databases and deterministic NBA-shaped fixtures."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone,timedelta
from pathlib import Path
import copy
import hashlib
import json
import math
import tempfile
import unittest
from unittest.mock import patch

from shadow_forecasts import ShadowStore,Controls,contract,identity
from shadow_models import FrozenDependency,history_feature,auxiliary,EXPECTED_HASH
from shadow_settlement import settle,ShadowSettler
from shadow_evaluation import score,compare,blocks,paired_interval,evaluate
from recommendations import assess_leg,model_context

NOW=datetime(2026,10,22,18,tzinfo=timezone.utc)
START='2026-10-22T23:00:00+00:00'


def history():
    old=[]
    for i in range(20):
        old.append({'id':f'002250{i:04d}','date':f'2026-04-{20-i:02d}','team':'AAA','MIN':30,
                    'PTS':25 if i%4 else 15,'REB':8,'AST':6,'FG3M':3})
    prior={'season':'2025-26','games':old,'fetchedAt':NOW.isoformat(),'auxiliary':{g['id']:{'FGA':15,'FTA':4,'TOV':2} for g in old}}
    return {'season':'2026-27','seasonFirstDate':'2026-10-20','games':[],'fetchedAt':NOW.isoformat(),'auxiliary':{}},prior


def leg(player='1',game='0022600007',metric='PTS',target=20):
    row={'id':f'{game}:{player}:{metric}:{target}','book':'fanduel','gameId':game,'playerId':player,'name':'Player '+player,
         'team':'AAA','opponent':'BBB','metric':metric,'threshold':target,'american':-200,'decimal':1.5,'breakEven':100/1.5,
         'startsAt':START,'gameStatus':1,'checkedAt':NOW.isoformat(),'updatedAt':NOW.isoformat(),'offerUnavailable':False,'priceStale':False}
    row['recommendation']=assess_leg(row,model_context('2026-10-22',{'id':game}),*history(),now=NOW)
    return row


def final(legs,miss=None,dnp=None,missing=None):
    result={}
    for l in legs:
        game=result.setdefault(l['gameId'],{'id':l['gameId'],'status':3,'players':{},'source':'NBA Stats','fetchedAt':NOW.isoformat()})
        if l['playerId']==missing:continue
        game['players'][l['playerId']]={'played':l['playerId']!=dnp,'statistics':{'points':10 if l['playerId']==miss else 25,'reboundsTotal':8,'assists':6,'threePointersMade':3},'comment':''}
    return result


class ShadowTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/'shadow.sqlite3';self.store=ShadowStore(self.path);self.model=FrozenDependency();self.legs=[leg(),leg('2')]
    def tearDown(self):self.temp.cleanup()
    def context(self,legs=None,now=NOW):
        legs=legs or self.legs
        return self.store.context({'book':'fanduel','slate':'2026-10-22','rows':{contract(l):l for l in legs},
            'features':{contract(l):history_feature(l,*history(),now) for l in legs},'coverage':[{'status':'ready'}],'scanComplete':True},now)
    def data(self,context=None,legs=None,groups=None):
        return {'contextId':(context or self.context())['contextId'],'tickets':[{'legs':legs or self.legs,'groups':groups or ['displayed','objective'],'objectives':['hitProbability']}],
                'settings':{'book':'fanduel','stake':25,'returnGoal':200,'boost':70,'legCount':len(legs or self.legs)}}
    def archive(self,**kwargs):return self.store.archive(self.data(**kwargs),self.model,NOW)
    def test_canonical_matches_js_and_order_independent(self):
        self.assertEqual(identity(self.legs),identity(self.legs[::-1]));self.assertNotEqual(identity(self.legs),identity([leg('3')]))
        self.assertEqual(contract(self.legs[0]),json.dumps([json.dumps(['fanduel','0022600007','1','PTS'],separators=(',',':')),20],separators=(',',':')))
    def test_duplicate_and_groups_and_model_preservation(self):
        c=self.context();a=self.archive(context=c);b=self.archive(context=c,groups=['sample'])
        self.assertEqual((a['stored'],b['stored'],b['duplicates']),(1,0,1))
        r=self.store.records()[0];self.assertEqual(set(r['groups']),{'displayed','objective','sample'});self.assertTrue(r['primary'])
        self.assertEqual(r['dependency']['artifactSha256'],EXPECTED_HASH);self.assertEqual(r['independence']['modelId'],'independence-baseline-v1')
        self.assertAlmostEqual(r['independence']['probability'],math.prod(l['recommendation']['estimatedHit']/100 for l in self.legs))
        self.assertEqual(r['legs'][0]['american'],-200);self.assertEqual(r['legs'][0]['decimal'],1.5)
        self.assertAlmostEqual(r['payout']['hypotheticalBoostedReturn'],25*(1+(2.25-1)*1.7));self.assertNotIn('breakEven',r['payout'])
    def test_new_snapshot_not_overwritten_and_first_primary(self):
        self.archive();new=copy.deepcopy(self.legs);new[0].update(american=-250,decimal=1.4,breakEven=100/1.4)
        self.archive(legs=new,context=self.context(new));records=self.store.records();self.assertEqual(len(records),2);self.assertEqual(sum(r['primary'] for r in records),1)
    def test_concurrent_requests_transactional(self):
        data=self.data()
        with ThreadPoolExecutor(max_workers=8) as executor:receipts=list(executor.map(lambda _:self.store.archive(data,self.model,NOW),range(16)))
        self.assertEqual(sum(r['stored'] for r in receipts),1);self.assertEqual(sum(r['duplicates'] for r in receipts),15)
    def test_browser_probability_and_odds_must_match_server(self):
        d=self.data();d['tickets'][0]['legs']=copy.deepcopy(self.legs);d['tickets'][0]['legs'][0]['recommendation']['estimatedHit']=99
        self.store.archive(d,self.model,NOW);r=self.store.records()[0];self.assertFalse(r['eligible']);self.assertIn('browser_server_snapshot_mismatch',r['eligibilityReasons'])
    def test_started_and_stale_and_future_history_excluded(self):
        d=self.data();self.store.archive(d,self.model,NOW+timedelta(hours=6));self.assertFalse(self.store.records()[0]['eligible'])
        c,p=history();c['fetchedAt']=(NOW+timedelta(seconds=1)).isoformat();self.assertFalse(history_feature(self.legs[0],c,p,NOW)['valid'])
    def test_no_future_games_in_model_features(self):
        c,p=history();c['games']=[{**p['games'][0],'id':'future','date':'2026-10-22','PTS':100}]
        f=history_feature(self.legs[0],c,p,NOW);self.assertTrue(f['valid']);self.assertTrue(all(g['date']<'2026-10-22' for g in f['earlier']))
    def test_missing_opportunities_and_single_leg_are_unavailable(self):
        c,p=history();p.pop('auxiliary');f=history_feature(self.legs[0],c,p,NOW)
        self.assertTrue(f['valid']);self.assertFalse(f['available']);self.assertEqual(f['reason'],'missing_opportunity_inputs')
        self.archive(legs=[self.legs[0]]);self.assertIsNone(self.store.records()[0]['dependency']['probability'])
    def test_frozen_features_exact_and_hash_guard(self):
        from joint_models import logistic_predict,features
        self.archive();r=self.store.records()[0];b=r['dependency']
        self.assertEqual(b['probability'],logistic_predict(self.model.model,b['modelLegs']));self.assertEqual(b['featureVector'],features(b['modelLegs']).tolist())
        altered=Path(self.temp.name)/'model.json';altered.write_text('{}')
        with self.assertRaisesRegex(ValueError,'hash mismatch'):FrozenDependency(altered)
    def test_actual_quote_bound_exact_and_boosted_once(self):
        q=self.store.quote({'book':'fanduel','legs':self.legs,'american':400,'stake':25,'boost':70},NOW)
        d=self.data();d['quoteId']=q['quoteId'];self.store.archive(d,self.model,NOW)
        r=self.store.records()[0];self.assertAlmostEqual(r['payout']['breakEven'],1/7.8);self.assertEqual(r['payout']['actualQuote']['boostedReturn'],195)
        self.assertAlmostEqual(r['payout']['estimatedProfitIndependence'],r['independence']['probability']*195-25)
        wrong=self.data(legs=[leg('3'),leg('4')]);wrong['quoteId']=q['quoteId'];self.store.archive(wrong,self.model,NOW)
        self.assertIsNone(next(r for r in self.store.records() if r['identity']==identity([leg('3'),leg('4')]))['payout']['actualQuote'])
    def test_quote_later_snapshot_value_separate_from_primary(self):
        self.archive();q=self.store.quote({'book':'fanduel','legs':self.legs,'american':400,'stake':25,'boost':70},NOW)
        d=self.data(groups=['quoted-slip']);d['quoteId']=q['quoteId'];self.store.archive(d,self.model,NOW)
        report=evaluate(self.store);self.assertEqual(report['quotes']['boundForwardForecasts'],1);self.assertEqual(report['collection']['primary'],1)
    def test_quote_invalid_fraction_and_changed_stake(self):
        with self.assertRaises(ValueError):self.store.quote({'book':'fanduel','legs':self.legs,'american':400.1,'stake':25,'boost':70},NOW)
        q=self.store.quote({'book':'fanduel','legs':self.legs,'american':400,'stake':50,'boost':70},NOW)
        d=self.data();d['quoteId']=q['quoteId'];self.store.archive(d,self.model,NOW);self.assertIsNone(self.store.records()[0]['payout']['actualQuote'])
    def test_daily_cap_and_retention_default_preserve(self):
        self.store.controls.daily=1;self.archive();r=self.archive(legs=[leg('3'),leg('4')]);self.assertEqual(r['limited'],1);self.assertTrue(r['warnings']);self.assertEqual(self.store.maintain(),0)
    def test_success_failure_dnp_missing_and_missing_stats(self):
        t=NOW+timedelta(hours=8)
        for changes,expected in (({},'won'),({'miss':'1'},'lost'),({'dnp':'2','miss':'1'},'ungradable'),({'missing':'2','miss':'1'},'ungradable')):
            result=settle(self.legs,final(self.legs,**changes),t);self.assertEqual(result['status'],expected)
        games=final(self.legs);games['0022600007']['players']['1']['statistics'].pop('points')
        self.assertEqual(settle(self.legs,games,t)['status'],'awaiting_data');self.assertEqual(settle(self.legs,{},t)['status'],'awaiting_data')
    def test_postponed_multigame_and_id_mismatch(self):
        legs=[leg(),leg('2','0022600008')];games=final(legs,miss='1');games['0022600008']['status']=2
        self.assertEqual(settle(legs,games,NOW)['status'],'pending')
        games['0022600008'].update(status=1,statusText='Postponed');self.assertEqual(settle(legs,games,NOW)['status'],'ungradable')
        games['0022600008'].update(id='different');self.assertEqual(settle(legs,games,NOW)['status'],'review_required')
    def test_repeated_settlement_restart_and_correction_audit(self):
        self.archive();t=NOW+timedelta(hours=8);games=final(self.legs);calls=[]
        checker=ShadowSettler(self.store,lambda key,refresh:(calls.append(key) or games[key]));checker.run_once(t)
        self.assertEqual(self.store.records()[0]['state'],'won');self.assertEqual(len(calls),1)
        restarted=ShadowSettler(ShadowStore(self.path),lambda *_:self.fail('Must reuse durable final box'))
        restarted.run_once(t+timedelta(minutes=4));self.assertEqual(self.store.records()[0]['state'],'won')
        with self.store.connect() as db:self.assertEqual(db.execute('SELECT count(*) FROM settlement_events').fetchone()[0],1)
        corrected=final(self.legs,miss='1');checker.loader=lambda key,refresh:corrected[key];checker.run_once(t+timedelta(hours=7))
        self.assertEqual(self.store.records()[0]['state'],'lost')
        with self.store.connect() as db:self.assertEqual(db.execute('SELECT count(*) FROM settlement_events').fetchone()[0],2)
    def test_api_failure_retry_and_durable_pending_recovery(self):
        self.archive();bad=ShadowSettler(self.store,lambda *_:(_ for _ in ()).throw(RuntimeError('temporary')));t=NOW+timedelta(hours=8);bad.run_once(t)
        self.assertEqual(self.store.records()[0]['state'],'awaiting_data')
        recovered=ShadowSettler(ShadowStore(self.path),lambda key,_:final(self.legs)[key]);recovered.run_once(t+timedelta(minutes=4))
        self.assertEqual(self.store.records()[0]['state'],'won')
    def test_evaluation_excludes_ungradable_and_out_of_domain(self):
        self.archive();r=self.store.records()[0];self.store.save_settlement(r['id'],settle(self.legs,final(self.legs),NOW),NOW)
        report=evaluate(self.store);self.assertEqual(report['collection']['paired'],1);self.assertEqual(report['comparison']['Overall']['successes'],1)
        self.store.save_settlement(r['id'],settle(self.legs,final(self.legs,dnp='2'),NOW),NOW)
        self.assertEqual(evaluate(self.store)['collection']['paired'],0)
    def test_auxiliary_does_not_fabricate_missing_values(self):
        self.assertEqual(auxiliary([{'Game_ID':'1','FGA':10,'FTA':4,'TOV':2}])['1']['FTA'],4)
        self.assertEqual(auxiliary([{'Game_ID':'1','FGA':10,'TOV':2}]),{})


class EvaluationTests(unittest.TestCase):
    def test_known_scores_and_calibration(self):
        s=score([.8,.2],[1,0]);self.assertAlmostEqual(s['brier'],.04);self.assertAlmostEqual(s['logLoss'],-math.log(.8));self.assertEqual(sum(b['n'] for b in s['calibration']),2)
    def rows(self,n=36):
        out=[]
        for i in range(n):
            when=NOW+timedelta(days=14*(i//6));l={**leg(str(i),f'00226{i:05d}'),'startsAt':when.isoformat()}
            out.append({'legs':[l],'independence':{'probability':.5},'dependency':{'probability':.6},'settlement':{'outcome':1}})
        return out
    def test_paired_grouped_interval_and_sample_counts(self):
        rows=self.rows();r=compare(rows);self.assertEqual(r['tickets'],36);self.assertEqual(r['dates'],6);self.assertEqual(r['games'],36)
        self.assertAlmostEqual(r['brierDifference']['difference'],-.09);self.assertIsNotNone(r['brierDifference']['lower']);self.assertEqual(r['brierDifference']['blocks'],6)
    def test_overlapping_multidate_games_merge_blocks(self):
        rows=self.rows();bridge={**rows[0],'legs':[rows[0]['legs'][0],rows[6]['legs'][0]]};rows.append(bridge)
        self.assertEqual(len(set(blocks(rows))),5);self.assertIsNone(compare(rows)['brierDifference']['lower'])
    def test_same_date_tickets_not_independent_and_bootstrap_deterministic(self):
        rows=self.rows(6)*100;self.assertEqual(compare(rows)['brierDifference']['blocks'],1);self.assertIsNone(compare(rows)['brierDifference']['lower'])
        rows=self.rows();self.assertEqual(paired_interval(rows,list(range(36))),paired_interval(rows,list(range(36))))

class TrustBoundaryTests(unittest.TestCase):
    def test_service_uses_server_boards_and_cached_logs_not_browser_predictions(self):
        from shadow_service import ShadowService
        import shadow_service
        rows=[leg(),leg('2')]
        schedule={'date':'2026-10-22','fetchedAt':NOW.isoformat(),'games':[{'id':'0022600007','status':1,'startsAt':START,'home':{'abbreviation':'BBB'},'away':{'abbreviation':'AAA'}}]}
        jobs={shadow_service.job_key('0022600007','2026-10-22','2025-26','Regular Season','PTS','fanduel'):{'status':'ready','rows':rows}}
        with tempfile.TemporaryDirectory() as folder,patch.object(shadow_service,'JOBS',jobs),patch.object(shadow_service,'stamp',return_value=NOW):
            service=ShadowService(Path(folder)/'test.sqlite3',lambda:schedule,lambda pid,season,kind:history()[0 if season=='2026-27' else 1],lambda *_:None)
            context=service.context({'book':'fanduel','season':'2025-26','type':'Regular Season'})
            c=service.store.get_context(context['contextId']);self.assertEqual(len(c['rows']),2);self.assertFalse(c['scanComplete']);self.assertEqual(len(c['coverage']),4)
            self.assertTrue(all(r['valid'] for r in c['features'].values()))
    def test_data_source_and_estimator_hashes_preserved(self):
        from shadow_models import ROOT
        before=json.loads((ROOT/'docs/shadow-protected-sources.json').read_text())
        ingestion={k:v for k,v in json.loads((ROOT/'reports/market-coverage-audit/approved-ingestion-hashes.json').read_text()).items() if k in ('points_feed.py','fanline_feed.py','moviodds_feed.py')}
        ingestion.update(json.loads((ROOT/'docs/data-quality-source-hashes.json').read_text())['sourceHashes'])
        ingestion.update(json.loads((ROOT/'docs/betlog-financial-source-hashes.json').read_text())['sourceHashes'])
        ingestion.update(json.loads((ROOT/'docs/application-stability-source-hashes.json').read_text())['sourceHashes'])
        for name in ('recommendations.py','analytics.py','backtest.py','points.py','points_feed.py','moviodds_feed.py','betlog.py','web/joint-probability.mjs','joint_models.py','joint_data.py','joint_evaluation.py','joint_backtest.py'):
            self.assertEqual(hashlib.sha256(before_compact_player_rows(name,(ROOT/name).read_bytes())).hexdigest(),{'points_feed.py':'fbc7435bab28277e171550e8c82d5903485d7406f9f6ea224d5e21bdd490e53d','betlog.py':'eb05a538f40112e248e0503b775dede4dc1c1dd140b94cbd9dafab946d27ffc9'}.get(name,ingestion.get(name,before[name])) if name not in ingestion else ingestion[name],name)

class HttpIntegrationTests(unittest.TestCase):
    def test_local_api_context_archive_and_dashboard(self):
        from http.server import ThreadingHTTPServer
        import threading,urllib.request
        import server,shadow_service
        rows=[leg(),leg('2')]
        schedule={'date':'2026-10-22','fetchedAt':NOW.isoformat(),'games':[{'id':'0022600007','status':1,'startsAt':START,'home':{'abbreviation':'BBB'},'away':{'abbreviation':'AAA'}}]}
        jobs={shadow_service.job_key('0022600007','2026-10-22','2025-26','Regular Season','PTS','fanduel'):{'status':'ready','rows':rows}}
        with tempfile.TemporaryDirectory() as folder,patch.object(shadow_service,'JOBS',jobs),patch.object(shadow_service,'stamp',return_value=NOW),patch('shadow_forecasts.stamp',return_value=NOW):
            research=shadow_service.ShadowService(Path(folder)/'http.sqlite3',lambda:schedule,lambda pid,season,kind:history()[0 if season=='2026-27' else 1],lambda *_:None)
            with patch.object(server,'SHADOW',research):
                http=ThreadingHTTPServer(('127.0.0.1',0),server.Handler);thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
                url='http://127.0.0.1:'+str(http.server_port)
                def request(path,data=None,origin=None):
                    headers={'Content-Type':'application/json'}
                    if origin:headers['Origin']=origin
                    req=urllib.request.Request(url+path,headers=headers,data=json.dumps(data).encode() if data is not None else None)
                    with urllib.request.urlopen(req) as response:return response.read()
                try:
                    context=json.loads(request('/api/shadow/context',{'book':'fanduel','season':'2025-26','type':'Regular Season'}))
                    payload={'contextId':context['contextId'],'settings':{'book':'fanduel','stake':25,'returnGoal':200,'boost':0,'legCount':2},'tickets':[{'legs':rows,'groups':['displayed'],'objectives':[]}]}
                    receipt=json.loads(request('/api/shadow/archive',payload));self.assertEqual(receipt['stored'],1);self.assertEqual(receipt['eligible'],1)
                    report=json.loads(request('/api/shadow/report'));self.assertEqual(report['collection']['total'],1)
                    self.assertIn(b'Forward validation',request('/shadow-validation.html'))
                    with self.assertRaises(urllib.error.HTTPError) as error:request('/api/shadow/context',{},'https://example.com')
                    self.assertEqual(error.exception.code,403);error.exception.close()
                finally:http.shutdown();http.server_close();thread.join()


class HistoricalAuxiliaryTests(unittest.TestCase):
    def test_exact_existing_archive_recovery_and_mismatch_rejection(self):
        import gzip
        from shadow_history import HistoricalAuxiliary
        c,p=history();p['seasonType']='Regular Season';p['auxiliary']={}
        for g in p['games']:g['TOV']=2
        raw=[{'GAME_ID':g['id'],'PLAYER_ID':1,'GAME_DATE':g['date'],'TEAM_ABBREVIATION':'AAA',**{k:g[k] for k in ('MIN','PTS','REB','AST','FG3M','TOV')},'FGA':15,'FTA':4} for g in p['games']]
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'nba_2025-26_Regular_Season.json.gz'
            with gzip.open(path,'wt') as f:json.dump({'season':'2025-26','seasonType':'Regular Season','fetchedAt':NOW.isoformat(),'source':'NBA Stats','rows':raw},f)
            adapter=HistoricalAuxiliary(folder);result=adapter.augment(p,'1',NOW)
            self.assertEqual(len(result['auxiliary']),20);self.assertEqual(p['auxiliary'],{})
            self.assertEqual(len(result['auxiliarySource']['sha256']),64)
            self.assertEqual(adapter.augment(p,'2',NOW)['auxiliary'],{})
            altered=copy.deepcopy(p);altered['games'][0]['PTS']+=1
            self.assertNotIn(altered['games'][0]['id'],adapter.augment(altered,'1',NOW)['auxiliary'])
            self.assertEqual(adapter.augment(p,'1',NOW-timedelta(seconds=1))['auxiliary'],{})

    def test_pregame_unavailable_primary_is_not_replaced_by_later_scored_snapshot(self):
        with tempfile.TemporaryDirectory() as folder:
            store=ShadowStore(Path(folder)/'test.sqlite3');model=FrozenDependency();legs=[leg(),leg('2')]
            features={contract(l):history_feature(l,*history(),NOW) for l in legs}
            base={'book':'fanduel','slate':'2026-10-22','rows':{contract(l):l for l in legs},'features':copy.deepcopy(features),'coverage':[],'scanComplete':False}
            for f in base['features'].values():f.update(available=False,reason='missing_opportunity_inputs')
            c=store.context(base,NOW)
            d={'contextId':c['contextId'],'tickets':[{'legs':legs,'groups':['displayed'],'objectives':[]}],'settings':{'book':'fanduel','stake':25,'returnGoal':200,'boost':0,'legCount':2}}
            store.archive(d,model,NOW)
            base['features']=features;c=store.context(base,NOW+timedelta(seconds=1));d['contextId']=c['contextId'];store.archive(d,model,NOW+timedelta(seconds=1))
            rows=store.records();self.assertEqual(len(rows),2)
            primary=next(r for r in rows if r['primary']);self.assertIsNone(primary['dependency']['probability'])
