const $=id=>document.getElementById(id),esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const num=(v,n=4)=>v==null?'—':Number(v).toFixed(n),pct=v=>v==null?'—':num(100*v,1)+'%',cash=v=>new Intl.NumberFormat('en-CA',{style:'currency',currency:'CAD'}).format(v);
let report=null;
function intervalText(ci){return ci.lower==null?`Insufficient independent sample: ${ci.blocks} merged two-week blocks; need ≥6 blocks and ≥30 tickets.`:`Dependency − independence: ${num(ci.difference,5)} (95% grouped interval ${num(ci.lower,5)} to ${num(ci.upper,5)}). ${ci.blocks} merged blocks.`;}
function comparison(){
 const c=report.comparison[$('cohort').value]||report.comparison.Overall;
 $('sample-note').textContent=`${c.tickets} paired primary tickets · ${c.games} distinct games · ${c.dates} dates · ${c.successes} wins. `+(c.brierDifference.lower==null?'Insufficient independent evidence.':'Descriptive comparison; no automatic superiority conclusion.');
 $('comparison').innerHTML=[['Brier score',num(c.independence.brier),num(c.dependency.brier)],['Log loss',num(c.independence.logLoss),num(c.dependency.logLoss)],['Mean predicted hit',pct(c.independence.predicted),pct(c.dependency.predicted)],['Actual hit rate',pct(c.independence.observed),pct(c.dependency.observed)],['Tickets',c.tickets,c.tickets]].map(r=>'<tr>'+r.map(x=>`<td>${esc(x)}</td>`).join('')+'</tr>').join('');
 $('interval').textContent=intervalText(c.brierDifference)+' Log loss: '+intervalText(c.logLossDifference);
 const table=[];for(const [name,s] of [['Independence',c.independence],['Dependency',c.dependency]])for(const bin of s.calibration)if(bin.n)table.push(`<tr><td>${pct(bin.from)}–${pct(bin.to)}</td><td>${name}</td><td>${bin.n}</td><td>${pct(bin.predicted)}</td><td>${pct(bin.observed)}</td></tr>`);
 $('calibration').innerHTML=table.join('')||'<tr><td colspan="5">No settled paired forecasts yet.</td></tr>';
 const dots=(s,color)=>s.calibration.filter(b=>b.n).map(b=>`<circle cx="${45+320*b.predicted}" cy="${350-300*b.observed}" r="5" fill="${color}"><title>n=${b.n}; predicted ${pct(b.predicted)}; observed ${pct(b.observed)}</title></circle>`).join('');
 $('chart').innerHTML=`<svg viewBox="0 0 400 405" role="img" aria-label="Calibration of paired ticket probabilities"><path d="M45 50V350H365" fill="none" stroke="#9eb5bd"/><path d="M45 350L365 50" stroke="#bacbcf" stroke-dasharray="5 5"/>${[0,.25,.5,.75,1].map(n=>`<text x="${45+320*n}" y="370" text-anchor="middle" font-size="10" fill="#58717b">${100*n}%</text><text x="36" y="${354-300*n}" text-anchor="end" font-size="10" fill="#58717b">${100*n}%</text>`).join('')}<text x="205" y="395" text-anchor="middle" font-size="12">Predicted hit probability</text><text x="45" y="22" font-size="11" fill="#126d57">● Independence</text><text x="205" y="22" font-size="11" fill="#ce702a">● Dependency</text>${dots(c.independence,'#126d57')}${dots(c.dependency,'#ce702a')}</svg>`;
}
function render(data){
 renderRecommendationAudit(data.recommendationAudit);
 renderExactComparison(data.exactOptimizer);
 report=data;const old=$('cohort').value;$('cohort').innerHTML=Object.entries(data.comparison).map(([k,v])=>`<option value="${esc(k)}">${esc(k)} · ${v.tickets}</option>`).join('');if(data.comparison[old])$('cohort').value=old;
 $('collection').innerHTML=Object.entries({Snapshots:data.collection.total,'Eligible pregame':data.collection.eligible,'Primary tickets':data.collection.primary,'Pending / awaiting':data.collection.pending,'Settled wins / losses':data.collection.settled,Ungradable:data.collection.ungradable,'Distinct games':data.collection.games,'Slate dates':data.collection.dates,'Collection days':data.collection.days,'Paired settled':data.collection.paired}).map(([label,value])=>`<div class="stat"><strong>${value}</strong><span>${label}</span></div>`).join('');
 const service=data.settlementService;$('service').textContent=`Settlement ${service.running?'checking now':'ready'} · last pass ${service.lastFinishedAt?new Date(service.lastFinishedAt).toLocaleString():'awaiting first pass'}.`+(service.error?' Warning: '+service.error:'')+(data.modelIntegrityError?' Model integrity warning: '+data.modelIntegrityError:'');
 const coverage=data.dependencyCoverage,snap=coverage.snapshots;
 const fraction=r=>`${r.numerator}/${r.denominator} (${r.percent==null?'no observations':num(r.percent,1)+'%'})`;
 $('dependency-coverage').innerHTML=Object.entries({'Eligible pregame snapshots':snap.total,'Numerical predictions available':snap.available,'Predictions unavailable':snap.unavailable,'Recorded out-of-support predictions':snap.recordedOutOfSupport,'Checked support/policy exclusions':snap.checkedOutOfSupport,'Transform failures':snap.featureGenerationFailures,'Model-loading failures':snap.modelLoadingFailures,'Model-evaluation failures':snap.modelEvaluationFailures,'Checked supported snapshots':snap.supported,'Support unverified':snap.supportUnverified,'Awaiting settlement':snap.pendingSettlement}).map(([k,v])=>`<div class="stat"><strong>${v}</strong><span>${esc(k)}</span></div>`).join('');
 $('coverage-summary').textContent=`Snapshot availability ${fraction(snap.availabilityCoverage)}. ${coverage.canonicalTickets.total} distinct canonical tickets. ${coverage.canonicalTickets.unavailableAndOutOfSupportAcrossSnapshots} canonical tickets have both an unavailable capture and an out-of-support later snapshot. ${snap.missingAndSupportReasons} unavailable snapshots also carry known support restrictions. Originally support-approved: ${snap.recordedSupported} snapshots, ${coverage.primary.recordedSupported} primary tickets. Counts at different levels must not be added.`;
 $('coverage-cohorts').innerHTML=[['All primary tickets',coverage.primary],['Six-leg primary tickets',coverage.sixLegPrimary],['Seven-leg primary tickets',coverage.sevenLegPrimary],['FanDuel primary tickets',coverage.sportsbooks.fanduel.primary],['bet365 primary tickets',coverage.sportsbooks.bet365.primary]].map(([name,c])=>`<tr><td>${name}</td><td>${fraction(c.availabilityCoverage)}</td><td>${fraction(c.pairedReadyCoverage)}</td></tr>`).join('');
 const reasonNames={latest_team_changed:'Latest history belongs to another team',recent_minutes_below_20:'Recent minutes below strict 20-minute boundary',structure_outside_historical_sampling_families:'Outside original historical ticket structures',season_opening_date_missing_for_inactivity_check:'Season opening date unavailable for activity check',insufficient_earlier_appearances:'Fewer than ten earlier appearances',marginal_outside_060_095:'Marginal outside 60–95% historical support',history_older_than_240_days:'History older than 240 days',inactive_over_30_in_season_days:'More than 30 inactive in-season days'};
 $('coverage-reasons').innerHTML=Object.entries({...snap.supportReasons,...snap.unverifiedChecks}).map(([k,v])=>`<div><span>${esc(reasonNames[k]||k)}</span><strong>${v}</strong></div>`).join('')||'<p class="muted">No recorded support restrictions.</p>';
 const statusNames={missing_data:'Missing required feature inputs',out_of_support:'Excluded by support · available or withheld',support_unverified:'Support unverified · available or withheld',feature_generation_failure:'Feature reconstruction/transform errors',model_loading_failure:'Frozen model loading/integrity errors',model_evaluation_failure:'Numerical model evaluation errors',validation_policy:'Pregame research policy exclusions',supported:'Available and checked supported'};
 $('coverage-statuses').innerHTML=Object.entries(snap.statuses).map(([k,v])=>`<div><span>${esc(statusNames[k]||k)}</span><strong>${v}</strong></div>`).join('')||'<p class="muted">No eligible snapshots yet.</p>';
 $('sizes').innerHTML=[6,7].map(n=>{const c=data.comparison[n+' legs'];return `<div class="size-card"><h3>${n}-leg tickets</h3><p>${c.tickets} tickets · ${c.games} games · ${c.dates} dates · ${c.successes} wins</p><p>Brier: ${num(c.independence.brier)} / ${num(c.dependency.brier)}<br>Log loss: ${num(c.independence.logLoss)} / ${num(c.dependency.logLoss)}</p><p>${esc(intervalText(c.brierDifference))}</p></div>`;}).join('');
 const labels={unavailable_dependency:'Unavailable dependency predictions · snapshots',out_of_domain_dependency:'Recorded support exclusions · eligible snapshots',unverified_support_dependency:'Unverified support · eligible snapshots',incomplete_scans:'Incomplete market scans',settlement_delays_24h:'Unresolved >24h after all tips',duplicates_suppressed:'Repeated snapshots suppressed',daily_limit_exclusions:'Daily cap exclusions',missing_player_appearance:'Missing player appearances',did_not_appear:'Confirmed DNP',missing_final_statistics:'Missing final statistics',stale_price:'Stale-price exclusions',missing_box_score:'Unavailable box scores',model_evaluation_failed:'Failed model evaluations'};
 const q={missing_player_appearance:0,did_not_appear:0,missing_final_statistics:0,stale_price:0,model_evaluation_failed:0,...data.quality};$('quality').innerHTML=Object.entries(q).map(([k,v])=>`<div><span>${esc(labels[k]||k.replaceAll('_',' '))}</span><strong>${v}</strong></div>`).join('');
 $('quotes').innerHTML=Object.entries({'Actual quote entry events':data.quotes.entryEvents,'Tickets with eligible forward quotes':data.quotes.boundForwardForecasts,'Primary tickets with hypothetical prices only':data.quotes.hypotheticalOnly,'Primary tickets with a boost':data.quotes.boostedForecasts}).map(([k,v])=>`<div class="quote-count"><span>${k}</span><strong>${v}</strong></div>`).join('');
 $('quote-note').textContent=data.quotes.note;
 const values=data.quotes.estimatedValue;const avg=key=>{const rows=values.filter(r=>r[key]!=null);return rows.length?cash(rows.reduce((s,r)=>s+r[key],0)/rows.length):'—';};$('quote-values').textContent=`Mean estimated profit at actual quoted stake: independence ${avg('independenceEstimatedProfit')}; dependency ${avg('dependencyEstimatedProfit')}. ${values.length} quoted ticket snapshots; these are estimates, not realized profits.`;
 $('journal').textContent=`${data.journal.placed} logged wagers · ${data.journal.settled} manually confirmed settlements · ${cash(data.journal.returned)} returned · ${cash(data.journal.profit)} net on that confirmed subset. ${data.journal.unconfirmed??'Unknown'} cash settlements remain unconfirmed. ${data.journal.automaticResultsNotConfirmedByBook||0} automatic calculated results excluded from confirmed returns.`;
 $('recent').innerHTML=data.recent.map(r=>`<tr title="${esc(r.id)}"><td>${esc(new Date(r.at).toLocaleString())}</td><td>${esc(r.book)} · ${r.legs}</td><td>${esc(r.groups.join(', '))}</td><td>${r.eligible?(r.primary?'Primary pregame':'Later pregame snapshot'):'Diagnostic: '+esc(r.reasons.join(', '))}</td><td>${esc(r.state)}</td><td>${esc(r.dependency)}</td></tr>`).join('')||'<tr><td colspan="6">No forecasts yet. Generate combinations in Parlay Lab to start collecting.</td></tr>';
 const c=data.controls;$('controls').textContent=`Additional sample cap ${c.sample}/generation · ${c.daily.toLocaleString()} new forecasts/UTC day · settlement ${c.settlement}s · report cache ${c.evaluation}s · retention ${c.retention?c.retention+' days for nonprimary diagnostics only':'disabled; no automatic deletion'}.`;
 $('limits').innerHTML=data.limitations.map(l=>`<li>${esc(l)}</li>`).join('');comparison();renderPilot(data);renderAutomation(data.automatedResearch);
}
function renderExactComparison(a){
 const section=$('exact-comparison');if(!section)return;section.hidden=!a;if(!a)return;
 $('exact-counts').innerHTML=Object.entries({'Generated captures':a.snapshots,'Primary tickets':a.primary,'Challenger supported':a.supportedPrimary,'Settled paired tickets':a.cohorts.reduce((n,c)=>n+c.pairedSettled,0)}).map(([label,n])=>`<div class="stat"><strong>${n}</strong><span>${esc(label)}</span></div>`).join('');
 $('exact-status').textContent=a.modelError?'Challenger unavailable: '+a.modelError:'Minutes-aware challenger loaded. The current model continues to select tickets. New generated tickets are captured automatically and graded after all games finish.';
 $('exact-cohorts').innerHTML=a.cohorts.map(c=>`<tr><td>${esc(c.cohort.optimizerVersion)}<small>${esc(c.cohort.strategy)} · ${c.cohort.funding==='bonus'?'free bet':'cash'}</small></td><td>${c.primary}</td><td>${c.pairedSettled}</td><td>${c.games} / ${c.dates}</td><td>${num(c.ticketScores.baseline.brier)} / ${num(c.ticketScores.challenger.brier)}</td><td>${num(c.milestoneScores.baseline.brier)} / ${num(c.milestoneScores.challenger.brier)}</td></tr>`).join('')||'<tr><td colspan="6">Awaiting newly generated exact-optimizer tickets. No older tickets are backfilled.</td></tr>';
 $('exact-note').textContent=a.note;
}
function renderRecommendationAudit(a){
 const section=$('recommendation-audit');if(!section)return;
 section.hidden=!a;if(!a)return;
 const m=a.milestones;
 $('audit-counts').innerHTML=Object.entries({'Settled primary tickets':a.gradablePrimary,'Distinct milestones':m.n,'Underlying games':a.games,'Settled slate dates':a.dates.length,'Milestones hit':`${m.hits} / ${m.n}`}).map(([label,value])=>`<div class="stat"><strong>${esc(value)}</strong><span>${esc(label)}</span></div>`).join('');
 $('audit-summary').textContent=m.n?`${a.wins} winning / ${a.losses} losing primary tickets. Distinct milestone estimates averaged ${pct(m.predicted)}; ${pct(m.observed)} actually hit. ${a.settledSnapshots} settled snapshots include repeated observations. The ${m.n} milestones involve ${a.playerGames} player-games and are still correlated.`:'No complete settled primary tickets yet. Pending, DNP, and missing results are not scored as losses.';
 const rows=values=>values.map(v=>`<tr><td>${esc(v.gameLabel||v.metric||v.book)}</td><td>${v.hits} / ${v.n}</td><td>${pct(v.predicted)}</td><td>${pct(v.observed)}</td></tr>`).join('')||'<tr><td colspan="4">No settled observations.</td></tr>';
 $('audit-games').innerHTML=rows(a.byGame);$('audit-metrics').innerHTML=rows(a.byMetric);$('audit-books').innerHTML=rows(a.byBook);
 $('audit-misses').innerHTML=a.dominantMisses.slice(0,12).map(v=>`<tr><td>${esc(v.name)} <strong>${v.threshold}+ ${esc(v.metric==='FG3M'?'3PM':v.metric)}</strong><small>${esc(v.gameLabel)}</small></td><td>${v.actual}</td><td>${pct(v.probability)}</td><td>${v.primaryTicketsAffected} / ${a.gradablePrimary}</td><td>${v.effectiveGames==null?'—':esc(v.effectiveGames)}</td></tr>`).join('')||'<tr><td colspan="5">No failed milestones in settled primary tickets.</td></tr>';
 $('audit-calibration').innerHTML=a.calibration.filter(v=>v.n).map(v=>`<tr><td>${pct(v.from)}–${pct(v.to)}</td><td>${v.n}</td><td>${pct(v.predicted)}</td><td>${pct(v.observed)}</td></tr>`).join('')||'<tr><td colspan="4">No settled observations.</td></tr>';
 $('audit-engines').innerHTML=a.engines.map(v=>`<tr><td>${esc(v.engine)}</td><td>${esc(v.origin)}</td><td>${v.tickets}</td><td>${v.wins}</td></tr>`).join('')||'<tr><td colspan="4">No settled captures.</td></tr>';
 $('audit-history').textContent=`${a.primaryTicketsWithUnder10EffectiveGames} settled primary tickets contain a leg with fewer than 10 effective appearances. This describes their original capture policy; it does not apply the newer interactive optimizer retrospectively. Results from an older sampler do not evaluate the current exact optimizer.`;
 $('audit-grading').textContent=a.gradingIssues.length?`${a.gradingIssues.length} primary tickets have inconsistent or incomplete stored grades and are excluded above. ${a.gradingIssues.map(v=>v.forecastId+': '+v.reason).join('; ')}`:'Stored final totals, leg grades, and ticket outcomes agree for all settled primary tickets. This is an archive consistency check, not an independent source verification.';
 $('audit-note').textContent=a.interpretation;
}
async function load(){
 $('refresh').disabled=true;
 try{const response=await fetch('/api/shadow/report',{signal:AbortSignal.timeout(30000)}),data=await response.json();if(!response.ok)throw new Error(data.error);render(data);$('status').textContent='Report generated '+new Date(data.generatedAt).toLocaleString()+'. Refreshes automatically.';$('status').classList.remove('error');}
 catch(error){$('status').textContent='Research report unavailable: '+error.message;$('status').classList.add('error');}
 finally{$('refresh').disabled=false;}
}
$('cohort').addEventListener('change',comparison);$('refresh').addEventListener('click',load);void load();setInterval(()=>{if(document.visibilityState==='visible')void load();},30000);

function pilotComparison(){
 const p=selectedPilot(report?.prospectiveComparison);if(!p)return;
 const c=p.cohorts[$('pilot-cohort').value]||Object.values(p.cohorts)[0];if(!c)return;
 const cells=values=>'<tr>'+values.map(v=>`<td>${esc(v)}</td>`).join('')+'</tr>';
 const ci=x=>`${num(x.difference,5)} · `+(x.lower==null?'insufficient sample':`[${num(x.lower,5)}, ${num(x.upper,5)}]`);
 $('pilot-sample').textContent=`${c.tickets} settled primary tickets · ${c.games} NBA games · ${c.slateDates} slate dates · ${c.dates} game dates · ${c.successes} wins · ${c.blocks} effective blocks. ${c.note}`;
 $('pilot-accuracy').innerHTML=Object.entries(c.models).map(([k,s])=>cells([k,s.n,num(s.brier),num(s.logLoss),pct(s.predicted),pct(s.observed)])).join('');
 $('pilot-pairs').innerHTML=Object.entries(c.pairs).map(([name,s])=>cells([name,s.tickets,`${s.games} / ${s.slateDates} / ${s.successes}`,s.blocks,ci(s.brierDifference),ci(s.logLossDifference)])).join('');
 $('pilot-calibration').innerHTML=Object.entries(c.models).flatMap(([k,s])=>s.calibration.filter(b=>b.n).map(b=>cells([k,`${pct(b.from)}–${pct(b.to)}`,b.n,pct(b.predicted),pct(b.observed)]))).join('')||'<tr><td colspan="5">No settled gradable pilot forecasts in this cohort.</td></tr>';
 $('pilot-sizes').innerHTML=[6,7].flatMap(n=>Object.entries(p.cohorts[n+' legs'].pairs).map(([name,s])=>cells([n,name,`${s.tickets} / ${s.games} / ${s.slateDates} / ${s.successes}`,s.blocks,ci(s.brierDifference),ci(s.logLossDifference)]))).join('');
}
function renderPilot(data){
 const p=selectedPilot(data.prospectiveComparison);if(!p)return;
 const fraction=r=>`${r.numerator}/${r.denominator} (${r.percent==null?'unobserved':num(r.percent,1)+'%'})`;
 const old=$('pilot-cohort').value;$('pilot-cohort').innerHTML=Object.entries(p.cohorts).map(([k,v])=>`<option value="${esc(k)}">${esc(k)} · ${v.tickets}</option>`).join('');
 if(p.cohorts[old])$('pilot-cohort').value=old;
 $('pilot-coverage').innerHTML=Object.entries(p.coverage).map(([k,v])=>`<tr><td>${k} · ${esc(v.modelId)}</td>${['numerical','supported','eligible','settledGradable'].map(n=>`<td>${fraction(v[n])}</td>`).join('')}</tr>`).join('');
 const s=p.collection;
 $('pilot-status').textContent=`${s.snapshots} new pilot snapshots · ${s.durablePregameSnapshots} durably committed before tipoff · ${s.primary} primary tickets · ${s.settledGradable} settled and gradable. ${s.legacySnapshotsExcluded} older snapshots excluded from the pilot. ${s.missingOrLateCommitReceipts} diagnostic or unverified commit snapshots excluded. Collection started ${p.collectionStartedAt?new Date(p.collectionStartedAt).toLocaleString():'when the pilot is activated'}. ${p.note}`;
 $('pilot-hybrid').innerHTML=[['B · original selected',p.hybridSelections.B],['C · expanded selected',p.hybridSelections.C],['A · independence fallback',p.hybridSelections.A]].map(([k,v])=>`<div><span>${k}</span><strong>${v}</strong></div>`).join('');
 const labels={missingFeatures:'Missing feature inputs',historicalSupport:'Historical support exclusions',unverifiedSupport:'Unverified support',modelLoading:'Loading / integrity failures'};
 $('pilot-exclusions').innerHTML=Object.entries(p.exclusions).flatMap(([k,v])=>Object.entries(labels).map(([key,label])=>`<div><span>${k} · ${label}</span><strong>${v[key]}</strong></div>`)).join('');
 $('pilot-uncertainty').textContent=p.uncertainty;
 const estimates=p.quotedEstimates;
 $('pilot-quotes').innerHTML='<p>'+estimates.length+' exact quoted ticket snapshots; mean estimated profit at quoted stake:</p><div class="quality">'+Object.keys(p.coverage).map(k=>{const values=estimates.map(e=>e.estimatedProfitByModel[k]).filter(v=>v!=null);return `<div><span>${k} · ${values.length} available estimates</span><strong>${values.length?cash(values.reduce((a,b)=>a+b,0)/values.length):'—'}</strong></div>`;}).join('')+'</div>';
 const errors=Object.entries(data.pilotIntegrityErrors||{}).filter(([,value])=>value);
 if(errors.length)$('pilot-status').textContent+=' Integrity warnings: '+errors.map(([k,v])=>k+': '+v).join('; ');
 pilotComparison();
}
$('pilot-cohort')?.addEventListener('change',pilotComparison);

function selectedPilot(p){if(!p)return p;return p.sources?.[$('pilot-source')?.value]||p;}
$('pilot-source')?.addEventListener('change',()=>{if(report)renderPilot(report);});

let configDirty=false,researchBusy=false;
function renderAutomation(a){
 if(!a){if($('research-status'))$('research-status').textContent='Automated research unavailable in this report.';return;}
 const c=a.collection||{},g=a.generation||{};
 const stats=(target,items)=>$(target).innerHTML=Object.entries(items).map(([k,v])=>`<div class="stat"><strong>${esc(v??'—')}</strong><span>${esc(k)}</span></div>`).join('');
 $('research-status').textContent=`Scheduler ${a.status} · ${a.config?.enabled?'enabled':'disabled'} · ${a.scope||''}`+(a.error?' '+a.error:'');
 stats('research-health',{'Scheduler':a.status,'Active job':a.activeJob?a.activeJob.slice(0,10):'—','Committed forecasts':c.forecasts,'Primary tickets':c.primary,'Eligible future games':a.books?.fanduel?.eligibleGames});
 const date=v=>v?new Date(v).toLocaleString():'—';
 $('research-timing').textContent=`Last schedule success ${date(a.lastScheduleSuccess)} · last market success ${date(a.lastMarketSuccess)} · next window ${date(a.nextWindow)} · last completed run ${date(a.lastCompletedRun)}.`;
 $('research-markets').innerHTML=Object.entries(a.books||{}).map(([b,v])=>`<tr><td>${esc(b)}</td><td>${v.scheduledGames} / ${v.eligibleGames}</td>${['PTS','REB','AST','FG3M'].map(m=>`<td>${v.markets[m]}</td>`).join('')}<td>${v.missing}</td><td>${v.failed}</td></tr>`).join('');
 stats('research-generation',{'6-leg generated':g.six,'7-leg generated':g.seven,'Optimizer selections':g.optimizer,'Sample / diversity':g.sample,'Duplicates suppressed':g.duplicates,'Rejected as ineligible':g.rejected,'Daily cap exclusions':g.limited,'Pending':c.pending,'Settled':c.settled,'Ungradable':c.ungradable,'Missing data':c.missingData,'DNP tickets':c.dnp});
 $('research-models').textContent=`Archived numerical predictions: A ${c.models?.A||0} · B ${c.models?.B||0} · C ${c.models?.C||0} · H ${c.models?.H||0}. ${c.supportExclusions||0} dependency support exclusions. Generation counters cover persisted execution attempts; snapshots and primary tickets have separate denominators.`;
 $('research-history').innerHTML=(a.recent||[]).map(r=>`<tr><td>${esc(date(r.started_at||r.created_at))}</td><td>${esc(r.book)} · ${r.request.windowMinutes==null?'manual':r.request.windowMinutes+'m'} · ${esc(r.request.trigger)}</td><td>${esc(r.status)} / ${r.attempts}</td><td>${r.result.archived||0} / ${r.result.duplicates||0}</td><td>${esc(r.result.error||r.result.reason||(r.result.limited?'Daily archive cap reached':r.result.scanComplete?'Complete scan':'Incomplete or not scanned'))}</td></tr>`).join('')||'<tr><td colspan="5">No research executions yet.</td></tr>';
 const errors=(a.scans||[]).filter(s=>s.status!=='ready');$('research-errors').innerHTML=errors.map(s=>`<div><span>${esc(s.book+' '+s.gameId+' '+s.metric+' · '+s.status)}</span><span>${esc(s.error||s.warning||s.note||'Partial scan; inspect market freshness and identity matching.')}</span></div>`).join('')+(a.events||[]).filter(e=>e.kind.includes('error')).map(e=>`<div><span>${esc(e.kind)}</span><span>${esc(e.payload.error)}</span></div>`).join('');
 if(!configDirty&&a.config)$('research-config').value=JSON.stringify(a.config.config,null,2);
 if(a.config)$('research-config-version').textContent='Configuration '+a.config.version+' · startup verified '+date(a.config.verifiedAt)+'.';
}
async function researchAction(path,payload){
 if(researchBusy)return;researchBusy=true;
 try{const response=await fetch('/api/shadow/research/'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload),signal:AbortSignal.timeout(30000)});const data=await response.json();if(!response.ok)throw new Error(data.error||'Research request failed');configDirty=false;await load();if(path==='run')$('research-status').textContent+=' Manual research run queued; it uses all ordinary pregame checks.';}
 catch(error){$('research-status').textContent='Research administration: '+error.message;}
 finally{researchBusy=false;}
}
$('research-config')?.addEventListener('input',()=>{configDirty=true;});
$('research-enable')?.addEventListener('click',()=>researchAction('config',{enabled:true}));
$('research-disable')?.addEventListener('click',()=>researchAction('config',{enabled:false}));
$('research-run')?.addEventListener('click',()=>researchAction('run',{}));
$('research-save')?.addEventListener('click',()=>{try{void researchAction('config',{config:JSON.parse($('research-config').value)});}catch(error){$('research-status').textContent='Configuration JSON: '+error.message;}});
