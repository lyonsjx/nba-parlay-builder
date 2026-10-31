// Synthetic, credential-free full-page journeys. No provider or production requests.
const assert=require('node:assert/strict'),http=require('node:http'),fs=require('node:fs'),path=require('node:path');
let playwright;try{playwright=require('playwright');}catch{playwright=require(process.env.COURTSIDE_PLAYWRIGHT||'/Users/jameslyons/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');}
const root=path.resolve(__dirname,'..'),out=process.env.COURTSIDE_BROWSER_OUTPUT||'/tmp/courtside-connected-research';fs.mkdirSync(out,{recursive:true});
const now='2026-10-29T20:00:00Z',tip='2026-10-30T02:00:00Z',gid='0022600146',results=[],errors=[],browsers=[];let activePage;
const game={id:gid,status:1,statusText:'Pregame',startsAt:tip,away:{id:1610612763,abbreviation:'MEM',name:'Memphis'},home:{id:1610612757,abbreviation:'POR',name:'Portland'}};
const people=[{id:'101',name:'Synthetic Guard',team:'MEM'},{id:'102',name:'Synthetic Center',team:'POR'},{id:'103',name:'Synthetic Wing',team:'MEM'}];
const categories=[['PTS','Points','PTS'],['REB','Rebounds','REB'],['AST','Assists','AST'],['FG3M','Threes','3PM']].map(([metric,label,short])=>({metric,label,short}));
const rows=people.flatMap(p=>categories.flatMap(c=>(c.metric==='FG3M'?[1,2,3]:c.metric==='PTS'?[5,10,15,20,25,30,35,40]:[2,4,6,8,10,12]).map(threshold=>({id:`${gid}:${p.id}:${c.metric}:${threshold}`,gameId:gid,gameLabel:'MEM @ POR',book:'fanduel',playerId:p.id,name:p.name,team:p.team,metric:c.metric,threshold,american:-200,decimal:1.5,teamId:p.team==='MEM'?1610612763:1610612757,checkedAt:now,updatedAt:now,startsAt:tip,gameStatus:1,historyStatus:'ready',season:{n:12,hits:8,pct:66.67},tier:'Review',breakEven:66.67}))));
const games=(p,year)=>Array.from({length:12},(_,i)=>({id:`000${year}${String(i).padStart(3,'0')}`,date:`${year}-10-${String(28-i).padStart(2,'0')}`,team:p.team,opponent:p.team==='MEM'?'POR':'MEM',venue:i%2?'home':'away',MIN:24+i%8,PTS:8+i*2,REB:3+i%6,AST:1+i%5,FG3M:i%4,result:'W'}));
let failResearch=false,changedPrice=false,lateResponse=0;
const json=(res,value,status=200)=>{res.writeHead(status,{'Content-Type':'application/json','Cache-Control':'no-store'});res.end(JSON.stringify(value));};
const server=http.createServer(async(req,res)=>{
 const u=new URL(req.url,'http://local'),q=u.searchParams;
 if(u.pathname.startsWith('/api/')){
  if(req.method!=='GET'&&u.pathname!=='/api/performance')return json(res,{error:'Mutation disabled in synthetic fixture'},403);
  if(u.pathname==='/api/bootstrap')return json(res,{currentSeason:'2026-27',teams:Object.values({a:game.away,h:game.home}).map(t=>({...t,full_name:t.name})),propCategories:categories,sportsbooks:['fanduel','bet365'].map(key=>({key,label:key==='fanduel'?'FanDuel':'bet365',source:'Synthetic fixture',categories}))});
  if(u.pathname==='/api/tonight')return json(res,{date:'2026-10-29',season:'2026-27',fetchedAt:now,games:[game]});
  if(u.pathname==='/api/game-roster')return json(res,{game,season:'2026-27',teams:['away','home'].map(side=>({side,team:game[side],players:people.filter(p=>p.team===game[side].abbreviation)}))});
  if(u.pathname==='/api/players')return json(res,{players:people.map(p=>({...p,full_name:p.name}))});
  if(u.pathname==='/api/prop-board'){
   if(lateResponse)await new Promise(r=>setTimeout(r,lateResponse));
   return json(res,{game,book:q.get('book')||'fanduel',metric:q.get('metric')||'PTS',status:'ready',rows:rows.filter(r=>r.metric===(q.get('metric')||'PTS')).map(r=>({...r,book:q.get('book')||'fanduel',...(changedPrice?{american:-250,decimal:1.4}:{})})),source:'Synthetic fixture',totalPlayers:3,completedPlayers:3,season:'2026-27',seasonType:'Regular Season'});
  }
  if(u.pathname==='/api/player-explorer'){
   if(failResearch)return json(res,{error:'Synthetic history outage'},503);
   return json(res,{game,gameId:gid,book:q.get('book')||'fanduel',season:'2026-27',priorSeason:'2025-26',options:people,directory:people,profiles:(q.get('players')||'').split(',').map(id=>people.find(p=>p.id===id)).filter(Boolean).map(p=>({...p,identityStatus:'verified',opponent:p.team==='MEM'?'POR':'MEM',current:games(p,2026),previous:games(p,2025),role:{warnings:['Recent minutes vary substantially']},historySources:[{season:'2026-27',available:true,fetchedAt:now}],markets:rows.filter(r=>r.playerId===p.id).map(r=>({...r,priceState:'current',priceAt:now,productionEstimate:null}))}))});
  }
  if(u.pathname==='/api/bets')return json(res,{bets:[]});
  if(u.pathname==='/api/pregame')return json(res,{players:[]});
  if(u.pathname==='/api/shadow/config')return json(res,{sampleLimit:12});
  if(u.pathname==='/api/version')return json(res,{release:'synthetic-ui-fixture'});
  return json(res,{error:'Not provided by synthetic fixture'},404);
 }
 const filename=path.resolve(root,'web','.'+(u.pathname==='/'?'/index.html':u.pathname));
 if(!filename.startsWith(path.join(root,'web')+path.sep)||!fs.existsSync(filename)){res.writeHead(404);return res.end();}
 const mime={'.html':'text/html','.js':'text/javascript','.mjs':'text/javascript','.css':'text/css','.json':'application/json','.svg':'image/svg+xml','.png':'image/png','.webp':'image/webp'}[path.extname(filename)]||'application/octet-stream';res.writeHead(200,{'Content-Type':mime});fs.createReadStream(filename).pipe(res);
});
const check=async(name,fn)=>{await fn();results.push({name,status:'PASS'});console.log('PASS',name);};
const research=page=>page.frameLocator('#player-research-dialog iframe');
const openResearch=async(page,selector)=>{await page.locator(selector).first().click();await research(page).locator('#pe-profiles .research-player').first().waitFor();return research(page);};
const stored=page=>page.evaluate(()=>JSON.parse(localStorage.getItem('courtside-book-drafts-v1')).fanduel);
const shot=(page,name)=>page.screenshot({path:path.join(out,name+'.png'),animations:'disabled'});
const mobileGeometry=page=>page.evaluate(()=>{
 const shell=document.querySelector('.mobile-shell'),nav=shell.querySelector('.mobile-nav'),box=shell.getBoundingClientRect(),style=getComputedStyle(shell),navBox=nav.getBoundingClientRect();
 return {top:box.top,bottom:box.bottom,height:box.height,visibleBottom:(visualViewport?.offsetTop||0)+(visualViewport?.height||innerHeight),navTop:navBox.top,navBottom:navBox.bottom,navHeight:navBox.height,paddingBottom:parseFloat(style.paddingBottom),border:parseFloat(style.borderTopWidth),reserved:parseFloat(getComputedStyle(document.body).paddingBottom),width:navBox.width,links:[...nav.children].map(a=>{const r=a.getBoundingClientRect();return {x:r.x,width:r.width,height:r.height,hit:document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)?.closest('a')===a};}),overflow:document.documentElement.scrollWidth>innerWidth+1};
});
const docked=async page=>{
 await page.waitForFunction(()=>Math.abs(document.querySelector('.mobile-shell').getBoundingClientRect().bottom-((visualViewport?.offsetTop||0)+(visualViewport?.height||innerHeight)))<2,undefined,{timeout:2000});
 const g=await mobileGeometry(page);
 assert.ok(Math.abs(g.bottom-g.visibleBottom)<2,'navigation must follow the visible viewport bottom');
 assert.ok(Math.abs(g.height-g.navHeight-g.paddingBottom-g.border)<2,'no unexplained empty navigation band');
 assert.ok(g.reserved>=g.height-1,'last content can scroll clear of the navigation');
 assert.ok(g.links.every(a=>a.height>=44&&a.hit),'every destination is reachable by touch');
 assert.equal(g.overflow,false);
};
const launch=async(engine)=>engine==='webkit'?playwright.webkit.launch({headless:true}):playwright.chromium.launch({headless:true,executablePath:process.env.COURTSIDE_CHROMIUM||'/Users/jameslyons/Library/Caches/ms-playwright/chromium-1248/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing'});
(async()=>{
 await new Promise(r=>server.listen(0,'127.0.0.1',r));const base=`http://127.0.0.1:${server.address().port}`;
 for(const engine of ['chromium','webkit']){
  const browser=await launch(engine);browsers.push(browser);
  for(const viewport of [{width:375,height:812},...(engine==='chromium'?[{width:1440,height:900}]:[])]){
   const tag=`${engine}-${viewport.width}`,context=await browser.newContext({viewport});
   await context.route('**/*',route=>new URL(route.request().url()).origin===base?route.continue():route.abort());
   const page=await context.newPage();activePage=page;page.setDefaultTimeout(12000);page.on('pageerror',e=>errors.push(tag+': '+e.message));await page.clock.install({time:new Date(now)});
   const original=rows.find(r=>r.playerId==='102'&&r.metric==='AST'&&r.threshold===2),other=rows.find(r=>r.playerId==='101'&&r.metric==='REB'&&r.threshold===6);
   await page.addInitScript(({original,other})=>{if(window===window.top)localStorage.setItem('courtside-book-drafts-v1',JSON.stringify({fanduel:{legs:[other,original],quoted:'+500',stake:'25'}}));},{original,other});
   await page.goto(base+`/?game=${gid}&book=fanduel&prop=PTS&season=2026-27&view=builder`);await page.locator('[data-point]').first().waitFor();
   if(viewport.width<768){
    await check(tag+' three navigation destinations use the full width',async()=>{
     const g=await mobileGeometry(page);
     assert.equal(g.links.length,3);
     assert.ok(g.links.every(a=>Math.abs(a.width-(g.width-6)/3)<2),'three equal columns without unused destinations');
    });
    await check(tag+' mobile navigation docks through scroll, resize and viewport recovery',async()=>{
     for(const size of [{width:320,height:640},{width:390,height:844},{width:430,height:932},viewport]){
      await page.setViewportSize(size);
      for(const y of [0,350,100000]){await page.evaluate(y=>scrollTo(0,y),y);await docked(page);}
     }
     // Desktop WebKit cannot display an iOS keyboard. Inject the API signals,
     // keeping this coverage distinct from an actual physical-device check.
     await page.evaluate(()=>{
      Object.defineProperty(visualViewport,'height',{configurable:true,value:520});
      Object.defineProperty(visualViewport,'offsetTop',{configurable:true,value:40});
      visualViewport.dispatchEvent(new Event('resize'));
     });
     await docked(page);await shot(page,tag+'-nav-reduced-viewport');
     await page.evaluate(()=>{
      Object.defineProperty(visualViewport,'offsetTop',{configurable:true,value:75});
      visualViewport.dispatchEvent(new Event('scroll'));
     });
     await docked(page);
     await page.evaluate(()=>{delete visualViewport.height;delete visualViewport.offsetTop;dispatchEvent(new Event('pageshow'));});
     await docked(page);
     await page.locator('.mobile-nav [data-mobile-section="slip"]').click();
     await page.locator('.points-slip input').first().focus();
     assert.equal(await page.locator('.mobile-shell').isVisible(),false);
     await page.locator('.mobile-slip-close').click();await docked(page);
     await page.setViewportSize({width:812,height:375});assert.equal(await page.locator('.mobile-shell').isVisible(),false);
     await page.setViewportSize(viewport);await docked(page);await shot(page,tag+'-nav-restored');
    });
   }
   if(process.env.COURTSIDE_NAV_ONLY){await context.close();continue;}
   await check(tag+' grid → research → Back preserves context and scroll',async()=>{
    assert.equal(await page.locator('.mobile-nav a').count(),3);
    await page.locator('#points-grid-wrap').evaluate(el=>{el.scrollLeft=150;el.scrollIntoView({block:'center'});});const pos=await page.evaluate(()=>({y:scrollY,x:document.querySelector('#points-grid-wrap').scrollLeft}));
    const f=await openResearch(page,'[data-market-info="101"]');await f.locator('[data-research-target="10"]').click();assert.match(await f.locator('.research-contract').textContent(),/10\+ PTS/);
    const box=await page.locator('#player-research-dialog').boundingBox();assert.equal(Math.round(box.height),viewport.height);assert.equal(Math.round(box.x+box.width),viewport.width);if(viewport.width>1000)assert.ok(box.width<=680);
    assert.equal(await f.locator('select').count(),0);assert.ok(await f.locator('.research-chart').isVisible());assert.match(await f.locator('.research-log').textContent(),/MIN/);await shot(page,tag+'-research');
    await page.locator('[data-player-context-close]').click();await page.waitForFunction(()=>!document.querySelector('dialog.player-context-dialog').open);
    await page.waitForFunction(p=>Math.abs(scrollY-p.y)<2&&Math.abs(document.querySelector('#points-grid-wrap').scrollLeft-p.x)<2,pos);
    assert.equal((await stored(page)).legs.length,2);assert.equal(new URL(page.url()).searchParams.get('prop'),'PTS');
   });
   await check(tag+' matchup search never chooses unrelated saved player',async()=>{
    await page.locator('[data-md-search]').click();const f=research(page);await f.locator('[data-research-player="103"]').waitFor();assert.equal(await f.locator('[data-research-player]').count(),3);assert.equal(await f.locator('#pe-profiles article').count(),0);await f.locator('[data-research-player="103"]').click();await f.locator('.research-player').waitFor();assert.match(await f.locator('#pe-title').textContent(),/Synthetic Wing/);await page.locator('[data-player-context-close]').click();
   });
   await check(tag+' exact slip leg, cross-stat comparison, explicit replacement and quote clearing',async()=>{
    if(viewport.width<1280)await page.locator('.mobile-nav [data-mobile-section="slip"]').click();
    const f=await openResearch(page,'#points-slip-legs [data-profile="102"]');assert.match(await f.locator('.research-contract').textContent(),/2\+ AST/);assert.match(await page.locator('[data-player-context-close]').textContent(),/My Slip/);
    await f.locator('#pe-compare').click();await f.locator('[data-research-player="103"]').click();await f.locator('[data-research-index="1"]').waitFor();await f.locator('[data-research-index="1"] [data-research-stat="PTS"]').click();await f.locator('[data-research-index="1"] [data-research-target="10"]').click();
    assert.match(await f.locator('#pe-comparison').textContent(),/2\+ AST/);assert.match(await f.locator('#pe-comparison').textContent(),/10\+ PTS/);await f.locator('[data-research-index="1"] .research-comparison-history summary').click();assert.ok(await f.locator('[data-research-index="1"] .research-log').isVisible());await shot(page,tag+'-compare');
    assert.equal((await stored(page)).legs[1].id,original.id);await f.locator('#pe-add').click();await f.locator('#pe-action-status').filter({hasText:'Leg replaced'}).waitFor();assert.equal(await f.locator('#pe-add').isDisabled(),true);const draft=await stored(page);assert.equal(draft.legs.length,2);assert.equal(draft.legs[1].id,`${gid}:103:PTS:10`);assert.equal(draft.legs[0].id,other.id);assert.equal(draft.quoted,'');await page.locator('[data-player-context-close]').click();await page.locator('.points-slip').waitFor({state:'visible'});await page.waitForFunction(id=>document.activeElement?.dataset.researchContract===id,`${gid}:103:PTS:10`);
   });
   await check(tag+' price changes and closed research cannot mutate the slip',async()=>{
    const f=await openResearch(page,'#points-slip-legs [data-profile="103"]');await f.locator('[data-research-target="15"]').click();const before=await stored(page);changedPrice=true;await f.locator('#pe-add').click();await f.locator('#pe-action-status').filter({hasText:'price changed'}).waitFor();assert.deepEqual(await stored(page),before);changedPrice=false;
    lateResponse=400;await f.locator('#pe-add').click();await page.locator('[data-player-context-close]').click();await page.waitForTimeout(500);assert.deepEqual(await stored(page),before);lateResponse=0;
   });
   await check(tag+' browser Back/Forward, Escape and failure recovery',async()=>{
    const f=await openResearch(page,'#points-slip-legs [data-profile="103"]');await page.goBack();assert.equal(await page.locator('#player-research-dialog').isVisible(),false);await page.goForward();await f.locator('.research-player').waitFor();await f.locator('[data-research-stat="REB"]').click();await page.keyboard.press('Escape');await page.waitForFunction(()=>!document.querySelector('#player-research-dialog').open);
    failResearch=true;await page.locator('#points-slip-legs [data-profile="103"]').click();await f.locator('[data-research-retry]').waitFor();failResearch=false;await f.locator('[data-research-retry]').click();await f.locator('.research-player').waitFor();await page.locator('[data-player-context-close]').click();assert.equal((await stored(page)).legs.length,2);
   });
   await check(tag+' adding from research returns to the grid without duplicating a submitted selection',async()=>{
    if(viewport.width<1280)await page.locator('.mobile-slip-close').click();
    const before=await stored(page),f=await openResearch(page,'[data-market-info="101"]');await f.locator('[data-research-target="15"]').click();await f.locator('#pe-add').click();await f.locator('#pe-action-status').filter({hasText:'Leg added'}).waitFor();assert.equal(await f.locator('#pe-add').isDisabled(),true);
    const after=await stored(page);assert.equal(after.legs.length,3);assert.deepEqual(after.legs.slice(0,2),before.legs);
    await page.locator('[data-player-context-close]').click();await page.waitForFunction(()=>document.activeElement?.dataset.marketInfo==='101');
    await page.locator(`[data-point="${gid}:101:PTS:15"]`).click();assert.equal((await stored(page)).legs.length,2);
    if(viewport.width<1280)await page.locator('.mobile-nav [data-mobile-section="slip"]').click();
   });
   await check(tag+' compact sizes, keyboard return, price expiry and light theme',async()=>{
    const f=await openResearch(page,'#points-slip-legs [data-profile="103"]');
    for(const size of (viewport.width===375?[[320,640],[812,375],[375,812]]:[[1440,900],[1024,768]])){
     await page.setViewportSize({width:size[0],height:size[1]});
     assert.ok(await f.locator('html').evaluate(el=>el.scrollWidth<=innerWidth+1),'research document overflow');
     assert.equal(await f.locator('[data-research-target="10"]').getAttribute('aria-pressed'),'true');
    }
    await page.setViewportSize(viewport);await f.locator('[data-research-target="15"]').click();
    await page.clock.fastForward(901000);await f.locator('#pe-add:disabled').waitFor();assert.match(await f.locator('#pe-action-status').textContent(),/fresh pregame/);
    await page.locator('[data-player-context-close]').click();await page.waitForFunction(()=>!document.body.classList.contains('research-open'));
    await page.evaluate(()=>localStorage.setItem('courtside-theme','light'));await openResearch(page,'#points-slip-legs [data-profile="103"]');assert.equal(await f.locator('html').getAttribute('data-theme'),'light');await shot(page,tag+'-light');await page.locator('[data-player-context-close]').click();
   });
   await context.close();
  }
  await browser.close();
 }
 assert.deepEqual(errors,[]);fs.writeFileSync(path.join(out,'results.json'),JSON.stringify({results,errors},null,2));
})().catch(async e=>{if(activePage){await activePage.screenshot({path:path.join(out,'failure.png')}).catch(()=>{});fs.writeFileSync(path.join(out,'failure.html'),await activePage.content().catch(()=>''));}console.error(e);fs.writeFileSync(path.join(out,'failure.txt'),String(e.stack));process.exitCode=1;}).finally(async()=>{for(const b of browsers)await b.close();server.close();});
