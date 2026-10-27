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


if __name__ == '__main__':
    unittest.main()
