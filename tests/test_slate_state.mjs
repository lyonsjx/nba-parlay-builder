import test from 'node:test';
import assert from 'node:assert/strict';
import {torontoDate,scheduleRefreshDue} from '../web/slate-state.mjs';

const now=Date.parse('2026-10-23T04:01:00Z'); // Just after midnight in Toronto.
test('tonight follows Toronto midnight, including late games after UTC midnight',()=>{
 assert.equal(torontoDate(Date.parse('2026-10-23T01:30:00Z')),'2026-10-22');
 assert.equal(torontoDate(now),'2026-10-23');
});
test('a long-open page reloads the slate after the Toronto date rolls over',()=>{
 assert.equal(scheduleRefreshDue({date:'2026-10-22'},now-60000,false,now),true);
 assert.equal(scheduleRefreshDue({date:'2026-10-23'},now-60000,false,now),false);
});
test('healthy schedules refresh every five minutes',()=>{
 const slate={date:'2026-10-23'};
 assert.equal(scheduleRefreshDue(slate,now-299999,false,now),false);
 assert.equal(scheduleRefreshDue(slate,now-300000,false,now),true);
});
test('failed, stale, and refreshing schedules retry after one minute',()=>{
 for(const [slate,failed] of [[null,true],[{date:'2026-10-23'},true],[{date:'2026-10-23',stale:true},false],[{date:'2026-10-23',refreshing:true},false]]){
  assert.equal(scheduleRefreshDue(slate,now-59999,failed,now),false);
  assert.equal(scheduleRefreshDue(slate,now-60000,failed,now),true);
 }
});
