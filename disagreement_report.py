"""Standalone research dashboard and export builder; no production integration."""
from pathlib import Path
import csv
import gzip
import html
import json

LABELS={'bayesian':'Production Bayesian','matchup':'Matchup research','minutes_uncertainty':'Minutes + uncertainty research',
 'combined':'Combined matchup/minutes','controlled_context':'Controlled context challenger','calibration':'Calibration-only control',
 'minutes_role':'Frozen minutes-role challenger','A':'Independence','B':'Original dependency','C':'Expanded dependency','H':'Frozen hybrid policy'}


def sections(result):
    rows={}
    for metric,d in result['historical']['individual'].items():
        for key in ('primary70to90','allRepresentative','calibrationControl'):
            rows['Historical individual · '+metric+' · '+key]=d[key]
    for key in ('commonFour','expandedSupported','sixSevenLeg'):
        rows['Historical same-game tickets · '+key]=result['historical']['joint'][key]
    for kind,d in result['prospective'].items():
        rows['Prospective '+kind+' · graded common cohort']=d['graded']
        if kind=='individual':
            rows['Prospective individual · baseline 70–90%']=d['primary70to90']
            for cat,v in d['categories'].items():rows['Prospective individual · '+cat]=v
        else:
            rows['Prospective tickets · expanded supported']=d['expandedSupported']
            rows['Prospective tickets · independence/hybrid']=d['independenceHybrid']
            rows['Prospective complete tickets · common four (includes multi-game)']=d['allTicketsCommonFour']
            rows['Prospective complete tickets · expanded (includes multi-game)']=d['allTicketsExpandedSupported']
    return rows


def export(result,output):
    tables={'scores':[],'disagreement-bins':[],'calibration':[],'paired-comparisons':[],'associations':[]}
    for name,d in sections(result).items():
        for model,s in d['scores'].items():tables['scores'].append({'cohort':name,'model':model,**{k:v for k,v in s.items() if k!='calibration'}})
        for b in d['bins']:
            for model,s in b['scores'].items():tables['disagreement-bins'].append({'cohort':name,'from':b['from'],'to':b['to'],'model':model,**{k:v for k,v in s.items() if k!='calibration'}})
        for model,s in d['scores'].items():
            for b in s['calibration']:tables['calibration'].append({'cohort':name,'model':model,**b})
        for model,values in d['paired'].items():
            for metric in ('brier','logLoss'):
                for kind,v in values[metric].items():
                    tables['paired-comparisons'].append({'cohort':name,'model':model,'loss':metric,'interval':kind,**(v or {})})
        for flag,groups in d['associations'].items():
            for value in ('True','False'):
                v=groups[value];tables['associations'].append({'cohort':name,'flag':flag,'value':value,**{k:x for k,x in v.items() if k!='baseline'},'baselineBrier':v['baseline']['brier']})
    for name,rs in tables.items():
        fields=list(dict.fromkeys(k for r in rs for k in r))
        with (output/(name+'.csv')).open('w',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader();writer.writerows(rs)


def plots(result,output):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,ax=plt.subplots(figsize=(8.6,4.7))
    for cat,d in result['historical']['individual'].items():
        bs=d['primary70to90']['bins'];xs=[1,3.5,7.5,15,22.5]
        ax.plot([x for x,b in zip(xs,bs) if b['n']],[b['scores']['bayesian']['brier'] for b in bs if b['n']],marker='o',label=cat)
    ax.set(xticks=[1,3.5,7.5,15,22.5],xticklabels=['0–2','2–5','5–10','10–20','20+'],xlabel='Disagreement range (percentage points)',
        ylabel='Bayesian Brier score (lower is better)',title='Does larger disagreement identify higher forecast error?')
    ax.legend(ncol=4);ax.grid(alpha=.2);fig.text(.01,.015,'Reused 2025–26; baseline 70–90% representatives. Raw composition differs by bin; association is not causation.',fontsize=8)
    fig.tight_layout(rect=(0,.04,1,1));fig.savefig(output/'disagreement-error.png',dpi=180);plt.close(fig)
    fig,axes=plt.subplots(2,2,figsize=(9,7),sharex=True,sharey=True)
    for ax,(cat,d) in zip(axes.flat,result['historical']['individual'].items()):
        ax.plot([0,1],[0,1],color='#888',linestyle='--',linewidth=1)
        for m in ('bayesian','matchup','minutes_uncertainty','combined','controlled_context'):
            bins=[b for b in d['primary70to90']['scores'][m]['calibration'] if b['n']>=30]
            ax.plot([b['predicted'] for b in bins],[b['observed'] for b in bins],marker='.',label=LABELS[m],linewidth=1)
        ax.set(title=cat,xlim=(0,1),ylim=(0,1),xlabel='Mean predicted probability',ylabel='Observed hit fraction');ax.grid(alpha=.2)
    handles,labels=axes[0,0].get_legend_handles_labels();fig.legend(handles,labels,loc='lower center',ncol=2,fontsize=8)
    fig.suptitle('Calibration on identical baseline 70–90% milestone cohorts')
    fig.tight_layout(rect=(0,.10,1,.96));fig.savefig(output/'calibration.png',dpi=180);plt.close(fig)


def examples(output):
    from model_disagreement import spread
    out={}
    for kind in ('historical-individual','historical-joint','prospective-individual','prospective-joint'):
        rows=[]
        with gzip.open(output/(kind+'.jsonl.gz'),'rt') as f:
            for line in f:
                r=json.loads(line);base='bayesian' if r['unit']=='individual' else 'A'
                models={k:v for k,v in r['models'].items() if k!='calibration'}
                s=spread(models,base);r={**r,'disagreement':s};rows.append(r)
        # Archive examples only, never a current recommendation or live odds list.
        out[kind]=sorted(rows,key=lambda r:(-r['disagreement']['range'],r['date'],r['id']))[:60]
    return out


def build(output):
    output=Path(output);result=json.loads((output/'results.json').read_text());export(result,output);plots(result,output)
    payload={'cohorts':sections(result),'examples':examples(output),'labels':LABELS,'prospective':{k:{q:v for q,v in d.items() if q in ('coverage','pendingOrUngradable')} for k,d in result['prospective'].items()}}
    data=json.dumps(payload,separators=(',',':'),allow_nan=False).replace('<','\\u003c')
    page='''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Courtside · Model disagreement research</title>
<style>
:root{font:15px/1.55 system-ui,sans-serif;color:#19343a;background:#edf2f3}*{box-sizing:border-box}body{margin:0}header{background:#143139;color:#fff;padding:36px max(22px,calc((100vw - 1260px)/2))}header small{color:#8cdbbf;letter-spacing:.12em}h1{font-size:clamp(26px,4vw,42px);line-height:1.15;margin:12px 0}h2{font-size:21px;margin-top:0}h3{font-size:17px}p{max-width:1000px}main{max-width:1304px;margin:auto;padding:22px}.notice{padding:16px 20px;border-left:4px solid #c47d23;background:#fff6e8;margin-bottom:20px}.panel{min-width:0;background:#fff;border:1px solid #cfdddf;border-radius:12px;padding:22px;margin:18px 0}.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px}.kpi{background:#f1f7f4;border-radius:8px;padding:16px}.kpi b{font-size:27px;display:block;color:#096c56}.kpi span{color:#527078}label{font-weight:650}select,input{font:inherit;padding:10px;border:1px solid #a4bdc2;border-radius:6px;max-width:100%;background:white}select{width:100%;margin:8px 0 16px}a{color:#006e63}header a{color:#9ee5ca}.scroll{overflow-x:auto}table{width:100%;border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums}td,th{padding:10px;text-align:left;border-bottom:1px solid #dfE7e8;white-space:nowrap}th{color:#527078;background:#f5f8f9}td:first-child,th:first-child{white-space:normal;min-width:150px}.muted{color:#5c737a;font-size:13px}.columns{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px}.columns .panel{margin:0}img{max-width:100%;height:auto}.chip{font-size:12px;background:#e2f2eb;padding:3px 7px;border-radius:4px}.range{height:10px;background:#edb765;display:inline-block;min-width:1px}.small{font-size:13px}#exampleTable td:nth-child(4){white-space:normal;max-width:340px;min-width:240px}#exampleTable td:nth-child(2){white-space:normal;max-width:260px;min-width:180px;overflow-wrap:anywhere}button{font:inherit;background:#0c705b;color:white;border:0;border-radius:6px;padding:8px 14px;cursor:pointer}details{margin:12px 0}summary{cursor:pointer;font-weight:650}footer{padding:20px;color:#5c737a}@media(max-width:700px){main{padding:12px}.panel{padding:16px}.grid{grid-template-columns:1fr 1fr}.columns{grid-template-columns:1fr}header{padding:24px 18px}.kpi b{font-size:23px}td,th{padding:9px 7px}}
</style>
<header><small>COURTSIDE / RESEARCH NOTE 01</small><h1>When the models disagree</h1><p>Measure uncertainty on the same event, with the same pregame information. Test whether disagreement identifies forecast error.</p><span class="chip" style="color:#143139">Research only · archived observations</span> <a href="findings.md">Findings</a> · <a href="methodology.md">Methodology</a> · <a href="results.json">Full results</a></header>
<main>
<div class="notice"><b>No production changes. No consensus probability.</b> Agreement does not establish correctness; the lowest estimate is not automatically best. The 2025–26 historical benchmark has already been inspected. Prospective results are too limited for a warning policy.</div>
<section class="panel"><h2>Choose a comparable cohort</h2><label for="cohort">Individual milestones and complete-ticket probabilities are kept separate</label><select id="cohort"></select><div class="grid" id="kpis"></div><p id="cohortNote" class="muted"></p></section>
<section class="panel"><h2>Same-event model comparison</h2><p class="muted">Lower Brier and log loss are better. ECE uses fixed 10% bins. Every model in this table is scored on the identical cohort.</p><div class="scroll" id="scores"></div><details><summary>Paired uncertainty</summary><p class="muted">Candidate minus baseline. Negative favors the candidate. Strict components retain shared players, games and dates. Temporal sensitivities are approximate, conditional on frozen fits; no selection or multiple-testing correction.</p><div class="scroll" id="paired"></div></details><details><summary>Pairwise prediction differences</summary><div class="scroll" id="pairs"></div></details></section>
<section class="panel"><h2>Does disagreement identify higher error?</h2><p class="muted">Fixed research bins, chosen without tuning to outcomes. High means at least 10 percentage points; low means below 5. The raw comparison may reflect different baseline probabilities, categories and roles.</p><div class="scroll" id="bins"></div><p id="contrast"></p><p id="adjusted" class="muted"></p><details><summary>Calibration by model</summary><div class="scroll" id="calibration"></div></details></section>
<div class="columns"><section class="panel"><h2>Role and evidence associations</h2><p class="muted">Only metadata saved before the event. Unknown is not treated as stable.</p><div class="scroll" id="roles"></div></section><section class="panel"><h2>Coverage comes first</h2><div id="coverage"></div><p class="muted">Historical H is a deterministic application of the unchanged frozen support-first policy to saved scores. On the common four-model population H equals B. Identical values are not independent confirmation.</p><p class="muted">Minutes uncertainty means a prediction distribution for playing time, not a confidence interval for milestone success. No current injury information was backfilled.</p></section></div>
<section class="panel"><h2>Archived disagreement examples</h2><p class="muted">Largest ranges in saved snapshots, including pending/unsupported coverage where shown. These are historical diagnostics, not recommended bets. Player IDs remain visible for exact identity.</p><label for="examples">Archive</label><select id="examples"></select><label for="search">Filter by player, game, category or date</label><input id="search" placeholder="Player, game ID, PTS…"><div class="scroll" id="exampleTable"></div></section>
<section class="panel"><h2>Historical diagnostic figures</h2><img src="disagreement-error.png" alt="Brier score by disagreement range and statistical category"><img src="calibration.png" alt="Calibration of saved individual models on identical historical cohorts"></section>
<section class="panel"><h2>Warning policy: defer</h2><p>There is not enough independent prospective evidence to claim that a disagreement flag reliably identifies risk. No warning, exclusion, new forecast or probability adjustment is activated.</p><p>A future study could pre-register a 10 pp range plus a 5 pp downside difference across distinct model families, then validate within category, baseline-probability and role groups. The suggested evidence floors and approval steps are in <a href="warning-policy.md">the proposed protocol</a>; they are not validated thresholds.</p><p><a href="inventory.md">Comparable-model inventory</a> · <a href="data-quality.md">Cutoff and coverage audit</a> · <a href="reproducibility.md">Reproduce</a> · <a href="test-results.json">Tests</a> · <a href="preservation.json">Preservation</a></p></section>
<footer>Computed on Black-Box. Production hoxbox data read only through a verified off-host backup. No deployment, service restart, model training or shadow activation.</footer></main>
<script id="data" type="application/json">__DATA__</script><script>
const D=JSON.parse(document.getElementById('data').textContent),$=id=>document.getElementById(id),esc=v=>String(v??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),fmt=(v,d=4)=>v==null?'—':Number(v).toFixed(d),pct=v=>v==null?'—':(v*100).toFixed(1)+'%',pp=v=>v==null?'—':(v*100).toFixed(2)+' pp',label=m=>D.labels[m]||m;
const table=(headers,rows)=>'<table><thead><tr>'+headers.map(h=>'<th>'+esc(h)+'</th>').join('')+'</tr></thead><tbody>'+rows.map(r=>'<tr>'+r.map(c=>'<td>'+esc(c)+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
Object.keys(D.cohorts).forEach(k=>$('cohort').add(new Option(k,k)));Object.keys(D.examples).forEach(k=>$('examples').add(new Option(k,k)));
function interval(v){return !v||v.lower==null?'Withheld (insufficient groups)':fmt(v.lower)+' to '+fmt(v.upper)}
function render(){const c=D.cohorts[$('cohort').value];$('kpis').innerHTML=[[c.n,'Graded events'],[c.dates,'Game dates'],[c.overlapComponents,'Strict overlap components'],[pp(c.meanRange),'Mean model range']].map(([v,t])=>'<div class="kpi"><b>'+esc(v)+'</b><span>'+esc(t)+'</span></div>').join('');$('cohortNote').textContent=`${c.games} games · ${c.players} players · Baseline: ${label(c.baseline)}. This cohort has ${c.models.length} supported predictions per event; these are correlated models, not independent votes.`;
$('scores').innerHTML=table(['Model','N','Mean prediction','Observed','Brier','Log loss','ECE'],Object.entries(c.scores).map(([m,s])=>[label(m),s.n,pct(s.predicted),pct(s.observed),fmt(s.brier),fmt(s.logLoss),pct(s.ece)]));
let paired=[];Object.entries(c.paired).forEach(([m,p])=>['brier','logLoss'].forEach(k=>paired.push([label(m),k,fmt(p[k].strict.difference),interval(p[k].strict),interval(p[k]['2WeekSensitivity']),interval(p[k]['4WeekSensitivity'])])));$('paired').innerHTML=table(['Candidate','Loss','Difference','Strict 95% interval','2-week sensitivity','4-week sensitivity'],paired);
$('pairs').innerHTML=table(['Model pair','Mean absolute','Maximum absolute','Mean relative to left'],Object.entries(c.pairwiseDifferences).map(([k,v])=>[k.split(' / ').map(label).join(' / '),pp(v.meanAbsolute),pp(v.maximumAbsolute),pct(v.meanRelativeToLeft)]));
$('bins').innerHTML=table(['Disagreement','N','Bayesian/independence prediction','Observed','Baseline Brier','Baseline log loss'],c.bins.map(b=>{const s=b.scores[c.baseline];return[(b.from*100).toFixed(0)+'–'+(b.to*100).toFixed(0)+' pp',b.n,pct(s.predicted),pct(s.observed),fmt(s.brier),fmt(s.logLoss)]}));
const b=c.highVsLow.brier;$('contrast').textContent=`High minus low baseline Brier: ${fmt(b.strict.difference)}. Strict 95% interval: ${interval(b.strict)}. High n=${b.strict.highN}; low n=${b.strict.lowN}.`;$('adjusted').textContent=`Descriptive baseline/category-adjusted difference: ${fmt(c.compositionAdjustedContrast.differences.brier)} (${c.compositionAdjustedContrast.strata.length} supported strata). No causal interpretation. Selecting the lowest probability gives Brier ${fmt(c.minimumDiagnostic.scores.brier)} versus baseline ${fmt(c.scores[c.baseline].brier)}; this does not establish that pessimism is better.`;
let calibration=[];Object.entries(c.scores).forEach(([m,s])=>s.calibration.filter(b=>b.n).forEach(b=>calibration.push([label(m),pct(b.from)+'–'+pct(b.to),b.n,pct(b.predicted),pct(b.observed)])));$('calibration').innerHTML=table(['Model','Prediction bin','N','Predicted','Observed'],calibration);
let roles=[];Object.entries(c.associations).forEach(([flag,gs])=>{['True','False'].forEach(v=>roles.push([flag,v,gs[v].n,pp(gs[v].meanRange),pct(gs[v].highDisagreementFraction)]));if(gs.unknown)roles.push([flag,'Unknown',gs.unknown,'—','—'])});$('roles').innerHTML=table(['Saved indicator','Flagged','N','Mean range','10+ pp'],roles);
$('coverage').innerHTML=Object.entries(D.prospective).map(([kind,v])=>'<h3>Prospective '+esc(kind)+'</h3><p>'+esc(v.coverage.events)+' eligible archived events; '+esc(v.coverage.complete)+' with all required predictions; '+esc(v.pendingOrUngradable)+' pending or ungradable.</p>'+table(['Model','Supported events'],Object.entries(v.coverage.perModel).map(([m,n])=>[label(m),n]))).join('');}
function renderExamples(){const key=$('examples').value,q=$('search').value.toLowerCase(),rs=D.examples[key].filter(r=>JSON.stringify([r.name,r.players,r.games,r.category,r.date]).toLowerCase().includes(q));$('exampleTable').innerHTML=table(['Event','Date / cutoff','Range','Saved probabilities','Outcome / support'],rs.map(r=>[r.unit==='individual'?`${r.name||r.players.join(', ')} · ${r.threshold}+ ${r.category} · ${r.games.join(', ')}`:`${r.legCount} legs · ${r.games.join(', ')} · ${r.id.slice(0,12)}`,r.date+' / '+r.cutoff,pp(r.disagreement.range),Object.entries(r.models).filter(([m])=>m!=='calibration').map(([m,p])=>label(m)+': '+pct(p)).join('; '),(r.outcome==null?'Pending / ungradable':r.outcome?'Hit':'Miss')+' · '+r.disagreement.availableModels+' models']));}
$('cohort').addEventListener('change',render);$('examples').addEventListener('change',renderExamples);$('search').addEventListener('input',renderExamples);render();renderExamples();
</script></html>'''
    (output/'report.html').write_text(page.replace('__DATA__',data))
    # External files contain the full tables and machine-readable uncertainty.
    (output/'dashboard-data.json').write_text(json.dumps(payload,sort_keys=True,indent=2,allow_nan=False)+'\n')


if __name__=='__main__':
    import sys
    build(Path(sys.argv[1]))
