from compact_player_rows_audit_guard import before_compact_player_rows
from copy import deepcopy
from datetime import datetime,timezone,date,timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import numpy as np
from test_joint_research import fixture_data,game
from expanded_features import profile,features,historical_leg,live_leg,context_leg,support,FEATURE_NAMES
from expanded_data import generate,known_team,categories
from expanded_model import fit,matrix,predict,save,load,MODEL_ID
from expanded_settings import SETTINGS
from expanded_evaluation import comparison,overlap_component_count
from joint_data import probability_at,independence
from recommendations import assess_leg,model_context


def test_leg(player='a',team='00',metric='PTS',prior=None,current=None,day='2024-10-22'):
    if prior is None:prior=[game('p'+str(i),(date(2024,4,30)-timedelta(days=i)).isoformat(),team,'01',i) for i in range(20)]
    current=current or [];fixture={'id':'g','date':day}
    p=probability_at(current,prior,metric,20 if metric=='PTS' else 2,profile(current,prior,team,day)['roleChanged'])
    return historical_leg(player,fixture,team,metric,20 if metric=='PTS' else 2,p,current,prior)


def model_fixture():
    rows=[]
    for i in range(60):
        legs=[test_leg(),test_leg('b',metric='AST')]
        rows.append({'date':(date(2024,10,22)+timedelta(days=i//3)).isoformat(),'legs':legs,'outcome':int(i%3!=0),'independence':independence(legs)})
    m=fit(rows,matrix(rows),.01);m['supportRestrictions']={'targets':SETTINGS['targets']}
    return m,rows


class ExpandedFeatureTests(unittest.TestCase):
    def test_earlier_minutes_team_change_and_prior_strength(self):
        old=[game('old'+str(i),'2024-04-20','OLD','B',i) for i in range(20)]
        cur=[game('c'+str(i),f'2024-10-{21-i}','NEW','B',i) for i in range(3)]
        for g in cur:g['MIN']=15
        p=profile(cur,old,'NEW','2024-10-22')
        self.assertEqual(p['priorMinutes'],30);self.assertEqual(p['currentSeasonMinutes'],15)
        self.assertEqual(p['minutesDelta'],-15);self.assertEqual(p['relativeMinutesDelta'],-.5)
        self.assertEqual(p['teamChanged'],1);self.assertEqual(p['minutesChanged'],1);self.assertEqual(p['effectivePrior'],5)
        self.assertEqual(p['currentTeamN'],3);self.assertEqual(p['consecutiveTeamN'],3)
    def test_known_empty_seasons_and_missing_sources_are_different(self):
        prior=[game('p'+str(i),'2024-04-20','00','01',i) for i in range(6)]
        p=profile([],prior,'00','2024-10-22');self.assertIsNone(p['currentSeasonMinutes']);self.assertEqual(p['missingCurrent'],1)
        cur=[game('c'+str(i),f'2024-10-{21-i}','00','01',i) for i in range(6)]
        p=profile(cur,[],'00','2024-10-22');self.assertIsNone(p['priorMinutes']);self.assertEqual(p['effectivePrior'],0)
        self.assertEqual(p['missingPrior'],1);self.assertEqual(p['limitedPrior'],1)
        l=test_leg(prior=[],current=cur);self.assertTrue(np.isfinite(features([l,test_leg('b')])).all())
        with self.assertRaisesRegex(ValueError,'history_source_missing'):context_leg({},None,{},datetime.now(timezone.utc))
    def test_target_date_and_invalid_minutes_are_rejected(self):
        with self.assertRaisesRegex(ValueError,'strictly_earlier'):profile([game('c','2024-10-22')],[],'A','2024-10-22')
        with self.assertRaisesRegex(ValueError,'invalid_earlier_minutes'):profile([{**game('c','2024-10-20'),'MIN':None}],[],'A','2024-10-22')
    def test_role_counts_count_players_once_and_no_outcome_is_a_feature(self):
        a=test_leg();b=test_leg(metric='AST');x=features([a,b])
        self.assertEqual(len(x),len(FEATURE_NAMES));self.assertEqual(x[FEATURE_NAMES.index('players_missingCurrent')],1)
        a['actual']=0;a['outcome']=0;self.assertTrue(np.array_equal(x,features([a,b])))
        a['opportunitiesPerMinute']='unavailable legacy auxiliary field'
        self.assertTrue(np.array_equal(x,features([a,b])))
    def test_historical_and_both_live_paths_match_all_features(self):
        now=datetime.fromisoformat('2024-10-22T16:00:00+00:00')
        for old_team in ('00','OLD'):
            prior=[game('p'+str(i),(date(2024,4,30)-timedelta(days=i)).isoformat(),old_team,'01',i) for i in range(20)]
            cur=[game('c','2024-10-20','00','01',1)]
            l=test_leg(prior=prior,current=cur);quote={**l,'decimal':1.5,'breakEven':100/1.5,'checkedAt':now.isoformat(),'startsAt':'2024-10-22T23:00:00Z','gameStatus':1}
            quote['recommendation']=assess_leg(quote,model_context('2024-10-22',{'id':'g'}),{'games':cur},{'games':prior},now=now)
            full=context_leg(quote,{'games':cur,'fetchedAt':now.isoformat()},{'games':prior,'fetchedAt':now.isoformat()},now)
            saved=live_leg(quote,{'earlier':(cur+prior)[:10]})
            for other in (full,saved):np.testing.assert_allclose(features([l,test_leg('b')]),features([other,test_leg('b')]),rtol=0,atol=1e-12)
    def test_saved_context_does_not_invent_unsaved_full_current_counts(self):
        l=test_leg();quote={**l,'recommendation':{'current':{'n':11},'prior':{'n':20},'priorMinutes':30,'currentMinutes':30,'roleChanged':False,
            'priorGames':20,'estimatedHit':80,'asOfDate':'2024-11-22','currentSeason':'2024-25'}}
        games=[game('c'+str(i),f'2024-11-{21-i}','00','01',i) for i in range(10)]
        with self.assertRaisesRegex(ValueError,'full_current_history_not_saved'):live_leg(quote,{'earlier':games})
    def test_future_fetched_source_and_probability_unit_mismatch_rejected(self):
        now=datetime.fromisoformat('2024-10-22T16:00:00+00:00')
        with self.assertRaisesRegex(ValueError,'history_not_available'):context_leg({}, {'games':[],'fetchedAt':'2024-10-23T00:00:00Z'},{'fetchedAt':now.isoformat()},now)


class ExpandedGenerationTests(unittest.TestCase):
    def settings(self):return {**SETTINGS,'replicates':1,'sixSevenReplicates':1}
    def test_date_order_and_unknown_participation_do_not_select_candidates(self):
        cur,prior=fixture_data();a,meta=generate(cur,prior,[],self.settings());changed=deepcopy(cur)
        for games in changed.values():
            for g in games:
                if g['date']>='2024-10-23':g.update(PTS=0,REB=0,AST=0,FG3M=0,MIN=1)
        b,_=generate(changed,prior,[],self.settings())
        for day in ('2024-10-22','2024-10-23'):
            self.assertEqual([(r['id'],r['legs']) for r in a if r['date']==day],[(r['id'],r['legs']) for r in b if r['date']==day])
        deleted=deepcopy(cur);del deleted['000'];c,_=generate(deleted,prior,[],self.settings())
        self.assertEqual([(r['id'],r['legs']) for r in a if r['date']=='2024-10-22'],[(r['id'],r['legs']) for r in c if r['date']=='2024-10-22'])
        missing=[r for r in c if r['date']=='2024-10-22' and any(l['playerId']=='000' for l in r['legs'])]
        self.assertTrue(missing);self.assertTrue(all(r['outcome'] is None for r in missing))
    def test_deterministic_all_sizes_and_new_live_structures(self):
        cur,prior=fixture_data();a,_=generate(cur,prior,[],self.settings());b,_=generate(cur,prior,[],self.settings())
        self.assertEqual(a,b);self.assertEqual({len(r['legs']) for r in a},set(range(2,9)))
        self.assertTrue(any(r['liveLike'] and len(r['legs']) in (6,7) for r in a))
        for r in a:self.assertFalse(support(r['legs'],SETTINGS['targets']))
    def test_dated_roster_event_uses_no_same_date_or_future_event(self):
        history=[game('p','2024-04-20','OLD','B')]
        e=[{'playerId':'a','announcedOn':'2024-10-21','team':'NEW','source':'official'}]
        self.assertEqual(known_team('a',history,'2024-10-21',e)[0],'OLD')
        self.assertEqual(known_team('a',history,'2024-10-22',e)[0],'NEW')
        history.insert(0,game('later','2024-10-23','OTHER','B'))
        self.assertEqual(known_team('a',history,'2024-10-24',e)[0],'OTHER')
    def test_broad_support_accepts_first_team_low_minutes_but_keeps_data_bounds(self):
        a=test_leg();a['role'].update(latestTeamChanged=1,lowMinutes=1,recent10Minutes=19.9)
        b=test_leg('b');self.assertFalse(support([a,b],SETTINGS['targets']))
        a['role']['currentN']=0;a['role']['priorN']=4
        self.assertIn('fewer_than_five_earlier_appearances',support([a,b],SETTINGS['targets']))
        a['role']['priorN']=20;a['role']['historyAgeDays']=366
        self.assertIn('history_older_than_365_days',support([a,b],SETTINGS['targets']))
        self.assertIn('duplicate_player_stat',support([b,b],SETTINGS['targets']))


class ExpandedModelTests(unittest.TestCase):
    def test_regularization_serialization_hash_bounds_and_deterministic_inference(self):
        model,rows=model_fixture()
        with TemporaryDirectory() as folder:
            path=Path(folder)/'model.json';sha=save(path,model);loaded=load(path,sha);self.assertEqual(model,loaded)
            a=predict(loaded,rows[0]['legs']);self.assertEqual(a,predict(loaded,rows[0]['legs']))
            self.assertTrue(0<=a['probability']<=min(l['probability'] for l in rows[0]['legs']))
            self.assertGreaterEqual(a['probability'],max(0,sum(l['probability'] for l in rows[0]['legs'])-1))
            with self.assertRaisesRegex(ValueError,'hash_mismatch'):load(path,'bad')
            changed=deepcopy(model);changed['featureNames'].reverse();save(path,changed)
            with self.assertRaisesRegex(ValueError,'schema'):load(path)
    def test_calibration_and_paired_blocks_use_identical_tickets(self):
        _,rows=model_fixture();settings={**SETTINGS,'bootstrapRepetitions':30}
        for i,r in enumerate(rows):r['date']=(date(2024,10,22)+timedelta(days=i)).isoformat()
        a=[.4]*len(rows);c=[.5]*len(rows);comp=comparison(rows,a,c,settings,'fixture')
        expected=np.mean([(p-r['outcome'])**2-(q-r['outcome'])**2 for r,p,q in zip(rows,c,a)])
        self.assertAlmostEqual(comp['metrics']['brier']['difference'],expected)
        self.assertEqual(comp['n'],len(rows));self.assertEqual(comp['metrics']['brier']['twoWeekInterval']['blockWeeks'],2)
        self.assertEqual(overlap_component_count(rows),1)
    def test_existing_shadow_archive_can_be_read_without_opportunity_imputation(self):
        from shadow_audit import ReadOnlyStore
        source=Path(__file__).resolve().parents[1]/'reports/shadow-validation/audit/input-snapshot.sqlite3'
        rows=ReadOnlyStore(source).records();before=deepcopy(rows)
        for r in rows:
            for l in r['legs']:
                value=live_leg(l,r['featureReferences'][l['key']]);self.assertIsNone(value['opportunitiesPerMinute'])
                self.assertAlmostEqual(value['probability'],l['recommendation']['estimatedHit']/100)
        self.assertEqual(rows,before)
    def test_frozen_original_and_production_sources_are_untouched(self):
        import hashlib
        root=Path(__file__).resolve().parents[1];before=json.loads((root/'reports/joint-probability-expanded/protected-before.json').read_text())
        # These research-only intake/report files were explicitly extended by
        # the later prospective pilot and automated scheduler wiring. Frozen math, support and all production
        # sources remain pinned to the original study's baseline.
        # The separately versioned interactive Lab UI is authorized to change;
        # its optimizer is new. The existing research optimizer/math stay pinned.
        pilot_files={'web/parlay-lab.js','server.py','shadow_forecasts.py','shadow_service.py','shadow_evaluation.py','shadow_diagnostics.py','web/shadow-validation.html','web/shadow-validation.js'}
        # Reviewed feed reporting and bonus-credit accounting/quote exclusion; retain exact source pins.
        approved_reporting={'web/shadow-client.js':'3bf67d8f6f297f266c7747afe1e0664d0f6b08c977b1ef50801cf820c628dbf7','betlog.py':'eb05a538f40112e248e0503b775dede4dc1c1dd140b94cbd9dafab946d27ffc9','points_feed.py':'fbc7435bab28277e171550e8c82d5903485d7406f9f6ea224d5e21bdd490e53d','web/points-math.mjs':'599fa5675f14d91e53bb8e8c3f2986e8989c7f221b1a716134a358c884ffc238'}
        approved_reporting.update({k:v for k,v in json.loads((root/'reports/market-coverage-audit/approved-ingestion-hashes.json').read_text()).items() if k in ('points_feed.py','fanline_feed.py','moviodds_feed.py')})
        approved_reporting.update({k:v for k,v in json.loads((root/'docs/pregame-intelligence-source-hashes.json').read_text())['sourceHashes'].items() if k in ('web/leg-rankings.mjs','web/betslip-advisor.mjs','web/exact-candidates.mjs')})
        approved_reporting.update(json.loads((root/'docs/data-quality-source-hashes.json').read_text())['sourceHashes'])
        approved_reporting.update(json.loads((root/'docs/parlay-lab-redesign-source-hashes.json').read_text())['sourceHashes'])
        approved_reporting.update(json.loads((root/'docs/adaptive-pricing-source-hashes.json').read_text())['sourceHashes'])
        approved_reporting.update(json.loads((root/'docs/betlog-financial-source-hashes.json').read_text())['sourceHashes'])
        approved_reporting.update(json.loads((root/'docs/application-stability-source-hashes.json').read_text())['sourceHashes'])
        self.assertTrue(all(hashlib.sha256(before_compact_player_rows(p,(root/p).read_bytes())).hexdigest()==approved_reporting.get(p,sha) for p,sha in before.items() if p not in pilot_files))
        self.assertEqual(hashlib.sha256((root/'reports/joint-probability-2025-26/historical-dependency-v1.json').read_bytes()).hexdigest(),'5204f8a98715f90b4d6d5bf3b00f6566a4884b7ed6e9cbd32e7936cc2356cf18')
    def test_study_refuses_retuning_and_changed_computation_after_freeze(self):
        from expanded_research import development,holdout
        with TemporaryDirectory() as folder:
            out=Path(folder);(out/'frozen.json').write_text(json.dumps({'settings':SETTINGS,'sourceHashes':{}}))
            with self.assertRaisesRegex(ValueError,'already_frozen'):development(out,SETTINGS)
            with self.assertRaisesRegex(ValueError,'changed_after_freeze'):holdout(out)
    def test_actual_frozen_artifact_and_saved_live_capture_are_compatible(self):
        from expanded_research import hashes
        from shadow_audit import ReadOnlyStore
        root=Path(__file__).resolve().parents[1];out=root/'reports/joint-probability-expanded'
        frozen=json.loads((out/'frozen.json').read_text());model=load(out/(MODEL_ID+'.json'),frozen['modelSha256'])
        self.assertEqual(frozen['sourceHashes'],hashes());self.assertFalse(model['prospectiveActivation'])
        row=next(r for r in ReadOnlyStore(out/'live-input-snapshot.sqlite3').records() if r['primary'])
        legs=[live_leg(l,row['featureReferences'][l['key']]) for l in row['legs']]
        self.assertEqual(predict(model,legs)['status'],'available')
    def test_actual_feature_audit_preserves_parity_and_records_missing_old_context(self):
        root=Path(__file__).resolve().parents[1];audit=json.loads((root/'reports/joint-probability-expanded/feature-audit.json').read_text())
        self.assertGreaterEqual(audit['caseCount'],70);self.assertEqual({c['size'] for c in audit['cases']},set(range(2,9)))
        self.assertLessEqual(audit['maxAbsoluteFeatureDifference'],1e-12);self.assertLessEqual(audit['maxProbabilityDifference'],1e-12)
        self.assertGreater(audit['savedContextCaseCount'],0)
        self.assertTrue(audit['oldArchivePathUnavailableReasons'])
        for c in audit['cases']:
            if c['savedArchiveDifference'] is not None:self.assertLessEqual(c['savedArchiveDifference'],1e-12)

if __name__=='__main__':unittest.main()
