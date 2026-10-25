"""Deterministic, read-only summaries. No inference, providers, scheduler or writes.

Cache invalidates on saved evaluation/settlement exports and SQLite/WAL changes.
Only existing aggregate outputs are read; GET never runs evaluation or fitting.
"""
from pathlib import Path
from datetime import datetime,timezone,timedelta
from zoneinfo import ZoneInfo
import json,sqlite3,time,threading,hashlib
VERSION='courtside-insights-v1'
LABELS={'Established','Promising','Monitoring','Insufficient evidence','Data unavailable'}
def load(path,limit=8_000_000):
 try:
  if path.stat().st_size>limit:return None
  return json.loads(path.read_text())
 except (OSError,ValueError):return None
def read(path,sql,args=()):
 if not path.is_file():return []
 with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=.25) as db:return db.execute(sql,args).fetchall()
def meta(root):
 rows=read(root/'data/forecasts.sqlite3',"SELECT key,payload FROM mh_meta WHERE key IN ('report','lastSuccess','lastError','backlog')")
 return {k:json.loads(v) for k,v in rows}
def evidence(source,period=None,n=None,dates=None,blocks=None,uncertainty=None,model=None,at=None,population=None):
 return dict(source=source,period=period,sampleSize=n,gameDates=dates,independentBlocks=blocks,uncertainty=uncertainty or 'Not estimated; descriptive evidence only.',modelVersion=model,updatedAt=at,population=population)
def insight(id,title,label,happened,matters,action,influence,e):
 assert label in LABELS
 return dict(id=id,title=title,label=label,whatHappened=happened,whyItMatters=matters,whatCourtsideIsDoing=action,influence=influence,evidence=e)
def ago(at,now,seconds):
 try:return (now-datetime.fromisoformat(at.replace('Z','+00:00'))).total_seconds()>seconds
 except (ValueError,TypeError,AttributeError):return True

def last_night(index,summary,now,available=True):
 date=(now.astimezone(ZoneInfo('America/Toronto')).date()-timedelta(days=1)).isoformat()
 # Wager rows only. Archived duplicates excluded, each actual source id once.
 selected={}
 for r in index.get('tickets',[]):
  if r.get('kind')=='wager' and not r.get('archived') and r.get('date')==date:selected.setdefault(r['sourceId'],r)
 rows=list(selected.values());settled=[r for r in rows if r.get('outcome') in ('won','lost') and r.get('wonLegs',0)+r.get('missedLegs',0)==r.get('legCount',-1)]
 at=summary.get('generatedAt');result=dict(date=date,available=available,placed=len(rows),settled=len(settled),won=sum(r['outcome']=='won' for r in settled),lost=sum(r['outcome']=='lost' for r in settled),pendingOrUngradable=len(rows)-len(settled),hitLegs=sum(r['wonLegs'] for r in settled),gradedLegs=sum(r['legCount'] for r in settled),nearMissOne=sum(r.get('nearMiss')==1 for r in settled),confirmedPayoutCount=sum(r.get('confirmedPayout') is not None for r in rows),confirmedReturned=sum(r.get('confirmedPayout') or 0 for r in rows),updatedAt=at,stale=ago(at,now,7200),tickets=rows)
 e=evidence('web/postgame-data/index.json + summary.json',date,len(settled),1 if settled else 0,None,'Ticket legs and shared games overlap. No independence or causal conclusion.',summary.get('version'),at,'Actual wagers, archived records excluded; NBA milestone outcomes, not verified financial settlement')
 cards=[]
 if not available:cards.append(insight('missing-results','Results awaiting analysis','Data unavailable','Saved postgame analysis is unavailable.','Missing outcomes cannot be graded as losses.','The existing postgame worker will publish results when its guarded maintenance window allows.','MONITORING',e))
 elif not rows:cards.append(insight('empty-results','No wagers in this view','Insufficient evidence',f'No analyzed actual wagers for {date}.','This is last night, not the latest date with a bet. New or missing diagnostics may still be pending.','No production prediction changed. Detailed diagnostics and the bet log remain available.','MONITORING',e))
 else:
  high=sum(bool(r.get('highConfidenceMiss')) for r in settled)
  cards.append(insight('results','Last night’s milestone outcomes','Monitoring',f'{len(settled)} of {len(rows)} analyzed wagers fully graded; {result["nearMissOne"]} missed by one leg.','A near miss alone does not establish a model defect or actual payout. Pending and ungradable tickets stay separate.','Recording outcomes and monitoring exposure. Postgame analysis does not change future recommendations.','MONITORING',e))
  if high:cards.append(insight('high-misses','High estimates can miss','Monitoring',f'{high} fully graded tickets included a missed milestone with a verified pregame estimate of at least 90%.','These are overlapping ticket references, not independent failed forecasts.','Retaining the original forecast for calibration review; no automatic adjustment or retraining.','MONITORING',e))
 groups=[g for g in summary.get('portfolio',[]) if g.get('kind')=='wager' and g.get('date')==date]
 for g in groups:
  repeated=[p for p in g.get('players',[]) if p.get('tickets',0)>1]
  if repeated:
   largest=max(repeated,key=lambda p:p['tickets'])
   cards.append(insight('exposure','Shared player exposure','Monitoring',f"{largest['label']} appeared on {largest['tickets']} tickets in this wager-date group.",'Shared milestones and game conditions can make several tickets miss together; this does not identify a cause.','Recording concentrated exposure for review. No automatic diversification or probability adjustment was applied.','MONITORING',e))
 return result,cards

class Insights:
 def __init__(self,root,operations=None,clock=lambda:datetime.now(timezone.utc)):
  self.root=Path(root);self.operations=operations;self.clock=clock;self.lock=threading.Lock();self.cache=None;self.signature=None;self.built=0
 def fingerprint(self):
  paths=['data/forecasts.sqlite3','data/forecasts.sqlite3-wal','data/bets.sqlite3','data/bets.sqlite3-wal','data/sgp_compatibility.sqlite3','data/sgp_compatibility.sqlite3-wal','web/postgame-data/summary.json','web/postgame-data/index.json','web/postgame-data/worker-status.json','docs/courtside-insights-evidence.json','docs/courtside-influence-map.json']
  out=[]
  for p in paths:
   try:s=(self.root/p).stat();out.append((p,s.st_mtime_ns,s.st_size))
   except OSError:out.append((p,None,None))
  return out
 def report(self):
  with self.lock:
   sig=self.fingerprint();now=self.clock()
   if self.cache is not None and sig==self.signature and time.monotonic()-self.built<15:return self.cache
   try:result=self.build(now)
   except (sqlite3.Error,OSError,ValueError,KeyError,TypeError) as e:
    if self.cache:return {**self.cache,'stale':True,'error':'Saved evidence temporarily unavailable; showing previous insight snapshot.'}
    return {'version':VERSION,'generatedAt':now.isoformat(),'stale':True,'error':'Saved evidence unavailable. No performance conclusion can be drawn.','cards':[],'results':{'available':False},'resultInsights':[],'influence':[]}
   self.cache=result;self.signature=sig;self.built=time.monotonic();return result
 def build(self,now):
  root=self.root;m=meta(root);h=m.get('report') or {};reg=h.get('registry',[]);individual=h.get('individual',{}).get('overall',{});joint=h.get('joint',{});sports=h.get('sportsbook',{});at=h.get('generatedAt');period=h.get('asOfDate');cards=[]
  counts=h.get('overview',{});n=individual.get('n');dates=individual.get('dates');blocks=individual.get('blocks');model=next((r for r in reg if r.get('modelId')=='season-blend-v1'),None)
  label='Data unavailable' if not h or not model else 'Insufficient evidence' if not h.get('complete') or not n or (blocks or 0)<6 or (dates or 0)<12 else 'Monitoring'
  predicted=individual.get('predicted');observed=individual.get('observed');detail=f'{n} representative milestones across {dates} game dates and {blocks} overlap blocks.' if n is not None else 'No saved prospective accuracy evaluation is available.'
  if predicted is not None and observed is not None:detail+=f' Average estimate {predicted:.1%}; observed hits {observed:.1%}.'
  cards.append(insight('players','Player Predictions',label,detail,'Shared players and games make records dependent. A small sample cannot establish calibration or model health.','Using the Bayesian season blend; collecting prospective calibration evidence. No automatic retraining.','ACTIVE',evidence('forecasts.sqlite3:mh_meta.report.individual + registry',period,n,dates,blocks,'Grouped evidence floors apply; inspect calibration and drift intervals in detailed Model Health.',model.get('version') if model else None,at,'Prospective deduplicated representative milestones')))
  cards.append(insight('joint','Parlay Probability Models','Data unavailable' if not joint else 'Insufficient evidence' if (counts.get('jointDates') or 0)<12 else 'Monitoring',f'{joint.get("settled",0)} settled primary shadow tickets across {counts.get("jointDates",0)} game dates.' if joint else 'No saved prospective shadow evaluation is available.','Repeated and overlapping tickets do not establish an independent model comparison.','A/B/C/H remain in the frozen shadow pilot. Live selection uses independence; the minutes challenger has a separate manual exact-ticket cohort.','SHADOW',evidence('forecasts.sqlite3:mh_meta.report.joint + manualExact',period,joint.get('settled'),counts.get('jointDates'),None,joint.get('uncertainty'),'; '.join(r['modelId'] for r in reg if r.get('status')=='frozen-shadow'),at,'Prospective research tickets; never actual wager returns')))
  research=load(root/'docs/courtside-insights-evidence.json') or {};studies=research.get('studies',{})
  for key,title in [('expected-minutes','Expected Minutes'),('contextual-milestones','Matchup Adjustments')]:
   s=studies.get(key);categories=s.get('categories',{}) if s else {};promising=[k for k,v in categories.items() if v.get('label')=='Promising'];text='Historical paired results are promising for '+', '.join(promising)+'. Other categories are mixed or inconclusive.' if promising else 'No supported historical improvement is available in the saved study summary.'
   ev=evidence(s.get('source') if s else 'Missing study summary',s.get('period') if s else None,{k:v['n'] for k,v in categories.items()},{k:v['gameDates'] for k,v in categories.items()},None,'Historical grouped paired intervals; repeated holdout inspection limits confirmation. Dates are not independent.',s.get('modelVersion') if s else None,s.get('updatedAt') if s else None,s.get('population') if s else 'Historical research')
   ev['comparisons']=categories;ev['sourceSha256']=s.get('sha256') if s else None
   action='Historical models stay research-only. A separately frozen minutes-role artifact is evaluated after legacy exact-ticket selection; it never changes that ticket.' if key=='expected-minutes' else 'The matchup model stays research-only and is not used by live selection or the current shadow pilot.'
   cards.append(insight(key,title,'Promising' if promising else 'Data unavailable' if not s else 'Insufficient evidence',text,'Past improvements do not establish current predictive benefit. '+research.get('historicalWarning',''),action,'RESEARCH',ev))
  observations=sports.get('observationCount');cards.append(insight('compatibility','Sportsbook Compatibility','Data unavailable' if observations is None else 'Monitoring',f'{observations} saved scoped compatibility observations.' if observations is not None else 'Saved compatibility coverage is unavailable.','Logical rules apply even with no bookmaker observations. Exact-ticket acceptance needs current matching evidence.','Applying logical and current scoped restrictions during selection; no blanket rules inferred from a single observation.','ACTIVE',evidence('mh_meta.report.sportsbook + sgp_compatibility.sqlite3',period,observations,None,None,'User observations are distinct from sportsbook API responses.','scoped-observations-logical-implications-v1',at,'Compatibility observations')))
  ratio=sports.get('pricingRatio',{});rn=ratio.get('n');cards.append(insight('pricing','SGP Pricing','Data unavailable' if rn is None else 'Insufficient evidence' if rn<100 else 'Monitoring',f'{rn} valid historical exact quotes matched to individual prices; {sports.get("freshExactQuotes",0)} fresh now.' if rn is not None else 'Matched quote coverage unavailable.','Actual SGP prices may differ from multiplied individual odds. Sparse, selected quotes cannot support a universal adjustment.','Collecting manual exact-ticket quotes. Aggregate discrepancy research does not rank tickets; scoped observed zero-contribution evidence can affect compatibility.','MONITORING',evidence('mh_meta.report.sportsbook.pricingRatio',period,rn,None,None,'No validated discrepancy estimator; quotes and tickets may overlap.','model-health-v2 pricing summary',at,'Actual historical exact quotes, pre-boost; not hypothetical profits')))
  ops=self.operations() if self.operations else h.get('operations',{}).get('scheduler') or {};ready=bool(ops.get('leaseOwned')) and not ops.get('error') and ops.get('status') in ('running','degraded');cards.append(insight('automatic','Automatic Research','Data unavailable' if not ops else 'Monitoring',f'Collector: {ops.get("status","unavailable")}; '+('owns scheduler lease.' if ops.get('leaseOwned') else 'lease ownership unconfirmed.'),'Coverage or budget degradation is different from a crashed collector. Collection supplies evidence, not automatic model learning.','Continuing guarded collection and settlement. Collected market boards feed the live automatic Lab; generated research tickets and experimental models remain shadow-only.' if ready else 'Operational status requires review; cached evidence is labeled by its last update. Collected market boards are live inputs; experimental forecasts remain separate.','ACTIVE',evidence('Existing scheduler health + mh_meta.report.operations',period,None,None,None,'Status does not establish prediction accuracy.','existing leased research scheduler',m.get('lastSuccess'), 'Operational status')))
  pg=load(root/'web/postgame-data/summary.json');ix=load(root/'web/postgame-data/index.json');results,resultcards=last_night(ix or {},pg or {},now,pg is not None and ix is not None)
  audit=load(root/'docs/courtside-influence-map.json') or {};influence=[]
  # Verify audited reader sources, never infer inference from registry status alone.
  for r in audit.get('components',[]):
   mismatches=[f for f,want in r.get('sourceHashes',{}).items() if not (root/f).is_file() or hashlib.sha256((root/f).read_bytes()).hexdigest()!=want]
   influence.append({k:v for k,v in r.items() if k not in ('sourceHashes',)}|{'auditVerified':not mismatches,'changedSources':mismatches})
  errors=any(not r['auditVerified'] for r in influence);registry_errors=[r['modelId'] for r in reg if not r.get('integrity',{}).get('ok')]
  if errors or registry_errors:cards.insert(0,insight('integrity','Evidence needs verification','Data unavailable','An audited source or registered artifact no longer matches its saved integrity evidence.','Recorded influence describes the audited version; current model attribution requires re-audit.','Showing the discrepancy; no model is changed by this dashboard.','MONITORING',evidence('Influence source hashes + registry integrity',period,None,None,None,str(registry_errors),VERSION,now.isoformat(),'Integrity check')))
  return dict(version=VERSION,generatedAt=now.isoformat(),evaluatedAt=at,stale=ago(at,now,3600),error=m.get('lastError'),cards=cards,results=results,resultInsights=resultcards,influence=influence,registry=[{k:r.get(k) for k in ['modelId','version','status','integrity','registeredAt']} for r in reg],historical=research,operations=ops,postgameWorker=load(root/'web/postgame-data/worker-status.json'),auditVerified=not errors,readOnly=True,productionModelsChanged=False)
