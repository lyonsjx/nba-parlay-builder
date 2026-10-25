"""Read saved, audited predictions; emit a separate offline research report.

No model is fitted or called for a new prediction. No provider/production API,
writer connection, activation, scheduler or registry mutation is implemented.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import csv
import gzip
import hashlib
import json
from pathlib import Path
import platform
import sqlite3
import sys
from zoneinfo import ZoneInfo
import numpy as np
from contextual_data import logical_hash
from expected_minutes_data import FEATURES
from model_disagreement import VERSION, SEED, cohort, digest, probability, spread, support
from shadow_pilot_evaluation import prospective
from shadow_pilot import IDS, usable
from betlog import instant

ROOT=Path(__file__).resolve().parent
METRICS=('PTS','REB','AST','FG3M')
BASE='bayesian'
INDIVIDUAL=['bayesian','matchup','minutes_uncertainty','combined','controlled_context']
JOINT=['A','B','C','H']
CHALLENGERS='reports/model-challengers/runs/controlled-v1-049cdd2a1d3b'
POLICY={'version':VERSION,'seed':SEED,'researchOnly':True,'productionChanges':False,'shadowChanges':False,
 'historicalSeason':'2025-26','historicalStatus':'Previously inspected retrospective chronological predictions, not historical as-observed pregame forecasts or a fresh holdout.',
 'historicalCutoff':'Strictly before prediction date, all same-date results excluded; originally saved date-lagged features and predictions only.',
 'prospectiveCutoff':'Identical saved snapshot, prediction and durable commit before earliest tipoff; no backfill or rescore.',
 'individualSampling':'One outcome-blind representative threshold nearest Bayesian 80% per player-game-stat; primary original Bayesian [70%,90%).',
 'spreadModels':INDIVIDUAL,'calibrationOnly':'Separate diagnostic, excluded from main range; correlated research models are not independent votes.',
 'highDisagreement':.10,'lowDisagreement':.05,'relativeDifference':'Absolute difference divided by baseline only if baseline in [0.05,0.95].',
 'inference':'Exploratory reused data; strict player/game/date overlap intervals withheld below six components. Two/four-week sensitivities approximate; no multiplicity/selection-uncertainty correction.',
 'warningPolicy':'Deferred: no production warning, exclusion or probability adjustment authorized.'}


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
    return h.hexdigest()


def load(path): return json.loads(Path(path).read_text())
def npz(path):
    with np.load(path,allow_pickle=False) as z:return {k:z[k] for k in z.files}
def write(path,value):
    Path(path).write_text(json.dumps(value,sort_keys=True,indent=2,allow_nan=False)+'\n')


class Inputs:
    def __init__(self):self.hashes={}
    def use(self,path):
        p=ROOT/path;self.hashes[path]=sha(p);return p
    def verify(self):
        changed=[p for p,h in self.hashes.items() if sha(ROOT/p)!=h]
        if changed:raise ValueError('Research input changed: '+', '.join(changed))


def historical_individual(inputs):
    cm=load(inputs.use('reports/contextual-milestones/data/dataset.json'))
    mm=load(inputs.use('reports/expected-minutes/data/dataset.json'))
    for season,raw in cm['inputs'].items():
        if mm['inputs'][season]['sha256']!=raw['sha256'] or sha(inputs.use(raw['archive']))!=raw['sha256']:
            raise ValueError('Historical raw archive identity changed')
    minutes=npz(inputs.use('reports/expected-minutes/data/2025-26.npz'))
    if logical_hash(minutes)!=mm['seasons']['2025-26']['logicalHash']:raise ValueError('Minutes dataset hash')
    for key in ('through','teamThrough'):
        if np.any(minutes[key]>=minutes['date']):raise ValueError('Future minutes inputs')
    unc=npz(inputs.use('reports/expected-minutes/data/2025-26-minutes-forecasts.npz'))
    if np.any(unc['calibrationThrough']>=minutes['date']):raise ValueError('Future minutes calibration')
    lookup={(p,g):i for i,(p,g) in enumerate(zip(minutes['player'],minutes['game']))}
    if len(lookup)!=len(minutes['player']):raise ValueError('Duplicate minutes identity')
    lock=load(inputs.use('reports/expected-minutes/development-lock.json'))
    ctxlock=load(inputs.use('reports/contextual-milestones/development-lock.json'))
    for f,h in lock['sourceHashes'].items():
        if sha(inputs.use(f))!=h:raise ValueError('Expected minutes frozen source changed: '+f)
    for f,h in ctxlock['codeHashes'].items():
        if sha(inputs.use(f))!=h:raise ValueError('Context frozen source changed: '+f)
    records=load(inputs.use('reports/model-challengers/registry-records.json'))
    for r in records:
        if sha(inputs.use(r['artifactLocation']))!=r['artifactSha256']:raise ValueError('Challenger artifact changed')
    output=[];audit={}
    for metric in METRICS:
        data=npz(inputs.use(f'reports/contextual-milestones/data/2025-26-{metric}.npz'))
        if logical_hash(data)!=cm['seasons']['2025-26']['logicalDatasetHashes'][metric]:raise ValueError('Context dataset hash')
        if np.any(data['contextThrough']>=data['date']):raise ValueError('Future matchup inputs')
        saved=npz(inputs.use(f'reports/expected-minutes/data/2025-26-{metric}-probabilities.npz'))
        old=npz(inputs.use(f'reports/contextual-milestones/data/2025-26-{metric}-predictions.npz'))
        family=ctxlock['metrics'][metric]['selectedContext'].split(':')[0]
        if not np.array_equal(saved['bayesian'],data['p']) or not np.array_equal(saved['matchup'],old[family]):
            raise ValueError('Unpaired saved baseline/matchup')
        for m in lock['metrics'][metric]['models'].values():
            if m['trainedThrough']>=str(min(data['date'])):raise ValueError('Future fitted model')
        contextual=lock['metrics'][metric]['frozenContextModel']
        controlled=load(inputs.use(f'{CHALLENGERS}/artifact-{metric}.json'))['model']
        if max(contextual['trainedThrough'],controlled['trainedThrough'])>=str(min(data['date'])):
            raise ValueError('Future contextual/challenger model fit')
        selected=np.flatnonzero(data['representative'])
        candidate=npz(inputs.use(f'{CHALLENGERS}/predictions-{metric}-reusedSeasonEvaluation.npz'))
        cidx={str(k):i for i,k in enumerate(candidate['ids'])}
        if len(cidx)!=len(candidate['ids']):raise ValueError('Duplicate challenger prediction')
        for i in selected:
            p,g,day=str(data['player'][i]),str(data['game'][i]),str(data['date'][i]);target=int(data['target'][i])
            ident=digest([p,g,metric,target]);j=lookup[(p,g)];k=cidx[ident]
            if day!=minutes['date'][j] or day!=candidate['dates'][k] or data['y'][i]!=candidate['y'][k] or data['p'][i]!=candidate['baseline'][k]:
                raise ValueError('Challenger contract/date/outcome/baseline join mismatch')
            if data['currentN'][i]!=minutes['X'][j,FEATURES.index('current_n')]:raise ValueError('Baseline information mismatch')
            role=str(minutes['role'][j]);cv=float(minutes['X'][j,FEATURES.index('last10_cv')])
            prior_n=float(minutes['X'][j,FEATURES.index('prior_n')]);baseline_changed=bool(minutes['X'][j,FEATURES.index('role_changed')])
            effective_n=float(data['currentN'][i])+min(5 if baseline_changed else 20,prior_n)
            models={m:float(saved[m][i]) for m in INDIVIDUAL if m!='controlled_context'}
            models['controlled_context']=float(candidate['candidate'][k]);models['calibration']=float(saved['calibration'][i])
            if not all(probability(v) for v in models.values()):raise ValueError('Invalid saved probabilities')
            output.append({'id':ident,'unit':'individual','date':day,'event':ident,'cutoff':'before-date:'+day,
                'category':metric,'players':[p],'games':[g],'threshold':target,'outcome':int(data['y'][i]),'models':models,
                'role':role,'minutesCV':cv,'currentN':int(data['currentN'][i]),
                'historyThrough':str(minutes['through'][j]),'contextThrough':str(data['contextThrough'][i]),
                'flags':{'roleChange':role in ('new_team','minutes_up','minutes_down'),
                         'unstableMinutes':cv>=.25,'limitedHistory':float(minutes['X'][j,16]+minutes['X'][j,17])<30,
                         'limitedEvidence':effective_n<30,'samePlayer':False}})
        audit[metric]={'allSavedGridRows':len(data['p']),'representatives':len(selected),'identityMatchedCandidates':len(candidate['ids']),
          'sameDateOrFutureFeatures':0,'baselineEquality':True,'matchupEquality':True,'prospective':False}
    return output,audit


def historical_joint(inputs):
    folder='reports/joint-probability-expanded'
    meta=load(inputs.use(folder+'/dataset-2025-26.json'))
    tickets=inputs.use(folder+'/tickets-2025-26.jsonl.gz')
    if sha(tickets)!=meta['ticketSha256']:raise ValueError('Joint ticket hash')
    with inputs.use(folder+'/scores.csv').open() as f:scores={r['ticketId']:r for r in csv.DictReader(f)}
    counts=Counter();output=[]
    with gzip.open(tickets,'rt') as f:
        for line in f:
            r=json.loads(line);counts['archiveTickets']+=1
            if r['outcome'] is None:counts['ungradable']+=1;continue
            s=scores[r['id']];legs=r['legs'];day=r['date']
            if any(l['latestHistoryDate']>=day for l in legs):raise ValueError('Joint history after cutoff')
            if s['date']!=day or int(s['outcome'])!=r['outcome'] or abs(float(s['independence-baseline-v1'])-r['independence'])>1e-12:
                raise ValueError('Joint saved score join mismatch')
            if len({l['gameId'] for l in legs})!=1:counts['multiGameExcluded']+=1;continue
            models={'A':float(s['independence-baseline-v1']),'C':float(s['historical-dependency-expanded-v1'])}
            if r['originalSupported']:
                models['B']=float(s['historical-dependency-v1']);models['H']=models['B']
            else:models['H']=models['C']
            if not all(probability(v) for v in models.values()):raise ValueError('Invalid joint saved prediction')
            roles=[l.get('role',{}) for l in legs]
            output.append({'id':r['id'],'unit':'joint','event':digest(sorted((str(l['gameId']),str(l['playerId']),l['metric'],l['threshold']) for l in legs)),
                 'date':day,'cutoff':'before-date:'+day,'players':sorted({str(l['playerId']) for l in legs}),
                 'games':sorted({str(l['gameId']) for l in legs}),'category':'joint','outcome':r['outcome'],'models':models,
                 'legCount':len(legs),'categories':sorted({l['metric'] for l in legs}),
                 'flags':{'roleChange':any(v.get('roleChanged') for v in roles),
                     'limitedHistory':any(v.get('limitedHistory') or v.get('limitedPrior') for v in roles),
                     'samePlayer':len({l['playerId'] for l in legs})<len(legs)}})
    counts['sameGameGraded']=len(output)
    counts['hybridDerivedFromSavedScores']=len(output)
    return output,dict(counts)


def read_snapshot(folder,name):
    """Immutable off-host backup only. Never open production or a WAL database."""
    folder=Path(folder).resolve();verification=load(folder/'OFFHOST-VERIFIED.json');expected=verification['databases'][name+'.sqlite3']
    path=folder/(name+'.sqlite3')
    if expected['integrity']!='ok' or sha(path)!=expected['sha256']:raise ValueError('Unverified backup '+name)
    db=sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True);db.row_factory=sqlite3.Row
    if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('Backup integrity failure')
    return db,{'database':name,'sha256':expected['sha256'],'integrity':'ok','generation':verification['generation'],
               'snapshotCreatedAt':verification['createdAt'],'offhostVerifiedAt':verification['verifiedAt']}


def prospective_joint(folder):
    db,provenance=read_snapshot(folder,'shadow_forecasts');counts=Counter();reasons=Counter();rows=[]
    query='''SELECT f.*, c.payload AS receipt FROM forecasts f LEFT JOIN pilot_commits c ON c.forecast_id=f.id ORDER BY f.predicted_at, f.id'''
    for r in db.execute(query):
        counts['snapshots']+=1
        if not r['is_primary']:counts['nonPrimaryExcluded']+=1;continue
        raw=json.loads(r['payload']);raw.update(id=r['id'],state=r['state'],settlement=json.loads(r['settlement']),commitReceipt=json.loads(r['receipt']) if r['receipt'] else None)
        if raw.get('predictedAt')!=r['predicted_at'] or not prospective(raw):counts['notVerifiedPilotExcluded']+=1;continue
        legs=raw['legs']
        same_game=len({l['gameId'] for l in legs})==1
        if not same_game:counts['multiGameTickets']+=1
        models={m:float(v['probability']) for m,v in raw['models'].items() if usable(v)}
        for m in JOINT:
            if m not in models:reasons[m+':'+str(raw['models'][m].get('reason','unsupported'))]+=1
        outcome=raw['settlement'].get('outcome') if r['state'] in ('won','lost') else None
        if outcome is not None and outcome not in (0,1):raise ValueError('Invalid saved outcome')
        # Features are metadata from the saved pregame snapshot, never a current log.
        recs=[l.get('recommendation',{}) for l in legs]
        rows.append({'id':r['id'],'unit':'joint','event':r['identity'],'date':r['slate'],'cutoff':r['predicted_at'],
          'book':r['book'],'players':sorted({str(l['playerId']) for l in legs}),'games':sorted({str(l['gameId']) for l in legs}),
          'category':'joint','legCount':len(legs),'categories':sorted({l['metric'] for l in legs}),
          'sameGame':same_game,
          'outcome':outcome,'models':models,'origin':raw.get('collection',{}).get('origin','unrecorded'),
          'selectedHybrid':raw['models']['H'].get('selectedKey'),'state':r['state'],
          'flags':{'roleChange':any(v.get('roleChanged') for v in recs),
                   'limitedHistory':any(v.get('effectiveGames',0)<30 for v in recs),
                   'samePlayer':len({l['playerId'] for l in legs})<len(legs)}})
    db.close();counts['eligiblePrimary']=len(rows);counts['eligibleSameGamePrimary']=sum(r['sameGame'] for r in rows)
    return rows,{'counts':dict(counts),'unavailableReasons':dict(reasons),'snapshot':provenance}


def exact_leg_rows(raw,receipt,model_hash):
    """Read exact-experiment marginals with original receipt/provenance checks."""
    if not raw.get('eligible') or not receipt or not receipt.get('eligible'):return [],'not_eligible_or_no_receipt'
    try:
        start=instant(raw['capturedAt']);end=instant(raw['predictedAt']);committed=instant(receipt['committedAt'])
        if not start<=end<=committed<min(instant(l['startsAt']) for l in raw['legs']):return [],'not_pregame_committed'
        if raw['cohort']['modelId']!='minutes-role-offset-v1' or raw['cohort']['artifactSha256']!=model_hash:return [],'model_identity'
        if raw['baseline']['modelId']!='season-blend-v1':return [],'baseline_identity'
        cl=raw['challenger']['legs'];legs=raw['legs'];ps=raw['baseline']['probabilities']
        if len(cl)!=len(legs) or len(ps)!=len(legs):return [],'unpaired_legs'
        actual={l['id']:l for l in raw['settlement'].get('legs',[])};rows=[]
        for l,p,q in zip(legs,ps,cl):
            if q['legId']!=l['id']:return [],'contract_order_mismatch'
            if q.get('status')!='available':continue
            if q.get('artifactSha256')!=model_hash or not probability(q.get('probability')) or not probability(p):return [],'invalid_model_or_probability'
            rec=l['recommendation']
            if rec['version']!='season-blend-v1' or abs(rec['estimatedHit']/100-p)>1e-12:return [],'baseline_changed'
            if len(q['provenance'])!=2 or any(not v.get('sha256') or instant(v['fetchedAt'])>start for v in q['provenance']):return [],'future_or_missing_provenance'
            day=instant(l['startsAt']).astimezone(ZoneInfo('America/Toronto')).date().isoformat()
            if rec['asOfDate']!=day:return [],'asof_date_mismatch'
            a=actual.get(l['id'],{});outcome=int(a['status']=='won') if a.get('status') in ('won','lost') and a.get('gameStatus')==3 else None
            ctx=q.get('context',{});sd=ctx.get('minutesSD');point=ctx.get('projectedMinutes');cv=sd/point if sd is not None and point else None
            event=digest([str(l['playerId']),str(l['gameId']),l['metric'],int(l['threshold'])])
            flags={'roleChange':bool(rec.get('roleChanged')),'limitedEvidence':rec.get('effectiveGames',0)<30,'samePlayer':False}
            if ctx.get('historyAppearances') is not None:flags['limitedHistory']=ctx['historyAppearances']<30
            if cv is not None:flags['unstableMinutes']=cv>=.25
            rows.append({'id':digest([event,raw['id']]),'unit':'individual','event':event,'date':day,'cutoff':raw['predictedAt'],
               'category':l['metric'],'players':[str(l['playerId'])],'games':[str(l['gameId'])],
               'threshold':int(l['threshold']),'name':l['name'],'outcome':outcome,
               'models':{'bayesian':p,'minutes_role':q['probability']},'flags':flags,
               'role':'changed' if flags['roleChange'] else 'no_change_recorded','minutesCV':cv,
               'book':raw['book'],'sourceTicket':raw['id'],'state':a.get('status','pending')})
        return rows,None
    except (KeyError,TypeError,ValueError):return [],'malformed_saved_snapshot'


def prospective_individual(folder,model_hash):
    db,provenance=read_snapshot(folder,'exact_shadow');counts=Counter();unique={};eligible=0
    query='''SELECT f.*, c.payload AS receipt FROM forecasts f LEFT JOIN pilot_commits c ON c.forecast_id=f.id ORDER BY f.predicted_at, f.id'''
    for r in db.execute(query):
        counts['ticketSnapshots']+=1
        if not r['is_primary']:counts['nonPrimaryExcluded']+=1;continue
        raw=json.loads(r['payload']);raw.update(settlement=json.loads(r['settlement']))
        if raw.get('predictedAt')!=r['predicted_at']:raise ValueError('Changed saved prediction timestamp')
        rows,reason=exact_leg_rows(raw,json.loads(r['receipt']) if r['receipt'] else None,model_hash)
        if reason:counts[reason]+=1;continue
        eligible+=1
        for row in rows:
            counts['supportedLegSnapshots']+=1
            # Earliest valid primary forecast of the statistical event across
            # books/tickets, chosen before checking whether its outcome is known.
            if row['event'] in unique:counts['repeatedContractExcluded']+=1;continue
            unique[row['event']]=row
    db.close();rows=list(unique.values());counts['eligiblePrimaryTickets']=eligible
    counts['uniqueMilestones']=len(rows);counts['gradedMilestones']=sum(r['outcome'] is not None for r in rows)
    return rows,{'counts':dict(counts),'snapshot':provenance,
       'selection':'Exact-optimizer-selected cohort only; not all market milestones. Earliest valid forecast per contract across books/tickets, no outcome-driven replacement.'}


def summarize(rows,baseline,models,primary=False):
    chosen=[r for r in rows if r['outcome'] is not None and all(m in r['models'] for m in models)
            and (not primary or .7<=r['models'][baseline]<.9)]
    return cohort(chosen,baseline,models)


def run(output,snapshot):
    output=Path(output).resolve()
    if output.exists() and (output/'results.json').exists():raise ValueError('Refusing to replace a completed study; use a new output path')
    output.mkdir(parents=True,exist_ok=True);inputs=Inputs()
    registry=load(inputs.use('docs/model-health-models.json'))
    for m in registry['models']:
        for p,h in m['integrityFiles'].items():
            if sha(inputs.use(p))!=h:raise ValueError('Frozen model integrity: '+p)
    frozen=load(inputs.use('deploy/artifacts.json'))['frozenFiles']
    for p,h in frozen.items():
        if sha(inputs.use(p))!=h:raise ValueError('Protected baseline changed: '+p)
    for p in ('model_disagreement.py','disagreement_research.py','disagreement_report.py','model_health.py','shadow_pilot_evaluation.py','minutes_challenger.py'):
        inputs.use(p)
    print('Reading frozen historical marginal arrays',flush=True)
    individual,ia=historical_individual(inputs)
    print('Reading saved historical ticket scores',flush=True)
    joint,ja=historical_joint(inputs)
    print('Reading verified off-host prospective snapshots',flush=True)
    pi,pia=prospective_individual(snapshot,sha(ROOT/'models/minutes-role-v1.json'))
    pj,pja=prospective_joint(snapshot)
    result={'version':VERSION,'policy':POLICY,'generatedAt':datetime.now(timezone.utc).isoformat(),
            'environment':{'python':sys.version,'numpy':np.__version__,'platform':platform.platform(),
                           'machine':'Black-Box','networkRequests':0,'trainingJobs':0},
            'inventory':registry,'historical':{'individual':{},'joint':{}},'prospective':{},'audits':{'historicalIndividual':ia,'historicalJoint':ja,'prospectiveIndividual':pia,'prospectiveJoint':pja}}
    for metric in METRICS:
        rs=[r for r in individual if r['category']==metric]
        print('Scoring historical',metric,flush=True)
        result['historical']['individual'][metric]={'allRepresentative':summarize(rs,BASE,INDIVIDUAL),
           'primary70to90':summarize(rs,BASE,INDIVIDUAL,True),
           'calibrationControl':summarize(rs,BASE,[BASE,'calibration'],True)}
    for label,models in [('commonFour',JOINT),('expandedSupported',['A','C','H'])]:
        print('Scoring historical same-game',label,flush=True)
        result['historical']['joint'][label]=summarize(joint,'A',models)
    result['historical']['joint']['coverage']=support(joint,JOINT)
    result['historical']['joint']['sixSevenLeg']=summarize([r for r in joint if r['legCount'] in (6,7)],'A',JOINT)
    for label,rs,base,models in [('individual',pi,'bayesian',['bayesian','minutes_role']),('joint',[r for r in pj if r['sameGame']],'A',JOINT)]:
        print('Scoring prospective',label,flush=True)
        section={'coverage':support(rs,models),'graded':summarize(rs,base,models),'pendingOrUngradable':sum(r['outcome'] is None for r in rs)}
        if label=='individual':
            section['primary70to90']=summarize(rs,base,models,True)
            section['categories']={m:summarize([r for r in rs if r['category']==m],base,models) for m in METRICS}
        else:
            section['expandedSupported']=summarize(rs,'A',['A','C','H'])
            section['independenceHybrid']=summarize(rs,'A',['A','H'])
            section['allTicketCoverage']=support(pj,JOINT)
            section['allTicketsCommonFour']=summarize(pj,'A',JOINT)
            section['allTicketsExpandedSupported']=summarize(pj,'A',['A','C','H'])
            section['origins']={o:{'sameGameCommonFour':summarize([r for r in rs if r['origin']==o],base,models),
               'sameGameExpandedSupported':summarize([r for r in rs if r['origin']==o],base,['A','C','H']),
               'allTicketCommonFour':summarize([r for r in pj if r['origin']==o],base,models)} for o in sorted({r['origin'] for r in pj})}
        result['prospective'][label]=section
    # Result arrays are preserved as independent, compressed analysis exports.
    for name,rs in [('historical-individual',individual),('historical-joint',joint),('prospective-individual',pi),('prospective-joint',pj)]:
        with gzip.open(output/(name+'.jsonl.gz'),'wt') as f:
            for r in rs:f.write(json.dumps(r,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n')
    result['warningProposal']={'status':'defer','activated':False,'reason':'Prospective independent dates/overlap components are insufficient; historical association is exploratory and category dependent.',
      'futureProtocol':{'unit':'Separate individual and same-game ticket policies; same cutoff/support required.',
        'candidateThresholds':{'rangeAtLeast':.10,'baselineDownsideAtLeast':.05,'minimumDistinctModelFamilies':2},
        'eligibility':'Before testing thresholds: >=60 prospective dates, >=6 strict overlap components, >=2000 graded unique milestones/category or >=500 graded same-game tickets; >=100 high-disagreement events and each outcome supported.',
        'evidence':'Pre-register thresholds in a new protocol; test error/calibration increase within baseline ranges and role/category strata, paired grouped intervals, separate untouched future period; no automatic pessimistic probability or exclusions.',
        'caveat':'Conservative evidence floors, not a power calculation. Strict overlap may remain one component; a revised inferential design needs review.',
        'approval':'Separate explicit approval for a prospective warning study and again for any production warning. Current pilot unchanged.'}}
    inputs.verify();write(output/'input-manifest.json',inputs.hashes)
    write(output/'results.json',result)
    write(output/'preservation.json',{'allInputHashesUnchanged':True,'inputs':len(inputs.hashes),'frozenFilesVerified':len(frozen),
      'productionDatabaseWrites':0,'registryWrites':0,'modelFits':0,'newPredictions':0,'serviceRestarts':0,'deployments':0,'snapshotReadOnly':True})
    from disagreement_report import build
    build(output)
    print(json.dumps({'output':str(output),'historicalMilestones':len(individual),'historicalSameGameTickets':len(joint),
                      'prospectiveMilestones':len(pi),'prospectiveSameGameTickets':sum(r['sameGame'] for r in pj),
                      'prospectiveCompleteTickets':len(pj)}),flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',default=str(ROOT/'reports/model-disagreement'))
    p.add_argument('--snapshot',required=True,help='Verified, consistent off-host generation directory; opened read-only')
    a=p.parse_args();run(a.output,a.snapshot)


if __name__=='__main__':main()
