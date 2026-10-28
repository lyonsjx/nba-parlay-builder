"""Versioned v3 capture: preserve v2 receipts and test stratified minutes separately."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import math
from pathlib import Path
from betlog import instant
from probability_audit import read, contract
from probability_repair import ROOT, write
from probability_repair_data import digest
from recommendations import _completed_games, posterior_parameters, role_context
from selected_calibration import load_model, canonical
from selected_trial import verified_snapshot, durable, source_row, fingerprint, comparison, gate
from minutes_stratified import load, prediction, POLICY
from shadow_settlement import settle
from joint_evaluation import score


def history_for(leg, folder, now):
    """Reconstruct the original baseline with inputs genuinely available now."""
    folder=Path(folder);manifest=json.loads((folder/'manifest.json').read_text())
    inventory={r['name']:r for r in manifest['records']};rec=leg['recommendation'];raw=[];refs=[]
    for key in ('currentSeason','priorSeason'):
        name=f"{leg['playerId']}_{rec[key]}_{rec['seasonType'].replace(' ','_')}.json"
        entry=inventory.get(name);path=folder/name
        if not entry or entry['status']!='copied' or not path.is_file():raise ValueError('history_file_missing')
        if digest(path)!=entry['sha256']:raise ValueError('history_hash_changed')
        data=json.loads(path.read_text())
        if instant(data['fetchedAt'])>now:raise ValueError('history_not_available_yet')
        if (str(data.get('player',{}).get('id'))!=str(leg['playerId']) or data.get('season')!=rec[key]
                or data.get('seasonType')!=rec['seasonType']):
            raise ValueError('history_player_or_season_mismatch')
        raw.append(data['games']);refs.append({'name':name,'sha256':entry['sha256'],'fetchedAt':data['fetchedAt']})
    cur=_completed_games(raw[0],rec['asOfDate']);old=_completed_games(raw[1],rec['asOfDate'],[g['id'] for g in cur])
    metric=leg['metric'];target=leg['threshold'];hits=[sum(g[metric]>=target for g in gs) for gs in (cur,old)]
    for label,gs,h in zip(('current','prior'),(cur,old),hits):
        if rec[label]['n']!=len(gs) or rec[label]['hits']!=h:raise ValueError('recorded_history_counts_changed')
    role=role_context(cur,old,leg['team'])
    a,b,_=posterior_parameters(hits[0],len(cur),hits[1],len(old),role['roleChanged'])
    if role['roleChanged']!=rec['roleChanged'] or abs(a/(a+b)-rec['estimatedHit']/100)>1e-10:
        raise ValueError('recorded_baseline_changed')
    return cur,old,refs


def capture(snapshot, histories, experiment, selected_experiment, output, slate):
    path,source_hash=verified_snapshot(snapshot);model,freeze=load(experiment)
    selected_model,selected_freeze=load_model(selected_experiment)
    policy=json.loads(POLICY.read_text());now=datetime.now(timezone.utc)
    if instant(freeze['at'])>=now or not '2026-10-27'<=slate<='2026-11-30':raise ValueError('outside_frozen_trial')
    output=Path(output).resolve()
    if not output.is_relative_to(ROOT/'reports/probability-repair'):raise ValueError('research_output_required')
    rows=[];seen=set();population=set();excluded=Counter();leg_diagnosis={}
    with read(path) as db:
        for record in db.execute('''SELECT f.payload,c.payload receipt FROM forecasts f LEFT JOIN pilot_commits c ON c.forecast_id=f.id
            WHERE f.slate=? ORDER BY f.predicted_at,f.id''',(slate,)):
            p=json.loads(record['payload'])
            if p.get('cohort',{}).get('captureSource')!='selected-game-lab-v1':continue
            key=(p['selection'],canonical(p['legs']));population.add(key)
            if key in seen:continue
            try:
                row=source_row(p,json.loads(record['receipt']) if record['receipt'] else None,selected_model,now)
            except (ValueError,KeyError,TypeError,FileNotFoundError) as e:
                excluded[str(e)]+=1;continue
            predictions=[];unavailable=False
            if [v['legId'] for v in p['challenger']['legs']] != [l['id'] for l in p['legs']]:
                raise ValueError('original_challenger_leg_order_mismatch')
            for index,(leg,original) in enumerate(zip(p['legs'],p['challenger']['legs'])):
                item={'contract':contract(leg),'name':leg['name'],'originalStatus':original['status'],'originalReason':original.get('reason'),
                      'originalProbability':original.get('probability'),
                      'selectedMarginal':row['candidate']['legProbabilities'][index]}
                if original['status']=='available' and (not isinstance(original.get('probability'),(int,float)) or not 0<original['probability']<1):
                    raise ValueError('invalid_original_leg_probability')
                try:
                    cur,old,refs=history_for(leg,histories,now)
                    pred=prediction(model,leg['recommendation']['estimatedHit']/100,leg['metric'],cur,old,leg['recommendation']['asOfDate'],leg['team'])
                    item.update(status='available',prediction=pred,provenance=refs)
                except (ValueError,KeyError,TypeError,FileNotFoundError) as e:
                    item.update(status='unavailable',reason=str(e));unavailable=True
                predictions.append(item);leg_diagnosis.setdefault(contract(leg),item)
            if unavailable:excluded['ticket_has_unsupported_leg']+=1;continue
            row['comparators']['selected-calibration-v3']=row['candidate']['probability']
            row['candidate']={'probability':math.prod(v['prediction']['probability'] for v in predictions)}
            row['minutesLegs']=predictions
            row['slices']={'shortHistory':any(v['prediction']['context']['historyN']<10 for v in predictions),
                           'lowMinutes':any(v['prediction']['context']['recentMeanMinutes']<20 for v in predictions),
                           'shortTeam':any(v['prediction']['context']['teamN']<3 for v in predictions),'ticketSize':len(predictions)}
            seen.add(key);rows.append(row)
    output.mkdir(parents=True)
    content={'createdAt':now.isoformat(),'model':model,'freeze':freeze,'selectedFreeze':selected_freeze,
             'sourceCodeSha256':digest(Path(__file__)),'policy':policy,'snapshotSha256':source_hash,
             'rows':rows,'population':sorted(population),'excluded':dict(excluded),'legDiagnosis':list(leg_diagnosis.values()),
             'slate':slate,'productionActive':False,'assumption':'Ticket probability multiplies marginals; same-game dependence is not modeled.'}
    durable(output/'forecasts.json',content)
    if not rows:raise ValueError('no_supported_new_minutes_tickets; diagnosis preserved')
    committed=datetime.now(timezone.utc);tip=min(instant(l['startsAt']) for r in rows for l in r['legs'])
    durable(output/'receipt.json',{'committedAt':committed.isoformat(),'earliestTipoff':tip.isoformat(),
                                  'forecastSha256':digest(output/'forecasts.json'),'eligible':committed<tip})
    if datetime.now(timezone.utc)>=tip:
        durable(output/'LATE.json',{'reason':'receipt_complete_after_tipoff'});raise ValueError('late_capture')
    return {'tickets':len(rows),'games':len({l['gameId'] for r in rows for l in r['legs']}),
            'uniqueContracts':len(leg_diagnosis),'originalMissingLegs':sum(v['originalStatus']!='available' for v in leg_diagnosis.values()),
            'newMissingLegs':sum(v['status']!='available' for v in leg_diagnosis.values()),'excluded':dict(excluded),
            'committedAt':committed.isoformat(),'earliestTipoff':tip.isoformat(),'promotionAllowed':False}


def validate_batch(folder, experiment):
    model,freeze=load(experiment);folder=Path(folder)
    c=json.loads((folder/'forecasts.json').read_text());r=json.loads((folder/'receipt.json').read_text())
    if (folder/'LATE.json').exists() or not r['eligible'] or digest(folder/'forecasts.json')!=r['forecastSha256']:
        raise ValueError('invalid_receipt')
    if c['sourceCodeSha256']!=digest(Path(__file__)) or c['model']!=model or c['freeze']!=freeze or c['policy']!=json.loads(POLICY.read_text()):
        raise ValueError('changed_frozen_trial')
    if not instant(freeze['at'])<instant(c['createdAt'])<=instant(r['committedAt']):raise ValueError('invalid_chronology')
    from minutes_stratified import probabilities
    for row in c['rows']:
        if instant(row['originalReceipt']['committedAt'])>instant(c['createdAt']) or any(instant(r['committedAt'])>=instant(l['startsAt']) for l in row['legs']):
            raise ValueError('late_prediction')
        if {tuple(v['contract']) for v in row['minutesLegs']}!=set(canonical(row['legs'])):raise ValueError('changed_contracts')
        p=probabilities(model,[v['prediction']['features'] for v in row['minutesLegs']])
        if any(abs(float(a)-v['prediction']['probability'])>1e-12 for a,v in zip(p,row['minutesLegs'])) or abs(math.prod(p)-row['candidate']['probability'])>1e-12:
            raise ValueError('changed_predictions')
        if any(instant(ref['fetchedAt'])>instant(c['createdAt']) for v in row['minutesLegs'] for ref in v['provenance']):
            raise ValueError('unavailable_input')
    return c,r


def evaluate(snapshot, experiment, batches, output):
    path,source_hash=verified_snapshot(snapshot);captures=[validate_batch(b,experiment) for b in batches]
    with read(path) as db:boxes={r['game_id']:json.loads(r['payload']) for r in db.execute('SELECT game_id,payload FROM final_games')}
    seen=set();population=set();rows=[];states=Counter();now=datetime.now(timezone.utc)
    for c,receipt in sorted(captures,key=lambda v:v[1]['committedAt']):
        population.update((s,tuple(tuple(l) for l in ls)) for s,ls in c['population'])
        for row in c['rows']:
            key=(row['selection'],canonical(row['legs']))
            if key in seen:continue
            seen.add(key);result=settle(row['legs'],boxes,now);states[row['selection']+':'+result['status']]+=1
            if result['outcome'] in (0,1):rows.append({**row,'y':result['outcome'],'settledLegs':result['legs']})
    primary=[r for r in rows if r['selection']=='primary'];den=sum(s=='primary' for s,k in population)
    coverage=sum(s=='primary' for s,k in seen)/den if den else 0
    policy=captures[0][0]['policy'];policy={**policy,'holdoutThroughSlate':'2026-11-30'}
    marginals={}
    for row in primary:
        outcomes={v['id']:v for v in row['settledLegs']}
        for leg,pred in zip(row['legs'],row['minutesLegs']):
            marginals.setdefault(contract(leg),{'metric':leg['metric'],'y':int(outcomes[leg['id']]['status']=='won'),
                'production':leg['recommendation']['estimatedHit']/100,'minutes':pred['originalProbability'],
                'candidate':pred['prediction']['probability'],'selected':pred['selectedMarginal'],
                'shortHistory':pred['prediction']['context']['historyN']<10,'lowMinutes':pred['prediction']['context']['recentMeanMinutes']<20})
    def leg_comparison(values, comparator):
        paired=[r for r in values if r[comparator] is not None]
        return {k:score([r[k] for r in paired],[r['y'] for r in paired]) for k in ('candidate',comparator)}
    values=list(marginals.values())
    results={'at':now.isoformat(),'sourceSnapshotSha256':source_hash,'states':dict(states),'coverage':coverage,
        'gate':gate(primary,coverage,now,policy,sum(states['primary:'+s] for s in ('pending','awaiting_data','review_required'))),
        'comparisons':{k:comparison(primary,k) for k in ('production','minutes','selected-calibration-v3')},
        'alternatives':{k:comparison([r for r in rows if r['selection']=='alternative'],k) for k in ('production','minutes','selected-calibration-v3')},
        'slices':{s:{str(v):comparison([r for r in primary if r['slices'][s]==v],'production') for v in sorted({r['slices'][s] for r in primary})}
                  for s in ('shortHistory','lowMinutes','shortTeam','ticketSize')},
        'uniqueLegs':{'count':len(values),'comparisons':{k:leg_comparison(values,k) for k in ('production','minutes','selected')},
                     'byStat':{m:leg_comparison([r for r in values if r['metric']==m],'production') for m in sorted({r['metric'] for r in values})},
                     'shortHistory':leg_comparison([r for r in values if r['shortHistory']],'production'),
                     'lowMinutes':leg_comparison([r for r in values if r['lowMinutes']],'production')},
        'promotionAllowed':False,'note':'Coverage recovery is not prediction improvement. Unavailable v1 forecasts remain unavailable.'}
    write(Path(output),results)
    return {'states':dict(states),'coverage':coverage,'reasons':results['gate']['reasons'],'promotionAllowed':False}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True)
    c=sub.add_parser('capture')
    for name in ('snapshot','histories','experiment','selected_experiment','output'):c.add_argument(name)
    c.add_argument('--slate',required=True)
    e=sub.add_parser('evaluate')
    for name in ('snapshot','experiment','output'):e.add_argument(name)
    e.add_argument('batches',nargs='+');a=p.parse_args()
    if a.command=='capture':r=capture(a.snapshot,a.histories,a.experiment,a.selected_experiment,a.output,a.slate)
    else:r=evaluate(a.snapshot,a.experiment,a.batches,a.output)
    print(json.dumps(r,indent=2))
