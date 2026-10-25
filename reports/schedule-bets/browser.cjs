const assert=require('node:assert/strict'),fs=require('node:fs');
const {chromium,webkit}=require('/Users/jameslyons/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const root='http://127.0.0.1:8767',results=[];
const card=(p,id)=>p.locator(`#tonight-games [data-game="${id}"]`);
const badge=(p,id,book)=>card(p,id).locator(`[data-bet-book="${book}"]`);
const count=async(p,id,book,n)=>{await p.waitForFunction(({id,book,n})=>document.querySelector(`#tonight-games [data-game="${id}"] [data-bet-book="${book}"] b`)?.textContent===String(n),{id,book,n});};
(async()=>{
 for(const engine of [chromium,webkit]){
  const mobile=engine===webkit,label=mobile?'webkit-mobile':'chrome-desktop';
  const browser=await engine.launch({headless:true,...(mobile?{}:{channel:'chrome'})}),c=await browser.newContext({viewport:mobile?{width:375,height:812}:{width:1440,height:900},isMobile:mobile,hasTouch:mobile}),p=await c.newPage(),errors=[];
  p.on('pageerror',e=>errors.push(e.message));let lastSaved,failGet=false;
  await p.request.post(root+'/fixture/reset',{data:{}});
  await p.route('**/api/tonight',async route=>{
   const response=await route.fetch(),data=await response.json();
   data.games.push(...Array.from({length:10},(_,i)=>({...structuredClone(data.games[0]),id:'00226999'+String(i).padStart(2,'0')})));
   await route.fulfill({json:data});
  });
  await p.route('**/api/bets',async route=>{
   if(route.request().method()==='POST'){
    const response=await route.fetch();lastSaved=(await response.json()).bet;failGet=true;
    return route.fulfill({response});
   }
   if(failGet)return route.fulfill({status:503,json:{error:'Isolated journal refresh failure'}});
   return route.continue();
  });
  await p.clock.install({time:new Date('2026-10-23T16:00:00Z')});await p.goto(root+'/?game=0022600007&season=2026-27&book=fanduel');
  await count(p,'0022600007','fanduel',3);await count(p,'0022600007','bet365',1);await count(p,'0022600010','fanduel',1);
  assert.equal(await badge(p,'0022600010','bet365').count(),0);
  assert.equal(await card(p,'0022699900').locator('.game-bets').isHidden(),true);
  assert.match(await card(p,'0022600007').getAttribute('aria-label'),/Logged bets: FanDuel 3, bet365 1/);
  assert.equal(await p.locator('#bet-log-count').textContent(),'4');
  results.push({browser:label,scenario:'Distinct tickets per game and book; multi-leg deduplication; multi-game attribution; archived excluded; settled included',status:'PASS'});
  await p.screenshot({path:`reports/schedule-bets/screenshots/${label}.png`});
  if(mobile)await p.locator('[data-market-toggle=PTS]').click();
  await p.locator('[data-point]:visible').first().click();if(mobile)await p.locator('.mobile-slip-summary').click();
  await p.locator('#bet-log-save').click();await p.locator('#bet-log-dialog').waitFor();
  await count(p,'0022600007','fanduel',4);assert.equal(await p.locator('#points-slip-count').textContent(),'0');
  await p.locator(`[data-bet-id="${lastSaved.id}"]`).waitFor();
  results.push({browser:label,scenario:'Confirmed save immediately updates badge and clears slip even if subsequent journal refresh fails',status:'PASS'});
  failGet=false;await p.locator(`[data-archive="${lastSaved.id}"]`).click();await count(p,'0022600007','fanduel',3);
  await p.locator('#bet-log-filter').selectOption('archived');await p.locator(`[data-archive="${lastSaved.id}"]`).click();await count(p,'0022600007','fanduel',4);
  await p.locator('#bet-log-dialog .close-dialog').click();
  if(await p.locator('.mobile-slip-close').isVisible())await p.locator('.mobile-slip-close').click();
  await p.reload();await count(p,'0022600007','fanduel',4);
  results.push({browser:label,scenario:'Archive/restore update counts; counts survive reload',status:'PASS'});
  await card(p,'0022600010').click();assert.equal(await card(p,'0022600010').getAttribute('aria-pressed'),'true');await count(p,'0022600010','fanduel',1);await count(p,'0022600007','fanduel',4);
  await card(p,'0022600010').focus();await p.locator('#tonight-games').evaluate(el=>el.scrollLeft=200);const before=await p.locator('#tonight-games').evaluate(el=>el.scrollLeft);
  await p.evaluate(()=>document.dispatchEvent(new Event('visibilitychange')));await p.waitForTimeout(250);
  assert.equal(await card(p,'0022600010').evaluate(el=>el===document.activeElement),true);
  assert.equal(await p.locator('#tonight-games').evaluate(el=>el.scrollLeft),before);
  results.push({browser:label,scenario:'Game selection preserved; background journal refresh retains schedule focus and scroll',status:'PASS'});
  const layout=[];
  for(const width of mobile?[320,375,390,430]:[1024,1280,1440]){
   await p.setViewportSize({width,height:mobile?812:900});await p.waitForTimeout(100);
   assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),`${width} document overflow`);
   const sizes=await card(p,'0022600007').locator('.game-bets').evaluate(el=>({width:el.clientWidth,scroll:el.scrollWidth,cardHeight:el.closest('button').getBoundingClientRect().height,badges:[...el.children].map(e=>({width:e.clientWidth,scroll:e.scrollWidth,height:e.getBoundingClientRect().height}))}));
   assert.ok(sizes.scroll<=sizes.width+1);assert.ok(sizes.badges.every(b=>b.scroll<=b.width+1));layout.push({width,...sizes});
  }
  assert.deepEqual(errors,[]);results.push({browser:label,scenario:'Compact badges fit phone and desktop cards without horizontal page overflow',status:'PASS',layout});
  console.log('PASS',label,'all schedule badge scenarios');await c.close();await browser.close();
 }
 fs.writeFileSync('reports/schedule-bets/browser-results.json',JSON.stringify({results,productionJournalWrites:false,upstreamOddsRequests:0,source:'Recorded markets; temporary SQLite BetStore'},null,2)+'\n');
})().catch(e=>{console.error(e);process.exit(1)});
