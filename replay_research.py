"""Run fixed policies in a read-only, network-denied Node sandbox on Black-Box."""
from pathlib import Path
from collections import Counter,defaultdict
import argparse,csv,hashlib,json,resource,shutil,subprocess,tempfile,time,os
from replay_core import *
from replay_audit import module_catalog
ROOT=Path(__file__).resolve().parent
SHIM="""import {compileCompatibility as actual,evaluateCompatibility,COMPATIBILITY_POLICY} from './sgp-compatibility.mjs';
export {evaluateCompatibility,COMPATIBILITY_POLICY};let enabled=true;
export function setCompatibility(value){enabled=value;}
export function compileCompatibility(...args){return enabled?actual(...args):{blocked:()=>false};}
"""
ENTRY="""import fs from 'node:fs';import {runPolicy,PROFILES} from './replay_policies.mjs';import {optimizeAutomatic,prepare} from './web/replay-auto.mjs';import {setCompatibility} from './web/replay-compatibility.mjs';
globalThis.fetch=()=>{throw Error('Network forbidden during offline replay');};
const c=JSON.parse(fs.readFileSync(0,'utf8'));let archived=null;if(c.originalModule)archived=(await import(c.originalModule)).optimizeParlays;
const results=PROFILES.map(p=>runPolicy(c,p,{solver:optimizeAutomatic,prepare,compatControl:setCompatibility,archivedSolver:archived}));process.stdout.write(JSON.stringify(results));
"""
IMPORT="from './sgp-compatibility.mjs'"
def sandbox(path,cases):
 path=Path(path);(path/'web').mkdir(parents=True)
 for p in (ROOT/'web').iterdir():
  if p.is_file() and p.suffix in ('.js','.mjs'):shutil.copy2(p,path/'web'/p.name)
 shutil.copy2(ROOT/'replay_policies.mjs',path/'replay_policies.mjs')
 raw=(ROOT/'web/automatic-optimizer.mjs').read_text()
 if raw.count(IMPORT)!=1:raise ValueError('Unexpected production optimizer import graph; review shim')
 clone=raw.replace(IMPORT,"from './replay-compatibility.mjs'");(path/'web/replay-auto.mjs').write_text(clone);(path/'web/replay-compatibility.mjs').write_text(SHIM);(path/'runner.mjs').write_text(ENTRY)
 catalog,_=module_catalog();graphs={}
 for c in cases:
  g=c['sourceGraph']
  if not g['complete']:continue
  key=digest(g['files']);folder=path/'historical'/key
  for f,h in g['files'].items():
   data=catalog.get((f,h))
   if data is None:raise ValueError('Missing audited source bytes')
   target=folder/f;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
  graphs[c['id']]='./historical/'+key+'/'+g['entry']
 return graphs,{'productionAutomaticSha256':hashlib.sha256(raw.encode()).hexdigest(),'experimentalCloneSha256':hashlib.sha256(clone.encode()).hexdigest(),'patch':'Only one import specifier changes to a reviewed compatibility switch; all production source files remain untouched.','shimSha256':hashlib.sha256(SHIM.encode()).hexdigest(),'sandboxRunnerSha256':hashlib.sha256(ENTRY.encode()).hexdigest()}

def quote_reference(record,quotes):
 if not record.get('selected'):return None
 matches=[]
 for q in quotes:
  if q['book']!=record['book'] or identity(q['contracts'])!=identity(record['selected']):continue
  try:
   at=instant(q['observedAt']);cut=instant(record['informationCutoff'])
   if at>cut or (cut-at).total_seconds()>900 or any(at>=instant(l['startsAt']) for l in record['selected']):continue
  except (ValueError,KeyError):continue
  if q.get('stake')!=record['stake'] or q.get('boost')!=record['boost']:continue
  matches.append(q)
 return {**max(matches,key=lambda q:q['observedAt']),'executionVerified':False,'use':'Time-aligned user-entered exact-contract reference only; original individual-price context/acceptance/placement not verified'} if matches else None

def summarize(records,cases):
 by=defaultdict(list)
 for r in records:by[r['policyId']].append(r)
 policies=[]
 def avg(vals):return statistics.mean(vals) if vals else None
 def p95(vals):return sorted(vals)[max(0,math.ceil(.95*len(vals))-1)] if vals else None
 for policy,rows in by.items():
  selected=[r for r in rows if r.get('selected')];dur=[r['elapsedMs'] for r in rows];policies.append({'policyId':policy,'identicalInputCases':len(rows),'selectedTickets':len(selected),'meanLegs':avg([r['legCount'] for r in selected]),'meanEstimatedProbability':avg([r['estimatedProbability'] for r in selected]),'meanHypotheticalPayout':avg([r['hypotheticalPayout'] for r in selected]),'targetMet':sum(r['targetMet'] for r in selected),'meanHypotheticalModelReturnFactor':avg([r['hypotheticalModelReturnFactor'] for r in selected]),'meanEligibleCandidates':avg([r['eligibleCandidates'] for r in rows if number(r.get('eligibleCandidates'))]),'meanElapsedMs':avg(dur),'p95ElapsedMs':p95(dur),'searchExhausted':sum(r.get('searchProven',False) for r in rows),'statuses':dict(Counter(r['status'] for r in rows)),'selectedLogicalRedundancies':sum(r['compatibility']['logicalRedundancies'] for r in selected),'actualQuoteReferences':sum(r['actualQuote'] is not None for r in rows),'accuracy':scores(rows)})
 baseline='flex-soft-default';pairs=[paired_comparison(records,baseline,p['policyId']) for p in policies if p['policyId']!=baseline]
 return {'version':VERSION,'caseCount':len(cases),'dates':sorted({c['slate'] for c in cases}),'policies':policies,'pairedComparisons':pairs,'performanceConclusion':'No scored policy comparison. All real sportsbook cases fall in the reserved prospective season. Engineering differences are not evidence of improved decision quality.','scoredTickets':sum(r.get('completeTicketOutcome') in (0,1) for r in records),'outcomesWithheld':sum(r['outcomeStatus']=='withheld-reserved-period' for r in records),'profitabilityEstablished':False,'parameterTuning':False,'providerCoverage':'Incomplete/unknown; replay proof never extends beyond exact retained inputs.'}

def run(out):
 out=Path(out);cases=json.loads((out/'cases.json').read_text());quotes=json.loads((out/'quotes.json').read_text());records=[];started=time.monotonic();protocol=json.loads((out/'protocol.json').read_text());assert len(cases)<=protocol['parameters']['maxCases']
 if (out/'comparison-results.json').exists():raise ValueError('Completed run exists; reproduce in a new output directory, never overwrite it')
 source_files=['replay_core.py','replay_audit.py','replay_policies.mjs','replay_research.py','web/automatic-optimizer.mjs','web/exact-optimizer.mjs','web/sgp-compatibility.mjs','web/candidate-pool.mjs']
 run_lock={'protocolSha256':hashlib.sha256((out/'protocol.json').read_bytes()).hexdigest(),'caseInputSha256':hashlib.sha256((out/'cases.json').read_bytes()).hexdigest(),'sourceHashes':{f:hashlib.sha256((ROOT/f).read_bytes()).hexdigest() for f in source_files},'outcomesAccessibleToWorker':False,'newTrainingOrTuning':False,'deterministicWorkBudget':{'logicalClockCalls':128,'nodeChecks':'once per64 nodes, plus initial call; clock threshold250 used only as deterministic sentinel','processTimeoutSecondsPerCase':30,'nodeMemoryMiB':512,'networkAndFSWrites':'denied by Node permission model','why':'Reproducible bounded-search selections; actual measured wall/CPU is reported separately, never called a 250ms wall-time benchmark.'},'lockedAt':datetime.now(timezone.utc).isoformat()};(out/'engineering-run-lock.json').write_text(json.dumps(run_lock,indent=2)+'\n')
 with tempfile.TemporaryDirectory(prefix='courtside-replay-readonly-') as temporary:
  temporary=str(Path(temporary).resolve())
  graphs,patch=sandbox(temporary,cases);(out/'sandbox-audit.json').write_text(json.dumps(patch,indent=2)+'\n')
  for c in cases:
   validate_case(c);input_case={**c}
   if c['id'] in graphs:input_case['originalModule']=graphs[c['id']]
   # No label file/settlement payload ever exists inside this sandbox.
   env={k:v for k,v in os.environ.items() if 'KEY' not in k and not k.startswith('COURTSIDE_')};env['UV_THREADPOOL_SIZE']='1'
   cmd=['node','--permission','--allow-fs-read='+temporary,'--max-old-space-size=512',str(Path(temporary)/'runner.mjs')]
   p=subprocess.run(cmd,input=encode(input_case),capture_output=True,text=True,timeout=30,cwd=temporary,env=env)
   if p.returncode:raise RuntimeError('Isolated replay failed: '+p.stderr[:700])
   result=json.loads(p.stdout)
   for r in result:
    # This guard returns before touching the empty label mapping on reserved dates.
    grade=grade_selection(r,{})
    r.update({k:v for k,v in grade.items() if k!='status'});r['outcomeStatus']=grade['status'];r['actualQuote']=quote_reference(r,quotes);records.append(r)
   print('Completed',c['id'][:10],c['book'],c['gameId'],len(result),'fixed policies',flush=True)
 summary=summarize(records,cases);summary['resources']={'wallSeconds':time.monotonic()-started,'peakRSSBytesParent':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,'maxChildRSSBytes':resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,'machine':'Black-Box','concurrency':1,'networkRequests':0,'productionWrites':0};(out/'policy-records.json').write_text(json.dumps(records,indent=2)+'\n');(out/'comparison-results.json').write_text(json.dumps(summary,indent=2)+'\n')
 with (out/'policy-comparisons.csv').open('w',newline='') as f:
  fields=[k for k in summary['policies'][0] if k not in ('statuses','accuracy')];writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader();writer.writerows({k:p[k] for k in fields} for p in summary['policies'])
 print(json.dumps({'cases':len(cases),'records':len(records),'scored':summary['scoredTickets'],'resources':summary['resources']},indent=2))
 return summary
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--output',required=True);a=p.parse_args();run(a.output)
