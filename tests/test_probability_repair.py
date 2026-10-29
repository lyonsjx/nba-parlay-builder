"""Credential-free checks of chronology, coherent probabilities and outcome joins."""
import json
import hashlib
from pathlib import Path
import sqlite3
import tempfile
import unittest

import numpy as np

from probability_audit import read, validate_ticket
from probability_repair import selection_proxy
from probability_repair_data import features, build, CONTEXT_NAMES
from probability_repair_models import fit, predict


def history():
    return [{'id': f'past-{i}', 'date': f'2024-11-{i:02d}', 'team': 'AAA', 'MIN': 30.,
             'PTS': i, 'REB': 5, 'AST': 4, 'FG3M': 2} for i in range(1, 11)]


class WholeSlateTrialTests(unittest.TestCase):
    def fixture(self, gid='0022601001'):
        from datetime import datetime, timezone
        now=datetime(2026,10,28,1,tzinfo=timezone.utc)
        game={'id':gid,'status':1,'startsAt':'2026-10-28T03:00:00Z',
              'home':{'abbreviation':'AAA','id':'1'},'away':{'abbreviation':'BBB','id':'2'}}
        rows=[{'id':f'fanduel:{gid}:{i}:PTS:10','book':'fanduel','gameId':gid,'playerId':str(i),
               'metric':'PTS','threshold':10,'team':'AAA','teamId':'1','identityStatus':'verified',
               'name':'Player '+str(i),'startsAt':game['startsAt'],'gameStatus':1,
               'checkedAt':now.isoformat(),'updatedAt':now.isoformat(),'american':-200,'decimal':1.5,
               'priceStale':False,'offerUnavailable':False,'dataQuality':{'modelBlocked':False},
               'recommendation':{'version':'season-blend-v1','currentSeason':'2026-27','asOfDate':'2026-10-27',
                   'status':'ready','eligible':True,'estimatedHit':80,'effectiveGames':20}} for i in range(1,5)]
        schedule={'date':'2026-10-27','season':'2026-27','fetchedAt':now.isoformat(),'games':[game]}
        detail={'gameId':gid,'book':'fanduel','metric':'PTS','status':'ready','checkedAt':now.isoformat(),
                'board':{'status':'ready','game':game,'date':schedule['date'],'book':'fanduel','metric':'PTS','rows':rows}}
        return now,schedule,game,rows,detail

    def test_full_stat_population_does_not_require_fresh_prices_but_solver_does(self):
        from whole_slate_trial import pool_for, solve, POLICY
        now,s,g,rows,d=self.fixture()
        for row in rows:row['checkedAt']=row['updatedAt']='2026-10-28T00:00:00Z'
        pool,_,_=pool_for(s,g,'fanduel',[d],now)
        self.assertEqual(len(pool),4)
        settings={**json.loads(POLICY.read_text())['settings'],'book':'fanduel','gameId':g['id'],'now':now.timestamp()*1000}
        result=solve(pool,settings)
        self.assertIsNone(result['primary'])
        self.assertEqual(result['diagnostics']['removed']['staleOrStarted'],4)

    def test_latest_failure_or_withdrawal_cannot_resurrect_an_old_board(self):
        from copy import deepcopy
        from whole_slate_trial import pool_for
        now,s,g,rows,d=self.fixture();failed=deepcopy(d)
        d['checkedAt']='2026-10-28T00:59:00Z';failed['status']='failed'
        pool,_,metrics=pool_for(s,g,'fanduel',[failed,d],now)
        self.assertEqual(pool,[])
        self.assertEqual(metrics['PTS'],'failed_or_expired_board')

    def test_wrong_identity_future_observation_and_started_games_are_excluded(self):
        from copy import deepcopy
        from whole_slate_trial import pool_for
        now,s,g,rows,d=self.fixture()
        d['checkedAt']='2026-10-28T01:00:01Z'
        self.assertEqual(pool_for(s,g,'fanduel',[d],now)[0],[])
        d['checkedAt']=now.isoformat();rows[0]['gameId']='0022609999'
        self.assertEqual(len(pool_for(s,g,'fanduel',[d],now)[0]),3)
        begun=deepcopy(g);begun['startsAt']=now.isoformat()
        self.assertEqual(pool_for(s,begun,'fanduel',[d],now)[0],[])

    def test_real_selector_excludes_confirmed_out_and_never_reads_candidate_predictions(self):
        from copy import deepcopy
        from whole_slate_trial import solve, POLICY
        now,s,g,rows,d=self.fixture()
        rows[0]['pregame']={'availability':{'confirmedUnavailable':True,'blockedUntil':g['startsAt']}}
        settings={**json.loads(POLICY.read_text())['settings'],'book':'fanduel','gameId':g['id'],'now':now.timestamp()*1000,'maxRuntimeMs':1000}
        a=solve(rows,settings)
        changed=deepcopy(rows)
        for i,r in enumerate(changed):r['candidateProbability']=i/10
        b=solve(changed,settings)
        self.assertIsNotNone(a['primary'])
        self.assertEqual(a['primary']['id'],b['primary']['id'])
        self.assertTrue(all(l['playerId']!='1' for t in [a['primary'],*a['alternatives']] for l in t['legs']))

    def test_whole_slate_continues_after_failure_and_repeated_runs_do_not_duplicate(self):
        from contextlib import ExitStack
        from datetime import timedelta
        from types import SimpleNamespace
        from unittest.mock import patch
        import whole_slate_trial as w
        now,s,g,rows,d=self.fixture()
        s['games']=[self.fixture('002260100'+str(i))[2] for i in range(1,4)]
        cohort={'at':(now-timedelta(hours=1)).isoformat(),'policy':json.loads(w.POLICY.read_text()),'sources':{}}
        def pull(dest,*args):
            dest.mkdir(parents=True);(dest/'schedule.json').write_text(json.dumps(s))
            (dest/'evidence.json').write_text('[]');(dest/'manifest.json').write_text('{}')
            with sqlite3.connect(dest/'research.sqlite3') as db:db.execute('CREATE TABLE boards(payload TEXT)')
            return {'sourceHashes':{}}
        def pool(schedule,game,book,*args):
            if game['id'].endswith('1'):raise ValueError('isolated_game_failure')
            return self.fixture(game['id'])[3],{},{}
        with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
            for name,value in [('research_path',lambda p:Path(p)),('frozen',lambda p:(cohort,{},{})),('utc',lambda:now),
                    ('pull',pull),('selector_sources',lambda:[]),('pool_for',pool),('MinutesChallenger',lambda:SimpleNamespace(model={})),
                    ('ticket_rows',lambda rows,*args:rows),('solve',lambda *args:{'status':'no-valid-ticket','diagnostics':{},'search':{}}),
                    ('leg_forecast',lambda leg,*args:{'leg':leg,'missing':{},'probabilities':{'production':.8,'candidate':.7}}),
                    ('evaluate',lambda *args:{k:0 for k in ('capturedGames','capturedDates','uniqueMarginals','uniquePrimaryTickets','states','promotionAllowed')})]:
                stack.enter_context(patch.object(w,name,value))
            first=w.run(folder)
            self.assertEqual(sum(r['newMarginals'] for r in first['coverage']),8)
            self.assertEqual(len({r['gameId'] for r in first['coverage'] if r['status']=='captured'}),2)
            self.assertEqual(len(w.read_batches(folder,cohort)),2)
            now+=timedelta(minutes=1)
            second=w.run(folder)
            self.assertEqual(sum(r['newMarginals'] for r in second['coverage']),0)
            path=next(Path(folder).glob('runs/*/captures/*/forecasts.json'))
            path.write_text(path.read_text()+' ')
            with self.assertRaisesRegex(ValueError,'changed_forecast_file'):w.read_batches(folder,cohort)

    def test_retained_official_out_snapshot_is_applied_without_provider_access(self):
        from unittest.mock import patch
        from whole_slate_trial import ticket_rows, solve, POLICY
        now,s,g,rows,d=self.fixture()
        pg={'retrievedAt':now.isoformat(),'snapshotId':'fixture',
            'rosters':{g['id']:{'teams':[{'team':g['home'],'fetchedAt':now.isoformat(),
                'players':[{'id':r['playerId'],'name':r['name']} for r in rows]}]}},
            'sources':[{'records':[{'name':rows[0]['name'],'team':'AAA','status':'Out','confirmed':True,
                'gameScoped':True,'gameDate':s['date'],'matchup':'BBB@AAA',
                'reportedAt':now.isoformat(),'retrievedAt':now.isoformat()}]}]}
        with tempfile.TemporaryDirectory() as folder, patch('pregame_sources.PublicSources.fetch',side_effect=AssertionError('network')):
            root=Path(folder);(root/'pregame.json').write_text(json.dumps(pg))
            prepared=ticket_rows(rows,g,root,now)
        self.assertTrue(prepared[0]['pregame']['availability']['confirmedUnavailable'])
        result=solve(prepared,{**json.loads(POLICY.read_text())['settings'],'book':'fanduel','gameId':g['id'],'now':now.timestamp()*1000})
        self.assertTrue(all(l['playerId']!='1' for l in result['primary']['legs']))

    def test_missing_history_remains_missing_and_cannot_invent_candidate_support(self):
        from whole_slate_trial import leg_forecast
        now,s,g,rows,d=self.fixture()
        with tempfile.TemporaryDirectory() as folder:
            p=leg_forecast(rows[0],folder,{}, {}, {},now)
            self.assertEqual(p['probabilities'],{'production':.8})
            self.assertIn('history',p['missing'])


class ProbabilityRepairTests(unittest.TestCase):
    def test_exact_inventory_delta_and_frozen_models_preserved(self):
        from probability_repair_audit_guard import before_probability_repair, ROOT
        audit = json.loads((ROOT / 'docs/probability-repair-source-hashes.json').read_text())
        for path, expected in audit['priorHashes'].items():
            raw = (ROOT / path).read_bytes()
            self.assertEqual(hashlib.sha256(before_probability_repair(path, raw)).hexdigest(), expected)
            with self.assertRaises(AssertionError):
                before_probability_repair(path, raw + b'\n')
        for path, expected in audit['preservedFrozen'].items():
            if (ROOT / path).exists():
                self.assertEqual(hashlib.sha256((ROOT / path).read_bytes()).hexdigest(), expected, path)

    def test_same_date_future_and_duplicate_history_rejected(self):
        for rows in (history() + [dict(history()[0], id='new', date='2024-12-01')],
                     history() + [history()[0]]):
            with self.assertRaises(ValueError):
                features(rows, [], '2024-12-01', 'AAA', 'PTS', [5, 10])

    def test_baseline_exact_posterior_and_monotone_history_distributions(self):
        p, x, meta = features([], history(), '2024-12-01', 'AAA', 'PTS', [5, 10, 15])
        np.testing.assert_allclose(p[:, 0], [6.5/11, 1.5/11, .5/11])
        self.assertTrue(np.all(np.diff(p, axis=0) <= 0))
        self.assertLess(meta['through'], '2024-12-01')
        self.assertEqual(x.shape, (len(CONTEXT_NAMES),))

    def test_target_result_and_minutes_cannot_change_own_features_or_eligibility(self):
        prior = {'p': history()}
        first = {'id': 'future1', 'date': '2024-12-01', 'team': 'AAA', 'MIN': 1., 'PTS': 0}
        second = dict(first, id='future2', date='2024-12-02', PTS=5)
        a, _ = build({'p': [first, second]}, prior, 'PTS')
        b, _ = build({'p': [dict(first, PTS=60, MIN=48), second]}, prior, 'PTS')
        mask = a['date'] == first['date']
        np.testing.assert_equal(a['probabilities'][mask], b['probabilities'][mask])
        np.testing.assert_equal(a['X'][mask], b['X'][mask])
        self.assertTrue(np.all(a['y'][mask] != b['y'][mask]))
        self.assertFalse(np.array_equal(a['probabilities'][~mask], b['probabilities'][~mask]))

    def test_probability_fit_is_monotone_and_has_no_access_to_prediction_labels(self):
        rng = np.random.default_rng(7)
        base = np.linspace(.03, .97, 1000)
        d = {'probabilities': np.column_stack([base, base ** .7, base ** 1.2, base ** .9]),
             'X': np.zeros((1000, len(CONTEXT_NAMES))), 'y': (rng.random(1000) < base ** 1.5).astype(int),
             'date': np.repeat('2024-12-01', 1000)}
        for family in ('calibration', 'history_stack'):
            model = fit(d, family, .01)
            q = predict(model, d)
            self.assertTrue(model['converged'])
            self.assertTrue(np.all(np.diff(q) >= 0))
            self.assertTrue(np.all((q > 0) & (q < 1)))
            np.testing.assert_equal(q, predict(model, {k: v for k, v in d.items() if k != 'y'}))
            self.assertLess(np.mean((q - d['y'])**2), np.mean((base - d['y'])**2))
            bad = json.loads(json.dumps(model)); bad['coefficients'][1] = -100
            with self.assertRaises(ValueError):
                predict(bad, d)

    def test_selection_contracts_do_not_use_candidate_predictions_or_results(self):
        n = 10
        d = {'player': np.array([str(i) for i in range(n)]), 'game': np.repeat('g', n),
             'target': np.full(n, 5), 'date': np.repeat('2025-01-01', n), 'y': np.ones(n),
             'probabilities': np.column_stack([np.linspace(.75, .9, n)] * 4)}
        a = selection_proxy([('PTS', d, np.full(n, .4))])
        d['y'][:4] = 0  # Unchosen low-ranked outcomes cannot affect this ticket.
        b = selection_proxy([('PTS', d, np.linspace(.99, .1, n))])
        self.assertEqual(a[0]['p'], b[0]['p'])
        self.assertEqual(a[0]['y'], b[0]['y'])

    def test_snapshot_connection_is_read_only(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'test.sqlite3'
            with sqlite3.connect(path) as db:
                db.execute('CREATE TABLE x (v INTEGER)')
            with read(path) as db:
                with self.assertRaises(sqlite3.OperationalError):
                    db.execute('INSERT INTO x VALUES (1)')

    def test_forward_reconstruction_requires_complete_matching_pregame_history(self):
        from datetime import datetime, timezone
        from probability_forward import reconstruct
        past = [dict(g, date=g['date'].replace('2024', '2025')) for g in history()]
        now = datetime(2026, 10, 27, 22, tzinfo=timezone.utc)
        leg = {'startsAt': '2026-10-28T00:00:00Z', 'team': 'AAA', 'metric': 'PTS', 'threshold': 5,
               'recommendation': {'currentSeason': '2026-27', 'priorSeason': '2025-26',
                  'asOfDate': '2026-10-27', 'current': {'n': 0, 'hits': 0}, 'prior': {'n': 10, 'hits': 6},
                  'estimatedHit': 100 * 6.5/11}}
        ref = {'available': True, 'asOfDate': '2026-10-27', 'earlier': past}
        data, _ = reconstruct(leg, ref, past, now)
        self.assertAlmostEqual(data['probabilities'][0, 0], 6.5/11)
        with self.assertRaisesRegex(ValueError, 'already_started'):
            reconstruct(dict(leg, startsAt='2026-10-27T21:00:00Z'), ref, past, now)
        with self.assertRaisesRegex(ValueError, 'incomplete_history'):
            reconstruct(leg, ref, past[:-1], now)
        leg['recommendation']['prior']['hits'] = 8
        with self.assertRaisesRegex(ValueError, 'hit_count'):
            reconstruct(leg, ref, past, now)

    def test_joint_stage_rejects_overlap_and_changed_prediction_files(self):
        from probability_joint_repair import dataset
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); file = root / 'chronologicalReused-PTS.npz'
            np.savez_compressed(file, representative=np.array([True]), date=np.array(['2025-02-13']))
            (root / 'manifest.json').write_text(json.dumps({file.name: hashlib.sha256(file.read_bytes()).hexdigest()}))
            with self.assertRaisesRegex(ValueError, 'overlapping_fit'):
                dataset(root, 'chronologicalReused', ['2025-02-15','2025-04-13'], '2025-02-14')
            file.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'changed_prediction_archive'):
                dataset(root, 'chronologicalReused', ['2025-02-15','2025-04-13'], '2025-02-14')

    def test_joint_calibration_respects_marginal_probability_bounds(self):
        from probability_joint_repair import bounded
        model = {'family': 'calibration', 'names': ['season_blend'], 'mean': [0], 'scale': [1],
                 'coefficients': [10, 0]}
        rows = [{'q': .5, 'lower': .2, 'upper': .7, 'date': '2025-03-01', 'y': 1}]
        q, count = bounded(model, rows)
        self.assertEqual((float(q[0]), count), (.7, 1))
        model['coefficients'][0] = -10
        q, count = bounded(model, rows)
        self.assertEqual((float(q[0]), count), (.2, 1))

    def test_outcome_audit_rejects_wrong_identity_and_marginal_product(self):
        from datetime import datetime, timezone
        now = datetime(2026, 1, 2, tzinfo=timezone.utc)
        leg = {'id': 'l', 'gameId': 'g', 'playerId': 'p', 'metric': 'PTS', 'threshold': 10,
               'startsAt': '2026-01-01T00:00:00Z', 'recommendation': {'estimatedHit': 80}}
        box = {'id': 'g', 'status': 3, 'players': {'p': {'played': True, 'statistics': {'points': 12}}}}
        saved = {'status': 'won', 'outcome': 1, 'legs': [{'id': 'l', 'gameId': 'g', 'playerId': 'p',
                                                       'actual': 12, 'status': 'won'}]}
        payload = {'legs': [leg], 'models': {'A': {'probability': .8}}}
        validate_ticket(payload, saved, {'g': box}, now)
        with self.assertRaises(ValueError):
            validate_ticket(payload, saved, {'g': dict(box, id='wrong')}, now)
        payload['models']['A']['probability'] = .9
        with self.assertRaisesRegex(ValueError, 'product'):
            validate_ticket(payload, saved, {'g': box}, now)

class SelectedCalibrationTests(unittest.TestCase):
    def fixture(self):
        from datetime import datetime, timezone
        from selected_trial import ROOT, digest
        model = {'leg': {'shift': -.5}, 'joint': {'shift': -.3}}
        legs = [{'id': str(i), 'gameId': 'g', 'playerId': str(i), 'metric': 'PTS', 'threshold': 10,
                 'startsAt': '2026-10-28T00:00:00Z', 'recommendation': {'estimatedHit': 80}}
                for i in range(2)]
        sources = ('recommendations.py','selected_game_lab.py','selected_game_worker.py',
                   'web/automatic-optimizer.mjs','web/lab-frontier.mjs','exact_shadow.py')
        p = {'id': 'ticket', 'slate': '2026-10-27', 'eligible': True, 'legs': legs, 'book': 'fixture',
             'capturedAt': '2026-10-27T20:00:00Z', 'predictedAt': '2026-10-27T20:00:01Z',
             'selection': 'primary', 'cohort': {'captureSource': 'selected-game-lab-v1',
                 'sourceHashes': {name:digest(ROOT/name) for name in sources}},
             'baseline': {'modelId':'season-blend-v1', 'probability': .64, 'probabilities':[.8,.8]},
             'challenger': {'status':'unavailable'}}
        receipt = {'eligible':True,'committedAt':'2026-10-27T20:00:02Z','earliestTipoff':'2026-10-28T00:00:00Z'}
        return p,receipt,model,datetime(2026,10,27,21,tzinfo=timezone.utc)

    def test_selected_intercept_weights_dates_and_games_not_snapshot_count(self):
        from selected_calibration import observation_weights, fit_shift, adjusted
        rows = [{'date':'2026-10-22','game':'a','p':.9,'y':0}]*10 + [
                {'date':'2026-10-22','game':'b','p':.8,'y':1},
                {'date':'2026-10-23','game':'c','p':.8,'y':0}]
        weights = observation_weights(rows)
        np.testing.assert_allclose([weights[:10].sum(),weights[10],weights[11]],[.25,.25,.5])
        model = fit_shift(rows)
        self.assertLess(model['shift'],0)
        self.assertTrue(np.all(np.diff(adjusted([.2,.5,.8],model['shift']))>0))
        with self.assertRaises(ValueError): fit_shift(rows,ridge=.01)

    def test_selected_prediction_rejects_duplicates_and_obeys_event_bounds(self):
        from selected_calibration import predict
        p,r,m,now = self.fixture()
        for shift in (-100,100):
            m['joint']['shift']=shift; q=predict(m,p['legs'])
            self.assertLessEqual(q['probability'],min(q['legProbabilities']))
            self.assertGreaterEqual(q['probability'],max(0,sum(q['legProbabilities'])-1))
        with self.assertRaises(ValueError): predict(m,[p['legs'][0]]*2)
        p['legs'][0]['recommendation']['estimatedHit']=float('nan')
        with self.assertRaises(ValueError): predict(m,p['legs'])

    def test_real_selection_receipts_and_exact_baseline_are_required(self):
        from copy import deepcopy
        from selected_trial import source_row
        p,r,m,now=self.fixture()
        row=source_row(p,r,m,now)
        self.assertEqual(row['selection'],'primary')
        self.assertEqual(row['comparators'],{'production':.64})
        for field,value in [('eligible',False),('committedAt','2026-10-28T00:01:00Z'),
                            ('earliestTipoff','2026-10-28T00:02:00Z')]:
            with self.assertRaises(ValueError): source_row(p,dict(r,**{field:value}),m,now)
        for value in (.8,float('nan')):
            q=deepcopy(p);q['baseline']['probability']=value
            with self.assertRaises(ValueError): source_row(q,r,m,now)
        q=deepcopy(p);q['cohort']['captureSource']='old-automatic-selector'
        with self.assertRaises(ValueError): source_row(q,r,m,now)
        q=deepcopy(p);q['cohort']['sourceHashes'].pop('selected_game_lab.py')
        with self.assertRaises(ValueError): source_row(q,r,m,now)

    def test_challenger_cannot_be_invented_or_joined_to_different_contracts(self):
        from selected_trial import source_row
        p,r,m,now=self.fixture()
        p['challenger']={'status':'available','probability':.64,'legs':[
            {'legId':'wrong','status':'available','probability':.8}]}
        with self.assertRaisesRegex(ValueError,'contract_mismatch'): source_row(p,r,m,now)

    def test_changed_or_late_local_prediction_cannot_be_scored(self):
        from datetime import datetime, timezone
        from selected_trial import source_row, validate_batch, durable, digest, PROTOCOL
        import selected_trial,selected_calibration
        p,r,m,now=self.fixture(); row=source_row(p,r,m,now)
        m.update(sourceSha256=digest(Path(selected_calibration.__file__)),protocolSha256=digest(PROTOCOL))
        encoded=(json.dumps(m,indent=2)+'\n').encode()
        content={'createdAt':now.isoformat(),'model':m,'protocol':json.loads(PROTOCOL.read_text()),
                 'captureCodeSha256':digest(Path(selected_trial.__file__)), 'rows':[row],
                 'freeze':{'at':'2026-10-27T20:30:00Z','artifactSha256':hashlib.sha256(encoded).hexdigest()}}
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);durable(root/'forecasts.json',content)
            receipt={'eligible':True,'committedAt':'2026-10-27T21:00:01Z','forecastSha256':digest(root/'forecasts.json')}
            durable(root/'receipt.json',receipt)
            validate_batch(root)
            receipt['committedAt']='2026-10-28T00:00:01Z'
            (root/'receipt.json').write_text(json.dumps(receipt))
            with self.assertRaisesRegex(ValueError,'late_forecast'):validate_batch(root)
            receipt['committedAt']='2026-10-27T21:00:01Z';(root/'receipt.json').write_text(json.dumps(receipt))
            content['model']['leg']['shift']=-2
            (root/'forecasts.json').write_text(json.dumps(content))
            receipt['forecastSha256']=digest(root/'forecasts.json');(root/'receipt.json').write_text(json.dumps(receipt))
            with self.assertRaisesRegex(ValueError,'changed_frozen_model'):validate_batch(root)

    def test_calendar_blocks_do_not_treat_duplicated_tickets_as_new_dates(self):
        from datetime import date, timedelta
        from selected_trial import day_interval
        rows=[{'date':str(date(2026,10,27)+timedelta(days=i)), 'y':i%2,
               'candidate':{'probability':.3},'comparators':{'production':.8}} for i in range(30)]
        a=day_interval(rows,'production',7,repetitions=100)
        b=day_interval(rows*10,'production',7,repetitions=100)
        np.testing.assert_allclose(a,b)
        self.assertIsNone(day_interval(rows[:2]*1000,'production',2))

    def test_scientific_gate_never_passes_small_or_missing_comparator_evidence(self):
        from selected_trial import source_row, gate, PROTOCOL
        p,r,m,now=self.fixture();row=source_row(p,r,m,now);row['y']=0
        result=gate([row],1,now,json.loads(PROTOCOL.read_text()),pending=1)
        self.assertFalse(result['promotionAllowed'])
        self.assertIn('minutes:insufficient_paired_support',result['reasons'])
        self.assertIn('fixed_evaluation_period_not_complete',result['reasons'])
        self.assertIn('unresolved_outcomes',result['reasons'])

    def test_repeated_batches_do_not_reduce_unique_contract_coverage(self):
        from unittest.mock import patch
        from selected_trial import source_row,evaluate,canonical,PROTOCOL
        p,r,m,now=self.fixture();row=source_row(p,r,m,now)
        c={'freeze':{'artifactSha256':'same'}, 'population':[['primary',canonical(p['legs'])]],
           'rows':[row],'protocol':json.loads(PROTOCOL.read_text())}
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);path=root/'exact.sqlite3'
            with sqlite3.connect(path) as db:db.execute('CREATE TABLE final_games(game_id TEXT,payload TEXT)')
            with patch('selected_trial.verified_snapshot',return_value=(path,'hash')), \
                 patch('selected_trial.validate_batch',return_value=(c,{'committedAt':'2026-10-27T21:00:01Z'})):
                evaluate(root,['first','repeated'],root/'result.json')
            result=json.loads((root/'result.json').read_text())
            self.assertEqual(result['modeledPrimaryCoverage'],1)
            self.assertEqual(sum(result['states'].values()),1)

class MinutesSupportTests(unittest.TestCase):
    def games(self,n=10,minutes=12):
        return [dict(g,MIN=minutes,team='AAA') for g in history()[:n]]

    def test_bench_and_two_game_history_are_supported_without_inventing_games(self):
        from minutes_support import context
        for n in (2,10):
            c=context(self.games(n),[],'2024-12-01','AAA','PTS')
            self.assertEqual(c['historyN'],n)
            self.assertAlmostEqual(c['projectedMinutes'],12)
            self.assertFalse(c['v1Supported'])
        with self.assertRaises(ValueError):context([],[],'2024-12-01','AAA','PTS')
        with self.assertRaises(ValueError):context(self.games(2),[],'2024-12-01','BBB','PTS')

    def test_minutes_repair_refuses_future_duplicate_and_invalid_history(self):
        from minutes_support import context
        for gs in (self.games()+[self.games()[0]], [dict(self.games()[0],MIN=0)],
                   [dict(self.games()[0],date='2024-12-01')]):
            with self.assertRaises(ValueError):context(gs,[],'2024-12-01','AAA','PTS')

    def test_existing_supported_context_values_are_preserved(self):
        from minutes_support import context
        from minutes_challenger import context as frozen_context
        gs=sorted(self.games(10,30),key=lambda g:g['date'],reverse=True)
        a=context(gs[:3],gs[3:],'2024-12-01','AAA','PTS')
        b=frozen_context(gs[:3],gs[3:],'AAA','PTS')
        np.testing.assert_allclose(a['values'],b['values'])
        self.assertTrue(a['v1Supported'])

    def test_target_outcome_minutes_cannot_change_minutes_repair_features(self):
        from minutes_support import build
        past={'p':self.games(10)}
        g={'id':'new','date':'2024-12-01','team':'AAA','MIN':1,'PTS':0,'REB':0,'AST':0,'FG3M':0}
        a,_=build({'p':[g]},past)
        b,_=build({'p':[dict(g,MIN=48,PTS=60,REB=30,AST=25,FG3M=10)]},past)
        np.testing.assert_equal(a['X'],b['X'])
        np.testing.assert_equal(a['representative'],b['representative'])
        self.assertFalse(np.array_equal(a['y'],b['y']))

    def test_broad_minutes_model_stays_monotone_and_does_not_need_labels(self):
        from minutes_support import context,vector,fit,probabilities
        c=context(self.games(2),[],'2024-12-01','AAA','PTS')
        p=np.linspace(.1,.9,100)
        X=np.array([vector(float(v),'PTS',c) for v in p]);y=(np.arange(100)%3==0).astype(float)
        m=fit({'X':X,'y':y,'w':np.ones(100)})
        q=probabilities(m,X)
        self.assertTrue(np.all(np.diff(q)>0))
        self.assertTrue(np.all(np.isfinite(q)))
        self.assertFalse(m['productionActive'])

class MinutesInputTests(unittest.TestCase):
    def test_history_requires_matching_identity_counts_hash_and_availability(self):
        from datetime import datetime,timezone
        from minutes_trial import history_for
        from probability_repair_data import digest
        from recommendations import posterior_parameters
        now=datetime(2026,10,27,23,tzinfo=timezone.utc)
        games=[dict(g,date=g['date'].replace('2024','2026').replace('-11-','-10-')) for g in history()[:2]]
        a,b,_=posterior_parameters(1,2,0,0,False)
        leg={'playerId':'p','metric':'PTS','threshold':2,'team':'AAA','recommendation':{
            'currentSeason':'2026-27','priorSeason':'2025-26','seasonType':'Regular Season','asOfDate':'2026-10-27',
            'current':{'n':2,'hits':1},'prior':{'n':0,'hits':0},'roleChanged':False,'estimatedHit':100*a/(a+b)}}
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);records=[]
            for season,gs in [('2026-27',games),('2025-26',[])]:
                name=f'p_{season}_Regular_Season.json';data={'player':{'id':'p'},'season':season,'seasonType':'Regular Season',
                    'fetchedAt':'2026-10-27T22:00:00Z','games':gs}
                (root/name).write_text(json.dumps(data));records.append({'name':name,'status':'copied','sha256':digest(root/name)})
            manifest=root/'manifest.json';manifest.write_text(json.dumps({'records':records}))
            cur,old,refs=history_for(leg,root,now);self.assertEqual((len(cur),len(old)),(2,0))
            path=root/records[0]['name'];data=json.loads(path.read_text());data['player']['id']='wrong';path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError,'hash_changed'):history_for(leg,root,now)
            records[0]['sha256']=digest(path);manifest.write_text(json.dumps({'records':records}))
            with self.assertRaisesRegex(ValueError,'player_or_season'):history_for(leg,root,now)
            data['player']['id']='p';data['fetchedAt']='2026-10-28T01:00:00Z';path.write_text(json.dumps(data))
            records[0]['sha256']=digest(path);manifest.write_text(json.dumps({'records':records}))
            with self.assertRaisesRegex(ValueError,'not_available_yet'):history_for(leg,root,now)

class StratifiedMinutesTests(unittest.TestCase):
    def test_support_regimes_are_exclusive_and_frozen_v1_is_preserved(self):
        from minutes_stratified import regimes, probabilities
        from minutes_support import FEATURES
        from minutes_challenger import MinutesChallenger
        old=MinutesChallenger().model
        plain={'features':list(FEATURES),'coefficients':[1.]+[0.]*(len(FEATURES)-1),
               'means':[0.]*len(FEATURES),'scales':[1.]*len(FEATURES)}
        model={'models':{'v1':old,**{k:plain for k in ('bench','newteam','sparse')}}}
        X=np.zeros((4,len(FEATURES)));X[:,0]=1.;X[:,1]=1.;X[:,7]=1.;X[:,12]=4.
        X[1,14]=1.;X[2,7]=.2;X[3,15]=1.;X[3,7]=.2;X[3,14]=1.
        self.assertEqual(regimes(X).tolist(),['v1','bench','newteam','sparse'])
        q=probabilities(model,X)
        z=(X[0,:12]-old['means'])/old['scales']@np.array(old['coefficients'])
        self.assertAlmostEqual(q[0],1/(1+np.exp(-np.clip(z,-35,35))))
        np.testing.assert_allclose(q[1:],1/(1+np.exp(-1)))
        for row in X:
            xx=np.tile(row,(10,1));xx[:,0]=np.linspace(-3,3,10)
            self.assertTrue(np.all(np.diff(probabilities(model,xx))>0))


class LabCalibrationSetupTests(unittest.TestCase):
    def fixture(self, day='2026-12-02', role='primary', book='fanduel'):
        from copy import deepcopy
        from lab_calibration import policy, REQUIRED_SOURCES
        from selected_trial import fingerprint
        rules=deepcopy(policy());rules['datePlanConfirmed']=True
        hashes={name:'verified-source' for name in REQUIRED_SOURCES}
        now=day+'T22:00:00Z';tip=day+'T23:00:00Z';gid='0022601001'
        legs=[{'id':str(i),'gameId':gid,'playerId':str(i),'metric':'PTS','threshold':10,
               'startsAt':tip,'checkedAt':now,'updatedAt':now,'identityStatus':'verified',
               'book':book,'gameStatus':1,'recommendation':{'version':'season-blend-v1',
               'asOfDate':day,'status':'ready','eligible':True,'estimatedHit':80}} for i in (1,2,3)]
        p={'id':'sample-'+book,'slate':day,'book':book,'selection':role,'legs':legs,
           'capturedAt':now,'predictedAt':now,'eligible':True,
           'cohort':{'captureSource':'lab-calibration-defaults-v1','sourceHashes':hashes,
                     'settingsSha256':fingerprint(rules['settings'])},
           'baseline':{'modelId':'season-blend-v1','probabilities':[.8]*3,'probability':.8**3}}
        r={'eligible':True,'committedAt':now,'earliestTipoff':tip}
        return p,r,rules,hashes

    def label(self,p):
        return {'status':'lost','outcome':0,'legs':[{'id':l['id'],'status':'won' if i else 'lost'} for i,l in enumerate(p['legs'])]}

    def test_protected_game_uses_real_tipoff_date_and_never_queries_labels(self):
        from lab_calibration import audit_records
        p,r,rules,hashes=self.fixture('2026-10-28');p['slate']='2026-10-26'
        def forbidden(_):raise AssertionError('Protected label was accessed')
        rows,excluded,_=audit_records([(p,r)],forbidden,rules,hashes)
        self.assertFalse(rows);self.assertEqual(excluded,{'protected_evaluation_game':1})

    def test_current_lab_reserved_records_are_not_relabelled_development(self):
        from lab_calibration import eligibility
        p,r,rules,hashes=self.fixture('2026-11-30')
        p['cohort']['captureSource']='selected-game-lab-v1'
        with self.assertRaisesRegex(ValueError,'protected_evaluation_game'):eligibility(p,r,rules,hashes)

    def test_old_optimizer_and_changed_sources_are_rejected(self):
        from copy import deepcopy
        from lab_calibration import eligibility
        p,r,rules,hashes=self.fixture('2026-10-24');p['cohort']['captureSource']='older-exact'
        with self.assertRaisesRegex(ValueError,'different_selector_population'):eligibility(p,r,rules,hashes)
        p,r,rules,hashes=self.fixture();p=deepcopy(p);p['cohort']['sourceHashes']['recommendations.py']='changed'
        with self.assertRaisesRegex(ValueError,'changed_selector_source'):eligibility(p,r,rules,hashes)

    def test_receipts_prices_product_and_timezone_are_enforced(self):
        from copy import deepcopy
        from lab_calibration import eligibility
        p,r,rules,hashes=self.fixture()
        self.assertEqual(eligibility(p,r,rules,hashes),'leg')
        for modify,reason in [
            (lambda a,b:b.update(committedAt=a['legs'][0]['startsAt']),'invalid_or_late_receipt'),
            (lambda a,b:a['legs'][0].update(checkedAt='2026-12-02T21:00:00Z'),'stale_or_future_price'),
            (lambda a,b:a['baseline'].update(probability=.9),'baseline_product_mismatch'),
            (lambda a,b:a['legs'][0].update(startsAt='2026-12-02T23:00:00'),'timezone_required')]:
            a,b=deepcopy(p),deepcopy(r);modify(a,b)
            with self.assertRaisesRegex(ValueError,reason):eligibility(a,b,rules,hashes)

    def test_future_dates_require_confirmation_and_same_population(self):
        from lab_calibration import eligibility
        p,r,rules,hashes=self.fixture();rules['datePlanConfirmed']=False
        with self.assertRaisesRegex(ValueError,'dates_unconfirmed'):eligibility(p,r,rules,hashes)
        rules['datePlanConfirmed']=True;p['cohort']['captureSource']='selected-game-lab-v1'
        with self.assertRaisesRegex(ValueError,'different_collection_population'):eligibility(p,r,rules,hashes)

    def test_cross_book_duplicates_do_not_expand_training_sample(self):
        from lab_calibration import audit_records
        p,r,rules,hashes=self.fixture();q,s,_,_=self.fixture(book='bet365')
        calls=[]
        rows,excluded,_=audit_records([(p,r),(q,s)],lambda p:(calls.append(p['id']) or self.label(p)),rules,hashes)
        self.assertEqual(len(rows),1);self.assertEqual(len(calls),1)
        self.assertEqual(excluded,{'duplicate_contract_set_across_books_or_snapshots':1})

    def test_unfinished_or_dnp_is_not_a_training_loss(self):
        from lab_calibration import audit_records
        p,r,rules,hashes=self.fixture()
        rows,excluded,_=audit_records([(p,r)],lambda p:{'status':'ungradable','outcome':None},rules,hashes)
        self.assertFalse(rows);self.assertEqual(excluded,{'ungradable_or_unfinished':1})

    def test_many_overlapping_rows_cannot_satisfy_game_date_floors(self):
        from lab_calibration import training_support
        from lab_calibration_model import fit
        p,r,rules,_=self.fixture()
        rows=[{'payload':p,'receipt':r,'period':'leg','settlement':self.label(p)}]*1000
        result=training_support(rows,rules)
        self.assertEqual(result['counts']['leg']['contracts'],3)
        self.assertEqual(result['counts']['leg']['games'],1)
        self.assertFalse(result['trainable'])
        with self.assertRaisesRegex(ValueError,'insufficient_training_support'):fit(rows,rules)

    def test_leg_model_moves_overconfident_synthetic_forecasts_down(self):
        from lab_calibration_model import fit_offset,leg_features,leg_probabilities,LEG_FEATURES
        p,_,_,_=self.fixture();legs=p['legs']*100
        offset,X=leg_features(legs);y=np.array([0,1]*150)
        m=fit_offset(offset,X,y,np.ones(300)/300,1.0);m['features']=list(LEG_FEATURES)
        q=leg_probabilities(m,legs)
        self.assertTrue(np.all(q<.8));self.assertTrue(np.all(q>.5))
        self.assertLess(np.mean((q-y)**2),np.mean((.8-y)**2))
        with self.assertRaisesRegex(ValueError,'unregistered_penalty'):fit_offset(offset,X,y,np.ones(300)/300,.1)

    def test_model_monotonicity_and_joint_probability_bounds(self):
        from copy import deepcopy
        from lab_calibration_model import LEG_FEATURES,TICKET_FEATURES,predict,leg_probabilities
        p,_,_,_=self.fixture();model={'leg':{'features':list(LEG_FEATURES),'coefficients':[-.2,0,0,0,0]},
                                   'ticket':{'features':list(TICKET_FEATURES),'coefficients':[100,0,0,0]}}
        v=predict(model,p['legs'],'primary');self.assertLessEqual(v['probability'],min(v['legProbabilities']))
        model['ticket']['coefficients'][0]=-100;v=predict(model,p['legs'],'primary')
        self.assertGreaterEqual(v['probability'],max(0,sum(v['legProbabilities'])-len(p['legs'])+1))
        model['leg']['coefficients'][1]=-2
        with self.assertRaisesRegex(ValueError,'non_monotone'):leg_probabilities(model['leg'],p['legs'])

    def test_outside_or_unconfirmed_window_never_copies_production(self):
        from unittest.mock import patch
        from lab_calibration_trial import run
        from lab_calibration import ROOT
        p,r,rules,_=self.fixture();rules['datePlanConfirmed']=False
        target=ROOT/'reports/probability-repair/lab-calibration-v1/test-not-created'
        with patch('lab_calibration_trial.validate_registration',return_value={'policy':rules}),patch('lab_calibration_trial.pull') as pull:
            result=run(target);self.assertEqual(result['status'],'DATES_UNCONFIRMED');pull.assert_not_called()

    def test_new_experiment_cannot_write_inside_old_trial(self):
        from lab_calibration import ROOT,safe_output
        with self.assertRaisesRegex(ValueError,'separate_lab_research_output_required'):
            safe_output(ROOT/'reports/probability-repair/whole-slate-v1/trial')

    def capture_fixture(self, root, name='first'):
        from datetime import datetime, timezone
        from lab_calibration import sha
        p,_,rules,hashes=self.fixture()
        now=datetime(2026,12,2,22,tzinfo=timezone.utc)
        _,schedule,game,rows,detail=WholeSlateTrialTests().fixture()
        game['startsAt']=p['legs'][0]['startsAt']
        schedule.update(date=p['slate'],fetchedAt=now.isoformat())
        for row in rows:
            row.update(startsAt=game['startsAt'],checkedAt=now.isoformat(),updatedAt=now.isoformat())
            row['recommendation']['asOfDate']=p['slate']
        detail['checkedAt']=now.isoformat();detail['board']['date']=p['slate']
        output=Path(root)/'runs'/name;snapshot=output/'snapshot';snapshot.mkdir(parents=True)
        (snapshot/'schedule.json').write_text(json.dumps(schedule));(snapshot/'evidence.json').write_text('[]')
        with sqlite3.connect(snapshot/'research.sqlite3') as db:
            db.execute('CREATE TABLE boards(payload TEXT)');db.execute('CREATE TABLE final_games(game_id TEXT,payload TEXT)')
            db.execute('INSERT INTO boards VALUES(?)',(json.dumps(detail),))
        manifest={'slate':p['slate'],'createdAt':now.isoformat(),'sourceHashes':hashes,
                  'counts':{'boards':1,'final_games':0},
                  'files':{f.name:sha(f) for f in snapshot.iterdir()}}
        (snapshot/'manifest.json').write_text(json.dumps(manifest))
        registration={'registeredAt':'2026-12-01T00:00:00Z','policy':rules,'selectorSources':hashes}
        return now,output,registration

    def capture_dependencies(self, stack):
        from types import SimpleNamespace
        from unittest.mock import patch
        import lab_calibration_trial as trial
        # The real pool, Node Lab selector, ticket validator, SQLite extract
        # verifier and receipts run; these prevalidated comparator/history
        # fixtures do not stand in for a scientific prediction-quality check.
        for name,value in [('load_minutes',lambda _:({},{})),('load_selected',lambda _:({},{})),
                           ('MinutesChallenger',lambda:SimpleNamespace(model={})),
                           ('ticket_rows',lambda rows,*args:rows),
                           ('leg_forecast',lambda *args:{'missing':{}})]:
            stack.enter_context(patch.object(trial,name,value))

    def test_real_lab_capture_receipts_idempotence_and_input_tampering(self):
        from contextlib import ExitStack
        from lab_calibration_trial import capture_snapshot,batches
        with tempfile.TemporaryDirectory() as root, ExitStack() as stack:
            self.capture_dependencies(stack)
            now,output,registration=self.capture_fixture(root)
            coverage=capture_snapshot(root,output,registration,clock=lambda:now)
            self.assertEqual(coverage[0]['status'],'captured')
            self.assertEqual(coverage[1]['status'],'not_captured')
            stored=batches(root,registration);self.assertEqual(len(stored),1)
            self.assertTrue(stored[0][0]['tickets'])
            _,second,_=self.capture_fixture(root,'second')
            repeated=capture_snapshot(root,second,registration,clock=lambda:now)
            self.assertEqual(repeated[0]['status'],'already_captured')
            self.assertEqual(len(batches(root,registration)),1)
            (output/'snapshot/manifest.json').write_text('{}')
            with self.assertRaisesRegex(ValueError,'capture_identity_or_chronology'):batches(root,registration)

    def test_solver_finishing_after_tipoff_cannot_create_a_forecast(self):
        from contextlib import ExitStack
        from datetime import timedelta
        from lab_calibration_trial import capture_snapshot,batches
        with tempfile.TemporaryDirectory() as root, ExitStack() as stack:
            self.capture_dependencies(stack)
            now,output,registration=self.capture_fixture(root)
            ticks=iter([now,now,now+timedelta(hours=1)])
            coverage=capture_snapshot(root,output,registration,clock=lambda:next(ticks,now+timedelta(hours=1)))
            self.assertIn('invalid_or_late_receipt',coverage[0]['reason'])
            self.assertFalse(batches(root,registration))

    def test_missing_history_prevents_silent_selected_population_change(self):
        from contextlib import ExitStack
        from unittest.mock import patch
        from lab_calibration_trial import capture_snapshot,batches
        with tempfile.TemporaryDirectory() as root, ExitStack() as stack:
            self.capture_dependencies(stack)
            stack.enter_context(patch('lab_calibration_trial.leg_forecast',return_value={'missing':{'history':'future_history'}}))
            now,output,registration=self.capture_fixture(root)
            coverage=capture_snapshot(root,output,registration,clock=lambda:now)
            self.assertFalse(batches(root,registration))
            self.assertEqual(coverage[0]['reason'],'selected_history_unavailable: future_history')

    def test_holdout_can_be_captured_but_never_admitted_for_training(self):
        from lab_calibration import eligibility,audit_records
        p,r,rules,hashes=self.fixture('2027-01-02')
        self.assertEqual(eligibility(p,r,rules,hashes,allow_holdout=True),'holdout')
        def forbidden(_):raise AssertionError('Holdout outcome requested by training')
        rows,excluded,_=audit_records([(p,r)],forbidden,rules,hashes)
        self.assertFalse(rows);self.assertEqual(excluded,{'outside_development_period':1})

    def test_marginal_slices_do_not_count_shared_legs_as_new_observations(self):
        from copy import deepcopy
        from lab_calibration_trial import marginal_report
        p,_,_,_=self.fixture();p['candidate']={'legProbabilities':[.7]*3}
        q=deepcopy(p);q['selection']='alternative'
        report=marginal_report([(p,self.label(p)),(q,self.label(q))])
        self.assertEqual(report['overall']['contracts'],3)
        self.assertEqual(report['overall']['games'],1)
        self.assertEqual(report['slices']['stat']['PTS']['contracts'],3)
        self.assertEqual(report['slices']['role']['unknown']['contracts'],3)

    def test_fit_stages_are_disjoint_and_artifact_cannot_activate_production(self):
        from copy import deepcopy
        from lab_calibration_model import fit,predict
        p,r,rules,_=self.fixture();admitted=[]
        rules['minimumTraining']={'leg':{'contracts':3,'games':1,'dates':1,'wins':1,'losses':1},
                                 'ticketEachRole':{'tickets':2,'games':2,'dates':2,'wins':1,'losses':1}}
        admitted.append({'payload':p,'receipt':r,'period':'leg','settlement':self.label(p)})
        for i,day in enumerate(('2026-12-17','2026-12-18')):
            for role in ('primary','alternative'):
                q,s,_,_=self.fixture(day,role)
                for leg in q['legs']:leg['gameId']=f'002260100{i+2}'
                outcome=self.label(q);outcome['outcome']=i
                admitted.append({'payload':q,'receipt':s,'period':'ticket','settlement':outcome})
        model=fit(admitted,rules)
        self.assertFalse(model['productionActive']);self.assertFalse(model['promotionAllowed'])
        self.assertLess(model['lastLegDate'],model['firstTicketDate'])
        self.assertTrue(0<predict(model,p['legs'],'primary')['probability']<1)
        changed=deepcopy(admitted)
        for leg in changed[0]['payload']['legs']:leg['startsAt']='2026-12-18T23:00:00Z'
        with self.assertRaisesRegex(ValueError,'stages_overlap'):fit(changed,rules)

    def test_evaluation_retains_missing_support_and_separates_primary_alternatives(self):
        from copy import deepcopy
        from datetime import datetime,timezone
        from unittest.mock import patch
        from contextlib import ExitStack
        import lab_calibration_trial as trial
        from lab_calibration_model import LEG_FEATURES,TICKET_FEATURES,predict
        p,_,rules,_=self.fixture('2027-01-02')
        model={'leg':{'features':list(LEG_FEATURES),'coefficients':[-.2,0,0,0,0]},
               'ticket':{'features':list(TICKET_FEATURES),'coefficients':[0,0,0,0]}}
        p.update(candidate=predict(model,p['legs'],'primary'),candidateArtifactSha256='frozen',
                 comparators={'production':.8**3,'minutes-support-v3':.7**3,'selected-calibration-v3':.6**3})
        alternative=deepcopy(p);alternative['selection']='alternative'
        missing=deepcopy(p);missing['candidate']=None
        for leg in missing['legs']:leg['gameId']='0022601002'
        data=[({'phase':'holdout','tickets':[p,alternative,missing,p]}, {})]
        box={'id':p['legs'][0]['gameId'],'status':3,'players':{
            l['playerId']:{'played':True,'statistics':{'points':12}} for l in p['legs']}}
        with tempfile.TemporaryDirectory() as folder, ExitStack() as stack:
            path=Path(folder)
            with sqlite3.connect(path/'research.sqlite3') as db:
                db.execute('CREATE TABLE final_games(game_id TEXT,payload TEXT)')
                db.execute('INSERT INTO final_games VALUES(?,?)',(box['id'],json.dumps(box)))
            for name,value in [('safe_output',lambda p:Path(p)),('validate_registration',lambda p:{'policy':rules}),
                ('verify',lambda p:{}),('load_candidate',lambda *a:(model,{'artifactSha256':'frozen','frozenAt':'2027-01-01T12:00:00Z'})),
                ('batches',lambda *a:data)]:stack.enter_context(patch.object(trial,name,value))
            result=trial.evaluate(path,path,clock=lambda:datetime(2027,1,3,tzinfo=timezone.utc))
            self.assertEqual(result['primaryEvidence']['primaryTickets'],1)
            self.assertEqual(result['comparisons']['alternative']['production']['paired'],1)
            self.assertEqual(result['modeledPrimaryCoverage'],.5)
            self.assertIn('labels_not_mature',result['blockers'])
            self.assertIn('fixed_holdout_not_complete',result['blockers'])
            self.assertFalse(result['promotionAllowed'])
            self.assertEqual(result['selectedMarginals']['overall']['contracts'],3)


if __name__ == '__main__':
    unittest.main()
