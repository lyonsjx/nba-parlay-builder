"""Descriptive settled-primary diagnostics. No fitting, selection, or archive writes."""
from collections import Counter,defaultdict
import math

POLICY='settled-primary-contract-audit-v1'

def _number(value):return isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value)
def _key(leg):return tuple(str(leg[k]) for k in ('gameId','playerId','metric','threshold'))
def _stats(rows):
    n=len(rows);hits=sum(r['hit'] for r in rows)
    return {'n':n,'hits':hits,'observed':hits/n if n else None,
            'predicted':sum(r['probability'] for r in rows)/n if n else None,
            'brier':sum((r['probability']-r['hit'])**2 for r in rows)/n if n else None}

def summarize(records):
    settled=[r for r in records if r.get('eligible') and r.get('state') in ('won','lost')]
    primary=sorted((r for r in settled if r.get('primary')),key=lambda r:(r['predictedAt'],r['id']))
    unique={};per_book={};misses=Counter();issues=[];valid=[];thin=0;engines=defaultdict(list)
    for ticket in primary:
        results={r['id']:r for r in ticket.get('settlement',{}).get('legs',[])};rows=[];reason=None
        for leg in ticket['legs']:
            result=results.get(leg['id'],{});actual=result.get('actual');prob=leg.get('recommendation',{}).get('estimatedHit')
            if result.get('status') not in ('won','lost') or not _number(actual) or actual<0 or actual!=int(actual):
                reason='missing_or_ungraded_leg';break
            if not _number(prob) or not 0<=prob<=100:
                reason='invalid_captured_estimate';break
            hit=actual>=leg['threshold']
            if (result['status']=='won')!=hit:
                reason='leg_result_disagrees_with_recorded_total';break
            rec=leg['recommendation']
            rows.append({'gameId':leg['gameId'],'gameLabel':leg.get('gameLabel',leg['gameId']),'playerId':leg['playerId'],
                         'name':leg['name'],'metric':leg['metric'],'threshold':leg['threshold'],'book':ticket['book'],
                         'actual':actual,'hit':int(hit),'probability':prob/100,'effectiveGames':rec.get('effectiveGames'),
                         'currentGames':rec.get('current',{}).get('n'),'priorMinutes':rec.get('priorMinutes'),
                         'predictedAt':ticket['predictedAt']})
        if not reason and (not rows or len(rows)!=len(results) or len({_key(l) for l in ticket['legs']})!=len(rows)):
            reason='incomplete_or_duplicate_leg_results'
        outcome=int(bool(rows) and all(r['hit'] for r in rows))
        if not reason and (ticket['state']!=('won' if outcome else 'lost') or ticket['settlement'].get('outcome')!=outcome or ticket['settlement'].get('allGamesFinal') is not True):
            reason='ticket_result_disagrees_with_leg_results'
        if reason:
            issues.append({'forecastId':ticket['id'],'reason':reason});continue
        valid.append(ticket)
        if any(_number(r['effectiveGames']) and r['effectiveGames']<10 for r in rows):thin+=1
        engine=ticket.get('search',{}).get('algorithm') or ticket.get('optimizerVersion') or 'unrecorded'
        origin=ticket.get('collection',{}).get('origin','manual')
        engines[(engine,origin)].append(ticket)
        for leg,row in zip(ticket['legs'],rows):
            key=_key(leg);unique.setdefault(key,row);per_book.setdefault((ticket['book'],*key),row)
            if not row['hit']:misses[key]+=1
    rows=list(unique.values());groups=defaultdict(list);by_stat=defaultdict(list);by_book=defaultdict(list)
    for row in rows:groups[(row['gameId'],row['gameLabel'])].append(row);by_stat[row['metric']].append(row)
    for row in per_book.values():by_book[row['book']].append(row)
    dominant=[{**unique[key],'primaryTicketsAffected':n} for key,n in misses.most_common()]
    dates=sorted({r['slate'] for r in valid})
    return {'policyVersion':POLICY,'settledSnapshots':len(settled),'settledPrimary':len(primary),'gradablePrimary':len(valid),
            'wins':sum(r['state']=='won' for r in valid),'losses':sum(r['state']=='lost' for r in valid),
            'dates':dates,'games':len(groups),'playerGames':len({(r['gameId'],r['playerId']) for r in rows}),
            'milestones':_stats(rows),'byGame':[{'gameId':gid,'gameLabel':label,**_stats(v)} for (gid,label),v in sorted(groups.items())],
            'byMetric':[{'metric':k,**_stats(v)} for k,v in sorted(by_stat.items())],
            'byBook':[{'book':k,**_stats(v)} for k,v in sorted(by_book.items())],
            'calibration':[{'from':lo/100,'to':hi/100,**_stats([r for r in rows if lo<=r['probability']*100 and (r['probability']*100<hi or hi==100 and r['probability']==1)])} for lo,hi in [(0,60),(60,70),(70,80),(80,90),(90,100)]],
            'dominantMisses':dominant,'primaryTicketsWithUnder10EffectiveGames':thin,'gradingIssues':issues,
            'engines':[{'engine':engine,'origin':origin,'tickets':len(v),'wins':sum(r['state']=='won' for r in v)} for (engine,origin),v in sorted(engines.items())],
            'interpretation':'Descriptive only. Earliest settled primary estimate per game/player/stat/target, deduplicated across books. Different milestones still share players and games. Book rows deduplicate within each book and overlap with each other. Results do not validate later optimizer versions or establish profitability.'}
