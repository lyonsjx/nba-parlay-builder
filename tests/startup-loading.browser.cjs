/* Functional fault injection; interception disables HTTP cache, so this is not
   a cold/warm performance benchmark. Uses only the loopback replay fixture. */
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const{chromium,webkit}=require(process.env.PLAYWRIGHT_PATH||'/Users/jameslyons/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const base=process.env.BASE_URL||'http://127.0.0.1:8772',baseline=process.env.BASELINE_URL||'http://127.0.0.1:8771',output=process.env.OUTPUT||'reports/lab-loading-reports/raw/loading-faults.json';
assert.equal(new URL(base).hostname,'127.0.0.1');assert.equal(new URL(baseline).hostname,'127.0.0.1');
const rows=[];
(async()=>{
 const engine=process.env.BROWSER==='webkit'?webkit:chromium,browser=await engine.launch(engine===chromium?{channel:'chrome',headless:true}:{headless:true});
 try{
  for(const [width,height] of [[375,812],[390,844],[1280,800],[1440,900],[1920,1080]]){
   const context=await browser.newContext({viewport:{width,height},isMobile:width<600,hasTouch:width<600});
   await context.route('https://**',route=>route.abort());
   await context.addInitScript(()=>{const D=Date;window.Date=class extends D{constructor(...a){super(...(a.length?a:[1793045396277]));}static now(){return 1793045396277;}};});
   const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
   await page.route('**/api/players',route=>route.fulfill({status:503,contentType:'application/json',body:'{"error":"fixture directory outage"}'}));
   await page.goto(baseline+'/?book=fanduel&game=0022600121');
   await page.waitForFunction(()=>document.querySelector('#points-status')?.textContent.includes('directory could not load'));
   assert.equal(await page.locator('#points-grid-wrap .point-price:not([disabled])').count(),0);
   await page.unroute('**/api/players');
   let requests=0,release;const gate=new Promise(resolve=>release=resolve);
   await page.route('**/api/players',async route=>{
    requests++;if(requests===1){await new Promise(r=>setTimeout(r,250));await route.fulfill({status:503,contentType:'application/json',body:'{"error":"fixture directory outage"}'});}
    else{await gate;await route.fulfill({response:await route.fetch()});}
   });
   await page.goto(base+'/?book=fanduel&game=0022600121');
   await page.waitForSelector('#points-grid-wrap .point-price:not([disabled])');assert.equal(requests,0);
   await page.keyboard.press('Control+k');await page.waitForSelector('#directory-retry');
   await page.locator('#directory-retry').click();await page.waitForFunction(()=>document.querySelector('#directory-note').textContent==='Loading player search…');
   await page.keyboard.press('Escape');
   await page.locator('#prop-tab-REB').click();await page.waitForSelector('#points-grid-wrap .point-price:not([disabled])');
   const next=await page.locator('#tonight-games [data-game]').evaluateAll(es=>es.map(e=>e.dataset.game).find(id=>id!=='0022600121'));
   await page.locator('#tonight-games [data-game="'+next+'"]').click();await page.waitForSelector('#points-grid-wrap .point-price:not([disabled])');
   release();await page.keyboard.press('Control+k');await page.waitForSelector('#player-results .player-result');
   await page.locator('#player-search').fill('Scottie');await page.waitForFunction(()=>document.querySelector('#player-results')?.textContent.includes('Scottie Barnes'));
   assert.equal(new URL(page.url()).searchParams.get('game'),next);assert.equal(requests,2);
   await page.keyboard.press('Escape');assert.ok(await page.locator('#prop-tab-PTS').count());
   assert.deepEqual(errors,[]);rows.push({viewport:[width,height],baselineDirectoryOutageBlocksMarkets:true,candidateMarketsIndependent:true,searchRetry:true,lateDirectoryPreservesGame:true,errors});
   await context.close();
  }
 }finally{await browser.close();fs.mkdirSync(path.dirname(output),{recursive:true});fs.writeFileSync(output,JSON.stringify({browser:process.env.BROWSER||'chromium',functionalOnly:true,rows},null,2));}
 assert.equal(rows.length,5);console.log('PASS: directory outage, retry and late-response checks at five viewports');
})().catch(e=>{console.error(e);process.exitCode=1});
