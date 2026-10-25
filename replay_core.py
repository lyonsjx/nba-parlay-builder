"""Research-only replay gates/scoring. Never imported by production code."""
from datetime import datetime,date,timezone
from collections import Counter,defaultdict
from pathlib import Path
from zoneinfo import ZoneInfo
import hashlib,json,math,random,re,statistics
VERSION='recommendation-replay-v1'
RESERVED_FROM='2026-07-01'
CORE=('PTS','REB','AST','FG3M')
BINS=((0,.05),(.05,.1),(.1,.2),(.2,.4),(.4,.6),(.6,.8),(.8,1.0000001))
FORBIDDEN={'settlement','outcome','actual','finalBox','boxScore','final_games','wonLegs','missedLegs'}
def encode(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)
def digest(v):return hashlib.sha256(encode(v).encode()).hexdigest()
def instant(v):
 if not isinstance(v,str):raise ValueError('Missing timestamp')
 d=datetime.fromisoformat(v.replace('Z','+00:00'))
 if d.tzinfo is None:raise ValueError('Timezone required')
 return d

def day(v):return instant(v).astimezone(ZoneInfo('America/Toronto')).date().isoformat()
def number(v):return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v)
def contract(l):return encode([str(l['gameId']),str(l['playerId']),l['metric'],l['threshold']])
def identity(legs):return encode(sorted(contract(l) for l in legs))
def scoring_allowed(slate):date.fromisoformat(slate);return slate<RESERVED_FROM

def assert_generation_input(v):
 if isinstance(v,dict):
  if FORBIDDEN.intersection(v):raise ValueError('Postgame labels forbidden in generation input')
  for x in v.values():assert_generation_input(x)
 elif isinstance(v,list):
  for x in v:assert_generation_input(x)

def validate_row(row,cutoff,slate,book,game_id,feature=None):
 reasons=[];at=instant(cutoff)
 if row.get('book')!=book or row.get('gameId')!=game_id or not re.fullmatch(r'\d{10}',str(game_id)) or not re.fullmatch(r'\d+',str(row.get('playerId') or '')):reasons.append('identity_or_scope')
 if row.get('metric') not in CORE or not isinstance(row.get('threshold'),int) or isinstance(row.get('threshold'),bool) or not 0<row['threshold']<=1000:reasons.append('contract')
 try:
  if row.get('gameStatus')!=1 or instant(row['startsAt'])<=at:reasons.append('not_pregame')
  checked=instant(row.get('checkedAt') or row.get('updatedAt'))
  if checked>at:reasons.append('price_from_future')
  if (at-checked).total_seconds()>900:reasons.append('stale_price')
  if row.get('updatedAt') and instant(row['updatedAt'])>at:reasons.append('provider_timestamp_future')
 except (ValueError,TypeError,KeyError):reasons.append('price_or_tip_time_unknown')
 try:
  a=row['american'];d=row['decimal'];expected=1+a/100 if a>0 else 1+100/abs(a)
  if not number(a) or a!=int(a) or abs(a)<100 or not number(d) or not 1<d<=100001:raise ValueError()
  if book=='bet365':
   converted=(d-1)*100 if d>=2 else -100/(d-1)
   if abs(converted-a)>.500001:raise ValueError()
  elif abs(d-expected)>1e-8:raise ValueError()
 except (KeyError,ValueError,TypeError,ZeroDivisionError):reasons.append('missing_or_inconsistent_price')
 rec=row.get('recommendation') or {}
 try:
  if rec.get('asOfDate')!=slate or date.fromisoformat(rec['asOfDate'])>date.fromisoformat(day(cutoff)):reasons.append('model_cutoff_mismatch')
 except (ValueError,KeyError):reasons.append('model_cutoff_unknown')
 if not number(rec.get('estimatedHit')) or not 0<rec['estimatedHit']<100:reasons.append('model_probability')
 if feature is not None:
  if feature.get('valid') is not True:reasons.append('history_unverified')
  try:
   if any(g['date']>=slate for g in feature.get('earlier',[])):reasons.append('future_history')
   if any(instant(p['fetchedAt'])>at for p in feature.get('provenance',[])):reasons.append('history_unavailable_at_cutoff')
  except (ValueError,KeyError,TypeError):reasons.append('history_provenance_invalid')
 return sorted(set(reasons))

def validate_case(case):
 assert_generation_input(case)
 required=('id','gameId','book','slate','informationCutoff','rows')
 if any(k not in case for k in required):raise ValueError('Missing replay input')
 date.fromisoformat(case['slate']);instant(case['informationCutoff'])
 if case['book'] not in ('fanduel','bet365') or not case['rows']:raise ValueError('Empty or invalid market snapshot')
 if any(validate_row(r,case['informationCutoff'],case['slate'],case['book'],case['gameId']) for r in case['rows']):raise ValueError('Future/invalid/out-of-scope row')
 if len({contract(r) for r in case['rows']})!=len(case['rows']):raise ValueError('Duplicate contract in snapshot')
 return True

def decision_classification(*,has_pool,has_prices,has_model,has_cutoff,code_complete,settings_complete,clock_exact,output_saved,pretip_commit,scope_exact):
 if not all((has_pool,has_prices,has_model,has_cutoff)):return 'unreplayable'
 return 'fully-reproducible' if all((code_complete,settings_complete,clock_exact,output_saved,pretip_commit,scope_exact)) else 'partially-reproducible'

def grade_selection(record,labels):
 # Reservation is enforced BEFORE accessing even one result label.
 times=[record['slate']]
 if record.get('informationCutoff'):times.append(day(record['informationCutoff']))
 times.extend(day(l['startsAt']) for l in record.get('selected',[]) if l.get('startsAt'))
 if any(not scoring_allowed(d) for d in times):return {'status':'withheld-reserved-period','completeTicketOutcome':None,'legsHit':None,'gradedLegs':0}
 if not record.get('selected'):return {'status':'no-ticket','completeTicketOutcome':None,'legsHit':None,'gradedLegs':0}
 hits=[]
 for l in record['selected']:
  x=labels.get(contract(l))
  if not x or x.get('gameStatus')!=3 or x.get('played') is not True or x.get('source')!='NBA final box score' or not number(x.get('value')) or x['value']<0 or x['value']!=int(x['value']):return {'status':'ungradable','completeTicketOutcome':None,'legsHit':None,'gradedLegs':len(hits)}
  hits.append(int(x['value']>=l['threshold']))
 return {'status':'graded','completeTicketOutcome':int(all(hits)),'legsHit':sum(hits),'gradedLegs':len(hits)}

def scores(rows):
 good=[r for r in rows if r.get('completeTicketOutcome') in (0,1) and number(r.get('estimatedProbability')) and 0<=r['estimatedProbability']<=1]
 if not good:return {'n':0,'brier':None,'logLoss':None,'hitFrequency':None,'calibration':[]}
 def one(rs):
  return {'n':len(rs),'predicted':statistics.mean(r['estimatedProbability'] for r in rs),'observed':statistics.mean(r['completeTicketOutcome'] for r in rs),'brier':statistics.mean((r['estimatedProbability']-r['completeTicketOutcome'])**2 for r in rs),'logLoss':statistics.mean(-math.log(max(1e-12,min(1-1e-12,r['estimatedProbability']))) if r['completeTicketOutcome'] else -math.log1p(-max(1e-12,min(1-1e-12,r['estimatedProbability']))) for r in rs)}
 s=one(good);return {**s,'hitFrequency':s['observed'],'calibration':[{'from':a,'to':min(1,b),**one(g)} for a,b in BINS if (g:=[r for r in good if a<=r['estimatedProbability']<b])]}

def grouped_interval(rows,values,seed=20261025,repetitions=1000,minimum=6):
 if len(rows)!=len(values) or any(not number(x) for x in values):raise ValueError('Invalid paired uncertainty inputs')
 groups=defaultdict(list)
 for row,value in zip(rows,values):groups[row['slate']].append(value)
 estimate=statistics.mean(values) if values else None
 result={'estimate':estimate,'dateGroups':len(groups),'lower':None,'upper':None,'method':'paired game-date cluster bootstrap; all overlapping same-date tickets retained','crossDatePlayersMayRemainDependent':True}
 if len(groups)<minimum:return {**result,'status':'insufficient-date-groups'}
 rng=random.Random(seed);keys=sorted(groups);boot=[]
 for _ in range(repetitions):
  sampled=[v for _ in keys for v in groups[rng.choice(keys)]];boot.append(statistics.mean(sampled))
 boot.sort();return {**result,'lower':boot[int(.025*repetitions)],'upper':boot[min(repetitions-1,int(.975*repetitions))],'status':'descriptive-interval'}

def overlap_groups(rows):
 parents=list(range(len(rows)))
 def find(i):
  while parents[i]!=i:parents[i]=parents[parents[i]];i=parents[i]
  return i
 seen={}
 for i,r in enumerate(rows):
  keys=[('date',r['slate']),('game',r['gameId'])]+[('player',str(l['playerId'])) for l in r.get('selected',[])]
  for k in keys:
   if k in seen:parents[find(i)]=find(seen[k])
   seen[k]=i
 return [find(i) for i in range(len(rows))]

def paired_comparison(records,a,b):
 if len({(r['policyId'],r['caseId']) for r in records})!=len(records):raise ValueError('Duplicate policy/snapshot result')
 cohorts={p:{r['caseId']:r for r in records if r['policyId']==p} for p in (a,b)};common=sorted(cohorts[a].keys()&cohorts[b].keys());pairs=[(cohorts[a][k],cohorts[b][k]) for k in common]
 graded=[(x,y) for x,y in pairs if x.get('completeTicketOutcome') in (0,1) and y.get('completeTicketOutcome') in (0,1) and x.get('selected') and y.get('selected')]
 rows=[x for x,y in graded];delta=[(y['estimatedProbability']-y['completeTicketOutcome'])**2-(x['estimatedProbability']-x['completeTicketOutcome'])**2 for x,y in graded]
 # Either policy's players can connect paired errors across dates.
 overlap_rows=[{**x,'selected':x['selected']+y['selected']} for x,y in graded]
 labels=overlap_groups(overlap_rows);strict=grouped_interval([{**r,'slate':'component-'+str(g)} for r,g in zip(rows,labels)],delta);strict['method']='paired connected date/game/player cluster bootstrap; stronger overlap sensitivity'
 return {'baseline':a,'challenger':b,'identicalSnapshots':len(common),'bothSelected':sum(bool(x.get('selected') and y.get('selected')) for x,y in pairs),'bothGradable':len(graded),'brierDifferenceChallengerMinusBaseline':grouped_interval(rows,delta),'strictConnectedOverlapGroups':len(set(labels)),'strictInterval':strict,'strictStatus':strict['status'],'selectionCoverage':{p:sum(bool(r.get('selected')) for r in cohorts[p].values()) for p in (a,b)},'profitabilityEstablished':False}
