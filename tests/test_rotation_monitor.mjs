import test from 'node:test';
import assert from 'node:assert/strict';
import {rotationCard,selectRotations} from '../web/rotation-monitor.mjs';
import {pregameMarkup} from '../web/pregame-intelligence.mjs';
const row={name:'Player <script>',playerId:'100',gameId:'g',team:'BOS',gameStatus:1,pregame:{availability:{status:'Questionable'},lineup:{status:'Projected starter',confirmed:false},rotation:{state:'sustained',label:'Sustained change',pregameCurrent:true,historyCurrent:true,minutes:{last5Mean:35,last10Mean:34,seasonMean:30,priorSeasonMean:25},coverage:{FGA:10,FG3A:0},signals:[],warnings:['Statistical evidence, not a confirmed injury.']}}};
test('four states and unsafe names are presented without invented probabilities',()=>{
 for(const state of ['stable','possible','sustained','insufficient']){const html=rotationCard({...row,pregame:{...row.pregame,rotation:{...row.pregame.rotation,state}}});assert.match(html,/&lt;script&gt;/);assert.doesNotMatch(html,/<script>/);assert.match(html,/not confirmed coaching intent/);assert.match(html,/unavailable/);}
});
test('filter uses only current pregame states; postgame remains separate',()=>{
 const data={players:[row,{...row,gameStatus:2},{...row,pregame:{rotation:{state:'insufficient',pregameCurrent:true}}}]};
 assert.equal(selectRotations(data).length,2);assert.equal(selectRotations(data,'changes').length,1);assert.equal(selectRotations(data,'insufficient').length,1);
});
test('role warnings annotate existing cards but leave source selection/model untouched',()=>{
 const before=structuredClone(row);const markup=pregameMarkup(row);assert.match(markup,/Sustained change \(statistical\)/);assert.match(markup,/probabilities are unchanged/);assert.deepEqual(row,before);
});
test('missing monitor is insufficient rather than stable',()=>{const html=rotationCard({name:'Unknown'});assert.match(html,/Insufficient evidence/);assert.match(html,/Availability: Unknown/)});
