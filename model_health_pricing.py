"""Book evidence coverage, exact historical quotes and verified journal separation."""
from collections import Counter
from pathlib import Path
from datetime import datetime,timezone
import json,math,subprocess,shutil,numpy as np
from sgp_feedback import ticket_id
from shadow_forecasts import identity
from shadow_pilot_evaluation import prospective
from model_registry import encode
from bet_accounting import summarize as summarize_cash

def sportsbook_report(compat_path,bet_path,shadow_path,now,node_path=None,root=None,forecast_path=None,records=None):
    from model_health import read_db,joint_records,normalized
    root=Path(root or Path(__file__).parent)
    evidence=[json.loads(r[0]) for r in read_db(compat_path,'SELECT payload FROM observations ORDER BY observed_at DESC LIMIT 1000')]
    checked=[];errors=[]
    if evidence:
        try:
            node=node_path or shutil.which('node')
            if not node:raise RuntimeError('Node unavailable; exact quote monitoring withheld')
            result=subprocess.run([node,str(root/'model_health_pricing.mjs')],input=encode({'evidence':evidence,'now':now.timestamp()*1000}),text=True,capture_output=True,timeout=10,check=True)
            checked=json.loads(result.stdout)
        except Exception as e:errors.append(str(e)[:300])
    quotes=[];seen=set()
    for c in checked:
        if not c['validAtObservation']:continue
        e=next(e for e in evidence if e['id']==c['id']);q=e['quote'];key=(c['book'],c['ticketId'],c['observedAt'],q['american'])
        if key in seen:continue
        seen.add(key);estimated=None
        if forecast_path:
            probabilities=[]
            for leg in c['legs']:
                found=read_db(forecast_path,'SELECT * FROM forecasts WHERE book=? AND game_id=? AND player_id=? AND metric=? AND threshold=? AND recorded_at<=? ORDER BY recorded_at DESC LIMIT 1',(leg['book'],leg['gameId'],str(leg['playerId']),leg['metric'],leg['threshold'],c['observedAt']))
                if not found:break
                try:
                    _,_,v=normalized(found[0]);age=(datetime.fromisoformat(c['observedAt'])-datetime.fromisoformat(v['predictedAt'])).total_seconds()
                    if not 0<=age<=900:break
                    probabilities.append(v['p'])
                except (ValueError,KeyError,TypeError):break
            if len(probabilities)==len(c['legs']):estimated=math.prod(probabilities)*c['quotedReturn']-(0 if c['terms'].get('funding')=='bonus' else c['terms']['stake'])
        quotes.append({'source':'compatibility observation','book':c['book'],'observedAt':c['observedAt'],'ratio':c['ratio'],'relationship':c['relationship'],'modelImpliedExpectedProfit':estimated,'probabilityBasis':'Matching pregame marginals archived within 15 minutes, assuming independence' if estimated is not None else 'No matching probability snapshot; EV withheld','freshNow':c['freshNow']})
    if records is None:records,_=joint_records(shadow_path)
    for r in records:
        q=r.get('payout',{}).get('actualQuote')
        if not q or not prospective(r) or q.get('identity')!=r['identity'] or q.get('book')!=r['book']:continue
        product=r['payout'].get('individualPriceProduct')
        if not isinstance(product,(float,int)) or product<=1:continue
        key=(r['book'],r['identity'],q['receivedAt'],q['american'])
        if key in seen:continue
        seen.add(key);quotes.append({'source':'bound pregame shadow quote','book':r['book'],'observedAt':q['receivedAt'],'ratio':q['decimal']/product,'relationship':'same-player multi-stat' if len({l['playerId'] for l in r['legs']})<len(r['legs']) else 'different players','modelImpliedExpectedProfit':r['payout'].get('estimatedProfitIndependence'),'probabilityBasis':'Archived exact quote cohort; independence estimate','freshNow':False})
    bets=[{**json.loads(r['payload']),'settlement':json.loads(r['settlement'])} for r in read_db(bet_path,'SELECT payload,settlement FROM bets WHERE archived=0')]
    cash=summarize_cash(bets,now=now)
    ratios=[q['ratio'] for q in quotes];bybook={book:{'observations':sum(e['book']==book for e in evidence),'validHistoricalExactQuotes':sum(q['book']==book for q in quotes),'freshExactQuotes':sum(q['book']==book and q['freshNow'] for q in quotes),'recordedWagerQuotes':sum(b.get('quotedAmerican') is not None and b.get('book')==book for b in bets)} for book in ('fanduel','bet365')}
    legacy=read_db(shadow_path,'SELECT count(*) FROM quotes')
    return {'observationCount':len(evidence),'classifications':dict(Counter(e['status'] for e in evidence)),'sourceTypes':dict(Counter(e['sourceType'] for e in evidence)),'supersededObservations':len({e['supersedes'] for e in evidence if e.get('supersedes')}),'quoteEntryEvents':(legacy[0][0] if legacy else 0)+sum(bool(e.get('quote')) for e in evidence),'validExactQuotes':len(quotes),'freshExactQuotes':sum(q['freshNow'] for q in quotes),'staleOrInvalidQuotes':sum(bool(e.get('quote')) and not c.get('freshNow') for e in evidence for c in checked if c['id']==e['id']),'invalidReasons':dict(Counter(c['invalidReason'] for c in checked if not c['freshNow'] and c.get('invalidReason'))),'byBook':bybook,'byRelationship':dict(Counter(q['relationship'] for q in quotes)),'pricingRatio':{'n':len(ratios),'minimum':min(ratios) if ratios else None,'median':float(np.median(ratios)) if ratios else None,'p10':float(np.quantile(ratios,.1)) if ratios else None,'p90':float(np.quantile(ratios,.9)) if ratios else None,'maximum':max(ratios) if ratios else None,'definition':'Actual pre-boost SGP decimal / product of individual decimals at the recorded observation; not a constant or generalized book rule'},'quotedEstimates':quotes[:100],'restrictions':[{'book':e['book'],'status':e['status'],'scope':e['scope'],'sourceType':e['sourceType'],'observedAt':e['observedAt'],'notes':e.get('notes'),'inferredRule':False} for e in evidence if e['status'] in ('rejected','redundant')][:30],'journal':{'placed':cash['tickets'],'manuallyConfirmedSettled':cash['confirmedTickets'],'confirmedReturned':cash['confirmedReturnedCents']/100,'confirmedProfit':cash['confirmedNetCents']/100,'confirmedCashStaked':cash['confirmedCashStakeCents']/100,'unconfirmedFinancialSettlements':cash['unconfirmedTickets'],'reconciliationComplete':cash['complete'],'automaticallyCalculatedSettlementsExcluded':sum(b['settlement'].get('returned') is not None and not b['settlement'].get('manual') for b in bets)},'errors':errors,'limits':{'maximumCompatibilityObservations':1000,'evaluatedObservations':len(evidence)},'note':'Quotes are user observations, not captured bookmaker API responses. Historical validity at observation is distinct from executable freshness now. Actual wager outcomes, model-implied EV and hypothetical prices are separate; research tickets were not necessarily wagered. No pricing ratio is generalized to another ticket.'}
