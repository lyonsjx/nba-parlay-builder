/* Local replay equivalence and lazy boundaries; not a timing benchmark. */
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {chromium,webkit}=require(process.env.PLAYWRIGHT_PATH||'/Users/jameslyons/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const before=process.env.BASELINE_URL||'http://127.0.0.1:8771',after=process.env.BASE_URL||'http://127.0.0.1:8772',out=process.env.OUTPUT||'reports/startup-bundles/raw/equivalence.json';
assert.equal(new URL(before).hostname,'127.0.0.1');assert.equal(new URL(after).hostname,'127.0.0.1');
const rows=[];fs.mkdirSync(path.dirname(out),{recursive:true});
(async()=>{for(const engine of [chromium,webkit]){
 const browser=await engine.launch(engine===chromium?{channel:'chrome',headless:true}:{headless:true});
 try{for(const [width,height] of [[375,812],[390,844],[1280,800],[1440,900],[1920,1080]]){
  let reference;
  for(const [kind,base] of [['before',before],['after',after]]){
   const context=await browser.newContext({viewport:{width,height},isMobile:width<600,hasTouch:width<600});await context.route('https://**',r=>r.abort());
   await context.addInitScript(()=>{const Native=Date,at=Date.parse('2026-10-26T20:30:00Z');window.Date=class extends Native{constructor(...a){super(...(a.length?a:[at]));}static now(){return at;}};});
   const page=await context.newPage(),errors=[],requested=[];page.on('pageerror',e=>errors.push(e.message));page.on('request',r=>requested.push(new URL(r.url()).pathname));
   await page.goto(base+'/?book=fanduel&game=0022600121&prop=PTS');await page.waitForSelector('#points-grid-wrap .point-price:not([disabled])');await page.waitForTimeout(250);
   const snapshot=await page.evaluate(()=>{
    const selectors=['.md-topbar','#tonight-games','#points-grid-wrap','.points-slip','#prop-tab-PTS','#prop-tab-REB'];
    return {prices:[...document.querySelectorAll('#points-grid-wrap .point-price')].map(e=>[e.textContent,e.dataset.point,e.disabled]),
     layout:selectors.map(s=>{const e=document.querySelector(s),r=e.getBoundingClientRect(),c=getComputedStyle(e);return {selector:s,x:r.x,y:r.y,w:r.width,h:r.height,color:c.color,background:c.backgroundColor,font:c.fontSize,display:c.display};}),
     chips:[...document.querySelectorAll('[role=tab][id^=prop-tab]')].map(e=>e.textContent)};
   });
   if(kind==='before')reference=snapshot;else {
    assert.deepEqual(snapshot,reference,'market values and layout differ');
    assert.equal(requested.some(p=>/startup-(automatic-lab|sgp-playground|betslip-advisor)/.test(p)),false,'tools loaded eagerly');
    await page.screenshot({path:path.join(path.dirname(out),`${engine.name()}-${width}.png`),fullPage:false});
    await page.getByRole('tab',{name:'Parlay Lab',exact:true}).click();await page.waitForSelector('#auto-results .auto-primary');
    assert(requested.some(p=>/startup-automatic-lab/.test(p)),'Lab chunk was not loaded');
    await page.getByRole('tab',{name:'Game Props',exact:true}).click();
    await page.locator('.pg-open').evaluate(e=>e.click());await page.waitForSelector('#sgp-playground[open]');
    assert(requested.some(p=>/startup-sgp-playground/.test(p)),'Playground chunk was not loaded');
    const worker=await page.evaluate(()=>new Promise((resolve,reject)=>{const w=new Worker('/sgp-playground-worker.mjs',{type:'module'}),timer=setTimeout(()=>{w.terminate();reject(Error('Worker did not respond'));},5000);w.onerror=e=>{clearTimeout(timer);w.terminate();reject(Error(e.message));};w.onmessage=e=>{clearTimeout(timer);w.terminate();resolve(e.data);};w.postMessage({});}));
    assert(worker.result||worker.error,'worker protocol did not respond');
    await page.locator('#sgp-playground [data-action=close]').click();
    await page.locator('#betslip-advisor [data-analyze]').evaluate(e=>e.click());await page.waitForTimeout(300);
    assert(requested.some(p=>/startup-betslip-advisor/.test(p)),'Advisor chunk was not loaded');
   }
   assert.deepEqual(errors,[]);rows.push({browser:engine.name(),viewport:[width,height],kind,passed:true,prices:snapshot.prices.length});await context.close();
  }
 }}finally{await browser.close();}
}fs.writeFileSync(out,JSON.stringify({passed:true,rows},null,2));})().catch(e=>{fs.writeFileSync(out,JSON.stringify({passed:false,error:String(e),rows},null,2));console.error(e);process.exitCode=1;});
