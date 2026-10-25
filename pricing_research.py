"""Black-Box-only versioned pricing research. No live training or promotion route."""
import argparse,json,os,platform,sys,hashlib
from contextlib import closing
from pathlib import Path
from datetime import datetime,timezone
from pricing_dataset import readiness,POLICY,FEATURE_SCHEMA,digest,encode,epoch,stamp
from pricing_models import fit,predict,metrics,grouped_difference,breakdowns

def chronological(rows):
    dates=sorted({r['gameDate'] for r in rows})
    a=max(1,int(len(dates)*.6));b=max(a+1,int(len(dates)*.8));parts=[[r for r in rows if r['gameDate'] in set(ds)] for ds in (dates[:a],dates[a:b],dates[b:])]
    groups=[{r['gameId'] for r in p} for p in parts]
    if any(groups[i]&groups[j] for i in range(3) for j in range(i)):raise ValueError('A game crossed chronological boundaries')
    return parts

def run(rows,cutoff,version,output,truncated=False):
    if not epoch(cutoff):raise ValueError('Explicit timezone-aware dataset freeze required')
    for r in rows:
        if r.get('featureSchema')!=FEATURE_SCHEMA or r.get('featureHash')!=digest(r.get('features',{})):raise ValueError('Feature schema/hash integrity failed')
        if r.get('trainingEligible'):
            actual=r.get('actualPreBoostDecimal');individual=r.get('individualProduct')
            import math
            if not actual or not individual or abs(r['logDiscrepancy']-(math.log(actual)-math.log(individual)))>1e-8:raise ValueError('Pricing target integrity failed')
    out=Path(output)/version
    if out.exists():raise ValueError('Version already exists; artifacts are immutable')
    out.mkdir(parents=True)
    # Reconstruct the eligible correction chain AS OF freeze, never a later correction.
    available=[r for r in rows if epoch(r.get('ingestedAt')) is not None and epoch(r['ingestedAt'])<=epoch(cutoff) and epoch(r.get('recordedAt')) is not None and epoch(r['recordedAt'])<=epoch(cutoff)]
    by_key={r['sourceKey']:r for r in available};superseded={r.get('supersedesSourceKey') for r in available};seen=set();eligible=[]
    active=[r for r in available if r['sourceKey'] not in superseded];groups={}
    for r in active:groups.setdefault((r['book'],r['ticketId'],epoch(r['observedAt'])),[]).append(r)
    conflicts=set()
    for group in groups.values():
        signatures={digest([r['actualPreBoostDecimal'],sorted((str(l.get('playerId')),l.get('metric'),l.get('threshold'),l.get('resolvedDecimal')) for l in r['legs'])]) for r in group if r.get('pricingComparable')}
        if len(signatures)>1:conflicts.update(r['sourceKey'] for r in group)
    for r in sorted(available,key=lambda r:(r['observedAt'] or '',r['id'])):
        event=digest([r['book'],r['ticketId'],r['observedAt'],r['actualPreBoostDecimal']])
        parent=by_key.get(r.get('supersedesSourceKey'))
        if r.get('supersedesSourceKey') and (not parent or parent['book']!=r['book'] or parent['ticketId']!=r['ticketId']):continue
        if not r.get('trainingEligible') or r['sourceKey'] in superseded or r['sourceKey'] in conflicts or event in seen:continue
        seen.add(event)
        if r['gameDate']<POLICY['futureReservedFrom']:eligible.append(r)
    ready=readiness(eligible);excluded_books=[]
    if ready['trainingEligible']:
        supported_books={b for b,v in ready['byBook'].items() if v['eligible']};excluded_books=sorted({r['book'] for r in eligible}-supported_books);eligible=[r for r in eligible if r['book'] in supported_books];ready=readiness(eligible)
    datahash=digest(sorted((r['sourceKey'],r['sourceHash']) for r in available));report={'version':version,'createdAt':stamp(),'cutoff':cutoff,'featureSchema':FEATURE_SCHEMA,'datasetHash':datahash,'policy':POLICY,'readiness':ready,'excludedUnsupportedBooks':excluded_books,'status':'deferred','comparisons':[],'registered':False,'productionActive':False,'shadowActive':False,'reservedFutureFrom':POLICY['futureReservedFrom'],'limitations':['Pricing evidence only; no outcomes or probability-pilot training data used.','Previously inspected historical quote dates are development evidence, not an untouched holdout.','No executable price or profitability claim.','Independent game/date floors are operating safeguards, not guarantees.']}
    registry_path=out.parent/'pricing-registry.sqlite3';previous=[]
    if registry_path.exists():
        import sqlite3
        with closing(sqlite3.connect(registry_path.resolve().as_uri()+'?mode=ro',uri=True)) as db:previous=[json.loads(r[0]) for r in db.execute('SELECT payload FROM model_registry WHERE model_id=? ORDER BY registered_at DESC LIMIT 1',('sgp-pricing-adjustment',))]
    new_games=len({r['gameId'] for r in eligible}-set(previous[0].get('evidenceGameIds',[]))) if previous else None
    report['newGamesSinceLastCandidate']=new_games
    if previous and new_games<POLICY['minimumNewGamesForRetrain']:report['reason']='Not enough new independent games since prior registered candidate'
    elif truncated:report['reason']='Truncated dataset; training refused'
    elif not ready['trainingEligible']:report['reason']='Insufficient independent evidence; no model fitted'
    else:
        train,valid,test=chronological(eligible);report['periods']={k:{'first':min((r['gameDate'] for r in v),default=None),'last':max((r['gameDate'] for r in v),default=None),'quotes':len(v),'games':len({r['gameId'] for r in v})} for k,v in zip(('train','validation','evaluation'),(train,valid,test))}
        if any(len({r['gameId'] for r in p})<minimum for p,minimum in zip((train,valid,test),(POLICY['minimumTrainGames'],POLICY['minimumValidationGames'],POLICY['minimumEvaluationGames']))) or len({r['gameDate'] for r in test})<POLICY['minimumEvaluationDates']:report['reason']='Chronological split has insufficient independent evaluation support'
        else:
            import numpy as np
            specs=[('independence',10),('book-mean',10),('book-leg-mean',10),*[("ridge",a) for a in (1,10,100)]]
            if len(eligible)>=POLICY['treeQuotes'] and len({r['gameId'] for r in eligible})>=POLICY['treeGames'] and len({r['gameDate'] for r in eligible})>=POLICY['treeDates']:specs.append(('tree',10))
            models=[fit(train,k,a) for k,a in specs]
            # Identical supported cohorts across ALL candidates. Coverage loss is reported.
            def supported(rs):
                def ok(r):
                    try:
                        for m in models:predict(m,r)
                        return True
                    except ValueError:return False
                return [r for r in rs if ok(r)]
            valid2,test2=supported(valid),supported(test);report['support']={'validationTotal':len(valid),'validationCommon':len(valid2),'evaluationTotal':len(test),'evaluationCommon':len(test2)}
            if len({r['gameId'] for r in test2})<10 or len({r['gameDate'] for r in test2})<8 or len({r['gameId'] for r in valid2})<10:report['reason']='Identical supported cohort is too small'
            else:
                vp=[[predict(m,r) for r in valid2] for m in models];best=min(range(len(models)),key=lambda i:metrics(valid2,vp[i])['maeLogOdds']);tp=[[predict(m,r) for r in test2] for m in models]
                for i,m in enumerate(models):
                    # Game maxima calibrate a conservative interval on validation ONLY.
                    residual={}
                    for r,p in zip(valid2,vp[i]):residual.setdefault(r['gameId'],[]).append(abs(p-r['logDiscrepancy']))
                    width=float(np.quantile([max(v) for v in residual.values()],.9,method='higher'));m['intervalHalfWidthLog']=width
                    bybook={b:metrics([r for r in test2 if r['book']==b],[p for r,p in zip(test2,tp[i]) if r['book']==b],width) for b in ('fanduel','bet365')}
                    buckets=[]
                    for lo,hi in ((1,2),(2,5),(5,10),(10,100000000)):
                        rs=[(r,p) for r,p in zip(test2,tp[i]) if lo<=r['actualPreBoostDecimal']<hi];buckets.append({'actualDecimalRange':[lo,hi],**metrics([r for r,p in rs],[p for r,p in rs],width)})
                    report['comparisons'].append({'kind':m['kind'],'alpha':m.get('alpha'),'validation':metrics(valid2,vp[i]),'evaluation':metrics(test2,tp[i],width),'byBook':bybook,'breakdowns':breakdowns(test2,tp[i],width),'calibrationByActualPrice':buckets,'pairedVsIndependence':grouped_difference(test2,tp[i],tp[0]),'selectedOnValidation':i==best})
                model=models[best];model.update(version=version,trainedThrough=report['periods']['train']['last'],validationThrough=report['periods']['validation']['last'],datasetHash=datahash,trainingPolicy=POLICY,experimental=True)
                artifact=out/'model.json';artifact.write_text(encode(model)+'\n');sha=hashlib.sha256(artifact.read_bytes()).hexdigest()
                baseline=report['comparisons'][0]['evaluation']['maeLogOdds'];comparison=report['comparisons'][best];ci=comparison['pairedVsIndependence'].get('ci95');recommend=best>0 and comparison['evaluation']['maeLogOdds']<baseline*.98 and ci and ci[1]<0 and comparison['evaluation']['intervalCoverage']>=.8
                book_checks={}
                for book in model['support']['books']:
                    br=[r for r in test2 if r['book']==book];bp=[p for r,p in zip(test2,tp[best]) if r['book']==book];ap=[p for r,p in zip(test2,tp[0]) if r['book']==book];bc=grouped_difference(br,bp,ap);book_checks[book]=bc
                recommend=bool(recommend and all(c.get('ci95') and c['ci95'][1]<0 for c in book_checks.values()))
                report['selectedModelPairedByBook']=book_checks
                report.update(status='research-candidate',selectedModel=model['kind'],artifactSha256=sha,manualShadowReviewRecommended=bool(recommend),recommendation='Eligible for explicit human shadow review only' if recommend else 'Evidence does not justify shadow recommendation')
                from model_registry import ModelRegistry
                metadata={'modelId':'sgp-pricing-adjustment','version':version,'status':'research-candidate','pricingStatus':'challenger' if recommend else 'research','artifactSha256':sha,'featureSchema':FEATURE_SCHEMA,'datasetHash':datahash,'periods':report['periods'],'evaluation':comparison,'support':model['support'],'productionActive':False,'shadowActive':False,'evidenceGameIds':sorted({r['gameId'] for r in eligible})}
                key=ModelRegistry(out.parent/'pricing-registry.sqlite3',out.parent).register(metadata);report.update(registered=True,registryKey=key)
    (out/'comparison.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n');return report

def main():
    p=argparse.ArgumentParser();p.add_argument('--ledger',required=True);p.add_argument('--cutoff',required=True);p.add_argument('--version',required=True);p.add_argument('--output',required=True);a=p.parse_args()
    if platform.system()!='Darwin':p.error('Training is restricted to Black-Box; export a verified pricing ledger first')
    if '/' in a.version or a.version in ('','.','..'):p.error('Use a single explicit version name')
    import resource
    resource.setrlimit(resource.RLIMIT_CPU,(180,180))
    # Open the research copy in read-only mode: never migrate or write the source ledger.
    import sqlite3
    with closing(sqlite3.connect(Path(a.ledger).resolve().as_uri()+'?mode=ro',uri=True)) as db:
        if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('Ledger integrity failed')
        rs=db.execute('SELECT o.payload,s.conflict FROM pricing_observations o JOIN pricing_samples s ON s.id=o.id LIMIT 100001').fetchall()
    rows=[{**json.loads(r[0]),'referenceConflict':bool(r[1])} for r in rs[:100000]]
    print(json.dumps(run(rows,a.cutoff,a.version,a.output,truncated=len(rs)>100000),indent=2))
if __name__=='__main__':
    for key in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','VECLIB_MAXIMUM_THREADS','MKL_NUM_THREADS'):os.environ[key]='1'
    main()
