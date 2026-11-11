import test from 'node:test';
import assert from 'node:assert/strict';
import {setupParlayLab} from '../web/parlay-lab.js';

// A select fires input before change in the browser. Exercise that event order
// without a browser dependency or any sportsbook requests.
function harness(){
 const elements=new Map();
 const element=id=>{
  if(!elements.has(id))elements.set(id,{id,value:'',textContent:'',innerHTML:'',checked:false,disabled:false,listeners:{},
   addEventListener(type,listener){this.listeners[type]=listener;},querySelectorAll(selector){return selector.includes('lab-metric')?['PTS','REB','AST','FG3M'].map(value=>({value,checked:true})):[];},scrollIntoView:()=>{},reportValidity:()=>true});
  return elements.get(id);
 };
 const previous=Object.fromEntries(['document','localStorage','fetch','requestAnimationFrame'].map(key=>[key,Object.getOwnPropertyDescriptor(globalThis,key)]));
 Object.defineProperty(globalThis,'document',{value:{getElementById:element},writable:true,configurable:true});
 Object.defineProperty(globalThis,'requestAnimationFrame',{value:fn=>fn(),writable:true,configurable:true});
 Object.defineProperty(globalThis,'localStorage',{value:{getItem:()=>null,setItem:()=>{}},writable:true,configurable:true});
 const state={game:'0022600007',book:'bet365',season:'2025-26',type:'Regular Season'};
 const pool={candidates:[],coverage:[],ready:0,total:8,complete:false,unknown:8,loading:0,failed:0,empty:0};
 let lab;
 lab=setupParlayLab({getState:()=>state,getPool:()=>pool,getMinDecimal:()=>1.2,getPriceLabel:()=>'-500 or better',
  getSlip:()=>({legs:[],quoted:'',quoteNeedsCheck:false,stake:25,returnGoal:200,legGoal:6,boost:0}),
  onBook:book=>{state.book=book;lab.sync();},notify:()=>{},scanAll:async()=>{},copyToSlip:()=>{}});
 return {element,state,lab,restore(){for(const [key,descriptor] of Object.entries(previous)){if(descriptor===undefined)delete globalThis[key];else Object.defineProperty(globalThis,key,descriptor);}}};
}

test('Lab book selection survives input before change and synchronizes to the actual selected book',()=>{
 const h=harness();try{
  const selector=h.element('lab-book');assert.equal(selector.value,'bet365');
  selector.value='fanduel';h.element('parlay-lab-form').listeners.input({target:selector});
  assert.equal(selector.value,'fanduel');selector.listeners.change();
  assert.equal(h.state.book,'fanduel');assert.equal(selector.value,'fanduel');
 }finally{h.restore();}
});
test('Lab reports unavailable backend gracefully and restores the generate control',async()=>{
 const h=harness();try{
  globalThis.fetch=async()=>{throw new Error('Discovery backend unavailable');};
  await h.element('parlay-lab-form').listeners.submit({preventDefault(){}});
  assert.equal(h.element('lab-generate').disabled,false);
  assert.match(h.element('lab-result-status').textContent,/Discovery backend unavailable/);
 }finally{h.restore();}
});

test('Lab defaults to same-game and submits an explicit parlay type',async()=>{
 const h=harness();try{
  assert.equal(h.element('lab-game-mode').value,'same-game');let received;
  globalThis.fetch=async(path,options)=>{received=JSON.parse(options.body);throw new Error('Stop after capture');};
  await h.element('parlay-lab-form').listeners.submit({preventDefault(){}});assert.equal(received.gameMode,'same-game');assert.equal(received.gameId,h.state.game);
  h.element('lab-game-mode').value='multi-game';await h.element('parlay-lab-form').listeners.submit({preventDefault(){}});assert.equal(received.gameMode,'multi-game');
 }finally{h.restore();}
});

test('Lab blocks same-game generation without a schedule selection',async()=>{
 const h=harness();try{h.state.game='';let called=false;globalThis.fetch=async()=>{called=true;};await h.element('parlay-lab-form').listeners.submit({preventDefault(){}});assert.equal(called,false);assert.match(h.element('lab-result-status').textContent,/Select a game/);}finally{h.restore();}
});
