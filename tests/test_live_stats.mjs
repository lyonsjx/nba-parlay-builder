import test from 'node:test';
import assert from 'node:assert/strict';
import {liveProgress,statsStale,gamePhase} from '../web/live-stats.mjs';
const now=Date.parse('2026-10-22T03:00:00Z');
const snapshot={gameId:'nba-game',fetchedAt:'2026-10-22T02:59:40Z',game:{status:2,period:2,halftime:true,clock:'0:00'},players:{nbaPlayer:{metrics:{PTS:12,REB:0,AST:null,PRA:19},minutes:'16',fouls:2}}};
const row={gameId:'nba-game',playerId:'nbaPlayer',metric:'PTS',threshold:20};
test('full-game milestone includes totals already accumulated',()=>{
 const progress=liveProgress(snapshot,row,now);
 assert.equal(progress.value,12);assert.equal(progress.needed,8);assert.equal(progress.progress,'Needs 8 more');
 assert.equal(liveProgress(snapshot,{...row,threshold:10},now).progress,'Target reached');
 assert.equal(liveProgress(snapshot,{...row,metric:'PRA',threshold:25},now).needed,6);
});
test('a real zero is distinct from unknown totals, DNPs and other games',()=>{
 assert.equal(liveProgress(snapshot,{...row,metric:'REB',threshold:4},now).value,0);
 assert.equal(liveProgress(snapshot,{...row,metric:'AST'},now).value,null);
 assert.equal(liveProgress(snapshot,{...row,playerId:'missing'},now).value,null);
 assert.equal(liveProgress(snapshot,{...row,gameId:'another'},now),null);
 assert.equal(liveProgress({...snapshot,game:{status:1}},row,now),null);
 const notPlayed={...snapshot,players:{nbaPlayer:{didNotPlay:true,metrics:{PTS:null}}}};
 assert.equal(liveProgress(notPlayed,row,now).progress,'No stats yet');
 assert.equal(liveProgress({...notPlayed,game:{status:3}},row,now).progress,'Did not play');
});
test('saved snapshots and old live totals are labeled stale',()=>{
 assert.equal(statsStale(snapshot,now),false);
 assert.equal(liveProgress(snapshot,row,now+120000).stale,true);
 assert.equal(statsStale({...snapshot,stale:true},now),true);
 assert.equal(statsStale({...snapshot,fetchedAt:null},now),true);
});
test('halftime, overtime and final have distinct phases',()=>{
 assert.equal(gamePhase(snapshot),'Halftime');
 assert.equal(gamePhase({...snapshot,game:{status:2,period:3,clock:'8:30'}}),'Q3 · 8:30');
 assert.equal(gamePhase({...snapshot,game:{status:2,period:6,clock:'1:00'}}),'2OT · 1:00');
 const final={...snapshot,game:{status:3,period:5}};
 assert.equal(gamePhase(final),'Final');
 assert.equal(liveProgress(final,row,now).progress,'8 short');
});
