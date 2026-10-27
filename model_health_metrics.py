"""Compact adapters around existing proper scores and overlap-aware intervals."""
from collections import defaultdict
from betlog import instant
from joint_evaluation import score
from shadow_pilot_evaluation import overlap_blocks,interval,cohort,prospective,COHORTS
from shadow_pilot import usable,IDS
from zoneinfo import ZoneInfo
import hashlib,json,math
POLICY='earliest-contract-nearest-80-v1'
def day(value):return instant(value).astimezone(ZoneInfo('America/Toronto')).date().isoformat()
def block_rows(rows):
    return [{'id':r['id'],'legs':r['legs']} for r in rows]
def counts(rows,labels=None):
    return {'n':len(rows),'players':len({str(l['playerId']) for r in rows for l in r['legs']}),'games':len({l['gameId'] for r in rows for l in r['legs']}),'dates':len({day(l['startsAt']) for r in rows for l in r['legs']}),'blocks':len({labels[r['id']] for r in rows}) if labels is not None else None}
def performance(rows,labels=None):
    s=score([r['p'] for r in rows],[r['y'] for r in rows]);return {**s,**counts(rows,labels)}
def individual_report(rows,all_thresholds=None):
    labels=overlap_blocks(block_rows(rows));groups=defaultdict(list)
    for r in rows:
        for k in ('metric','book','threshold','evidence','currentGamesBand','roleChanged','teamChanged','priorWeightBand','evaluationPolicy'):groups[k+': '+str(r.get(k,'unknown'))].append(r)
    descriptive=all_thresholds if isinstance(all_thresholds,dict) else {str(k):performance(v) for k,v in _group(all_thresholds or [],lambda r:r['metric']+' '+str(r['threshold'])).items()}
    return {'policy':POLICY,'overall':performance(rows,labels),'breakdowns':{k:performance(v,labels) for k,v in sorted(groups.items())},'allThresholdDescriptive':descriptive,'note':'One pre-outcome representative threshold per player/game/stat/book/model policy, nearest 80% with deterministic ties. Other thresholds and books share outcomes; breakdowns are descriptive, not independent trials. Repeated snapshots remain in the source archive.'}
def _group(rows,key):
    out=defaultdict(list)
    for r in rows:out[key(r)].append(r)
    return out
def compact_joint(records):
    # Keep durable receipt gate and frozen hybrid validation authoritative.
    seen=set();out=[];quality=defaultdict(int)
    for r in sorted(records,key=lambda r:(r['predictedAt'],r['id'])):
        if not prospective(r):quality['notDurableProspective']+=1;continue
        if not r['primary']:quality['subsequentSnapshots']+=1;continue
        key=(r['book'],r['slate'],r['identity'],r['pilot']['policySha256'])
        if key in seen:quality['duplicates']+=1;continue
        seen.add(key);out.append(r)
    return out,dict(quality)
def joint_report(records):
    forward,quality=compact_joint(records)
    graded=[r for r in forward if r['state'] in ('won','lost') and r['settlement'].get('outcome')==int(r['state']=='won')]
    labels=overlap_blocks(graded)
    groups={COHORTS[0]:graded,COHORTS[1]:[r for r in graded if r['models']['B'].get('support',{}).get('status')=='supported' and all(usable(r['models'][k]) for k in IDS)],COHORTS[2]:[r for r in graded if r['models']['B'].get('support',{}).get('status')=='out_of_support' and all(usable(r['models'][k]) for k in ('A','C','H'))],COHORTS[3]:[r for r in graded if all(r['models'][k].get('support',{}).get('status')=='out_of_support' for k in ('B','C')) and r['models']['H'].get('fallback')]}
    for n in range(2,9):groups[f'{n} legs']=[r for r in graded if len(r['legs'])==n]
    for r in graded:
        legs=r['legs'];keys=['Book: '+r['book'],'Same game' if len({l['gameId'] for l in legs})==1 else 'Multiple games','Same-player multi-stat' if len({l['playerId'] for l in legs})<len(legs) else 'Different players','Complete scan' if r['scanComplete'] else 'Incomplete scan','Origin: '+r.get('collection',{}).get('origin','unrecorded')]+['Sampling: '+g for g in r.get('groups',[])]
        for key in keys:groups.setdefault(key,[]).append(r)
    coverage={k:{'available':sum(usable(r['models'][k]) for r in forward),'denominator':len(forward),'settled':sum(usable(r['models'][k]) for r in graded),'supported':sum(r['models'][k].get('support',{}).get('status')=='supported' for r in forward)} for k in IDS}
    return {'primary':len(forward),'settled':len(graded),'coverage':coverage,'quality':quality,'hybridSelections':{k:sum(r['models']['H'].get('selectedKey')==k for r in forward) for k in ('A','B','C')},'cohorts':{k:cohort(v,labels) for k,v in groups.items()},'uncertainty':'Existing paired two-week blocks are unioned transitively by shared players/games/dates across the complete population. Fewer than 30 tickets or six effective blocks suppress intervals. Cohorts overlap; per-model scores are comparable only in explicit paired rows.'},forward,graded


def exact_monitor(path):
    """Current interactive archive is a distinct cohort, never retrofitted A/B/C/H."""
    from model_health import read_db,MAX_TICKETS
    groups=defaultdict(list);excluded=0
    for raw in read_db(path,'SELECT f.payload,f.state,f.settlement,c.payload AS receipt FROM forecasts f LEFT JOIN pilot_commits c ON c.forecast_id=f.id WHERE f.is_primary=1 ORDER BY f.predicted_at DESC LIMIT ?',(MAX_TICKETS,)):
        r=json.loads(raw['payload']);receipt=json.loads(raw['receipt']) if raw['receipt'] else {}
        try:valid=r['eligible'] and receipt['eligible'] and instant(r['predictedAt'])<=instant(receipt['committedAt'])<min(instant(l['startsAt']) for l in r['legs'])
        except (KeyError,ValueError,TypeError):valid=False
        if not valid:excluded+=1;continue
        r.update(state=raw['state'],settlement=json.loads(raw['settlement']));groups[r['cohortId']].append(r)
    out=[]
    for key,rs in groups.items():
        paired=[r for r in rs if r['state'] in ('won','lost') and r['settlement'].get('outcome') in (0,1) and r['challenger']['status']=='available'];y=[r['settlement']['outcome'] for r in paired]
        out.append({'cohortId':key,'cohort':rs[0]['cohort'],'primary':len(rs),'pairedSettled':len(paired),'ticketSizes':dict(__import__('collections').Counter(len(r['legs']) for r in rs)),'baseline':score([r['baseline']['probability'] for r in paired],y),'challenger':score([r['challenger']['probability'] for r in paired],y),'games':len({l['gameId'] for r in paired for l in r['legs']}),'dates':len({r['slate'] for r in paired})})
    return {'primary':sum(v['primary'] for v in out),'pairedSettled':sum(v['pairedSettled'] for v in out),'excluded':excluded,'cohorts':out,'note':'Manual exact-optimizer captures stay separate by optimizer/funding/source policy. Only baseline and the already-archived minutes challenger are available; B/C/H are never backfilled or mixed with the frozen four-model pilot.'}


def coverage_periods(forward,as_of):
    from datetime import date,timedelta
    end=date.fromisoformat(as_of);out={}
    for days in (7,14,30):
        start=end-timedelta(days=days-1)
        rows=[r for r in forward if start.isoformat()<=day(r['predictedAt'])<=as_of]
        out[str(days)+'d']={k:{'available':sum(usable(r['models'][k]) for r in rows),'denominator':len(rows),'from':start.isoformat(),'through':as_of} for k in IDS}
    return out
