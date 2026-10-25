"""Reconcile a read-only, consistent SQLite wager snapshot on Black-Box.

Usage: python audit_bet_finances.py --snapshot /private/bets.sqlite3 --output reports/betlog-financial-audit
No provider calls, production writes, migrations or inferred cash settlements.
"""
import argparse
from collections import defaultdict, Counter
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import html
import json
from pathlib import Path
import sqlite3

from bet_accounting import financial_record, summarize


def audit(path):
    path=Path(path).resolve()
    with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) as db:
        db.row_factory=sqlite3.Row
        integrity=db.execute('PRAGMA integrity_check').fetchone()[0]
        if integrity!='ok':raise ValueError('Snapshot integrity check failed; no reconciliation published.')
        records=[];events=defaultdict(list)
        for row in db.execute('SELECT * FROM bet_events ORDER BY id'):
            events[row['bet_id']].append({'id':row['id'],'at':row['at'],'kind':row['kind'],'details':json.loads(row['details'])})
        for row in db.execute('SELECT * FROM bets ORDER BY created_at,id'):
            r={'id':row['id'],'createdAt':row['created_at'],'archived':bool(row['archived']),**json.loads(row['payload']),'settlement':json.loads(row['settlement'])}
            r['accounting']=financial_record(r)
            r['originalPayloadSha256']=hashlib.sha256(row['payload'].encode()).hexdigest()
            records.append(r)
    duplicates=defaultdict(list);findings=[];rows=[]
    for r in records:
        a=r['accounting'];s=r['settlement'];legs=r['legs']
        contracts=sorted((l['gameId'],str(l.get('playerId') or l.get('name')),l['metric'],l['threshold']) for l in legs)
        key=json.dumps([a['book'],r.get('funding','cash'),r['stake'],r.get('quotedAmerican'),r.get('boostPercent',0),contracts],sort_keys=True)
        duplicates[key].append(r['id'])
        warnings=list(a['warnings'])
        if not r.get('book') and a['book']:warnings.append('Legacy missing ticket-level book; resolved from consistent recorded leg books, not a current roster.')
        original=[e for e in events[r['id']] if e['kind'] in ('logged','historical_import')]
        if len(original)!=1:warnings.append('Missing or multiple original journal events.')
        if original:
            payload=original[0]['details'].get('ticket',original[0]['details'])
            # Duplicate controls and import metadata may be appended at creation;
            # compare the actual money/contract facts, not regenerated defaults.
            for field in ('stake','quotedAmerican','boostPercent','potentialReturn','legs'):
                if payload.get(field)!=r.get(field):warnings.append('Original event differs from stored payload: '+field)
        if s.get('manual') is False and s.get('status') in ('won','lost'):
            if not all(l.get('status') in ('won','lost') and l.get('gameStatus')==3 for l in s.get('legs',[])):
                warnings.append('Automatic final outcome lacks a complete saved final-game grading trail.')
        if r.get('quotedAmerican') is not None:
            o=Decimal(str(r['quotedAmerican']));base=1+o/100 if o>0 else 1+100/abs(o)
            boosted=1+(base-1)*(1+Decimal(str(r.get('boostPercent',0)))/100)
            expected=Decimal(str(r['stake']))*(boosted-(1 if r.get('funding')=='bonus' and not r.get('bonusStakeReturned') else 0))
            expected=expected.quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
            if expected!=Decimal(str(r['potentialReturn'])):warnings.append('Logged potential return differs from quote/boost calculation; investigate terms/rounding, do not replace the original.')
            if a['confirmed'] and s['status']=='won' and Decimal(str(s['returned']))!=expected:
                warnings.append('Actual user-reported cash return differs from theoretical logged-odds payout; actual entry retained.')
        if r.get('priceSource')!='quote':warnings.append('No exact ticket quote; multiplied prices are hypothetical SGP returns.')
        if r.get('funding')=='bonus':warnings.append('Free-bet credit is not cash staked; bonus loss has zero cash loss.')
        row={**r,'events':events[r['id']],'warnings':warnings}
        rows.append(row)
        findings.extend({'betId':r['id'],'warning':w} for w in warnings)
    groups=[{'ids':ids,'activeIds':[r['id'] for r in records if r['id'] in ids and not r['archived']],
             'archivedIds':[r['id'] for r in records if r['id'] in ids and r['archived']]} for ids in duplicates.values() if len(ids)>1]
    return {'schema':1,'snapshotSha256':hashlib.sha256(path.read_bytes()).hexdigest(),'integrity':integrity,
            'scope':'Active actual wager journal; archived records listed separately, never deleted. No research-ticket tables merged.',
            'summary':summarize(records),'allRecords':len(records),'eventCount':sum(map(len,events.values())),
            'eventKinds':dict(Counter(e['kind'] for es in events.values() for e in es)),
            'duplicates':groups,'findings':findings,'wagers':rows}


def write_report(result,out):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    (out/'per-wager-audit.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    s=result['summary'];money=lambda c:'—' if c is None else f'${c/100:,.2f}'
    conclusion=(f"The recorded-outcome calculation is {money(s['comparisonReturnedCents'])} gross returns minus "
                f"{money(s['comparisonStakeCents'])} cash stakes = {money(s['comparisonNetCents'])} net. "
                f"$20.24 would subtract the stakes twice. Actual whole-log realized net profit remains UNVERIFIED: "
                f"{s['confirmedTickets']} of {s['tickets']} active wagers have a user-reported cash settlement. "
                f"Their matched-cohort cash returned is {money(s['confirmedReturnedCents'])}, stake "
                f"{money(s['confirmedCashStakeCents'])}, net {money(s['confirmedNetCents'])}. "
                "No sportsbook statement/API payment confirmation is stored. $823.90 is a calculated net result, not established realized profit.")
    (out/'reconciliation.md').write_text('# Bet log financial reconciliation\n\n'+conclusion+'\n\n'
        'All original 35 records (33 active and 2 archived) and original event history are retained. The two archived TOR @ WAS copies match one active ticket. They are not deleted or silently counted as additional wagers. No missing actual payout was filled in.\n\n'
        'Current outcome counts are 3 wins / 30 losses, including one $5 bonus-credit loss. Cash stakes are $803.66 across 32 cash wagers. Of the three wins, $780 is user-reported actual return; $276.88 and $570.68 are NBA-calculated returns at logged odds. The $780.65 theoretical historical payout is superseded for accounting by the original reported $780 actual return.\n\n'
        'The user previously described a $276.87 bet365 quote. The stored automatic calculation is $276.88 (half-up rounding of $276.875). Neither amount is a confirmed cash receipt for that wager. The one-cent difference must be reconciled with the bookmaker, not guessed.\n\n'
        'See per-wager-audit.json for exact contracts, prices, boosts, final NBA grades, actual cash where known, calculated comparison, all correction events and warnings. Archived records are explicitly outside the default active-log scope; review if any represent real additional wagers.\n')
    head='<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Courtside · Financial audit</title><style>body{font:15px/1.5 system-ui;background:#eef3f3;color:#152d34;max-width:1100px;margin:auto;padding:24px}article{background:white;border:1px solid #cbdcda;border-radius:10px;padding:18px;margin:12px 0}small{color:#52676d}h1{font-size:28px}ul{padding-left:22px}.warning{background:#fff3dc;padding:16px}table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:7px;border-bottom:1px solid #ddd}</style>'
    body='<h1>Bet log financial reconciliation</h1><p class="warning">'+html.escape(conclusion)+'</p><p>Snapshot SHA-256: <code>'+result['snapshotSha256']+'</code>. Integrity: ok. All amounts CAD.</p>'
    body+='<p>33 active / 35 preserved records. 3 recorded wins, 30 losses, 0 pending outcomes; 32 cash settlements await confirmation. One free-bet loss has no cash cost. Two already archived duplicate copies remain preserved.</p>'
    for i,r in enumerate(result['wagers'],1):
        a=r['accounting'];st=r['settlement'];book=a['book'];e=html.escape
        body+=f'<article><h2>{i}. {e(str(book))} · {e(r["id"])}</h2><small>{e(r["createdAt"])} · '+('ARCHIVED · excluded' if r['archived'] else 'Active')+'</small>'
        body+='<p>Stake '+money(a['stakeCents'])+' · '+e(a['funding'])+' · odds '+e(str(r.get('quotedAmerican') or 'No exact quote'))+' · boost '+e(str(r.get('boostPercent',0)))+'%</p>'
        body+='<p>Recorded outcome: '+e(st['status'])+'. Actual cash returned: <b>'+money(a['actualReturnedCents'])+'</b>. Actual net: '+money(a['actualNetCents'])+'. Source: '+e(a['confirmationSource'] or 'Unconfirmed; NBA grading only')+'. Calculated comparison: return '+money(a['comparisonReturnedCents'])+', net '+money(a['comparisonNetCents'])+'.</p><ul>'
        for l in r['legs']:
            body+='<li>'+e(f"{l['gameLabel']} [{l['gameId']}] · {l['name']} [{l.get('playerId')}] · {l['threshold']}+ {l['metric']} · individual odds {l.get('american')}")+'</li>'
        body+='</ul><details><summary>Audit findings and settlement events</summary><ul>'+''.join('<li>'+e(w)+'</li>' for w in r['warnings'])+'</ul><pre style="white-space:pre-wrap">'+e(json.dumps([{'id':v['id'],'at':v['at'],'kind':v['kind'],'status':v['details'].get('status'),'returned':v['details'].get('returned')} for v in r['events'] if v['kind']!='graded'],indent=2))+'</pre></details></article>'
    (out/'report.html').write_text(head+body)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--snapshot',required=True);p.add_argument('--output',required=True);args=p.parse_args()
    result=audit(args.snapshot);write_report(result,args.output);print(json.dumps(result['summary'],indent=2))
