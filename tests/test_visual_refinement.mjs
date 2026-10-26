import test from 'node:test';
import assert from 'node:assert/strict';
import {marketStatusSummary,boostStatusSummary,marketEvidenceLabel} from '../web/md-refinement.mjs';
import {accountingSummaryHTML,summarizeAccounting} from '../web/bet-accounting.mjs';
test('saved offers cannot read as current prices',()=>{assert.match(marketStatusSummary('FanDuel · After tip-off · saved price references'),/Saved prices|saved prices/);assert.match(marketStatusSummary('The odds feed could not refresh'),/unavailable/);assert.match(marketStatusSummary('Choose tonight’s matchup'),/Choose a matchup/);});
test('compact statuses distinguish loading, no game and errors; full detail stays a separate input',()=>{assert.match(marketStatusSummary('Loading FanDuel prices…'),/Loading/);assert.equal(marketStatusSummary(''), '');assert.equal(marketStatusSummary('Prices checked just now'), 'Prices checked just now');assert.match(boostStatusSummary('FanDuel: No upcoming games remain for pregame boost picks'),/closed/);});
test('presentation refinement preserves cash accounting and does not render unknown as zero',()=>{const row={accounting:{version:'bet-accounting-v1',scope:'wager',valid:true,funding:'cash',cashStakeCents:2500,bonusStakeCents:0,pendingOutcome:false,confirmed:false,outcome:'won',comparisonReturnedCents:20000}};const before=structuredClone(row),s=summarizeAccounting([row]),html=accountingSummaryHTML([row],{money:v=>'$'+v.toFixed(2),escape:String});assert.equal(s.realizedNet,null);assert.equal(s.comparisonNet,17500);assert.match(html,/Net P\/L · tracked/);assert.match(html,/\$175\.00/);assert.match(html,/not independently verified/);assert.deepEqual(row,before);});

test('boost failures stay unavailable rather than implying active work',()=>{
 for(const message of ['Refresh failed','Boost recommendations unavailable. Retry later.','Provider error'])assert.equal(boostStatusSummary(message),'Boost picks unavailable · Details');
 for(const message of ['Refreshing picks','Loading recommendations','Checking offers'])assert.equal(boostStatusSummary(message),'Boost picks updating · Details');
});

test('mobile evidence labels preserve saved, reference and weaker-support distinctions',()=>{
 assert.equal(marketEvidenceLabel('Saved price'),'Saved price');
 assert.equal(marketEvidenceLabel('History only'),'History only');
 assert.equal(marketEvidenceLabel('Review'),'Review estimate');
 assert.equal(marketEvidenceLabel('Insufficient history'),'Limited history');
 assert.equal(marketEvidenceLabel('Model unavailable'),'No estimate');
 assert.equal(marketEvidenceLabel('Model edge'),'Model edge');
 assert.equal(marketEvidenceLabel('Provider status unknown'),'Provider status unknown');
});
