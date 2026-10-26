/* Offline replay only. Synthetic comparison values reproduce the reported layout. */
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const{chromium,webkit}=require(process.env.PLAYWRIGHT_PATH||'/Users/jameslyons/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const base=process.env.BASE_URL||'http://127.0.0.1:8772',out=process.env.OUTPUT||'reports/lab-comparison/raw/browser.json',rows=[];
assert.equal(new URL(base).hostname,'127.0.0.1');fs.mkdirSync(path.dirname(out),{recursive:true});
const sample=[{label:'Balanced · 3 legs',probability:.456,hypothetical:204.29,actual:null},{label:'Alternative 1 · 3 legs',probability:.536,hypothetical:123.14,actual:null},{label:'Alternative 2 · 3 legs',probability:.359,hypothetical:774.14,actual:null}];
(async()=>{for(const engine of[chromium,webkit]){const browser=await engine.launch(engine===chromium?{channel:'chrome',headless:true}:{headless:true});try{
 for(const[width,height]of[[320,812],[375,812],[768,1024],[1440,900],[1920,1080]]){
  const context=await browser.newContext({viewport:{width,height},isMobile:width<600,hasTouch:width<600});await context.route('https://**',r=>r.abort());await context.addInitScript(()=>{const N=Date,at=Date.parse('2026-10-26T20:30:00Z');window.Date=class extends N{constructor(...a){super(...(a.length?a:[at]));}static now(){return at;}};});
  const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));await page.goto(base+'/?book=fanduel&game=0022600121&prop=PTS');await page.waitForSelector('#points-grid-wrap .point-price:not([disabled])');await page.getByRole('tab',{name:'Parlay Lab',exact:true}).click();await page.waitForSelector('.ux-ticket-comparison');
  assert.equal(await page.locator('script[src*="startup-entry.js"]').count(),1,'new comparison must load through the production bundle');assert.equal(await page.getByRole('table',{name:'Ticket hit estimates and returns'}).count(),1);
  // Freeze only the comparison area for deterministic visual stress checks.
  const original=await page.locator('#ux-ticket-comparison').innerHTML();
  for(const theme of['dark','light']){
   await page.evaluate(async({sample,theme})=>{const{ticketComparison}=await import('/ux-analytics.mjs');document.documentElement.dataset.theme=theme;document.getElementById('ux-ticket-comparison').innerHTML=ticketComparison(sample,{target:200});},{sample,theme});
   const panel=page.locator('.ux-ticket-comparison');await panel.scrollIntoViewIfNeeded();
   assert.equal(await panel.locator('tbody tr').count(),3);assert.equal(await panel.getByText('Unconfirmed',{exact:true}).count(),3);assert.equal(await panel.locator('details').count(),0);assert.ok((await panel.innerText()).includes('$4.29 above target'));assert.ok((await panel.innerText()).includes('$76.86 below target'));
   const layout=await panel.evaluate(el=>({width:el.getBoundingClientRect().width,scroll:el.scrollWidth,client:el.clientWidth,overflows:[...el.querySelectorAll('th,td,strong,small')].filter(e=>e.scrollWidth>e.clientWidth+1).map(e=>e.textContent),table:getComputedStyle(el.querySelector('tbody tr')).display}));
   assert.ok(layout.scroll<=layout.client+1,JSON.stringify(layout));assert.deepEqual(layout.overflows,[]);assert.ok(layout.width<=1002);
   if(engine===chromium&&[375,1440].includes(width)){await page.setViewportSize({width,height:Math.max(height,1100)});await panel.screenshot({path:path.join(path.dirname(out),`comparison-${width}-${theme}.png`)});await page.setViewportSize({width,height});}
   rows.push({browser:engine.name(),width,theme,passed:true,layout});
  }
  // Missing/zero quotes, long names, large payouts and 200% text must remain readable.
  await page.evaluate(async()=>{const{ticketComparison}=await import('/ux-analytics.mjs');document.getElementById('ux-ticket-comparison').innerHTML=ticketComparison([{label:'A very long ticket name with eight players · 8 legs',probability:0,hypothetical:1234567.89,actual:0},{label:'Missing quote',probability:1,hypothetical:0,actual:-1}],{target:0});for(const e of document.querySelectorAll('.ux-ticket-comparison,.ux-ticket-comparison *')){e.dataset.testSize=getComputedStyle(e).fontSize;}for(const e of document.querySelectorAll('[data-test-size]'))e.style.fontSize=(parseFloat(e.dataset.testSize)*2)+'px';});
  const stress=await page.locator('.ux-ticket-comparison').evaluate(el=>({scroll:el.scrollWidth,client:el.clientWidth,overflow:[...el.querySelectorAll('th,td,strong,small')].filter(e=>e.scrollWidth>e.clientWidth+1).map(e=>e.textContent)}));assert.ok(stress.scroll<=stress.client+1);assert.deepEqual(stress.overflow,[]);assert.deepEqual(errors,[]);
  rows.push({browser:engine.name(),width,case:'200% text, long names, zero/missing quotes, large return',passed:true});await context.close();
 }
}finally{await browser.close();}}fs.writeFileSync(out,JSON.stringify({passed:true,rows},null,2));})().catch(e=>{fs.writeFileSync(out,JSON.stringify({passed:false,error:String(e),rows},null,2));console.error(e);process.exitCode=1;});
