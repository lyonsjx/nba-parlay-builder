from copy import deepcopy
from pathlib import Path
import csv
import io
import json
import math
import tempfile
import unittest

from test_shadow import leg,history,NOW,final
from shadow_forecasts import ShadowStore,contract
from shadow_models import FrozenDependency,history_feature,EXPECTED_HASH
from shadow_support import support,families
from shadow_diagnostics import coverage,diagnose,diagnostic_csv,paired_ready
from shadow_settlement import settle
from betlog import grade_leg,grade_ticket
from shadow_audit import parity,ReadOnlyStore,OUTPUT
from joint_models import FEATURE_NAMES,logistic_predict


def prepared(legs):
    rows=deepcopy(legs);records={}
    for row in rows:
        row['key']=contract(row);records[row['key']]=history_feature(row,*history(),NOW)
    return rows,records


def fixture_row(available=True,in_domain=True,primary=True,key='f1'):
    legs,refs=prepared([leg(),leg('2')]);model=FrozenDependency().predict(legs,refs)
    if not available:model.update(status='unavailable',probability=None,inDomain=False,reason='required_live_features_unavailable',details=['missing_opportunity_inputs'])
    else:model['inDomain']=in_domain
    if not in_domain:refs[legs[0]['key']]['domainWarnings']=['Recent minutes below historical support']
    return {'id':key,'identity':'canonical-'+key,'eligible':True,'primary':primary,'predictedAt':NOW.isoformat(),'book':'fanduel',
        'state':'pending','eligibilityReasons':[],'legs':legs,'featureReferences':refs,'dependency':model}


class FeatureParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.results=parity()
    def test_original_development_and_holdout_tickets_round_trip_all_23_features(self):
        p=self.results;self.assertEqual(p['caseCount'],62);self.assertEqual(p['featureNames'],list(FEATURE_NAMES))
        self.assertEqual({r['size'] for r in p['cases']},set(range(2,9)))
        self.assertEqual({r['category'] for r in p['cases']},{'same_player','teammates','opponents','cross_game','mixed_slate'})
        self.assertLessEqual(p['maxAbsoluteFeatureDifference'],1e-12);self.assertTrue(all(c['exactDeterministicFeatures'] for c in p['cases']))
    def test_frozen_artifact_version_hash_normalization_and_probabilities_match(self):
        p=self.results;model=FrozenDependency()
        self.assertEqual(p['artifactSha256'],EXPECTED_HASH);self.assertEqual(p['modelId'],model.model['modelId'])
        self.assertEqual(model.model['featureNames'],list(FEATURE_NAMES))
        self.assertLessEqual(p['maxProbabilityDifference'],1e-12)
        self.assertTrue(all(c['support']=='supported' for c in p['cases']))
    def test_historical_structures_all_match_original_families(self):
        for season,d in self.results['historicalDistributions'].items():
            self.assertEqual(sum(d['topologyFamilies'].values()),d['generated']);self.assertTrue(all(d['topologyFamilies']))


class SupportTests(unittest.TestCase):
    def test_two_game_six_leg_three_stat_ticket_was_not_in_historical_sampler(self):
        metrics=['PTS','REB','AST','PTS','REB','AST']
        ls=[leg(str(i),game='0022600007' if i<3 else '0022600008',metric=m,target=20 if m=='PTS' else 2) for i,m in enumerate(metrics)]
        from recommendations import assess_leg,model_context
        rows=[];records={}
        for row in ls:
            cur,prior=history()
            for i,g in enumerate(prior['games']):
                g.update(PTS=0 if i<4 else 25,REB=0 if i<4 else 8,AST=0 if i<4 else 6,FG3M=0 if i<4 else 3)
            row['recommendation']=assess_leg(row,model_context('2026-10-22',{'id':row['gameId']}),cur,prior,now=NOW)
            row['key']=contract(row);rows.append(row);records[row['key']]=history_feature(row,cur,prior,NOW)
        r=FrozenDependency().predict(rows,records)
        self.assertEqual({x['code'] for x in r['support']['reasons']},{'structure_outside_historical_sampling_families'})
        self.assertEqual(r['status'],'available');self.assertFalse(r['inDomain'])
        reason=next(r for r in r['support']['reasons'] if r['code']=='structure_outside_historical_sampling_families')
        self.assertEqual(reason['category'],'validation_policy')
    def test_original_supported_families_and_team_opponent_relationships(self):
        a=leg('1');b=leg('2');self.assertEqual(families([a,b]),['teammates'])
        b['team']='BBB';self.assertEqual(families([a,b]),['opponents'])
        self.assertIn('cross_game',families([a,{**b,'gameId':'0022600008'}]))
        same=leg('1',metric='AST',target=2);self.assertEqual(families([a,same]),['same_player'])
    def test_first_new_team_and_19_point_9_minutes_are_not_rounded_into_support(self):
        rows,refs=prepared([leg(),leg('2')]);record=refs[rows[0]['key']]
        for g in record['earlier']:g['MIN']=19.9
        record['earlier'][0]['team']='OLD'
        reasons={r['code'] for r in support(rows,refs)['reasons']}
        self.assertIn('recent_minutes_below_20',reasons);self.assertIn('latest_team_changed',reasons)
    def test_missing_season_start_is_unverified_not_invented_and_old_history_excluded(self):
        rows,refs=prepared([leg(),leg('2')])
        for r in refs.values():r['seasonFirstDate']=None
        self.assertEqual(support(rows,refs)['status'],'unverified')
        for r in refs.values():r['earlier'][0]['date']='2025-01-01'
        self.assertIn('history_older_than_240_days',{r['code'] for r in support(rows,refs)['reasons']})
    def test_known_in_season_inactivity_bound_is_enforced(self):
        rows,refs=prepared([leg(),leg('2')])
        for r in refs.values():r.update(seasonFirstDate='2026-08-01',currentN=0)
        self.assertIn('inactive_over_30_in_season_days',{r['code'] for r in support(rows,refs)['reasons']})
    def test_bad_probability_units_contract_and_team_are_not_silently_accepted(self):
        rows,refs=prepared([leg(),leg('2')]);model=FrozenDependency();key=rows[0]['key']
        variants=[('probability',80,'feature_probability_scale_or_marginal_mismatch'),('playerId','999','feature_contract_mismatch'),('team',None,'feature_team_missing_or_mismatched')]
        for field,value,reason in variants:
            changed=deepcopy(refs);changed[key]['leg'][field]=value
            r=model.predict(rows,changed);self.assertEqual(r['status'],'unavailable');self.assertEqual(r['reason'],reason)
    def test_missing_opportunities_stays_unavailable_with_support_reasons_preserved(self):
        rows,refs=prepared([leg(),leg('2')]);r=refs[rows[0]['key']];r.update(available=False,reason='missing_opportunity_inputs',domainWarnings=['Recent minutes below historical support'])
        prediction=FrozenDependency().predict(rows,refs)
        self.assertIsNone(prediction['probability']);self.assertIn('Recent minutes below historical support',prediction['warnings'])
        self.assertEqual(prediction['support']['status'],'out_of_support')
    def test_threshold_grid_is_not_expanded_for_live_offers(self):
        rows,refs=prepared([leg(),leg('2')]);rows[0]['threshold']=55
        self.assertIn('threshold_outside_historical_grid',{r['code'] for r in support(rows,refs)['reasons']})

    def test_single_leg_and_unsupported_category_cannot_enter_primary_comparison(self):
        rows,refs=prepared([leg()]);self.assertEqual(FrozenDependency().predict(rows,refs)['reason'],'model_supports_two_to_eight_legs')
        self.assertIn('unsupported_stat_category',{r['code'] for r in support([{**rows[0],'metric':'PRA'}],refs)['reasons']})


class CoverageTests(unittest.TestCase):
    def test_snapshot_and_primary_denominators_and_cross_snapshot_overlap(self):
        first=fixture_row(available=False,key='same');later=fixture_row(in_domain=False,primary=False,key='later');later['identity']=first['identity']
        good=fixture_row(key='good');data=coverage([first,later,good])
        self.assertEqual(data['snapshots']['availabilityCoverage'],{'numerator':2,'denominator':3,'percent':200/3})
        self.assertEqual(data['primary']['available'],1);self.assertEqual(data['primary']['total'],2)
        self.assertEqual(data['canonicalTickets']['total'],2);self.assertEqual(data['canonicalTickets']['unavailableAndOutOfSupportAcrossSnapshots'],1)
        self.assertIsNone(data['sevenLegPrimary']['availabilityCoverage']['percent'])
        self.assertEqual(data['sportsbooks']['bet365']['primary']['total'],0)
    def test_overlapping_reasons_count_once_per_snapshot_not_per_leg(self):
        row=fixture_row(available=False)
        for r in row['featureReferences'].values():r['domainWarnings']=['Recent minutes below historical support','Latest historical team differs from current team']
        c=coverage([row])['snapshots'];self.assertEqual(c['supportReasons']['recent_minutes_below_20'],1)
        self.assertEqual(c['supportReasons']['latest_team_changed'],1);self.assertEqual(c['missingAndSupportReasons'],1)
        self.assertEqual(c['statuses'],{'missing_data':1});self.assertEqual(c['modelEvaluationFailures'],0)
    def test_loading_transform_missing_and_prediction_errors_are_distinct(self):
        rows=[]
        for reason in ('artifact_integrity_failure','feature_contract_mismatch','model_evaluation_failed','required_live_features_unavailable'):
            r=fixture_row(available=False,key=reason);r['dependency']['reason']=reason;rows.append(r)
        c=coverage(rows)['snapshots'];self.assertEqual(c['modelLoadingFailures'],1);self.assertEqual(c['featureGenerationFailures'],1);self.assertEqual(c['modelEvaluationFailures'],1)
        self.assertEqual(c['statuses'],{'model_loading_failure':1,'feature_generation_failure':1,'model_evaluation_failure':1,'missing_data':1})
    def test_paired_eligibility_never_promotes_an_old_exclusion_or_corrupt_model_hash(self):
        r=fixture_row(in_domain=False);self.assertFalse(paired_ready(r))
        r=fixture_row();self.assertTrue(paired_ready(r));r['dependency']['artifactSha256']='wrong';self.assertFalse(paired_ready(r))
        r=fixture_row();r['eligible']=False;self.assertFalse(paired_ready(r))
    def test_new_uncertified_support_is_not_reported_as_a_known_historical_exclusion(self):
        row=fixture_row()
        for ref in row['featureReferences'].values():ref['seasonFirstDate']=None
        row['dependency']=FrozenDependency().predict(row['legs'],row['featureReferences'])
        diagnostic=diagnose(row)
        self.assertEqual(diagnostic['recordedSupport'],'unverified')
        self.assertEqual(diagnostic['status'],'support_unverified')
        self.assertTrue(diagnostic['numericalPredictionAvailable'])
        self.assertFalse(diagnostic['pairedReadyBeforeSettlement'])
        self.assertEqual(coverage([row])['snapshots']['recordedOutOfSupport'],0)
    def test_csv_has_identifiers_characteristics_and_no_monetary_or_personal_fields(self):
        text=diagnostic_csv([fixture_row()]);rows=list(csv.DictReader(io.StringIO(text)))
        self.assertEqual(len(rows),1);self.assertEqual(rows[0]['forecastId'],'f1');self.assertIn('checkedSupport',rows[0])
        self.assertFalse({'stake','return','quotedAmerican','notes','playerName'}&set(rows[0]))
    def test_actual_input_counts_explain_original_54_without_rewriting(self):
        rows=ReadOnlyStore(OUTPUT/'input-snapshot.sqlite3').records();before=deepcopy(rows);c=coverage(rows)
        self.assertEqual(c['snapshots']['available'],36);self.assertEqual(c['snapshots']['unavailable'],18)
        self.assertEqual(c['snapshots']['recordedOutOfSupport'],34);self.assertEqual(c['primary']['total'],20);self.assertEqual(c['primary']['available'],2)
        self.assertEqual(c['canonicalTickets']['unavailableAndOutOfSupportAcrossSnapshots'],17)
        self.assertEqual(c['snapshots']['supportReasons']['structure_outside_historical_sampling_families'],48)
        self.assertEqual(c['sixLegPrimary']['availabilityCoverage']['percent'],10);self.assertEqual(c['sevenLegPrimary']['total'],0)
        self.assertEqual(rows,before)


class IndependentSettlementTests(unittest.TestCase):
    def test_same_final_totals_and_inclusive_milestones_as_existing_bet_grader(self):
        legs=[leg(),leg('2',metric='AST',target=6)];games=final(legs);now=NOW.replace(hour=23,minute=59)
        result=settle(legs,games,now)
        for l,s in zip(legs,result['legs']):
            old=grade_leg(l,games[l['gameId']],now.isoformat());self.assertEqual((s['actual'],s['status']),(old['actual'],old['status']))
        self.assertEqual(result['status'],'won')
    def test_pregame_dnp_missing_and_multigame_never_become_automatic_losses(self):
        legs=[leg(),leg('2','0022600008')]
        self.assertEqual(settle(legs,{},NOW)['status'],'pending')
        games=final(legs,miss='1',dnp='2');self.assertEqual(settle(legs,games,NOW)['status'],'ungradable')
        games=final(legs,miss='1');games['0022600008']['status']=2;self.assertEqual(settle(legs,games,NOW)['status'],'pending')
        games.pop('0022600008');self.assertNotEqual(settle(legs,games,NOW.replace(hour=23,minute=59))['status'],'lost')

class AuditApiTests(unittest.TestCase):
    def test_diagnostic_csv_download_and_host_restriction(self):
        import http.client,threading
        from types import SimpleNamespace
        from unittest.mock import patch
        import server
        store=ReadOnlyStore(OUTPUT/'input-snapshot.sqlite3')
        with patch.object(server,'SHADOW',SimpleNamespace(store=store)):
            class QuietHandler(server.Handler):
                def log_message(self,*args):pass
            webserver=server.ThreadingHTTPServer(('127.0.0.1',0),QuietHandler)
            thread=threading.Thread(target=webserver.serve_forever,daemon=True);thread.start()
            try:
                client=http.client.HTTPConnection('127.0.0.1',webserver.server_port);client.request('GET','/api/shadow/diagnostics.csv')
                response=client.getresponse();text=response.read().decode();self.assertEqual(response.status,200)
                self.assertIn('attachment',response.getheader('Content-Disposition'));self.assertEqual(len(list(csv.DictReader(io.StringIO(text)))),54);client.close()
                client=http.client.HTTPConnection('127.0.0.1',webserver.server_port);client.request('GET','/api/shadow/diagnostics.csv',headers={'Host':'example.com'})
                response=client.getresponse();response.read();self.assertEqual(response.status,403);client.close()
            finally:webserver.shutdown();webserver.server_close();thread.join()

    def test_individual_forecast_writer_releases_database_connection(self):
        import sqlite3
        from unittest.mock import patch
        from forecast_log import ForecastStore
        connections=[];original=sqlite3.connect
        class Tracked(sqlite3.Connection):
            closed=False
            def close(self):self.closed=True;super().close()
        def connect(*args,**kwargs):
            c=original(*args,**kwargs,factory=Tracked);connections.append(c);return c
        with tempfile.TemporaryDirectory() as folder,patch('forecast_log.sqlite3.connect',side_effect=connect):
            store=ForecastStore(Path(folder)/'forecasts.sqlite3');self.assertEqual(store.record([leg()],NOW),1)
            self.assertTrue(connections[0].closed)
