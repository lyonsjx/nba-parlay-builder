"""Build the standalone role-monitor research report; no app/production writes."""
from pathlib import Path
import csv,html,json
OUT=Path(__file__).resolve().parent/'reports/role-change-detection'
NAMES={'currentBayesian':'Existing Bayesian role flag','cusum':'Robust local CUSUM','rollingMonitor':'Possible or sustained monitor','sustainedMonitor':'Sustained monitor'}
def num(v,d=3):return '—' if v is None else f'{v:.{d}f}'
def pct(v):return '—' if v is None else f'{v*100:.2f}%'
def table(headers,rows):
 return '<div class="scroll"><table><thead><tr>'+''.join('<th>'+html.escape(str(h))+'</th>' for h in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+html.escape(str(v))+'</td>' for v in row)+'</tr>' for row in rows)+'</tbody></table></div>'
def build():
 import matplotlib
 matplotlib.use('Agg')
 import matplotlib.pyplot as plt
 r=json.loads((OUT/'results.json').read_text());exports=[];sim=[]
 for season,d in r['historical'].items():
  for method,s in d['methods'].items():exports.append({'season':season,'method':method,**{k:v for k,v in s.items() if k!='delayDefinition'}})
 for dataset in ('simulation','simulationValidation','serialStress'):
  for scenario,d in r[dataset]['scenarios'].items():
   for method,s in d.items():sim.append({'dataset':dataset,'scenario':scenario,'method':method,**s})
 for name,rows in [('historical-methods',exports),('simulation-results',sim)]:
  with (OUT/(name+'.csv')).open('w',newline='') as f:
   w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for row in rows for k in row)));w.writeheader();w.writerows(rows)
 fig,ax=plt.subplots(figsize=(9,4.5));methods=list(NAMES);width=.24
 for j,key in enumerate(('simulation','simulationValidation','serialStress')):
  y=[r[key]['scenarios']['stationary'][m]['anyAlarmFraction']*100 for m in methods]
  ax.bar([i+(j-1)*width for i in range(4)],y,width,label={'simulation':'Development null ρ=.3','simulationValidation':'Independent seed ρ=.3','serialStress':'Serial stress ρ=.6'}[key])
 ax.set(xticks=range(4),xticklabels=['Bayesian role flag','CUSUM','Possible/sustained','Sustained only'],ylabel='Trajectories with any false alert (%)',title='Known stationary roles · 200 simulated players × 50 evaluated looks');ax.legend();ax.grid(axis='y',alpha=.2);fig.tight_layout();fig.savefig(OUT/'false-alerts.png',dpi=180);plt.close(fig)
 fig,ax=plt.subplots(figsize=(9,4.5));cases=['minutes_up','minutes_down','gradual_minutes','usage_only'];width=.18
 for j,m in enumerate(methods):
  y=[r['simulationValidation']['scenarios'][c][m]['detectedAfterShift'] for c in cases]
  ax.bar([i+(j-1.5)*width for i in range(4)],y,width,label=NAMES[m])
 ax.set(xticks=range(4),xticklabels=['Minutes up','Minutes down','Gradual minutes','Attempts only'],ylabel='Detected trajectories out of 100',title='Independent-seed intervention sensitivity · flags after true changes');ax.legend(fontsize=8);ax.grid(axis='y',alpha=.2);fig.tight_layout();fig.savefig(OUT/'detection-sensitivity.png',dpi=180);plt.close(fig)
 states=[[s,d['quality']['appearances'],d['quality']['states'].get('stable',0),d['quality']['states'].get('possible',0),d['quality']['states'].get('sustained',0),d['quality']['states'].get('insufficient',0)] for s,d in r['historical'].items()]
 false_rows=[]
 for label,key in [('Development null','simulation'),('Independent seed','simulationValidation'),('High serial correlation','serialStress')]:
  for m,s in r[key]['scenarios']['stationary'].items():false_rows.append([label,NAMES[m],s['trajectories'],pct(s['perLookAlarmFraction']),pct(s['anyAlarmFraction']),' – '.join(pct(x) for x in s['trajectoryWilson95'])])
 delays=[]
 for c,d in r['simulationValidation']['scenarios'].items():
  if c in ('stationary','one_unusual_game'):continue
  for m,s in d.items():delays.append([c,NAMES[m],s['detectedAfterShift'],s['missedByWindow'],num(s['medianDelayAppearances'],1),num(s['p90Delay'],1),s['preexistingAlarms']])
 historical=[];increments=[]
 for season,d in r['historical'].items():
  for m,s in d['methods'].items():historical.append([season,NAMES[m],s['flagged'],pct(s['stableProxyFlagRate']),s['episodesDetectedWithin15'],s['episodes'],s['episodesAlreadyFlagged'],num(s['nonPreexistingMedianDelay'],1)])
  for m,s in d['milestones'].items():
   x=s['incrementalBeyondExisting'];n=s['newOnly']['n'];increments.append([season,m,n,num(x['weightedAbsoluteFuture20Difference'],4),x.get('rawUncertainty',{}).get('strict',{}).get('groups',0)])
 page='''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Courtside · Role and rotation change detection</title><style>
*{box-sizing:border-box}body{margin:0;font:15px/1.6 system-ui;background:#eef3f3;color:#18353d}header{background:#152e36;color:white;padding:30px max(20px,calc((100vw - 1180px)/2))}header p{color:#bcd4d1}h1{font-size:clamp(26px,4vw,38px);line-height:1.2}main{max-width:1220px;margin:auto;padding:20px}section{padding:22px;background:white;border:1px solid #d1dfdd;border-radius:10px;margin:18px 0;min-width:0}h2{font-size:21px;margin-top:0}.notice{background:#fff5e5;border-left:4px solid #c58a35;padding:16px}.scroll{overflow-x:auto}table{width:100%;border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums}th,td{padding:10px;border-bottom:1px solid #e0e8e6;text-align:left;white-space:nowrap}th{color:#526e74;background:#f4f7f6}img{max-width:100%;height:auto}a{color:#086b57}.kpis{display:flex;gap:22px;flex-wrap:wrap}.kpis b{font-size:27px;display:block}.muted{color:#5b7379;font-size:13px}code{overflow-wrap:anywhere}@media(max-width:600px){main{padding:12px}section{padding:16px}}
</style><header>COURTSIDE · PREGAME MONITORING RESEARCH<h1>Player roles &amp; rotation changes</h1><p>Detect sustained changes in observed minutes and shooting attempts. Keep statistical evidence separate from confirmed availability and lineup announcements.</p></header><main>
<div class="notice"><b>Monitoring only.</b> The Bayesian parameters, five-game prior cap, individual probabilities, optimizer and frozen shadow experiment are unchanged. Strong serial correlation still raises false alerts; these classifications do not establish permanent roles or coaching intent.</div>
<section><h2>What the detector sees</h2><p>Compare 5/10 recent appearances with the preceding 20 on the same team. Test minutes, field-goal attempts per 36 observed minutes and three-point attempts per 36. Require meaningful median/rank effects; sustained classifications need consistent evidence in both five-game halves and ten current-season observations.</p><p>Use a fixed six-test Holm family plus a nominal 82-look budget. Rank p-values are approximate, and dependent games do not provide a formal season-wide false-alert guarantee. Missing/stale identity or history remains insufficient.</p><p>Starting-history, rebound chances and potential assists are absent from the available archives. They are not synthesized from rebounds, assists or final box scores. Current official availability and pre-tip lineup context remain separate.</p><p><a href="methodology.md">Methodology &amp; sources</a> · <a href="findings.md">Full findings</a> · <a href="prospective-monitoring.md">Prospective monitoring</a> · <a href="reproducibility.md">Reproduce</a></p></section>
<section><h2>Chronological historical coverage</h2>__STATES__<p class="muted">Corrected 2023–24 context, 2024–25 descriptive development, 2025–26 reused evaluation. Every historical season was previously inspected; no fresh holdout claim. Predicted team is the latest earlier observed team, never the target box-score team.</p></section>
<section><h2>False alerts and serial dependence</h2><img src="false-alerts.png" alt="False alerts on stationary simulated player trajectories">__FALSE__<p class="muted">Independent simulated trajectories, 30 warmup appearances plus 50 evaluated pregame looks. Wilson intervals use trajectories, not game-level pseudo-replication. The initial v1 produced excessive repeated-look alerts and is retained under initial-v1/. V2 uses the theoretical look budget; the independent seed was not used to select it. The serial stress shows why nominal alpha cannot be advertised as an error guarantee.</p></section>
<section><h2>Detection speed and missed changes</h2><img src="detection-sensitivity.png" alt="Sensitivity to known minutes and attempt changes">__DELAYS__<p class="muted">Independent-seed validation. Delay counts completed post-change appearances before a pregame flag, among detected trajectories only. Missed cases and preexisting alarms must be read alongside the median. No delay is defined for stationary or one-outlier scenarios.</p></section>
<section><h2>Historical proxy false alerts and delays</h2>__HIST__<p class="muted">Stable-window proxy means 20 future minutes observations remain close to the preceding 20; it is not known true role stability. The existing Bayesian rule compares prior-season role, so it may legitimately remain flagged during a locally stable new role. These columns are not head-to-head true false-positive rates. Proxy episode onset uses ten future appearances only as an outcome label; preexisting alarms and misses are explicit.</p></section>
<section><h2>Does it add predictive information beyond the Bayesian flag?</h2>__INCR__<p>New-only cases exist, including shooting-attempt changes without a minutes change. Their baseline-band-adjusted association with later milestone hit-rate movement is sparse and inconsistent across seasons/categories. <b>No consistent incremental probability improvement is established.</b></p><p class="muted">All probability scores use the unchanged Bayesian algorithm. Comparisons by flag are different populations, not evidence that an adjusted probability model improved. Future 10/20-appearance hit fractions are noisy realized proxies. Shared players/games and overlapping outcome windows collapse strict groups to one; strict intervals are withheld. Approximate temporal sensitivities are separate in results.json.</p></section>
<section><h2>Pregame Intelligence panel</h2><p>Four descriptive states, recent/season/prior minutes, shooting-attempt coverage, availability and lineup context. The current pregame worker records immutable revisions and actual pre-tip commit receipts using cached logs. It adds no provider request or scheduler.</p><img src="chromium-1440-rotation.png" alt="Synthetic desktop role monitoring panel"><p class="muted">Synthetic fixture, not real player statuses. Mobile screenshots and regression results are retained beside this report.</p><p><a href="completion.md">Deployment and completion</a> · <a href="test-results.json">Tests</a> · <a href="results.json">Numerical results</a> · <a href="historical-methods.csv">Historical methods CSV</a> · <a href="simulation-results.csv">Simulation CSV</a></p></section></main></html>'''
 replacements={'__STATES__':table(['Season','Appearances','Stable','Possible','Sustained','Insufficient'],states),
 '__FALSE__':table(['Experiment','Method','Trajectories','Per-look false alert','Any false alert / 50 looks','Trajectory 95% interval'],false_rows),
 '__DELAYS__':table(['Known intervention','Method','Detected / 100','Missed','Median delay','90th delay','Preexisting alarms'],delays),
 '__HIST__':table(['Season','Method','Flagged looks','Stable-window flag fraction','Episodes detected','Episodes','Preexisting','Fresh median delay'],historical),
 '__INCR__':table(['Season','Stat','New-only milestones','Adjusted absolute future hit-rate movement Δ','Strict groups'],increments)}
 for token,value in replacements.items():page=page.replace(token,value)
 (OUT/'report.html').write_text(page)


if __name__=='__main__':build()
