import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

test('Coverage UI separates available/excluded counts, uses primary denominators and shows empty cohorts as unobserved',async()=>{
 const previous={document:globalThis.document,fetch:globalThis.fetch,setInterval:globalThis.setInterval};
 const elements=new Map();const element=id=>{if(!elements.has(id))elements.set(id,{value:id==='cohort'?'Overall':'',textContent:'',innerHTML:'',classList:{add(){},remove(){}},addEventListener(){}});return elements.get(id);};
 const coverage=JSON.parse(fs.readFileSync(new URL('../reports/shadow-validation/audit/coverage.json',import.meta.url)));
 const scores={brier:null,logLoss:null,predicted:null,observed:null,calibration:[]};const empty={tickets:0,games:0,dates:0,successes:0,independence:scores,dependency:scores,brierDifference:{lower:null,blocks:0},logLossDifference:{lower:null,blocks:0}};
 const report={dependencyCoverage:coverage,generatedAt:'2026-10-22T22:00:00Z',comparison:{Overall:empty,'6 legs':empty,'7 legs':empty},
  collection:{total:54,eligible:54,primary:20,pending:54,settled:0,ungradable:0,games:2,dates:1,days:1,paired:0},settlementService:{running:false,lastFinishedAt:null},
  quality:{},quotes:{entryEvents:0,boundForwardForecasts:0,hypotheticalOnly:20,boostedForecasts:0,estimatedValue:[],note:''},
  journal:{placed:0,settled:0,returned:0,profit:0},recent:[],controls:{sample:12,daily:10000,settlement:180,evaluation:60,retention:0},limitations:[]};
 try{
  globalThis.document={getElementById:element};globalThis.fetch=async()=>({ok:true,json:async()=>report});globalThis.setInterval=()=>0;
  await import('../web/shadow-validation.js');await new Promise(resolve=>setImmediate(resolve));
  assert.match(element('dependency-coverage').innerHTML,/>36<\/strong><span>Numerical predictions available/);
  assert.match(element('dependency-coverage').innerHTML,/>34<\/strong><span>Recorded out-of-support predictions/);
  assert.match(element('coverage-cohorts').innerHTML,/2\/20 \(10\.0%\)/);
  assert.match(element('coverage-cohorts').innerHTML,/Seven-leg primary tickets.*0\/0 \(no observations\)/);
  assert.match(element('coverage-statuses').innerHTML,/Missing required feature inputs/);
  assert.match(element('coverage-summary').textContent,/17 canonical tickets/);
 }finally{Object.assign(globalThis,previous);}
});
