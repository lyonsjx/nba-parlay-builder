import test from 'node:test';
import assert from 'node:assert/strict';
import {replaceTicketSelections} from '../web/ticket-selections.mjs';
import {leg} from './parlay-fixtures.mjs';

test('copying a changed selection set invalidates the actual quote and preserves other draft fields',()=>{
 const draft={legs:[leg('a')],quoted:'+500',quoteNeedsCheck:true,stake:25,boost:70};
 const copy=replaceTicketSelections(draft,[leg('b')]);
 assert.equal(copy.quoted,'');assert.equal(copy.quoteNeedsCheck,false);assert.equal(copy.stake,25);assert.equal(copy.boost,70);assert.equal(draft.quoted,'+500');
});
test('identical selections retain the quote regardless of order; moved prices require rechecking',()=>{
 const a=leg('a'),b=leg('b'),draft={legs:[a,b],quoted:'+500',quoteNeedsCheck:false};
 const same=replaceTicketSelections(draft,[b,a]);assert.equal(same.quoted,'+500');assert.equal(same.quoteNeedsCheck,false);
 const moved=replaceTicketSelections(draft,[{...a,american:150},b]);assert.equal(moved.quoted,'+500');assert.equal(moved.quoteNeedsCheck,true);
});
test('invalid, mixed and conflicting selection sets cannot replace the slip',()=>{
 const draft={legs:[leg('a')],quoted:'500'};
 for(const rows of [[],[leg('x',{american:0})],[leg('a'),leg('b',{book:'bet365'})],[leg('a'),leg('alt',{playerId:'a',threshold:25})],Array.from({length:9},(_,i)=>leg(String(i)))])assert.throws(()=>replaceTicketSelections(draft,rows));
});
