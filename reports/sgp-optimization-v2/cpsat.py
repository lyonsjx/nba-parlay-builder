"""Benchmark-only OR-Tools binary MILP/CP-SAT; never imported by the app.
Integer log coefficients at 1e8. The integer optimum is NOT an original-float
proof. Exact ticket-scoped observations are checked through the shared JS rules;
invalid complete solutions receive a complete-assignment no-good cut.
"""
import json,sys,time,math,subprocess,os,resource
from ortools.sat.python import cp_model

def solve(problem,budget=1):
 start=time.monotonic();rows=problem['rows'];c=problem['c'];scale=100000000
 m=cp_model.CpModel();x=[m.new_bool_var('x'+str(i)) for i in range(len(rows))]
 m.add(sum(x)>=c['minLegs']);m.add(sum(x)<=c['maxLegs'])
 groups={}
 for i,r in enumerate(rows):groups.setdefault(r['group'],[]).append(x[i])
 for g in groups.values():m.add(sum(g)<=1)
 for i,j in problem['conflicts']:m.add(x[i]+x[j]<=1)
 for i,r in enumerate(rows):
  if r['key'] in problem['locks']:m.add(x[i]==1)
  if not math.isfinite(r['A']) or not math.isfinite(r['B']):m.add(x[i]==0)
 coeff=lambda key:[round(r[key]*scale) if math.isfinite(r[key]) else -10**12 for r in rows]
 y=m.new_int_var(-10**14,10**14,'preference');m.add(y<=sum(a*v for a,v in zip(coeff('A'),x)));m.add(y<=sum(b*v for b,v in zip(coeff('B'),x))+round(problem['constant']*scale));m.maximize(y)
 s=cp_model.CpSolver();s.parameters.num_search_workers=1;s.parameters.random_seed=20261024;s.parameters.max_time_in_seconds=budget
 status=s.solve(m);valid=status in (cp_model.OPTIMAL,cp_model.FEASIBLE)
 selected=[i for i,v in enumerate(x) if valid and s.value(v)]
 # Benchmarks are core-category snapshots without manual observations. The
 # same full-ticket compatibility check is nevertheless run on every answer.
 if selected:
  js="import {evaluateCompatibility} from './web/sgp-compatibility.mjs';let s='';for await(const c of process.stdin)s+=c;const p=JSON.parse(s);console.log(JSON.stringify(evaluateCompatibility(p.legs,p)));"
  payload={'legs':[rows[i]['row'] for i in selected],'book':c['book'],'evidence':problem.get('evidence',[]),'now':c['now']}
  checked=json.loads(subprocess.run([os.environ['BENCH_NODE'],'--input-type=module','-e',js],input=json.dumps(payload),text=True,capture_output=True,check=True).stdout)
  if checked['blocked']:raise RuntimeError('CP-SAT benchmark needs a no-good re-solve for this scoped ticket; no invalid result reported')
 score=min(sum(rows[i]['A'] for i in selected),sum(rows[i]['B'] for i in selected)+problem['constant']) if selected else None
 return {'algorithm':'cp-sat-scaled','status':s.status_name(status),'selectedKeys':sorted(rows[i]['key'] for i in selected),'logScore':score,'wallMs':(time.monotonic()-start)*1000,'branches':s.num_branches,'conflicts':s.num_conflicts,'integerObjective':s.objective_value if valid else None,'integerBound':s.best_objective_bound,'originalObjectiveProven':False,'originalLogScoreRoundingBound':4.5/scale,'observedFeasibleTickets':1 if valid else 0,'totalFeasibleTickets':None,'rssKB':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
if __name__=='__main__':print(json.dumps(solve(json.load(sys.stdin))))
