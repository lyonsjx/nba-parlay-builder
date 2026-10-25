// Read-only private deployment checks in fresh, isolated browser contexts.
const fs=require('node:fs'),assert=require('node:assert/strict');
const {chromium,webkit}=require('/Users/jameslyons/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const root='https://hoxbox.tail2f7cb5.ts.net:9443',dir='reports/market-coverage-audit',results=[];
(async()=>{
 for(const [type,width]of[[chromium,1440],[webkit,375]]){
  const browser=await type.launch({headless:true,...(type===chromium?{channel:'chrome'}:{})});
  for(const game of['0022600104','0022600106'])for(const book of['fanduel','bet365']){
   const context=await browser.newContext({viewport:{width,height:width===375?812:1000},isMobile:width===375,hasTouch:width===375}),p=await context.newPage(),boards=new Map(),errors=[];
   p.on('pageerror',e=>errors.push(e.message));p.on('response',async response=>{try{const u=new URL(response.url());if(u.pathname!='/api/prop-board'||!response.ok())return;const b=await response.json();if(b.rows?.length&&['ready','loading'].includes(b.status))boards.set([b.game.id,b.book,b.metric].join('|'),b);}catch{}});
   await p.goto(root+`/?game=${game}&book=${book}&season=2025-26&prop=PTS`,{waitUntil:'domcontentloaded',timeout:60000});
   for(const metric of['PTS','REB','AST','FG3M']){
    if(metric!=='PTS')await p.locator(width===375?'#market-toggle-'+metric:'#prop-tab-'+metric).click();
    const key=[game,book,metric].join('|');await p.waitForFunction(metric=>[...document.querySelectorAll('#points-grid-wrap [data-point]')].some(e=>e.dataset.point.includes(':'+metric+':')),metric,{timeout:90000});
    for(let i=0;i<30&&!boards.has(key);i++)await p.waitForTimeout(100);
    const b=boards.get(key);assert.ok(b,'Priced API rows missing for '+key);const expected=new Set(b.rows.map(r=>String(r.playerId||r.name)));
    const dom=await p.locator('#points-grid-wrap tr[data-market-player]').evaluateAll(es=>es.map(e=>({key:e.dataset.marketPlayer,visible:getComputedStyle(e).display!=='none'})));
    assert.equal(dom.length,expected.size,key);assert.ok(dom.every(r=>expected.has(r.key)&&r.visible),key);
    assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    results.push({at:new Date().toISOString(),browser:type.name(),width,gameId:game,book,metric,apiPlayers:expected.size,visiblePlayers:dom.length,unmatchedPlayers:new Set(b.rows.filter(r=>!r.playerId).map(r=>r.sportsbookName||r.name)).size,sourceAt:b.pricesAt,apiStatus:b.status,providerCoverage:b.coverage?.status,status:'PASS'});
   }
   await p.waitForSelector('#coverage-summary');assert.match(await p.locator('#coverage-summary').textContent(),/Coverage (Unknown|Partial|Unavailable|Complete)/);await p.locator('#points-coverage>summary').click();assert.match(await p.locator('#coverage-details').textContent(),new RegExp(book==='fanduel'?'FanDuel':'bet365'));
   await p.screenshot({path:`${dir}/screenshots/live-${type.name()}-${book}-${game}.png`});
   assert.deepEqual(errors,[]);await context.close();
  }
  await browser.close();
 }
 fs.writeFileSync(dir+'/live-browser-results.json',JSON.stringify({at:new Date().toISOString(),results,productionBetOrQuoteWrites:0,errors:[]},null,2)+'\n');console.log('PASS',results.length,'live board comparisons');
})().catch(e=>{fs.writeFileSync(dir+'/live-browser-results.json',JSON.stringify({results,error:e.stack},null,2));console.error(e);process.exit(1)});
