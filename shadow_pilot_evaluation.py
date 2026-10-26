"""Read-only paired evaluation of genuine, durably committed pilot forecasts."""
from collections import Counter,defaultdict
from copy import deepcopy
from datetime import date
from zoneinfo import ZoneInfo
import hashlib
import json
import numpy as np
from betlog import instant
from joint_evaluation import score
from shadow_pilot import OUT,PILOT_ID,POLICY_HASH,POLICY_VERSION,IDS,HASHES,numerical,usable,hybrid

PAIRS=(('A','B'),('A','C'),('A','H'),('B','C'),('B','H'),('C','H'))
COHORTS=('D All eligible prospective','A Original supported · common four-model population',
         'B Expanded-only · common A/C/H population','C Outside both · common A/H population')


def prospective(row):
    """Never infer a missing receipt or rescore legacy forecasts."""
    try:
        marker=row['pilot'];receipt=row['commitReceipt'];models=row['models'];at=instant(row['predictedAt'])
        if not row['eligible'] or marker['pilotId']!=PILOT_ID or marker['policySha256']!=POLICY_HASH:return False
        if not receipt or not receipt['eligible'] or receipt['pilotId']!=PILOT_ID:return False
        if not instant(marker['collectionStartedAt'])<=at<=instant(receipt['committedAt'])<min(instant(l['startsAt']) for l in row['legs']):return False
        if any(models[k]['modelId']!=name or models[k]['predictedAt']!=row['predictedAt'] or models[k]['contextId']!=row['contextId'] for k,name in IDS.items()):return False
        if len({m['snapshotSha256'] for m in models.values()})!=1:return False
        for k,expected_hash in HASHES.items():
            m=models[k]
            if m.get('artifactSha256')!=expected_hash and not (m.get('artifactSha256') is None and m.get('expectedArtifactSha256')==expected_hash and m.get('reason')=='artifact_integrity_failure' and not numerical(m)):return False
        h=models['H'];expected=hybrid(models['A'],models['B'],models['C'])
        if any(h.get(k)!=expected[k] for k in ('probability','selectedModel','selectionReason','fallback','policyVersion','policySha256','modelArtifactHashes')):return False
        return usable(models['A']) and usable(h)
    except (KeyError,ValueError,TypeError):return False


def overlap_blocks(rows):
    """Union two-week buckets by every shared player/game/date, transitively.

    Conservative across all scored pilot tickets, before selecting a cohort.
    Repeated NBA players may collapse an entire season to one block. We then
    suppress intervals instead of pretending this is independent evidence.
    """
    parent={};seen={};labels=[];epoch=date(1970,1,5)
    def find(x):
        parent.setdefault(x,x)
        while parent[x]!=x:parent[x]=parent[parent[x]];x=parent[x]
        return x
    def union(a,b):
        a,b=find(a),find(b)
        if a!=b:parent[max(a,b)]=min(a,b)
    for row in rows:
        buckets=[]
        for leg in row['legs']:
            day=instant(leg['startsAt']).astimezone(ZoneInfo('America/Toronto')).date()
            bucket=(day-epoch).days//14;find(bucket);buckets.append(bucket)
            for token in (('game',str(leg['gameId'])),('player',str(leg['playerId'])),('date',day.isoformat())):
                if token in seen:union(bucket,seen[token])
                seen[token]=bucket
        for other in buckets[1:]:union(buckets[0],other)
        labels.append(buckets[0])
    return {row['id']:find(label) for row,label in zip(rows,labels)}


def interval(rows,values,labels,repetitions=1000):
    groups=[labels[r['id']] for r in rows];keys=sorted(set(groups))
    result={'difference':float(np.mean(values)) if len(values) else None,'lower':None,'upper':None,'blocks':len(keys),
        'method':'paired two-week blocks unioned transitively by shared players, games, dates and multi-date tickets',
        'minimumTickets':30,'minimumBlocks':6,'repetitions':repetitions,'seed':20261022,'status':'insufficient independent blocks or tickets'}
    if len(rows)<30 or len(keys)<6:return result
    totals=defaultdict(float);counts=Counter(groups)
    for g,v in zip(groups,values):totals[g]+=v
    sums=np.array([totals[k] for k in keys]);sizes=np.array([counts[k] for k in keys]);rng=np.random.default_rng(20261022)
    draws=rng.integers(0,len(keys),(repetitions,len(keys)));estimates=sums[draws].sum(axis=1)/sizes[draws].sum(axis=1)
    result.update(lower=float(np.quantile(estimates,.025)),upper=float(np.quantile(estimates,.975)),status='descriptive grouped 95% interval; no automatic model promotion')
    return result


def counts(rows,labels):
    return {'tickets':len(rows),'uniqueTickets':len({(r['identity'],r['book'],r['slate']) for r in rows}),
        'games':len({str(l['gameId']) for r in rows for l in r['legs']}),
        'slateDates':len({r['slate'] for r in rows}),
        'dates':len({instant(l['startsAt']).astimezone(ZoneInfo('America/Toronto')).date().isoformat() for r in rows for l in r['legs']}),
        'settled':sum(r['state'] in ('won','lost') for r in rows),
        'successes':sum(r['state']=='won' for r in rows),'blocks':len({labels[r['id']] for r in rows if r['id'] in labels})}


def paired(rows,a,b,labels):
    same=[r for r in rows if usable(r['models'][a]) and usable(r['models'][b])]
    y=np.array([r['settlement']['outcome'] for r in same]);p=np.array([r['models'][a]['probability'] for r in same]);q=np.array([r['models'][b]['probability'] for r in same])
    def loss(v):
        v=np.clip(v,1e-12,1-1e-12);return -(y*np.log(v)+(1-y)*np.log1p(-v))
    return {**counts(same,labels),'left':a,'right':b,'leftScores':score(p,y),'rightScores':score(q,y),
        'ticketIdsSha256':hashlib.sha256(json.dumps(sorted(r['id'] for r in same)).encode()).hexdigest(),
        'brierDifference':interval(same,(q-y)**2-(p-y)**2,labels),'logLossDifference':interval(same,loss(q)-loss(p),labels),
        'direction':'right minus left; negative favors right on this exact paired population only'}


def model_scores(rows,k,labels):
    subset=[r for r in rows if usable(r['models'][k])]
    return {**counts(subset,labels),**score([r['models'][k]['probability'] for r in subset],[r['settlement']['outcome'] for r in subset])}


def cohort(rows,labels):
    return {**counts(rows,labels),'models':{k:model_scores(rows,k,labels) for k in IDS},
        'pairs':{a+' vs '+b:paired(rows,a,b,labels) for a,b in PAIRS},
        'note':'Per-model availability may change n in D/breakdowns. Only each explicit paired row compares identical tickets. Support denotes frozen research domain, not proof of calibration.'}


def origin(row):return row.get('collection',{}).get('origin','unrecorded')


def summary(records,_split=True,_labels=None,_cohorts=None):
    # All slices in one report use these same immutable row objects and global
    # overlap labels. Preserve row order (including floating-point summation),
    # reuse identical populations, and discard the cache after this report.
    cache={} if _cohorts is None else _cohorts
    def scored(rows):
        key=tuple(id(row) for row in rows)
        if key in cache:return deepcopy(cache[key])
        value=cohort(rows,labels);cache[key]=value;return value
    captures=[r for r in records if r.get('pilot',{}).get('pilotId')==PILOT_ID]
    forward=[r for r in captures if prospective(r)];primary=[r for r in forward if r['primary']]
    graded=[r for r in primary if r['state'] in ('won','lost') and r.get('settlement',{}).get('outcome') in (0,1)
            and r['settlement']['outcome']==int(r['state']=='won')]
    labels=overlap_blocks(graded) if _labels is None else _labels
    groups={COHORTS[0]:graded,
        COHORTS[1]:[r for r in graded if r['models']['B']['support']['status']=='supported' and all(usable(r['models'][k]) for k in IDS)],
        COHORTS[2]:[r for r in graded if r['models']['B']['support']['status']=='out_of_support' and all(usable(r['models'][k]) for k in ('A','C','H'))],
        COHORTS[3]:[r for r in graded if all(r['models'][k]['support']['status']=='out_of_support' for k in ('B','C')) and r['models']['H']['fallback']]}
    # Unknown support and unavailable inference remain visible rather than being
    # mislabeled "outside both" or "expanded-only".
    groups['Unknown support or inference unavailable']=[r for r in graded if not any(r in groups[k] for k in COHORTS[1:])]
    for n in range(2,9):groups[f'{n} legs']=[r for r in graded if len(r['legs'])==n]
    for trigger in ('scheduled','manual','browser','unrecorded'):
        groups['Trigger: '+trigger]=[r for r in graded if r.get('collection',{}).get('trigger','unrecorded')==trigger]
    for r in graded:
        n=len(r['legs']);games=len({l['gameId'] for l in r['legs']});players=len({l['playerId'] for l in r['legs']})
        roles=[f.get('leg',{}).get('role') for f in r.get('expandedFeatureReferences',{}).values()]
        role='Unknown role' if not roles or any(v is None for v in roles) else 'Role changed' if any(v['roleChanged'] for v in roles) else 'No role change'
        team='Unknown team history' if not roles or any(v is None for v in roles) else 'Team changed' if any(v['teamChanged'] or v['latestTeamChanged'] or v['multipleCurrentTeams'] for v in roles) else 'No team change'
        keys=[r['book'],'Same game' if games==1 else 'Multi-game','Repeated player' if players<n else 'Different players',
            f'{players} unique players',f'{games} unique games','Stats: '+' + '.join(f'{k} × {v}' for k,v in sorted(Counter(l['metric'] for l in r['legs']).items())),role,team]
        keys+=['Group: '+g for g in r.get('groups',[])]+['Objective: '+o for o in r.get('objectives',[])]
        for key in keys:groups.setdefault(key,[]).append(r)
    denominator=len(primary)
    def fraction(n):return {'numerator':n,'denominator':denominator,'percent':100*n/denominator if denominator else None}
    coverage={}
    for k,name in IDS.items():
        coverage[k]={'modelId':name,'numerical':fraction(sum(numerical(r['models'][k]) for r in primary)),
            'supported':fraction(sum(r['models'][k].get('support',{}).get('status')=='supported' for r in primary)),
            'eligible':fraction(sum(usable(r['models'][k]) for r in primary)),
            'settledGradable':fraction(sum(usable(r['models'][k]) for r in graded))}
    selections=Counter(r['models']['H']['selectedKey'] for r in primary)
    exclusions={k:{'missingFeatures':sum(bool(r['models'][k].get('missingFeatures')) for r in primary),
        'historicalSupport':sum(r['models'][k].get('support',{}).get('status')=='out_of_support' for r in primary),
        'unverifiedSupport':sum(r['models'][k].get('support',{}).get('status')=='unverified' for r in primary),
        'modelLoading':sum(r['models'][k].get('reason')=='artifact_integrity_failure' for r in primary),
        'reasons':dict(Counter(r['models'][k].get('reason') for r in primary if r['models'][k].get('reason')))} for k in ('B','C')}
    # Quote estimates use the identical exact-ticket boosted return for every
    # available model. Quotes never change calibration cohorts or hybrid choice.
    quotes={}
    for r in forward:
        q=r.get('payout',{}).get('actualQuote')
        if q:quotes.setdefault((r['identity'],r['book'],r['slate']),r)
    quoted=[{'forecastId':r['id'],'book':r['book'],'state':r['state'],'quotedReturn':r['payout']['actualQuote']['boostedReturn'],
        'estimatedProfitByModel':{k:r['models'][k]['probability']*r['payout']['actualQuote']['boostedReturn']-r['settings']['stake'] if usable(r['models'][k]) else None for k in IDS}} for r in quotes.values()]
    activation=json.loads((OUT/'activation.json').read_text()) if (OUT/'activation.json').exists() else {}
    result={'collectionStartedAt':activation.get('collectionStartedAt'),'pilotId':PILOT_ID,'policyVersion':POLICY_VERSION,'policySha256':POLICY_HASH,
        'collection':{'snapshots':len(captures),'durablePregameSnapshots':len(forward),'primary':len(primary),'settledGradable':len(graded),
            'legacySnapshotsExcluded':sum(not r.get('pilot') for r in records),'missingOrLateCommitReceipts':sum(not prospective(r) for r in captures)},
        'coverage':coverage,'hybridSelections':{k:selections[k] for k in ('B','C','A')},'exclusions':exclusions,
        'cohorts':{key:scored(rows) for key,rows in groups.items()},'quotedEstimates':quoted,
        'uncertainty':'Shared players, games, dates and multi-date tickets merge two-week blocks transitively across the full gradable pilot population. At least 30 tickets and six effective blocks; otherwise no interval. This conservative rule may leave an entire season as one block.',
        'note':'Research only. Production still uses independence. Compare automated/manual/unrecorded origins separately; the combined cohort is descriptive. No retrospective predictions, later replacement primaries, automatic promotion or profitability claim.'}
    if _split:result['sources']={key:summary([r for r in records if origin(r)==key],False,labels,cache) for key in ('automated','manual','unrecorded')}
    return result
