import test from 'node:test';
import assert from 'node:assert/strict';
import {selectedSuggestionBoards,selectedSuggestionRows} from '../web/suggestion-context.mjs';
const s={game:'0022600007',season:'2026-27',type:'Regular Season',book:'bet365',prop:'PTS'};
const row=(extra={})=>({id:'current',gameId:s.game,book:s.book,metric:s.prop,...extra});
const board=(extra={})=>({game:{id:s.game},season:s.season,seasonType:s.type,book:s.book,metric:s.prop,status:'ready',rows:[row()],...extra});
test('only selected game, book, season, competition and stat enter suggestions',()=>{
 const boards=[board(),board({game:{id:'0022600008'}}),board({book:'fanduel'}),board({season:'2025-26'}),board({seasonType:'Playoffs'}),board({metric:'REB'})];assert.equal(selectedSuggestionBoards(boards,s).length,1);assert.deepEqual(selectedSuggestionRows(boards,s).map(r=>r.id),['current']);
});
test('no selected game never falls back to cached games',()=>{assert.deepEqual(selectedSuggestionRows([board()],{...s,game:''}),[]);});
test('mismatched individual rows cannot leak from a valid board',()=>{
 const b=board({rows:[row(),row({gameId:'0022600008'}),row({book:'fanduel'}),row({metric:'REB'})]});assert.deepEqual(selectedSuggestionRows([b],s).map(r=>r.id),['current']);
});
test('multiple stat coverage remains within the selected matchup',()=>{
 const boards=['PTS','REB','AST','FG3M'].flatMap(metric=>[board({metric}),board({metric,game:{id:'0022600008'}})]);assert.equal(selectedSuggestionBoards(boards,s,['PTS','REB','AST','FG3M']).length,4);
});
test('already available rows may display while remaining histories load',()=>{
 const b=board({status:'loading'});assert.equal(selectedSuggestionRows([b],s).length,1);
});
