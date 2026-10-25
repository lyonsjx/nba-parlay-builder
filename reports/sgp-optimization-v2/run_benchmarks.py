import json,subprocess,time,resource,os,pathlib,csv,platform,tempfile,hashlib
ROOT=pathlib.Path(__file__).resolve().parents[2];HERE=pathlib.Path(__file__).resolve().parent
memory=[]
def run(command,**kwargs):
 with tempfile.NamedTemporaryFile() as timing:
  p=subprocess.run(['/usr/bin/time','-f','%M','-o',timing.name,*command],**kwargs);timing.seek(0);memory.append(int(timing.read().strip()));return p
node=os.environ.get('BENCH_NODE','node');cases=json.loads((HERE/'benchmark-cases.json').read_text());out=[]
for case in cases:
 for algorithm in ['baseline','supported','cp-sat-scaled']:
  memory.clear();payload={'rows':case['rows'],'settings':case['settings'],'algorithm':algorithm};start=time.monotonic();cpu=resource.getrusage(resource.RUSAGE_CHILDREN)
  if algorithm=='cp-sat-scaled':
   problem=run([node,'automatic_optimizer.mjs'],cwd=ROOT,input=json.dumps({**payload,'operation':'integer-problem'}),text=True,capture_output=True,check=True).stdout
   proc=run([os.environ.get('BENCH_PYTHON','python3'),str(HERE/'cpsat.py')],cwd=ROOT,input=problem,text=True,capture_output=True,check=True,env={**os.environ,'BENCH_NODE':node})
   result=json.loads(proc.stdout);score=result['logScore'];status=result['status'];nodes=result['branches'];pruned=result['conflicts'];feasible=None;eligible=len(json.loads(problem)['rows']);gap=max(0,__import__('math').expm1(result['integerBound']/1e8+4.5e-8-score)) if score is not None else None;timeout=status not in ['OPTIMAL','INFEASIBLE'];rss=result['rssKB'];keys=result['selectedKeys']
  else:
   proc=run([node,'--max-old-space-size=192','automatic_optimizer.mjs'],cwd=ROOT,input=json.dumps(payload),text=True,capture_output=True,check=True);result=json.loads(proc.stdout);s=result['search'];score=(result.get('primary') or {}).get('logScore');status=result['status'];nodes=s['nodes'];pruned=s['pruned'];feasible=s['observedFeasibleTickets'];eligible=result['diagnostics']['eligible'];gap=s['relativeGap'];timeout=s['timedOut'];rss=None;keys=[l['id'] for l in (result.get('primary') or {}).get('legs',[])]
  after=resource.getrusage(resource.RUSAGE_CHILDREN);wall=(time.monotonic()-start)*1000
  record={'case':case['name'],'origin':case['origin'],'book':case['settings']['book'],'algorithm':algorithm,'receivedCandidates':len(case['rows']),'candidates':eligible,'minLegs':3,'maxLegs':8,'target':case['settings'].get('returnGoal',200),'floor':case['settings'].get('hardMinHit'),'wallMs':wall,'cpuMs':1000*(after.ru_utime+after.ru_stime-cpu.ru_utime-cpu.ru_stime),'processPeakRSSKB':max(memory),'nodes':nodes,'pruned':pruned,'feasibleTicketVisits':feasible,'totalFeasibleTickets':None,'logScore':score,'status':status,'relativeGap':gap,'timedOut':timeout};out.append(record);print(json.dumps(record),flush=True)
  (HERE/'benchmark-raw.json').write_text(json.dumps(out,indent=2))
with (HERE/'algorithm-benchmarks.csv').open('w') as f:
 w=csv.DictWriter(f,fieldnames=list(out[0]));w.writeheader();w.writerows(out)
(HERE/'benchmark-host.json').write_text(json.dumps({'host':platform.node(),'platform':platform.platform(),'node':subprocess.check_output([node,'--version'],text=True).strip(),'conditions':'nice 19; one algorithm process at a time; one CP-SAT worker; 192MiB Node heap; 1s search budget; wall/CPU include process startup (CP includes formulation export); per-case peak RSS from GNU time, max of CP and export process. FeasibleTicketVisits includes duplicate seed visits; total feasible count unknown under pruning. CP branches/conflicts differ from B&B nodes/prunes.','cases':len(cases),'hashes':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [ROOT/'web/automatic-optimizer.mjs',ROOT/'automatic_optimizer.mjs',HERE/'benchmark-cases.json',HERE/'cpsat.py']}},indent=2))
