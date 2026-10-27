import test from 'node:test';
import assert from 'node:assert/strict';
import {slipLegMarkup} from '../web/slip-leg.mjs';
import {pregameMarkup,availabilityBlocked} from '../web/pregame-intelligence.mjs';
const now=Date.parse('2026-10-26T20:30:00Z');
const row={id:'bet365:0022600121:1628401:REB:5',playerId:'1628401',name:'Player <One>',team:'BOS',gameId:'0022600121',gameLabel:'CHI @ BOS',book:'bet365',metric:'REB',threshold:5,american:-250,startsAt:'2026-10-26T23:30:00Z'};
const compact=p=>pregameMarkup({...row,pregame:p},now,{compact:true});
test('missing metadata and generic low-history role warnings add no badge or claim of availability',()=>{
 for(const p of[undefined,{}, {availability:{status:'Unknown'},role:{warnings:['Limited recent playing-time history','Fewer than five current-season appearances with this team','Minutes context unavailable']}}])assert.equal(compact(p),'');
 assert.match(pregameMarkup(row,now),/Unknown availability/,'full research context remains available');
});
test('current, conflicting, expired and confirmed unavailable evidence remain distinguishable',()=>{
 const p={assessedAt:new Date(now).toISOString(),availability:{status:'Questionable',current:true,validUntil:new Date(now+600000).toISOString(),warnings:['<bad>']}};
 assert.match(compact(p),/<summary>Questionable<\/summary>/);
 assert.match(compact({...p,availability:{...p.availability,conflict:true}}),/<summary>Availability conflict<\/summary>/);
 assert.match(compact({...p,assessedAt:new Date(now-1800000).toISOString()}),/<summary>Saved: Questionable<\/summary>/);
 assert.match(compact({...p,availability:{...p.availability,validUntil:new Date(now-1).toISOString()}}),/Saved: Questionable/);
 assert.match(compact({...p,assessedAt:new Date(now+1).toISOString()}),/Saved: Questionable/);
 const out={...row,pregame:{...p,availability:{...p.availability,status:'Out',confirmedUnavailable:true,blockedUntil:new Date(now+600000).toISOString()}}};
 assert.equal(availabilityBlocked(out,now),true);assert.match(slipLegMarkup(out,{unit:'REB',status:'current',now}),/Confirmed Out/);assert.equal(availabilityBlocked(out,now),true);
 assert.match(compact(p),/&lt;bad&gt;/);assert.doesNotMatch(compact(p),/<bad>/);
});
test('specific lineup and minutes signals keep their evidence without the generic role label',()=>{
 const p={assessedAt:new Date(now).toISOString(),lineup:{changed:true,status:'Confirmed starter',reason:'Verified announcement'},role:{warnings:['Limited recent playing-time history','Recent minutes shifted down','Team or playing-time role changed']}};
 const html=compact(p);assert.match(html,/<summary>Lineup changed · Minutes down · Role changed<\/summary>/);assert.match(html,/Recent minutes shifted down/);assert.match(html,/Verified announcement/);assert.doesNotMatch(html,/Role uncertainty/);
 assert.match(compact({...p,rotation:{state:'possible',label:'Possible rotation change',historyCurrent:true}}),/Possible rotation change \(statistical\)/);
});
test('compact slip retains exact removal/research context, signed odds, freshness and live progress without mutation',()=>{
 const before=structuredClone(row);
 for(const[status,live,label]of[['current',false,''],['current',true,'Live'],['saved',false,'Saved'],['final',false,'Final · saved'],['unavailable',false,'Unavailable']]){
  const html=slipLegMarkup(row,{unit:'REB',status,live,progress:'2 REB now · 3 to go',now});
  assert.match(html,/data-remove="bet365:0022600121:1628401:REB:5"/);assert.match(html,/data-profile="1628401"/);assert.match(html,/data-profile-metric="REB"/);assert.match(html,/data-explorer-game="0022600121"/);assert.match(html,/data-explorer-book="bet365"/);assert.match(html,/Player &lt;One&gt;/);assert.match(html,/-250 American odds/);assert.match(html,/Remove Player &lt;One&gt;, 5\+ REB/);assert.match(html,/2 REB now · 3 to go/);assert.ok(!label||html.includes(label));assert.doesNotMatch(html,/heatmap-shortcut|Unknown|Role uncertainty/);
 }
 assert.deepEqual(row,before);assert.match(slipLegMarkup({...row,american:210},{unit:'REB',status:'current',now}),/\+210 American odds/);
 assert.doesNotMatch(slipLegMarkup({...row,playerId:null},{unit:'REB',status:'saved',now}),/data-profile=/);
});
