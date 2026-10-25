import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

test('Prospective dashboard uses isolated pilot counts, exact pair populations, six/seven rows and sample safeguards',async()=>{
 const previous={document:globalThis.document,fetch:globalThis.fetch,setInterval:globalThis.setInterval};
 const elements=new Map();const element=id=>{if(!elements.has(id))elements.set(id,{value:'',textContent:'',innerHTML:'',listeners:{},classList:{add(){},remove(){}},addEventListener(k,fn){this.listeners[k]=fn;}});return elements.get(id);};
 const pilot=JSON.parse(fs.readFileSync(new URL('../reports/shadow-validation/three-model-pilot/synthetic-report.json',import.meta.url)));
 const coverage=JSON.parse(fs.readFileSync(new URL('../reports/shadow-validation/audit/coverage.json',import.meta.url)));
 const scores={brier:null,logLoss:null,predicted:null,observed:null,calibration:[]},empty={tickets:0,games:0,dates:0,successes:0,independence:scores,dependency:scores,brierDifference:{lower:null,blocks:0},logLossDifference:{lower:null,blocks:0}};
 const report={prospectiveComparison:pilot,pilotIntegrityErrors:{},dependencyCoverage:coverage,generatedAt:'2026-10-22T22:00:00Z',comparison:{Overall:empty,'6 legs':empty,'7 legs':empty},
  collection:{total:54,eligible:54,primary:20,pending:54,settled:0,ungradable:0,games:2,dates:1,days:1,paired:0},settlementService:{running:false,lastFinishedAt:null},
  quality:{},quotes:{entryEvents:0,boundForwardForecasts:0,hypotheticalOnly:20,boostedForecasts:0,estimatedValue:[],note:''},
  journal:{placed:0,settled:0,returned:0,profit:0},recent:[],controls:{sample:12,daily:10000,settlement:180,evaluation:60,retention:0},limitations:[]};
 try{
  globalThis.document={getElementById:element};globalThis.fetch=async()=>({ok:true,json:async()=>report});globalThis.setInterval=()=>0;
  await import('../web/shadow-validation.js?pilot-verification');await new Promise(resolve=>setImmediate(resolve));
  assert.match(element('pilot-coverage').innerHTML,/B · historical-dependency-v1.*1\/3 \(33\.3%\)/);
  assert.match(element('pilot-coverage').innerHTML,/C · historical-dependency-expanded-v1.*2\/3 \(66\.7%\)/);
  assert.match(element('pilot-coverage').innerHTML,/H · hybrid-dependency-v1.*3\/3 \(100\.0%\)/);
  assert.match(element('pilot-hybrid').innerHTML,/expanded selected<\/span><strong>1/);
  element('pilot-cohort').value='D All eligible prospective';element('pilot-cohort').listeners.change();
  assert.match(element('pilot-pairs').innerHTML,/A vs B<\/td><td>1<\/td>/);
  assert.match(element('pilot-pairs').innerHTML,/A vs C<\/td><td>2<\/td>/);
  assert.match(element('pilot-pairs').innerHTML,/A vs H<\/td><td>3<\/td>/);
  assert.match(element('pilot-pairs').innerHTML,/insufficient sample/);
  assert.match(element('pilot-sample').textContent,/3 settled primary tickets/);
  assert.match(element('pilot-sizes').innerHTML,/<td>6<\/td>/);assert.match(element('pilot-sizes').innerHTML,/<td>7<\/td>/);
  assert.match(element('pilot-status').textContent,/older snapshots excluded/);
  assert.match(element('pilot-uncertainty').textContent,/players, games, dates/);
  element('pilot-cohort').value='B Expanded-only · common A/C/H population';element('pilot-cohort').listeners.change();
  assert.match(element('pilot-accuracy').innerHTML,/<td>B<\/td><td>0<\/td>/);
  assert.match(element('pilot-calibration').innerHTML,/<td>C<\/td>/);
 }finally{Object.assign(globalThis,previous);}
});
