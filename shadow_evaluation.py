"""Paired forward scores and overlap-preserving block uncertainty. No tuning."""
from collections import Counter,defaultdict
from datetime import date
from zoneinfo import ZoneInfo
import math
import threading
import time
import numpy as np
from joint_evaluation import score
from bet_accounting import summarize as summarize_cash
from betlog import instant
from shadow_forecasts import stamp
from shadow_diagnostics import coverage,paired_ready
from shadow_pilot_evaluation import summary as pilot_summary,prospective
from shadow_recommendation_audit import summarize as recommendation_audit


def blocks(rows):
    """Two-week calendar buckets, unioned across all dates/games of each ticket."""
    parent={};game_bucket={};ticket_buckets=[]
    def find(x):
        parent.setdefault(x,x)
        if parent[x]!=x:parent[x]=find(parent[x])
        return parent[x]
    def union(a,b):
        a,b=find(a),find(b)
        if a!=b:parent[max(a,b)]=min(a,b)
    epoch=date(1970,1,5)
    for row in rows:
        buckets=[]
        for leg in row['legs']:
            day=instant(leg['startsAt']).astimezone(ZoneInfo('America/Toronto')).date()
            bucket=(day-epoch).days//14;find(bucket);buckets.append(bucket)
            if leg['gameId'] in game_bucket:union(bucket,game_bucket[leg['gameId']])
            game_bucket[leg['gameId']]=bucket
        for b in buckets[1:]:union(buckets[0],b)
        ticket_buckets.append(buckets[0])
    return [find(b) for b in ticket_buckets]


def paired_interval(rows,values,repetitions=1000,seed=20261022):
    groups=blocks(rows);unique=sorted(set(groups))
    result={'difference':float(np.mean(values)) if len(values) else None,'lower':None,'upper':None,'blocks':len(unique),
        'method':'paired resampling of two-week calendar blocks merged by shared games and multi-date tickets',
        'repetitions':repetitions,'seed':seed,'status':'insufficient independent blocks or tickets'}
    if len(unique)<6 or len(rows)<30:return result
    totals=np.array([sum(v for g,v in zip(groups,values) if g==k) for k in unique]);counts=np.array([groups.count(k) for k in unique])
    rng=np.random.default_rng(seed);draws=rng.integers(0,len(unique),(repetitions,len(unique)))
    estimates=totals[draws].sum(axis=1)/counts[draws].sum(axis=1)
    result.update(lower=float(np.quantile(estimates,.025)),upper=float(np.quantile(estimates,.975)),status='descriptive interval; overlapping cohorts and temporal drift remain')
    return result


def compare(rows):
    y=np.array([r['settlement']['outcome'] for r in rows]);a=np.array([r['independence']['probability'] for r in rows]);b=np.array([r['dependency']['probability'] for r in rows])
    sa,sb=score(a,y),score(b,y)
    def loss(p):
        p=np.clip(p,1e-12,1-1e-12);return -(y*np.log(p)+(1-y)*np.log1p(-p))
    dates={instant(l['startsAt']).astimezone(ZoneInfo('America/Toronto')).date().isoformat() for r in rows for l in r['legs']}
    return {'tickets':len(rows),'games':len({l['gameId'] for r in rows for l in r['legs']}),'dates':len(dates),
        'successes':int(y.sum()),'independence':sa,'dependency':sb,
        'brierDifference':paired_interval(rows,(b-y)**2-(a-y)**2),'logLossDifference':paired_interval(rows,loss(b)-loss(a)),
        'interpretation':'Research only. Lower scores alone do not establish superiority or profitability.'}


def evaluate(store,bet_store=None):
    now=stamp();records=store.records();diagnostics=coverage(records);primary=[r for r in records if r['primary'] and r['eligible']]
    graded=[r for r in primary if r['state'] in ('won','lost')]
    paired=[r for r in graded if paired_ready(r)]
    groups={'Overall':paired}
    for n in range(1,9):groups[f'{n} legs']=[r for r in paired if len(r['legs'])==n]
    for r in paired:
        games=len({l['gameId'] for l in r['legs']});players=len({l['playerId'] for l in r['legs']})
        keys=[r['book'],'Single game' if games==1 else 'Multiple games','Same player' if players<len(r['legs']) else 'Different players',
              f'{games} unique games',f'{players} unique players','Complete scan' if r['scanComplete'] else 'Incomplete scan']
        keys+=['Group: '+g for g in r['groups']]+['Objective: '+o for o in r['objectives']]
        floor=min(l['recommendation']['estimatedHit'] for l in r['legs'])
        keys+=['Marginals ≥'+str(n)+'%' for n in (60,70,80,90) if floor>=n]
        for key in keys:groups.setdefault(key,[]).append(r)
    states=Counter(r['state'] for r in records);quality=Counter(reason for r in records for reason in r['eligibilityReasons'])
    for r in records:
        for leg in r['settlement'].get('legs',[]):quality[leg['reason']]+=1
        reason=r['dependency'].get('reason')
        if reason:quality[reason]+=1
    quality.update({'invalid_diagnostic_snapshots':sum(not r['eligible'] for r in records),'unavailable_dependency':sum(r['dependency']['status']!='available' for r in records),
                    'out_of_domain_dependency':diagnostics['snapshots']['recordedOutOfSupport'],'unverified_support_dependency':diagnostics['snapshots']['supportUnverified'],
                    'incomplete_scans':sum(not r['scanComplete'] for r in records),
                    'settlement_delays_24h':sum(r['eligible'] and r['state'] not in ('won','lost','ungradable') and all((now-instant(l['startsAt'])).total_seconds()>86400 for l in r['legs']) for r in records)})
    with store.connect() as db:
        receipts=[__import__('json').loads(r[0]) for r in db.execute('SELECT payload FROM generations')]
        quotes=[__import__('json').loads(r[0]) for r in db.execute('SELECT payload FROM quotes')]
    quality['duplicates_suppressed']=sum(r['duplicates'] for r in receipts);quality['daily_limit_exclusions']=sum(r['limited'] for r in receipts)
    # Quote-value cohort: earliest eligible quoted snapshot, separate from the
    # earliest primary probability forecast. No future quote is backdated.
    quoted={}
    for r in records:
        if r.get('pilot') and not prospective(r):continue
        if r['eligible'] and r['payout'].get('actualQuote'):quoted.setdefault((r['book'],r['slate'],r['identity']),r)
    actual=list(quoted.values())
    values=[{'forecastId':r['id'],'book':r['book'],'state':r['state'],'breakEven':r['payout']['breakEven'],
             'independenceEstimatedProfit':r['payout']['estimatedProfitIndependence'],'dependencyEstimatedProfit':r['payout']['estimatedProfitDependency']} for r in actual]
    journal={'placed':0,'settled':0,'returned':0,'profit':0,'source':'Manually confirmed settled returns in the actual bet journal only; automatic calculated payouts are excluded.'}
    if bet_store:
        bets=[b for b in bet_store.list() if not b['archived']];cash=summarize_cash(bets,now=now)
        journal['automaticResultsNotConfirmedByBook']=sum(b['settlement'].get('returned') is not None and not b['settlement'].get('manual') for b in bets)
        journal.update(placed=cash['tickets'],settled=cash['confirmedTickets'],returned=cash['confirmedReturnedCents']/100,profit=cash['confirmedNetCents']/100,confirmedCashStaked=cash['confirmedCashStakeCents']/100,unconfirmed=cash['unconfirmedTickets'],reconciliationComplete=cash['complete'])
    games={l['gameId'] for r in records for l in r['legs']};dates={r['slate'] for r in records}
    days=(now.date()-instant(records[0]['predictedAt']).date()).days+1 if records else 0
    return {'generatedAt':now.isoformat(),'controls':store.controls.json(),'collection':{'total':len(records),'eligible':sum(r['eligible'] for r in records),
        'primary':len(primary),'pending':sum(r['eligible'] and r['state'] in ('pending','awaiting_data','review_required') for r in records),'settled':states['won']+states['lost'],
        'ungradable':states['ungradable'],'games':len(games),'dates':len(dates),'days':days,'paired':len(paired),'gradablePrimary':len(graded),'states':dict(states)},
        'comparison':{key:compare(rows) for key,rows in groups.items()},'quality':dict(quality),'dependencyCoverage':diagnostics,
        'prospectiveComparison':pilot_summary(records),'recommendationAudit':recommendation_audit(records),
        'quotes':{'entryEvents':len(quotes),'boundForwardForecasts':len(actual),'hypotheticalOnly':sum(not any(q['identity']==r['identity'] and q['slate']==r['slate'] for q in actual) for r in primary),
                  'boostedForecasts':sum(r['settings']['boost']>0 for r in primary),'estimatedValue':values,
                  'note':'Estimated profits require an exact fresh pregame quote. Entry events alone are not valid quoted forecasts.'},
        'journal':journal,'recent':[{'id':r['id'],'at':r['predictedAt'],'book':r['book'],'legs':len(r['legs']),'eligible':r['eligible'],
                   'primary':r['primary'],'groups':r['groups'],'state':r['state'],'dependency':r['dependency']['status'],'reasons':r['eligibilityReasons']} for r in records[-30:][::-1]],
        'limitations':['Insufficient evidence until multiple independent calendar blocks accrue. No automatic model promotion.',
            'Scores condition on confirmed participation. Missing appearances are excluded, never losses.',
            'Primary paired cohort excludes missing features, one-leg model B, and historical support violations.',
            'Individual probability accuracy, joint calibration, quote-based estimated value and realized betting profit are separate questions.']}


class ReportCache:
    def __init__(self,store,bet_store=None):self.store=store;self.bet_store=bet_store;self.lock=threading.Lock();self.at=0;self.report=None
    def get(self):
        with self.lock:
            if self.report is None or time.monotonic()-self.at>=self.store.controls.evaluation:
                self.report=evaluate(self.store,self.bet_store);self.at=time.monotonic()
            return self.report
