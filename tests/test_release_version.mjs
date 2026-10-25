import test from 'node:test';import assert from 'node:assert/strict';import vm from 'node:vm';import fs from 'node:fs';
const source=fs.readFileSync(new URL('../web/release-version.mjs',import.meta.url),'utf8');
test('version polling detects stale assets without modifying betting state or navigating',async()=>{
 const element={dataset:{}},events=[],calls=[];let interval;
 const context={URLSearchParams,CustomEvent:class {constructor(name,{detail}){this.type=name;this.detail=detail;}},document:{visibilityState:'visible',documentElement:element,querySelector:s=>({content:s.includes('assets')?'old-assets':s.includes('backend')?'backend':'r-old'}),addEventListener(){}},window:{dispatchEvent:e=>events.push(e)},setInterval:fn=>interval=fn,fetch:async url=>{calls.push(url);return {ok:true,json:async()=>({complete:true,frontend:{browserMatches:false}})}}};
 vm.runInNewContext(source,context);await new Promise(r=>setImmediate(r));assert.equal(element.dataset.courtsideVersionState,'stale');assert.equal(events[0].type,'courtside:version');assert.match(calls[0],/assets=old-assets/);assert.match(calls[0],/backend=backend/);assert.equal(typeof interval,'function');assert.equal('location' in context,false);
});
