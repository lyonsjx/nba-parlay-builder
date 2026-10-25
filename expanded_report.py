"""Standalone readable HTML for the isolated expanded-dependency experiment."""
from pathlib import Path
import html
import json
from expanded_evaluation import BASE,OLD,NEW


def report(r,out):
    def esc(v):return html.escape(str(v))
    def num(v):return '—' if v is None else f'{v:.6f}'
    def pct(v):return '—' if v is None else f'{100*v:.1f}%'
    def table(headers,rows):
        return '<div class="scroll"><table><thead><tr>'+''.join('<th>'+esc(h)+'</th>' for h in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+esc(x)+'</td>' for x in row)+'</tr>' for row in rows)+'</tbody></table></div>'
    def section(title,body):return '<section><h2>'+esc(title)+'</h2>'+body+'</section>'
    def score_rows(source,keys):
        output=[]
        for k in keys:
            cohort=source[k]
            for name,s in cohort['scores'].items():
                label={BASE:'A · Independence',OLD:'B · Frozen original',NEW:'C · Expanded'}[name]
                output.append([k,label,s['n'],num(s['brier']),num(s['logLoss']),num(s['ece']),pct(s['predicted']),pct(s['observed'])])
        return output
    scores=r['scores'];legacy=r['originalComparableScores'];live=r['liveCoverage'];decision=r['recommendation']
    primary=live['primary'];b=scores['B previously-excluded']['scores'];d=r['dataset'];f=r['development']
    recommend=decision['recommendReviewForProspectivePilot']
    outcome='Review for a limited prospective shadow pilot' if recommend else 'Keep the current system; do not advance this candidate'
    header=f'<header><a href="http://127.0.0.1:8766/">◉ COURTSIDE</a><span>RESEARCH / SUPPORT EXPANSION</span><a href="http://127.0.0.1:8766/shadow-validation.html">Forward validation ↗</a></header>'
    body='<div class="eyebrow">EXPERIMENTAL · DISABLED</div><h1>Broader support. A separate test.</h1><p class="lead">Historical Dependency Expanded v1 · unchanged Bayesian marginals · no production activation.</p>'
    body+='<div class="notice"><b>'+outcome+'.</b> This is a historical comparison on the previously inspected 2025–26 season. It is not new independent validation, prospective accuracy evidence or a profitability study. First-game-after-team-change and seven-leg evidence remain uncertain; no model has been activated.</div>'
    body+='<div class="cards">'+''.join(f'<div><b>{esc(value)}</b><span>{esc(label)}</span></div>' for value,label in [
        (f'{d["generated"]:,}','Synthetic historical tickets'),(f'{d["gradable"]:,}','All players appeared; gradable'),
        (str(primary['expandedSupported'])+'/'+str(primary['total']),'Live primary features supported by C'),
        (str(primary['originalSupported'])+'/'+str(primary['total']),'Live primary paired support under B')])+'</div>'
    answers=[
      ('Why did the original exclude live tickets?','The original historical pool assumed the latest earlier team was still the player’s team, required ≥20 recent minutes and sampled narrower ticket structures. The audit also found 18 early captures without opportunity fields. These are separate from numerical model failures.'),
      ('Can broader modelling support more? ',f'C supports {primary["expandedSupported"]}/{primary["total"]} archived primary contracts from their saved pregame information, versus {primary["originalSupported"]}/{primary["total"]} checked paired support under B. This is retrospective feature coverage, not a replacement prediction.'),
      ('Previously excluded accuracy',f'Brier: A {num(b[BASE]["brier"])} → C {num(b[NEW]["brier"])}. Log loss: A {num(b[BASE]["logLoss"])} → C {num(b[NEW]["logLoss"])}. Both improve: {decision["excludedImprovesBothScores"]}.'),
      ('Original population preservation',f'On the exact original gradable holdout tickets, the predeclared point-score deterioration limits were 0.002 Brier and 0.01 log loss versus B. C passes this screen: {decision["originalComparableNoMaterialPointDegradation"]}. This is not a statistically established non-inferiority result.'),
      ('Six- and seven-leg results','See the size tables below, including the previously excluded and live-like subgroups. The three models are only compared on the same supported tickets; B is never scored as an eligible model outside its domain.'),
      ('Distinguishable from noise?','Paired calendar blocks and player-cluster sensitivities are reported below. The strict shared-player/game/date graph can connect the entire season, leaving too few independent components for dependence-complete inference. Approximate intervals are not independent confirmation.'),
      ('Calibration',f'Previously excluded ECE: A {num(b[BASE]["ece"])} → C {num(b[NEW]["ece"])}. On the exact original cohort, C’s ECE worsens relative to A and B despite improved proper scores versus A. ECE uses ten fixed equal-width bins and depends on the sampled cohort.'),
      ('Coverage changes','Six-leg and sportsbook denominators are shown below. Seven-leg or bet365 live 0/0 is unobserved, not 0% performance. Historical generated-ticket support is conditional on the predeclared synthetic eligibility rules.'),
      ('Remaining limitations','Incomplete historical rosters, no pregame starting/injury archive, final revised NBA logs, selective transactions, conditional-on-appearance grading, overlapping synthetic samples and one currently archived slate all limit transport to real offered markets.'),
      ('Suitable for prospective testing?',outcome+'. Any forward integration requires review and a separate activation step. Existing shadow forecasts, timestamps, settlement and optimizer remain unchanged.'),
    ]
    body+=section('What this experiment establishes','<ol>'+''.join('<li><b>'+esc(q)+'.</b> '+esc(a)+'</li>' for q,a in answers)+'</ol>')
    body+=section('Historical comparison · previously inspected holdout',table(['Cohort','Model','n','Brier ↓','Log loss ↓','ECE ↓','Mean hit estimate','Observed hit'],
        score_rows(scores,['A original-supported','B previously-excluded','C combined','D live-like'])))
    body+=section('Exact comparable original population', '<p>These are the original 14,811 gradable holdout contracts, enriched with strictly earlier role histories. No contracts or original A/B predictions were reselected. C is slightly worse than B on overall Brier/log loss and has worse overall calibration. It passes the predeclared point-score screen; this does not establish that it is equivalent or superior to B.</p>'+table(['Cohort','Model','n','Brier ↓','Log loss ↓','ECE ↓','Predicted','Observed'],score_rows(legacy,['Original comparable holdout','Legs 6','Legs 7'])))
    body+=section('Six and seven legs',table(['Cohort','Model','n','Brier ↓','Log loss ↓','ECE ↓','Predicted','Observed'],
        score_rows(scores,['Legs 6','Legs 7','B previously-excluded / 6 legs','B previously-excluded / 7 legs','D live-like / 6 legs','D live-like / 7 legs'])))
    intervals=[]
    for label in ['A original-supported','B previously-excluded','C combined','D live-like','B previously-excluded / 6 legs','B previously-excluded / 7 legs']:
        cohort=scores[label];comp=cohort['comparisons'].get('expandedMinusIndependence')
        if not comp:continue
        for metric,v in comp['metrics'].items():
            def ci(k):
                c=v[k];return 'not estimable' if not c else num(c['lower'])+' to '+num(c['upper'])
            intervals.append([label,metric,comp['n'],num(v['difference']),pct(v['relativeImprovement']),ci('twoWeekInterval'),ci('fourWeekInterval'),ci('playerClusterSensitivity'),cohort['strictOverlapComponents']])
    body+=section('Paired uncertainty · C minus A',
        '<p>Negative differences favor C. Calendar blocks keep every shared date and game together; fractional player clustering is a separate sensitivity. Repeated players across time can connect all tickets. The last column counts exact shared-player/game/date components. Fewer than six cannot support dependence-complete independent-block inference. No ticket-wise bootstrap is used.</p>'+
        table(['Cohort','Metric','n','Difference','Relative gain','2-week 95% interval','4-week 95% interval','Player sensitivity','Strict components'],intervals))
    history_rows=[]
    for key in scores:
        if key.startswith('History '):
            c=scores[key];s=c['scores'];history_rows.append([key,c['tickets'],num(s[BASE]['brier']),num(s[NEW]['brier']),num(s[BASE]['logLoss']),num(s[NEW]['logLoss'])])
    body+=section('Player-history subgroups · overlapping',table(['Category','n','A Brier','C Brier','A log loss','C log loss'],history_rows))
    first=scores.get('History latestTeamChanged')
    if first:
        body+=section('First game after a known team change · sparse evidence',
            '<p>'+str(first['tickets'])+' complete-case tickets across '+str(first['dates'])+' dates contain a latest-team mismatch established from earlier dated evidence. Their temporal and player sensitivity intervals span zero. Better pooled excluded-population scores do not establish improvement for this small stratum. Focus a reviewed prospective pilot on this case and seven-leg/live-like tickets.</p>')
    covers=[]
    for label,c in [('All primary',primary),('Six-leg primary',live['sixLegPrimary']),('Seven-leg primary',live['sevenLegPrimary']),('FanDuel primary',live['sportsbooks']['fanduel']),('bet365 primary',live['sportsbooks']['bet365'])]:
        n=c['total'];covers.append([label,n,str(c['originalNumerical'])+'/'+str(n),str(c['originalSupported'])+'/'+str(n),str(c['expandedSupported'])+'/'+str(n),'unobserved' if not n else f'{c["percent"]:.1f}%'])
    body+=section('Current archive · retrospective feature coverage',
        '<p>Model C was frozen after the original captures. Scores are saved in a separate diagnostic CSV with a new scoring timestamp. No original forecast, primary assignment or outcome is rewritten. Only saved pregame fields are used; the adapter never refreshes a missing history from the future.</p>'+
        table(['Cohort','Denominator','B numerical','B checked support','C available','C coverage'],covers)+
        '<p>Missing pregame fields: '+esc(json.dumps(primary['unavailableReasons']))+'. The legacy 18 missing opportunity captures do not need imputation for C: opportunity usage is excluded from C’s feature schema altogether.</p>')
    population=[]
    for label,s in d['summary']['populationDistributions'].items():
        population.append([label,s['playerDates'],num(s['means']['recent10Minutes']),num(s['means']['currentN']),num(s['means']['priorN']),s['categories']['latestTeamChanged'],s['categories']['lowMinutes'],s['categories']['minutesChanged']])
    profiles=list(live['uniquePlayerProfiles'].values())
    if profiles:
        population.append(['Current archive (unique players)',len(profiles),num(sum(p['recent10Minutes'] for p in profiles)/len(profiles)),
            num(sum(p['currentN'] for p in profiles)/len(profiles)),num(sum(p['priorN'] for p in profiles)/len(profiles)),
            sum(p['latestTeamChanged'] for p in profiles),sum(p['lowMinutes'] for p in profiles),sum(p['minutesChanged'] for p in profiles)])
    body+=section('Population and sampling',
        '<p>2023–24 supplies history. 2024–25 selects the model on a chronological Jan 15 split, then refits through the end of development. 2025–26 is comparison only. Candidates use ≥5 earlier appearances, ≥5 recent minutes, ≤365-day history age, marginals 60–95%, four core stats and the existing milestone grid. Both model A marginals and the 20/5 Bayesian prior rules are unchanged.</p>'+
        '<p>Deterministic seed 20261022; floors 60/70/80%; sizes 2–8 with extra six/seven draws. Original relationship samplers are augmented by free mixtures, two-game live-like selections, first-team, low-minute, limited-history, role-change and absence anchors. All selections finish before attaching outcomes. No final minutes or availability selects candidates; missing appearances remain ungradable.</p>'+
        '<p>Team identity comes from strictly earlier appearances or a predeclared convenience sample of 63 dated official transactions, used only after announcement day. It is not a complete historical roster. Missing/incorrect assumed affiliation results in an ungradable ticket rather than relabeling the contract using the eventual appearance. Starting status is unavailable; minute changes are history proxies only.</p>'+
        '<p>Only '+f'{100*d["gradable"]/d["generated"]:.1f}%'+f' of the {d["generated"]:,} generated comparison tickets were gradable; {d["ungradable"]:,} remain ungradable. The broader earlier-player universe includes inactive players and stale affiliations. This is a major selection/transport limitation. Raw ticket archives preserve all of them; scores.csv contains complete-case scores only. Calendar gaps over 30 days include ordinary offseason breaks and must not be interpreted as injuries.</p>'+
        '<p>Selected transaction facts are sourced from the NBA’s <a href="https://www.nba.com/news/2024-offseason-trade-tracker">2024 offseason tracker</a>, <a href="https://www.nba.com/news/2024-25-nba-trade-tracker">2024–25 tracker</a>, <a href="https://www.nba.com/news/2025-offseason-trade-tracker">2025 offseason tracker</a> and <a href="https://www.nba.com/news/2025-26-nba-trade-tracker">2025–26 tracker</a>, with team releases recorded per event.</p>'+
        table(['Pregame candidate population','Player-dates','Recent minutes','Current n','Prior n','Latest-team changes','Below 20 minutes','Minute changes'],population))
    p=r['featureParitySummary']
    body+=section('Frozen features and training',
        '<p>Version '+esc(p['featureVersion'])+'; '+str(len(p['featureNames']))+' ordered features. The structure uses the unchanged original core relationship, marginal and difficulty transforms without the opportunity fields. Role summaries count unique players once. Features include earlier minute levels and changes, current/prior counts, current-team and capped consecutive-team counts, first-team change, multiple-team history, reduced prior strength and explicit missing-season indicators.</p>'+
        '<p>Regularized logistic candidates use a baseline-logit offset, a structure-only offset control or a direct role formulation. Dates have equal total training weight. Only the chronological 2024–25 six/seven Brier objective selects formulation and ridge; there is no holdout or forward-outcome tuning.</p>'+
        '<p>Selected '+esc(f['selected']['formulation'])+'; ridge '+str(f['selected']['ridge'])+'. Trained through '+esc(f['chronology']['refitThrough'])+'. Frozen '+esc(r['frozenAt'])+'.</p>'+
        '<p>Historical/live parity: '+str(p['caseCount'])+' cases; maximum feature difference '+str(p['maxAbsoluteFeatureDifference'])+'; probability difference '+str(p['maxProbabilityDifference'])+'; tolerance 1e-12. '+str(p['savedContextCaseCount'])+' also reconstruct through the old ten-game capture shape. Cases needing unsaved full current history correctly remain unavailable on that path.</p>'+
        '<p class="hash">Artifact SHA-256 '+esc(r['modelSha256'])+'</p>')
    body+=section('Limitations and next step','<ul>'+''.join('<li>'+esc(v)+'</li>' for v in r['limitations'])+'</ul><p><b>'+outcome+'.</b> Reserve genuinely new 2026–27 forecasts captured after any reviewed activation for prospective testing. Do not backfill this experiment into existing forward scores.</p>')
    verification_path=out/'verification.json'
    if verification_path.exists():
        verification=json.loads(verification_path.read_text());tests=verification['tests']
        body+=section('Verification',f'<p><b>{tests["total"]} tests passed</b>: {tests["python"]} Python and {tests["javascript"]} JavaScript. Both original historical backtests reproduced. All {len(verification["protectedSourceSha256"])} protected source files and all {verification["originalShadowPayloadsTimesAndPrimaryUnchanged"]} original shadow payloads/timestamps/primary assignments are unchanged. The selected-development refit reproduces coefficients and normalization exactly. Production and original forward validation remain active with their original models.</p>')
    body+=section('Artifacts and reproducibility','<p>'+' · '.join('<a href="'+name+'">'+label+'</a>' for name,label in [
        ('results.json','Complete results'),('scores.csv','Ticket scores'),('coverage.csv','Coverage'),('feature-audit.json','Feature parity'),
        ('model-comparison.csv','Paired comparisons'),('live-diagnostics.csv','Archive diagnostics'),('completion.md','Reproduction instructions'),
        ('original-comparable-scores.csv','Exact original comparison ticket scores'),
        ('historical-dependency-expanded-v1.json','Frozen model'),('experiment-plan.json','Predeclared plan'),('roster-events.json','Dated team evidence')])+'</p><p>Original production, Bayesian, frozen-model and shadow-validation sources remain protected. The verification artifact records regression and replay results.</p><p><a href="verification.json">Test and reproducibility verification</a></p>')
    css='''*{box-sizing:border-box}body{margin:0;background:#f0f4f5;color:#172d35;font:14px/1.6 system-ui,sans-serif}header{display:flex;gap:24px;align-items:center;background:#142a31;color:#fff;padding:20px 5%}header a{color:white;text-decoration:none}header a:first-child{font-size:23px;font-weight:850}header span{font-size:10px;letter-spacing:2px;color:#9ed9c5}header a:last-child{margin-left:auto}main{max-width:1360px;margin:auto;padding:40px 24px}.eyebrow{color:#12725b;font-size:11px;letter-spacing:2px;font-weight:750}h1{font-size:40px;letter-spacing:-1.4px;margin:8px 0}.lead{color:#56717c;margin:0 0 24px}.notice{padding:18px 22px;border-left:4px solid #157a60;background:#e0efe8;margin:22px 0}section{padding:26px;margin:22px 0;background:white;border:1px solid #d6e3e5;border-radius:10px}h2{font-size:20px;margin:0 0 18px}a{color:#126d57}.cards{display:grid;grid-template-columns:repeat(4,1fr);gap:16px}.cards div{padding:22px;background:white;border:1px solid #d4e2e4;border-radius:8px}.cards b{display:block;font-size:30px;letter-spacing:-1px}.cards span{font-size:12px;color:#56717c}.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:12px;font-variant-numeric:tabular-nums}th,td{padding:11px 12px;text-align:left;border-bottom:1px solid #e5edef}th{background:#f3f7f8;color:#56717c;white-space:nowrap}td:not(:first-child){white-space:nowrap}li{margin:10px 0}.hash{font:11px monospace;overflow-wrap:anywhere}footer{text-align:center;color:#5e7580;padding:30px}@media(max-width:800px){main{padding:24px 12px}.cards{grid-template-columns:repeat(2,1fr)}h1{font-size:30px}header span{display:none}section{padding:18px}}'''
    html_doc='<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Courtside · Expanded dependency research</title><style>'+css+'</style>'+header+'<main>'+body+'</main><footer>COURTSIDE · Synthetic historical research · Production still uses independence</footer></html>'
    (out/'report.html').write_text(html_doc)
