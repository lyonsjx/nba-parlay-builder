const assert=require('node:assert/strict'),fs=require('node:fs');
const {chromium,webkit}=require('/Users/jameslyons/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const root='http://127.0.0.1:8767',results=[];
async function add(p,mobile){
 if(mobile&&await p.locator('[data-market-toggle=PTS]').getAttribute('aria-expanded')!=='true')await p.locator('[data-market-toggle=PTS]').click();
 await p.locator('[data-point]:visible').first().click();
 await p.waitForFunction(()=>document.querySelector('#points-slip-count').textContent==='1');
}
async function open(p,mobile){if(mobile)await p.locator('.mobile-slip-summary').click();}
(async()=>{
 for(const engine of [chromium,webkit]){
  const label=engine===chromium?'chrome-desktop':'webkit-mobile',mobile=engine===webkit;
  const browser=await engine.launch({headless:true,...(mobile?{}:{channel:'chrome'})});
  for(const scenario of ['success','failed-save-retry','edited-during-save','book-switched-during-save']){
   const c=await browser.newContext({viewport:mobile?{width:375,height:812}:{width:1440,height:900},isMobile:mobile,hasTouch:mobile}),p=await c.newPage(),errors=[],posts=[];
   p.on('pageerror',e=>errors.push(e.message));
   let savedId;
   let fail=scenario==='failed-save-retry',release,start;
   const pending=new Promise(resolve=>{start=resolve;});
   const gate=new Promise(resolve=>{release=resolve;});
   await p.route('**/api/bets',async route=>{
    if(route.request().method()!=='POST')return route.continue();
    posts.push(route.request().postDataJSON());start();
    if(fail){fail=false;return route.fulfill({status:503,json:{error:'Isolated save failure'}});}
    if(scenario.endsWith('during-save'))await gate;
    const response=await route.fetch();savedId=(await response.json()).bet.id;await route.fulfill({response});
   });
   await p.clock.install({time:new Date('2026-10-23T16:00:00Z')});
   await p.request.post(root+'/fixture/reset',{data:{}});await p.goto(root+'/?game=0022600007&season=2026-27&book=fanduel');
   await p.locator('#points-book').waitFor();
   if(scenario==='book-switched-during-save'){
    await p.locator('#points-book').selectOption('bet365');await add(p,mobile);
    await p.locator('#points-book').selectOption('fanduel');
    await p.waitForFunction(()=>document.querySelector('#points-slip-count').textContent==='0');
   }
   await add(p,mobile);await open(p,mobile);
   await p.locator('#ticket-stake').fill('25');await p.locator('#ticket-boost').fill('30');
   await p.locator('.ticket-quote-options>summary').click();await p.locator('#ticket-quote').fill('+775');
   await p.locator('#bet-log-save').click();await pending;
   if(scenario==='failed-save-retry'){
    await p.waitForFunction(()=>!document.querySelector('#bet-log-save').disabled);
    assert.equal(await p.locator('#points-slip-count').textContent(),'1');
    assert.equal(await p.locator('#ticket-quote').inputValue(),'+775');
    assert.equal(await p.locator('#ticket-boost').inputValue(),'30');
    assert.match(await p.locator('#bet-log-save-note').textContent(),/Isolated save failure/);
    await p.locator('#bet-log-save').click();
   }else if(scenario==='edited-during-save'){
    await p.locator('#ticket-stake').fill('45');release();
   }else if(scenario==='book-switched-during-save'){
    if(mobile)await p.locator('.mobile-slip-close').click();
    await p.locator('#points-book').selectOption('bet365');
    await p.waitForFunction(()=>document.querySelector('#points-slip-count').textContent==='1');release();
   }
   await p.locator('#bet-log-dialog').waitFor();
   const requestId=posts[0].requestId;
   const data=await(await p.request.get(root+'/api/bets')).json(),saved=data.bets.filter(b=>b.id===savedId);
   assert.equal(saved.length,1);assert.equal(saved[0].stake,25);assert.equal(saved[0].boostPercent,30);assert.equal(saved[0].quotedAmerican,775);
   const retained=scenario.endsWith('during-save');
   assert.equal(await p.locator('#points-slip-count').textContent(),retained?'1':'0');
   if(scenario==='edited-during-save')assert.equal(await p.locator('#ticket-stake').inputValue(),'45');
   if(!retained){
    assert.equal(await p.locator('#ticket-quote').inputValue(),'');assert.equal(await p.locator('#ticket-boost').inputValue(),'0');assert.equal(await p.locator('#bet-log-save').isDisabled(),true);
    assert.equal(await p.locator('.point-price[aria-pressed=true]').count(),0);
   }
   if(scenario==='failed-save-retry'){assert.equal(posts.length,2);assert.equal(posts[0].requestId,posts[1].requestId);}
   await p.reload();await p.locator('#points-book').waitFor();
   await p.waitForFunction(count=>document.querySelector('#points-slip-count').textContent===count,retained?'1':'0');
   const drafts=await p.evaluate(()=>JSON.parse(localStorage.getItem('courtside-book-drafts-v1')));
   if(!retained)assert.equal(drafts.fanduel.legs.length,0);
   if(scenario==='edited-during-save')assert.equal(drafts.fanduel.stake,'45');
   if(scenario==='book-switched-during-save'){assert.equal(drafts.bet365.legs.length,1);assert.equal(drafts.fanduel.legs.length,1);}
   assert.deepEqual(errors,[]);
   results.push({browser:label,scenario,status:'PASS',persistedAfterReload:true});console.log('PASS',label,scenario);
   await c.close();
  }
  await browser.close();
 }
 fs.writeFileSync('reports/sgp-pricing-intelligence/regression-artifacts/slip-results.json',JSON.stringify({results,productionJournalWrites:false,source:'Recorded markets; actual BetStore in a temporary SQLite database'},null,2)+'\n');
})().catch(e=>{console.error(e);process.exit(1);});
