import {createReadCoordinator} from './read-coordinator.mjs';
const spans=[],tasks=[],events=[],pending=new Map();let sequence=0;
const bounded=(list,value,limit=100)=>{list.push(value);if(list.length>limit)list.shift();};
export function startMeasure(kind){const id=++sequence;if(pending.size>=100)pending.delete(pending.keys().next().value);pending.set(id,{kind,start:performance.now()});return (status='ready')=>{const s=pending.get(id);if(s){pending.delete(id);bounded(spans,{kind:s.kind,durationMs:Math.round(performance.now()-s.start),status});}};}
export function measureEvent(kind,status='ready'){bounded(events,{kind,status,atMs:Math.round(performance.now())});}
let coordinator;
function safeResource(e){let path;try{const u=new URL(e.name);path=u.origin===location.origin?u.pathname:'/external-resource';}catch{path='/unknown';}if(path.startsWith('/media/'))path='/media/avatar';path=path.replace(/\/[0-9a-f-]{24,}(?=\/|$)/gi,'/:id');return {path,type:e.initiatorType,startMs:Math.round(e.startTime),durationMs:Math.round(e.duration),ttfbMs:Math.round(Math.max(0,e.responseStart-e.requestStart)),transferBytes:e.transferSize,encodedBytes:e.encodedBodySize,decodedBytes:e.decodedBodySize};}
export function performanceReport(){
 const n=performance.getEntriesByType('navigation')[0];
 return {schema:'courtside-browser-performance-v1',capturedAt:new Date().toISOString(),device:{viewport:[innerWidth,innerHeight],pixelRatio:devicePixelRatio,userAgent:navigator.userAgent,physicalDeviceVerified:false},navigation:n?{dnsMs:n.domainLookupEnd-n.domainLookupStart,connectMs:n.connectEnd-n.connectStart,tlsMs:n.secureConnectionStart?n.connectEnd-n.secureConnectionStart:0,ttfbMs:n.responseStart,htmlTransferMs:n.responseEnd-n.responseStart,domInteractiveMs:n.domInteractive,domContentLoadedMs:n.domContentLoadedEventEnd,loadMs:n.loadEventEnd}:null,paint:performance.getEntriesByType('paint').map(e=>({name:e.name,atMs:e.startTime})),domNodes:document.querySelectorAll('*').length,spans:[...spans],events:[...events],longTasks:[...tasks],resources:performance.getEntriesByType('resource').slice(-150).map(safeResource),reads:coordinator?.diagnostics(),limits:'Local in-memory measurements only; no ticket payloads, URL queries or automatic telemetry. Emulation is not physical-device verification.'};
}
if(typeof window!=='undefined'&&!window.courtsidePerformance){
 coordinator=createReadCoordinator(window.fetch.bind(window),{origin:location.origin});window.fetch=coordinator.read;
 window.addEventListener('pagehide',()=>coordinator.cancelPending());
 performance.setResourceTimingBufferSize(1000);
 try{new PerformanceObserver(list=>{for(const e of list.getEntries())bounded(tasks,{startMs:Math.round(e.startTime),durationMs:Math.round(e.duration)},50);}).observe({type:'longtask',buffered:true});}catch{}
 window.courtsidePerformance={report:performanceReport};
 const ready=startMeasure('page-initialization');
 function check(){if(document.querySelector('#points-book:not([disabled])')&&document.querySelector('#tonight-games [data-game]')){ready();observer.disconnect();}}
 const observer=new MutationObserver(check);observer.observe(document,{childList:true,subtree:true,attributes:true,attributeFilter:['disabled']});
 window.addEventListener('load',()=>{if(!document.getElementById('points-book')){ready();observer.disconnect();}else check();},{once:true});
 document.addEventListener('click',e=>{if(e.target.closest('[data-mobile-section],.topbar nav button,.topbar nav a'))measureEvent('destination-navigation');if(e.target.closest('.mobile-slip-summary,[data-mobile-section="slip"],#ins-slip-open')){const done=startMeasure('betslip-opening');requestAnimationFrame(()=>requestAnimationFrame(()=>done()));}},true);
}
