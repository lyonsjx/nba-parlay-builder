"""Prospective whole-slate research, independent of UI activity and live models."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import fcntl
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
from zoneinfo import ZoneInfo

from betlog import instant
from minutes_challenger import MinutesChallenger, context as v1_context, prediction as v1_prediction
from minutes_stratified import load, prediction
from minutes_stratified_trial import history_for
from probability_audit import contract, read
from probability_repair import ROOT
from probability_repair_data import digest
from player_identity import identity_cache_current
from selected_calibration import load_model, predict as selected_prediction
from selected_trial import canonical, comparison, durable, fingerprint
from sgp_validation import validate_ticket
from shadow_settlement import settle
from tools.whole_slate_snapshot import pull, verify

POLICY = ROOT/'docs/whole-slate-trial-v1.json'
BOOKS = ('fanduel','bet365')
CORE = ('PTS','REB','AST','FG3M')


def utc():
    return datetime.now(timezone.utc)


def selector_sources():
    """Pin the complete transitive JS selector, not just its entry point."""
    pending = [ROOT/'lab_optimizer.mjs'];seen = set()
    while pending:
        path = pending.pop().resolve()
        if path in seen:
            continue
        if not path.is_relative_to(ROOT):
            raise ValueError('external_selector_source')
        seen.add(path)
        for name in re.findall(r"from\s*['\"](\.[^'\"]+)['\"]", path.read_text()):
            pending.append(path.parent/name)
    return sorted({str(p.relative_to(ROOT)) for p in seen} | {
        'recommendations.py','minutes_challenger.py','sgp_validation.py','player_identity.py',
        'pregame_intelligence.py','pregame_sources.py','role_detection.py','data_quality.py','points.py'})


def research_path(path):
    path = Path(path).resolve()
    if not path.is_relative_to(ROOT/'reports/probability-repair'):
        raise ValueError('research_output_required')
    return path


def freeze(folder, minutes, selected):
    folder = research_path(folder);folder.mkdir(parents=True, exist_ok=True)
    model, receipt = load(minutes);other, other_receipt = load_model(selected)
    sources = set(selector_sources()) | {'whole_slate_trial.py','tools/whole_slate_snapshot.py',
        'minutes_stratified_trial.py','selected_trial.py','selected_calibration.py',
        'shadow_settlement.py','betlog.py','joint_evaluation.py','probability_audit.py'}
    value = {'at':utc().isoformat(),'policy':json.loads(POLICY.read_text()),'policySha256':digest(POLICY),
        'sources':{p:digest(ROOT/p) for p in sorted(sources)},
        'minutes':str(Path(minutes).resolve()),'minutesFreeze':receipt,
        'selected':str(Path(selected).resolve()),'selectedFreeze':other_receipt,'promotionAllowed':False}
    durable(folder/'freeze.json',value)
    return {'frozenAt':value['at'],'sourceFiles':len(sources),'promotionAllowed':False}


def frozen(folder):
    value = json.loads((Path(folder)/'freeze.json').read_text())
    if digest(POLICY)!=value['policySha256'] or any(digest(ROOT/p)!=h for p,h in value['sources'].items()):
        raise ValueError('changed_frozen_collection_protocol_or_source')
    model, receipt = load(value['minutes']);other, other_receipt = load_model(value['selected'])
    if receipt!=value['minutesFreeze'] or other_receipt!=value['selectedFreeze']:
        raise ValueError('changed_frozen_candidate')
    return value,model,other


def eligible_game(game, now):
    return (game.get('status')==1 and instant(game['startsAt'])>now and
        not any(w in str(game.get('statusText','')).lower() for w in ('postpon','cancel','abandon')))


def pool_for(schedule, game, book, details, now):
    """Stat forecasts use real threshold definitions; only the solver uses prices."""
    excluded = Counter();rows = [];metrics = {}
    if not eligible_game(game,now):
        return [],{'game_not_pregame':1},{}
    teams = {game[t]['abbreviation'] for t in ('home','away')}
    for metric in CORE:
        # Never fall back to an older good observation after a failure/withdrawal.
        choices = [d for d in details if d.get('book')==book and d.get('gameId')==game['id'] and d.get('metric')==metric]
        if not choices:
            metrics[metric]='missing_board';continue
        detail = max(choices,key=lambda d:instant(d['checkedAt']));b = detail.get('board') or {}
        try:
            age = (now-instant(detail['checkedAt'])).total_seconds()
            if not 0<=age<=86400 or detail.get('status') not in ('ready','loading') or b.get('status') not in ('ready','loading'):
                raise ValueError('failed_or_expired_board')
            if (not identity_cache_current(b) or b.get('book')!=book or b.get('metric')!=metric or b.get('date')!=schedule['date']
                    or b.get('game',{}).get('id')!=game['id'] or b['game']['startsAt']!=game['startsAt']):
                raise ValueError('board_identity_mismatch')
            metrics[metric]={'status':'observed','ageSeconds':age,'rows':len(b.get('rows',[]))}
            for leg in b.get('rows',[]):
                r=leg.get('recommendation') or {}
                if (leg.get('gameId')!=game['id'] or leg.get('book')!=book or leg.get('metric')!=metric
                    or leg.get('startsAt')!=game['startsAt'] or leg.get('gameStatus')!=1
                    or not re.fullmatch(r'\d+',str(leg.get('playerId','')))
                    or leg.get('identityStatus')!='verified' or leg.get('team') not in teams
                    or type(leg.get('threshold')) is not int or not 0<leg['threshold']<=200
                    or r.get('version')!='season-blend-v1' or r.get('status')!='ready'
                    or r.get('currentSeason')!=schedule['season'] or r.get('asOfDate')!=schedule['date']
                    or not isinstance(r.get('estimatedHit'),(int,float)) or not 0<r['estimatedHit']<100
                    or leg.get('dataQuality',{}).get('modelBlocked')):
                    excluded['invalid_identity_or_baseline']+=1;continue
                rows.append(leg)
        except (ValueError,KeyError,TypeError) as error:
            metrics[metric]=str(error)
    # Identical row IDs with differing contracts are not silently accepted.
    mapping={}
    for row in rows:
        if row['id'] in mapping and mapping[row['id']]!=row:
            raise ValueError('conflicting_contract_rows')
        mapping[row['id']]=row
    return list(mapping.values()),dict(excluded),metrics


def leg_forecast(leg, histories, model, old_model, selected_model, now):
    base=leg['recommendation']['estimatedHit']/100
    result={'leg':leg,'probabilities':{'production':base},'missing':{}}
    try:
        cur,old,refs=history_for(leg,histories,now)
        # Do not silently remove same-day/future appearances from cache copies.
        for ref in refs:
            raw=json.loads((Path(histories)/ref['name']).read_text())
            if any(g['date']>=leg['recommendation']['asOfDate'] for g in raw['games']):
                raise ValueError('same_day_or_future_history')
        result['provenance']=refs
    except (ValueError,KeyError,TypeError,FileNotFoundError) as error:
        result['missing']['history']=str(error)
        return result
    try:
        pred=prediction(model,base,leg['metric'],cur,old,leg['recommendation']['asOfDate'],leg['team'])
        result['minutesFeatures']=pred
        result['probabilities']['candidate']=pred['probability']
    except (ValueError,KeyError,TypeError) as error:
        result['missing']['candidate']=str(error)
    recent=(cur+old)[:10]
    if len(recent)<10 or sum(g['MIN'] for g in recent)/10<20:
        result['missing']['minutes']='outside_historical_minutes_support'
    else:
        pred=v1_prediction(old_model,base,leg['metric'],v1_context(cur,old,leg['team'],leg['metric']))
        if pred['status']=='available':result['probabilities']['minutes']=pred['probability']
        else:result['missing']['minutes']=pred['reason']
    from selected_calibration import adjusted
    result['probabilities']['selected-calibration-v3']=float(adjusted([base],selected_model['leg']['shift'])[0])
    return result


def ticket_rows(rows, game, snapshot, now):
    """Reapply production pregame and quality gates to retained local inputs."""
    from pregame_intelligence import PregameService
    from data_quality import gate_row, row_issues
    snapshot=Path(snapshot)
    pg=json.loads((snapshot/'pregame.json').read_text())
    if pg.get('retrievedAt') and instant(pg['retrievedAt'])>now:
        raise ValueError('future_availability_snapshot')
    def no_roster(*args):raise ValueError('network_fetch_forbidden_in_research')
    def logs(pid,season,kind):
        path=snapshot/'history'/f'{pid}_{season}_{kind.replace(" ","_")}.json'
        return json.loads(path.read_text()) if path.is_file() else None
    service=PregameService(snapshot,no_roster,logs,sources=object(),clock=lambda:now)
    service.snapshot=pg
    output=[]
    for row in rows:
        value=service.annotate(row,game)
        errors=row_issues(value,game,metric=row['metric'],book=row['book'],at=now.timestamp())
        errors += [e for e in row.get('dataQuality',{}).get('issues',[]) if e.get('confirmed') and e['code'] not in {v['code'] for v in errors}]
        if any(instant(row[k])>now for k in ('checkedAt','updatedAt') if row.get(k)):
            errors.append({'code':'future-research-price','confirmed':True,'stage':'research','message':'Source observation is after prediction time.'})
        output.append(gate_row(value,errors))
    return output


def solve(rows, settings):
    node=shutil.which('node')
    if not node:raise ValueError('node_unavailable')
    raw=json.dumps({'rows':rows,'settings':settings},allow_nan=False)
    if len(raw.encode())>16*1024*1024:raise ValueError('solver_input_limit')
    result=subprocess.run([node,'--max-old-space-size=192',str(ROOT/'lab_optimizer.mjs')],
        input=raw,text=True,capture_output=True,cwd=ROOT,timeout=15,check=True)
    if len(result.stdout)>32*1024*1024:raise ValueError('solver_output_limit')
    return json.loads(result.stdout)


def read_batches(folder, cohort):
    batches=[]
    for path in sorted(Path(folder).glob('runs/*/captures/*/receipt.json')):
        receipt=json.loads(path.read_text());data_path=path.parent/'forecasts.json'
        if not receipt['eligible'] or (path.parent/'LATE.json').exists():continue
        if digest(data_path)!=receipt['forecastSha256']:raise ValueError('changed_forecast_file')
        data=json.loads(data_path.read_text())
        if data['cohortSha256']!=fingerprint(cohort):raise ValueError('changed_cohort')
        manifest_path=path.parents[2]/'snapshot/manifest.json'
        if digest(manifest_path)!=data['snapshotManifestSha256']:raise ValueError('changed_input_manifest')
        if not instant(cohort['at'])<=instant(data['createdAt'])<=instant(receipt['committedAt'])<instant(data['game']['startsAt']):
            raise ValueError('late_or_invalid_receipt')
        if any(instant(ref['fetchedAt'])>instant(data['createdAt']) for p in data['marginals'] for ref in p.get('provenance',[])):
            raise ValueError('future_input')
        batches.append((data,receipt))
    return sorted(batches,key=lambda pair:pair[1]['committedAt'])


def evaluate(folder, snapshot, cohort):
    verify(snapshot)
    with read(Path(snapshot)/'research.sqlite3') as db:
        boxes={r['game_id']:json.loads(r['payload']) for r in db.execute('SELECT * FROM final_games')}
    states=Counter();marginals={};tickets={};now=utc();games=set();dates=set()
    for data,receipt in read_batches(folder,cohort):
        games.add(data['game']['id']);dates.add(data['slate'])
        for p in data['marginals']:marginals.setdefault(contract(p['leg']),(p,data['slate']))
        for t in data['tickets']:tickets.setdefault((t['selection'],canonical(t['legs'])),(t,data['slate']))
    def scored(items,kind):
        output=[]
        for item,day in items:
            legs=[item['leg']] if kind=='marginal' else item['legs']
            settled=settle(legs,boxes,now);states[kind+':'+settled['status']]+=1
            if settled['outcome'] not in (0,1) or 'candidate' not in item['probabilities']:continue
            output.append({'date':day,'legs':legs,'y':settled['outcome'],
                'candidate':{'probability':item['probabilities']['candidate']},
                'comparators':{k:v for k,v in item['probabilities'].items() if k!='candidate'}})
        return output
    marginal=scored(marginals.values(),'marginal')
    primary=scored([v for (role,_),v in tickets.items() if role=='primary'],'primary')
    alternatives=scored([v for (role,_),v in tickets.items() if role=='alternative'],'alternative')
    def comparisons(rows):
        return {k:comparison(rows,k) for k in ('production','minutes','selected-calibration-v3')}
    return {'at':now.isoformat(),'promotionAllowed':False,'status':'UNVERIFIED',
        'reason':'Fixed prospective collection; final independent review required. No automatic promotion.',
        'capturedGames':len(games),'capturedDates':len(dates),'uniqueMarginals':len(marginals),
        'uniquePrimaryTickets':sum(role=='primary' for role,_ in tickets),'states':dict(states),
        'candidateMarginalCoverage':sum('candidate' in p['probabilities'] for p,_ in marginals.values())/len(marginals) if marginals else None,
        'settledGames':len({l['gameId'] for row in marginal for l in row['legs']}),
        'settledDates':len({r['date'] for r in marginal}),
        'marginals':comparisons(marginal),'primary':comparisons(primary),'alternatives':comparisons(alternatives),
        'byStat':{m:comparisons([r for r in marginal if r['legs'][0]['metric']==m]) for m in CORE},
        'limitations':['Conditional on confirmed appearance; no confirmed-availability forecast.',
            'All observed thresholds are correlated; dates/games and block intervals govern evidence.',
            'Frozen v3 preserves supported v1; equality is not superiority. No exact-ticket payout or ROI claim.']}


def run(folder):
    folder=research_path(folder);cohort,model,selected=frozen(folder)
    with (folder/'run.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        now=utc();slate=now.astimezone(ZoneInfo('America/Toronto')).date().isoformat()
        collect_allowed=slate<=cohort['policy']['holdoutThroughSlate']
        prior=read_batches(folder,cohort)
        seen={contract(p['leg']) for d,_ in prior for p in d['marginals']}
        ticket_games={(d['game']['id'],d['book']) for d,_ in prior if d['tickets']}
        label_games={d['game']['id'] for d,_ in prior}
        output=folder/'runs'/now.strftime('%Y%m%dT%H%M%S.%fZ');output.mkdir(parents=True)
        manifest=pull(output/'snapshot',slate,selector_sources(),label_games)
        if any(manifest['sourceHashes'][p]!=cohort['sources'][p] for p in selector_sources()):
            raise ValueError('production_selector_or_baseline_changed')
        schedule=json.loads((output/'snapshot/schedule.json').read_text())
        evidence=json.loads((output/'snapshot/evidence.json').read_text())
        with read(output/'snapshot/research.sqlite3') as db:
            details=[json.loads(r['payload']) for r in db.execute('SELECT payload FROM boards')]
        schedule_ok=(schedule['date']==slate and not schedule.get('stale') and
                     0<=(utc()-instant(schedule['fetchedAt'])).total_seconds()<=900)
        old_model=MinutesChallenger().model;coverage=[]
        for game in schedule['games']:
            for book in BOOKS:
                started=utc();entry={'gameId':game['id'],'matchup':game['away']['abbreviation']+' @ '+game['home']['abbreviation'],'book':book,
                    'newMarginals':0,'newTickets':0,'status':'not_captured'};coverage.append(entry)
                if not collect_allowed:entry['reason']='fixed_trial_has_ended_evaluation_only';continue
                if not schedule_ok:entry['reason']='stale_schedule';continue
                if not eligible_game(game,started):entry['reason']='game_not_pregame';continue
                try:
                    rows,excluded,metrics=pool_for(schedule,game,book,details,started)
                    entry.update(observedContracts=len(rows),excluded=excluded,metrics=metrics)
                    if not rows:entry['reason']='no_valid_market_inputs';continue
                    forecasts={r['id']:leg_forecast(r,output/'snapshot/history',model,old_model,selected,started) for r in rows}
                    new=[p for p in forecasts.values() if contract(p['leg']) not in seen and 'history' not in p['missing']]
                    entry['historyFailures']=dict(Counter(p['missing']['history'] for p in forecasts.values() if 'history' in p['missing']))
                    tickets=[]
                    if (game['id'],book) not in ticket_games:
                        settings={**cohort['policy']['settings'],'book':book,'gameId':game['id'],'now':utc().timestamp()*1000,
                            'evidence':[e for e in evidence if e.get('book')==book and e.get('gameId')==game['id']]}
                        try:
                            inputs=ticket_rows(rows,game,output/'snapshot',started)
                            result=solve(inputs,settings);entry['search']={k:result[k] for k in ('status','diagnostics','search')}
                            for role,ticket in [('primary',result.get('primary')),*[('alternative',t) for t in result.get('alternatives',[])[:7]]]:
                                if not ticket:continue
                                legs=validate_ticket(ticket,{**settings,'legCount':len(ticket['legs'])},game['id'],inputs)
                                base=math.prod(l['recommendation']['estimatedHit']/100 for l in legs)
                                if abs(base-ticket['probability'])>1e-10:raise ValueError('altered_baseline_probability')
                                preds=[forecasts[l['id']] for l in legs]
                                ps={k:math.prod(p['probabilities'][k] for p in preds) for k in ('production','minutes','candidate') if all(k in p['probabilities'] for p in preds)}
                                ps['selected-calibration-v3']=selected_prediction(selected,legs)['probability']
                                tickets.append({'selection':role,'legs':legs,'probabilities':ps,'original':ticket,
                                    'missing':[p['missing'] for p in preds]})
                        except (ValueError,KeyError,subprocess.SubprocessError) as error:
                            entry['solverError']=type(error).__name__+':'+str(error)[:180]
                    else:entry['ticketStatus']='already_captured'
                    if not new and not tickets:entry['reason']='no_new_supported_forecasts_or_fresh_tickets';continue
                    dest=output/'captures'/(game['id']+'-'+book);dest.mkdir(parents=True)
                    content={'createdAt':started.isoformat(),'cohortSha256':fingerprint(cohort),'slate':slate,'game':game,'book':book,
                        'snapshotManifestSha256':digest(output/'snapshot/manifest.json'),'marginals':new,'tickets':tickets,
                        'selectionPopulation':'automated research; not user-generated tickets','coverage':entry}
                    durable(dest/'forecasts.json',content);committed=utc()
                    receipt={'committedAt':committed.isoformat(),'forecastSha256':digest(dest/'forecasts.json'),
                        'eligible':committed<instant(game['startsAt'])}
                    durable(dest/'receipt.json',receipt)
                    if utc()>=instant(game['startsAt']):
                        durable(dest/'LATE.json',{'at':utc().isoformat()});entry['reason']='finished_after_tipoff';continue
                    seen.update(contract(p['leg']) for p in new)
                    if tickets:ticket_games.add((game['id'],book))
                    entry.update(status='captured',newMarginals=len(new),newTickets=len(tickets))
                except (ValueError,KeyError,TypeError,OSError) as error:
                    entry['reason']=type(error).__name__+':'+str(error)[:180]
        durable(output/'coverage.json',{'at':utc().isoformat(),'slate':slate,'games':coverage,'productionModified':False})
        report=evaluate(folder,output/'snapshot',cohort);durable(output/'evaluation.json',report)
        return {'output':str(output),'coverage':coverage,'evaluation':{k:report[k] for k in ('capturedGames','capturedDates','uniqueMarginals','uniquePrimaryTickets','states','promotionAllowed')}}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True)
    f=sub.add_parser('freeze');f.add_argument('folder');f.add_argument('minutes');f.add_argument('selected')
    r=sub.add_parser('run');r.add_argument('folder')
    a=p.parse_args()
    print(json.dumps(freeze(a.folder,a.minutes,a.selected) if a.command=='freeze' else run(a.folder),indent=2))
