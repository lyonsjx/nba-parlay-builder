"""Prospective pilot verification uses synthetic fixtures and temporary DBs only."""
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import hashlib
import json
import math
import unittest
import numpy as np

from test_shadow import NOW,START,history,leg,final
from recommendations import assess_leg,model_context
from shadow_models import history_feature,FrozenDependency,EXPECTED_HASH
from shadow_forecasts import ShadowStore,contract
from shadow_pilot import ProspectiveModels,expanded_feature,hybrid,IDS,HASHES,PILOT_ID,POLICY_HASH,EXPANDED_HASH,usable,sha
from shadow_pilot_evaluation import summary,prospective,paired,interval,overlap_blocks,COHORTS
from shadow_settlement import settle,ShadowSettler

MARKER={'pilotId':PILOT_ID,'policyVersion':'support-first-v1','policySha256':POLICY_HASH,
        'collectionStartedAt':NOW.isoformat(),'artifactHashes':HASHES}


def fixture(kind='original',n=2,offset=0):
    rows=[];refs={};expanded={}
    for i in range(n):
        row=leg(str(i+1+offset));current,prior=history()
        if kind=='expanded':row['team']='NEW'
        if kind=='outside':
            for g in prior['games']:g['MIN']=4
        row['recommendation']=assess_leg(row,model_context('2026-10-22',{'id':row['gameId']}),current,prior,now=NOW)
        key=contract(row);rows.append(row);refs[key]=history_feature(row,current,prior,NOW)
        expanded[key]=expanded_feature(row,current,prior,NOW,refs[key])
    context={'book':'fanduel','slate':'2026-10-22','rows':{contract(l):l for l in rows},'features':refs,
             'expandedFeatures':expanded,'pilot':MARKER,'coverage':[],'scanComplete':False}
    return rows,context


def data(store,rows,context,now=NOW):
    return {'contextId':store.context(context,now)['contextId'],'tickets':[{'legs':rows,'groups':['displayed','objective','sample'],'objectives':['hitProbability']}],
            'settings':{'book':'fanduel','stake':25,'returnGoal':200,'boost':70,'legCount':len(rows)}}


class PilotLoadingTests(unittest.TestCase):
    def test_correct_artifacts_hashes_and_policy(self):
        m=ProspectiveModels();self.assertEqual(m.errors,{})
        self.assertEqual(m.original.hash,EXPECTED_HASH)
        root=Path(__file__).resolve().parents[1]
        self.assertEqual(sha(root/'reports/joint-probability-expanded/historical-dependency-expanded-v1.json'),EXPANDED_HASH)
        self.assertEqual(sha(root/'reports/shadow-validation/three-model-pilot/hybrid-policy.json'),POLICY_HASH)
    def test_missing_corrupt_and_hash_mismatched_models_fail_closed_independently(self):
        with TemporaryDirectory() as folder:
            path=Path(folder)/'missing.json'
            for content in (None,'broken json','{}'):
                if content is not None:path.write_text(content)
                for key,kwargs in (('B',{'original_path':path}),('C',{'expanded_path':path})):
                    m=ProspectiveModels(**kwargs);self.assertIn(key,m.errors)
                    rows,context=fixture();legs=[{**l,'key':contract(l)} for l in rows]
                    preds=m.predictions(legs,context,.5)
                    self.assertIsNone(preds[key]['probability']);self.assertEqual(preds[key]['reason'],'artifact_integrity_failure')
                    self.assertTrue(usable(preds['C' if key=='B' else 'B']))
    def test_model_version_mismatch_even_with_matching_test_hash(self):
        root=Path(__file__).resolve().parents[1]
        with TemporaryDirectory() as folder:
            p=Path(folder)/'model.json'
            original=json.loads((root/'reports/joint-probability-2025-26/historical-dependency-v1.json').read_text());original['modelId']='wrong-version';p.write_text(json.dumps(original))
            with patch('shadow_models.EXPECTED_HASH',sha(p)):
                self.assertIn('version_mismatch',ProspectiveModels(original_path=p).errors['B'])
            expanded=json.loads((root/'reports/joint-probability-expanded/historical-dependency-expanded-v1.json').read_text());expanded['featureVersion']='wrong-version';p.write_text(json.dumps(expanded))
            with patch('shadow_pilot.EXPANDED_HASH',sha(p)):
                self.assertIn('schema_mismatch',ProspectiveModels(expanded_path=p).errors['C'])
    def test_policy_mismatch_disables_pilot(self):
        with patch('shadow_pilot.POLICY_HASH','incorrect'):
            with self.assertRaisesRegex(ValueError,'policy_integrity'):ProspectiveModels()


class PilotArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory();self.store=ShadowStore(Path(self.temp.name)/'test.sqlite3');self.models=ProspectiveModels()
    def tearDown(self):self.temp.cleanup()
    def archive(self,kind='original',n=2,offset=0,now=NOW):
        rows,ctx=fixture(kind,n,offset);request=data(self.store,rows,ctx,now)
        result=self.store.archive(request,self.models.original,now,pilot=self.models)
        from shadow_forecasts import identity
        return result,next(r for r in self.store.records() if r['identity']==identity(rows)),request
    def test_three_synthetic_paths_and_archived_versions_hashes_snapshot_and_support(self):
        for kind,selected,offset in (('original','B',0),('expanded','C',10),('outside','A',20)):
            receipt,row,_=self.archive(kind,n=6,offset=offset)
            self.assertEqual(receipt['eligible'],1);self.assertTrue(prospective(row));self.assertTrue(row['primary'])
            m=row['models'];self.assertEqual(m['H']['selectedKey'],selected);self.assertEqual(m['H']['fallback'],selected=='A')
            self.assertEqual(m['H']['modelArtifactHashes'],HASHES)
            self.assertEqual({x['predictedAt'] for x in m.values()},{row['predictedAt']})
            self.assertEqual({x['contextId'] for x in m.values()},{row['contextId']})
            self.assertEqual(len({x['snapshotSha256'] for x in m.values()}),1)
            self.assertEqual({k:x['modelId'] for k,x in m.items()},IDS)
            self.assertEqual(m['B']['artifactSha256'],EXPECTED_HASH);self.assertEqual(m['C']['artifactSha256'],EXPANDED_HASH)
            for k in ('B','C'):
                if m[k]['support']['status']!='supported':self.assertIsNone(m[k]['probability'])
            if kind=='original':self.assertTrue(all(usable(x) for x in m.values()))
            self.assertLess(row['commitReceipt']['committedAt'],row['commitReceipt']['earliestTipoff'])
        report=summary(self.store.records());self.assertEqual(report['hybridSelections'],{'A':1,'B':1,'C':1})
        self.assertEqual(report['coverage']['B']['eligible']['numerator'],1)
        self.assertEqual(report['coverage']['C']['eligible']['numerator'],2)
        self.assertEqual(report['coverage']['H']['eligible']['numerator'],3)
    def test_dedup_primary_immutability_no_retrospective_population(self):
        # A real old-shape fixture remains immutable and primary. New pilot
        # scoring for the same canonical ticket cannot replace it.
        rows,ctx=fixture();old=deepcopy(ctx);old.pop('pilot');old.pop('expandedFeatures')
        old_data=data(self.store,rows,old);self.store.archive(old_data,self.models.original,NOW)
        with self.store.connect() as db:before=tuple(db.execute('SELECT id,payload,predicted_at,is_primary FROM forecasts').fetchone())
        d=data(self.store,rows,ctx);r=self.store.archive(d,self.models.original,NOW,pilot=self.models)
        repeat=self.store.archive(d,self.models.original,NOW+timedelta(seconds=1),pilot=self.models)
        self.assertEqual((r['stored'],repeat['stored'],repeat['duplicates']),(1,0,1))
        with self.store.connect() as db:self.assertEqual(before,tuple(db.execute('SELECT id,payload,predicted_at,is_primary FROM forecasts WHERE id=?',(before[0],)).fetchone()))
        records=self.store.records();self.assertEqual(sum(r['primary'] for r in records),1)
        self.assertNotIn('models',next(r for r in records if r['primary']))
        self.assertEqual(summary(records)['collection']['primary'],0)
    def test_same_new_context_inputs_deduplicate_without_timestamp_poisoning(self):
        _,first,d=self.archive();rows,ctx=fixture();d2=data(self.store,rows,ctx,NOW+timedelta(seconds=1))
        r=self.store.archive(d2,self.models.original,NOW+timedelta(seconds=1),pilot=self.models)
        self.assertEqual((r['stored'],r['duplicates']),(0,1));self.assertEqual(len(self.store.records()),1)
        self.assertEqual(first,self.store.records()[0])
    def test_changed_snapshot_keeps_earliest_pilot_primary(self):
        _,first,_=self.archive();rows,ctx=fixture();rows[0].update(american=-250,decimal=1.4)
        d=data(self.store,rows,ctx,NOW+timedelta(seconds=1));self.store.archive(d,self.models.original,NOW+timedelta(seconds=1),pilot=self.models)
        self.assertEqual(len(self.store.records()),2);self.assertEqual([r['id'] for r in self.store.records() if r['primary']],[first['id']])
    def test_commit_after_tip_excluded_even_when_scoring_finished_pregame(self):
        rows,ctx=fixture();d=data(self.store,rows,ctx)
        with patch('shadow_forecasts.stamp',side_effect=[NOW,NOW,NOW+timedelta(hours=6)]):
            receipt=self.store.archive(d,self.models.original,pilot=self.models)
        row=self.store.records()[0];self.assertFalse(row['primary']);self.assertFalse(prospective(row))
        self.assertEqual(receipt['eligible'],0);self.assertTrue(receipt['warnings'])
    def test_missing_commit_receipt_is_never_reconstructed_or_backfilled(self):
        _,row,d=self.archive()
        with self.store.connect() as db:db.execute('DELETE FROM pilot_commits');db.execute('UPDATE forecasts SET is_primary=0')
        repeat=self.store.archive(d,self.models.original,NOW,pilot=self.models)
        self.assertEqual(repeat['duplicates'],1);self.assertIsNone(self.store.records()[0]['commitReceipt'])
        self.assertEqual(summary(self.store.records())['collection']['primary'],0)
    def test_quote_uses_identical_actual_boosted_payout_for_every_model(self):
        rows,ctx=fixture();q=self.store.quote({'book':'fanduel','legs':rows,'american':400,'stake':25,'boost':70},NOW)
        d=data(self.store,rows,ctx);d['quoteId']=q['quoteId'];self.store.archive(d,self.models.original,NOW,pilot=self.models)
        row=self.store.records()[0];profits=row['payout']['estimatedProfitByModel']
        for k,v in profits.items():self.assertAlmostEqual(v,row['models'][k]['probability']*195-25)
        evaluated=summary([row]);self.assertEqual(evaluated['quotedEstimates'][0]['estimatedProfitByModel'],profits)
        self.assertTrue(row['payout']['hypothetical'])
    def test_missing_features_and_inference_errors_recorded_and_fallback_explicit(self):
        rows,ctx=fixture();keys=list(ctx['features'])
        for k in keys:ctx['features'][k].update(available=False,reason='missing_opportunity_inputs')
        d=data(self.store,rows,ctx);self.store.archive(d,self.models.original,NOW,pilot=self.models)
        row=self.store.records()[0];self.assertEqual(row['models']['H']['selectedKey'],'C')
        self.assertEqual(row['models']['B']['missingFeatures'],['missing_opportunity_inputs'])
        for k in keys:ctx['expandedFeatures'][k]={'available':False,'reason':'history_source_missing'}
        d=data(self.store,rows,ctx);self.store.archive(d,self.models.original,NOW,pilot=self.models)
        fallback=next(r for r in self.store.records() if r['models']['H']['fallback'])
        self.assertIsNone(fallback['models']['C']['probability']);self.assertEqual(fallback['models']['H']['selectedKey'],'A')
    def test_shared_settlement_waits_for_all_games_and_never_counts_dnp_as_loss(self):
        for kind,offset in (('original',0),('expanded',10),('outside',20)):self.archive(kind,offset=offset)
        records=self.store.records();alllegs=[l for r in records for l in r['legs']];games=final(alllegs)
        checker=ShadowSettler(self.store,lambda key,refresh:games[key]);checker.run_once(NOW+timedelta(hours=8))
        report=summary(self.store.records());self.assertEqual(report['collection']['settledGradable'],3)
        self.assertEqual(report['cohorts'][COHORTS[0]]['pairs']['A vs B']['tickets'],1)
        self.assertEqual(report['cohorts'][COHORTS[0]]['pairs']['A vs C']['tickets'],2)
        self.assertEqual(report['cohorts'][COHORTS[0]]['pairs']['A vs H']['tickets'],3)
        for r in self.store.records():
            self.assertEqual(r['state'],'won');self.assertTrue(all(r['settlement']['outcome']==1 for _ in r['models']))
            self.store.save_settlement(r['id'],settle(r['legs'],final(r['legs'],dnp=r['legs'][0]['playerId']),NOW+timedelta(hours=8)))
        self.assertEqual(summary(self.store.records())['collection']['settledGradable'],0)


class PilotHybridTests(unittest.TestCase):
    def predictions(self):
        return {k:{'modelId':IDS[k],'status':'available','probability':v,'support':{'status':'supported'}} for k,v in (('A',.9),('B',.2),('C',.8))}
    def test_deterministic_priority_ignores_higher_probability(self):
        p=self.predictions();h=hybrid(p['A'],p['B'],p['C']);self.assertEqual(h,hybrid(p['A'],p['B'],p['C']))
        self.assertEqual(h['probability'],.2);self.assertEqual(h['selectedKey'],'B');self.assertFalse(h['fallback'])
    def test_each_unavailable_support_branch_and_fallback_metadata(self):
        for reason in ('out_of_support','unverified'):
            p=self.predictions();p['B']['support']['status']=reason;self.assertEqual(hybrid(p['A'],p['B'],p['C'])['selectedKey'],'C')
        for value in (None,float('nan'),-1,2):
            p=self.predictions();p['B']['probability']=value;self.assertEqual(hybrid(p['A'],p['B'],p['C'])['selectedKey'],'C')
            p['C']['status']='unavailable';h=hybrid(p['A'],p['B'],p['C']);self.assertEqual(h['selectedKey'],'A');self.assertTrue(h['fallback'])
            self.assertEqual(h['policySha256'],POLICY_HASH);self.assertEqual(h['modelArtifactHashes'],HASHES)


class PilotEvaluationTests(unittest.TestCase):
    def rows(self,n=36):
        with TemporaryDirectory() as folder:
            store=ShadowStore(Path(folder)/'test.sqlite3');models=ProspectiveModels();rows,ctx=fixture();d=data(store,rows,ctx)
            store.archive(d,models.original,NOW,pilot=models);base=store.records()[0]
        result=[]
        for i in range(n):
            r=deepcopy(base);r.update(id=str(i),identity=str(i),state='won' if i%2 else 'lost',settlement={'outcome':i%2})
            day=NOW+timedelta(days=14*(i//6));r['slate']=day.date().isoformat()
            for j,l in enumerate(r['legs']):l.update(playerId=str(i*10+j),gameId=str(i),startsAt=day.isoformat())
            for k,p in (('A',.4),('B',.5),('C',.6),('H',.5)):r['models'][k]['probability']=p
            result.append(r)
        return result
    def test_exact_paired_metrics_logloss_and_calibration_alignment(self):
        rows=self.rows();labels=overlap_blocks(rows);r=paired(rows,'A','C',labels)
        self.assertEqual(r['tickets'],36);self.assertEqual(r['blocks'],6);self.assertEqual(r['leftScores']['n'],r['rightScores']['n'])
        y=np.array([x['settlement']['outcome'] for x in rows]);self.assertAlmostEqual(r['rightScores']['brier'],float(np.mean((.6-y)**2)))
        self.assertAlmostEqual(r['rightScores']['logLoss'],-(.5*math.log(.6)+.5*math.log(.4)))
        self.assertAlmostEqual(r['brierDifference']['difference'],0);self.assertIsNotNone(r['brierDifference']['lower'])
        self.assertEqual(sum(b['n'] for b in r['rightScores']['calibration']),36)
        rows[0]['models']['C'].update(status='unavailable',probability=None)
        q=paired(rows,'A','C',labels);self.assertEqual(q['tickets'],35);self.assertEqual(q['leftScores']['n'],35)
    def test_shared_players_games_dates_and_multidate_bridge_merge_effective_blocks(self):
        rows=self.rows();self.assertEqual(len(set(overlap_blocks(rows).values())),6)
        rows[6]['legs'][0]['playerId']=rows[0]['legs'][0]['playerId'];self.assertEqual(len(set(overlap_blocks(rows).values())),5)
        rows[12]['legs'][0]['gameId']=rows[0]['legs'][0]['gameId'];self.assertEqual(len(set(overlap_blocks(rows).values())),4)
        rows[18]['legs'].append(deepcopy(rows[0]['legs'][0]));labels=overlap_blocks(rows)
        self.assertEqual(len(set(labels.values())),3);self.assertIsNone(paired(rows,'A','C',labels)['brierDifference']['lower'])
    def test_bootstrap_reproducible_and_both_minimums_required(self):
        rows=self.rows();labels=overlap_blocks(rows);values=list(range(36));a=interval(rows,values,labels)
        self.assertEqual(a,interval(rows,values,labels));self.assertLess(a['lower'],a['upper'])
        self.assertIsNone(interval(rows[:29],values[:29],labels)['lower'])
        self.assertIsNone(interval(rows,values,{r['id']:0 for r in rows})['lower'])
    def test_metadata_tampering_late_or_legacy_not_prospective(self):
        with TemporaryDirectory() as folder:
            store=ShadowStore(Path(folder)/'test.sqlite3');models=ProspectiveModels();rows,ctx=fixture();d=data(store,rows,ctx)
            store.archive(d,models.original,NOW,pilot=models);row=store.records()[0];self.assertTrue(prospective(row))
            for field in ('models','pilot','commitReceipt'):
                bad=deepcopy(row);bad.pop(field);self.assertFalse(prospective(bad))
            bad=deepcopy(row);bad['models']['C']['artifactSha256']='bad';self.assertFalse(prospective(bad))
            bad=deepcopy(row);bad['models']['H']['selectedModel']=IDS['C'];self.assertFalse(prospective(bad))
            bad=deepcopy(row);bad['models']['C']['predictedAt']=START;self.assertFalse(prospective(bad))
            bad=deepcopy(row);bad['models']['C']['snapshotSha256']='bad';self.assertFalse(prospective(bad))

if __name__=='__main__':unittest.main()

class PilotServiceIntegrationTests(unittest.TestCase):
    def test_normal_server_context_captures_full_live_adapter_and_report(self):
        from shadow_service import ShadowService
        import shadow_service
        from shadow_evaluation import evaluate
        rows=[leg(),leg('2')]
        schedule={'date':'2026-10-22','fetchedAt':NOW.isoformat(),'games':[{'id':rows[0]['gameId'],'status':1,'startsAt':START,'home':{'abbreviation':'BBB'},'away':{'abbreviation':'AAA'}}]}
        jobs={shadow_service.job_key(rows[0]['gameId'],'2026-10-22','2026-27','Regular Season','PTS','fanduel'):{'status':'ready','rows':rows}}
        with TemporaryDirectory() as folder,patch.object(shadow_service,'JOBS',jobs),patch.object(shadow_service,'stamp',return_value=NOW),patch('shadow_forecasts.stamp',return_value=NOW),patch.object(ProspectiveModels,'marker',return_value=MARKER):
            service=ShadowService(Path(folder)/'test.sqlite3',lambda:schedule,lambda pid,season,kind:history()[0 if season=='2026-27' else 1],lambda *_:None)
            context=service.context({'book':'fanduel','season':'2026-27','type':'Regular Season'});saved=service.store.get_context(context['contextId'])
            self.assertEqual(saved['schemaVersion'],'shadow-context-v2');self.assertEqual(set(saved['features']),set(saved['expandedFeatures']))
            for key in saved['features']:self.assertEqual(saved['features'][key]['provenance'],saved['expandedFeatures'][key]['provenance'])
            d={'contextId':context['contextId'],'tickets':[{'legs':rows,'groups':['displayed'],'objectives':[]}],'settings':{'book':'fanduel','stake':25,'returnGoal':200,'boost':0,'legCount':2}}
            self.assertEqual(service.archive(d)['eligible'],1)
            report=service.report();self.assertEqual(report['prospectiveComparison']['coverage']['C']['eligible']['numerator'],1)
            self.assertEqual(report['prospectiveComparison']['hybridSelections']['B'],1)
    def test_pilot_support_exclusions_do_not_look_like_missing_data_in_legacy_diagnostics(self):
        from shadow_diagnostics import diagnose
        with TemporaryDirectory() as folder:
            store=ShadowStore(Path(folder)/'test.sqlite3');models=ProspectiveModels();rows,ctx=fixture('expanded');d=data(store,rows,ctx)
            store.archive(d,models.original,NOW,pilot=models)
            self.assertEqual(diagnose(store.records()[0])['status'],'out_of_support')
    def test_concurrent_archive_keeps_one_primary_and_one_durable_receipt(self):
        from concurrent.futures import ThreadPoolExecutor
        with TemporaryDirectory() as folder:
            store=ShadowStore(Path(folder)/'test.sqlite3');models=ProspectiveModels();rows,ctx=fixture();d=data(store,rows,ctx)
            with ThreadPoolExecutor(max_workers=6) as pool:
                results=list(pool.map(lambda _:store.archive(d,models.original,NOW,pilot=models),range(12)))
            self.assertEqual(sum(r['stored'] for r in results),1);self.assertEqual(sum(r['duplicates'] for r in results),11)
            self.assertEqual(sum(r['primary'] for r in store.records()),1)
            self.assertEqual(summary(store.records())['collection']['primary'],1)
