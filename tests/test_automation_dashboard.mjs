import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

test('Automatic collection dashboard shows durable counts, configuration and distinct automatic/manual model cohorts',async()=>{
 const previous={document:globalThis.document,fetch:globalThis.fetch,setInterval:globalThis.setInterval};
 const elements=new Map();const element=id=>{if(!elements.has(id))elements.set(id,{value:id==='pilot-source'?'automated':'',textContent:'',innerHTML:'',listeners:{},classList:{add(){},remove(){}},addEventListener(k,fn){this.listeners[k]=fn;}});return elements.get(id);};
 const dry=JSON.parse(fs.readFileSync(new URL('../reports/automated-shadow-research/dry-run.json',import.meta.url)));
 const coverage=JSON.parse(fs.readFileSync(new URL('../reports/shadow-validation/audit/coverage.json',import.meta.url)));
 const scores={brier:null,logLoss:null,predicted:null,observed:null,calibration:[]},empty={tickets:0,games:0,dates:0,successes:0,independence:scores,dependency:scores,brierDifference:{lower:null,blocks:0},logLossDifference:{lower:null,blocks:0}};
 const report={automatedResearch:dry.dashboard,prospectiveComparison:dry.prospectiveReport,pilotIntegrityErrors:{},dependencyCoverage:coverage,generatedAt:'2026-10-22T22:00:00Z',comparison:{Overall:empty,'6 legs':empty,'7 legs':empty},
  collection:{total:54,eligible:54,primary:20,pending:54,settled:0,ungradable:0,games:2,dates:1,days:1,paired:0},settlementService:{running:false,lastFinishedAt:null},
  quality:{},quotes:{entryEvents:0,boundForwardForecasts:0,hypotheticalOnly:20,boostedForecasts:0,estimatedValue:[],note:''},
  journal:{placed:0,settled:0,returned:0,profit:0},recent:[],controls:{sample:12,daily:10000,settlement:180,evaluation:60,retention:0},limitations:[]};
 try{
  globalThis.document={getElementById:element};globalThis.fetch=async()=>({ok:true,json:async()=>report});globalThis.setInterval=()=>0;
  await import('../web/shadow-validation.js?automated-qa');await new Promise(resolve=>setImmediate(resolve));
  assert.match(element('research-health').innerHTML,/>12<\/strong><span>Committed forecasts/);
  assert.match(element('research-generation').innerHTML,/>12<\/strong><span>Duplicates suppressed/);
  assert.match(element('research-markets').innerHTML,/fanduel/);assert.match(element('research-markets').innerHTML,/bet365/);
  assert.deepEqual(JSON.parse(element('research-config').value).ticketSizes,[6,7]);
  assert.match(element('pilot-status').textContent,/12 primary tickets/);
  element('pilot-source').value='manual';element('pilot-source').listeners.change();
  assert.match(element('pilot-status').textContent,/0 primary tickets/);
  assert.match(element('pilot-coverage').innerHTML,/0\/0 \(unobserved\)/);
  element('research-config').listeners.input();element('research-config').value='preserve editing';
  element('pilot-source').value='automated';element('pilot-source').listeners.change();assert.equal(element('research-config').value,'preserve editing');
  assert.equal(typeof element('research-run').listeners.click,'function');assert.equal(typeof element('research-disable').listeners.click,'function');
 }finally{Object.assign(globalThis,previous);}
});
