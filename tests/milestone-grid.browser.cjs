/* Recorded feed -> real board importer replay; missing history stays unavailable. */
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const{chromium,webkit}=require(process.env.PLAYWRIGHT_PATH||'/Users/jameslyons/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const base=process.env.BASE_URL||'http://127.0.0.1:8772',raw=process.env.FIXTURE||'reports/milestone-grid/raw',out=process.env.OUTPUT||raw+'/browser.json',results=[];
assert.equal(new URL(base).hostname,'127.0.0.1');
const read=name=>JSON.parse(fs.readFileSync(path.join(raw,name))),boards=read('replay-boards.json'),tonight=read('tonight.json'),roster=read('roster.json');
const targets={PTS:[5,10,15,20,25,30,35,40,45],REB:[2,4,6,8,10,12,14,16],AST:[2,4,6,8,10,12,14],FG3M:[1,2,3,4,5,6,7,8]};
const setClock=async(c,at)=>c.addInitScript(at=>{const N=Date,ms=N.parse(at);window.Date=class extends N{constructor(...args){super(...(args.length?args:[ms]));}static now(){return ms;}};},at);
(async()=>{for(const engine of[chromium,webkit]){const b=await engine.launch(engine===chromium?{channel:'chrome',headless:true}:{headless:true});try{for(const[width,height]of[[375,812],[1440,1000]]){
 const c=await b.newContext({viewport:{width,height},isMobile:width<600,hasTouch:width<600});await c.route('https://**',r=>r.abort());await setClock(c,'2026-10-27T00:40:00Z');
 await c.route('**/api/tonight',r=>r.fulfill({json:tonight}));await c.route('**/api/game-roster?*',r=>r.fulfill({json:roster}));await c.route('**/api/live-game?*',r=>r.fulfill({json:{game:roster.game,players:{},fetchedAt:tonight.fetchedAt}}));
 await c.route('**/api/prop-board?*',r=>{const m=new URL(r.request().url()).searchParams.get('metric');return r.fulfill({json:boards[m]||{...boards.PTS,metric:m,rows:[]}});});
 const p=await c.newPage(),errors=[];p.on('pageerror',e=>errors.push(e.message));await p.goto(base+'/?book=fanduel&game=0022600126&prop=PTS&tab=props');
 for(const metric of['PTS','REB','AST','FG3M','PTS']){
  await p.locator('#prop-tab-'+metric).click();await p.waitForFunction(metric=>document.querySelector('#points-grid-wrap thead th')?.textContent.includes(metric==='FG3M'?'3PM':metric),metric);
  const grid=p.locator('#points-grid-wrap');const rows=boards[metric].rows;
  assert.equal(await grid.locator('tbody tr[data-market-player]').count(),new Set(rows.map(r=>r.playerId)).size);
  assert.deepEqual(new Set(await grid.locator('[data-point]').evaluateAll(es=>es.map(e=>e.dataset.point))),new Set(rows.map(r=>r.id)));
  const headers=await grid.locator('thead th').evaluateAll(es=>es.slice(1).map(e=>parseInt(e.textContent)));assert.deepEqual(headers,targets[metric]);
  assert.ok((await grid.locator('button[data-point]').first().getAttribute('aria-label')).includes('Saved price'));
  const sticky=grid.locator('tbody td:first-child').first(),x=(await sticky.boundingBox()).x;
  await p.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));await grid.evaluate(el=>el.scrollLeft=el.scrollWidth);await p.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));const geometry=await grid.evaluate(el=>({scroll:el.scrollLeft,width:el.clientWidth,content:el.scrollWidth,last:el.querySelector('thead th:last-child').getBoundingClientRect().right,right:el.getBoundingClientRect().right}));
  if(geometry.content>geometry.width){assert.ok(geometry.scroll>0,JSON.stringify(geometry));assert.ok(Math.abs((await sticky.boundingBox()).x-x)<2);assert.ok(geometry.last<=geometry.right+2);}
  assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  await grid.evaluate(el=>el.scrollLeft=0);const price=grid.locator('button[data-point]:not(:disabled)').first(),id=await price.getAttribute('data-point');await price.click();await p.waitForFunction(id=>document.querySelector('[data-point="'+CSS.escape(id)+'"]')?.getAttribute('aria-pressed')==='true',id);assert.equal(await p.locator('#points-slip-count').innerText(),'1');await price.click();await p.waitForFunction(()=>document.getElementById('points-slip-count').textContent==='0');
  results.push({browser:engine.name(),width,metric,players:new Set(rows.map(r=>r.playerId)).size,contracts:rows.length,headers,geometry,selection:'exact saved reference add/remove',passed:true});
  if(metric==='PTS'&&engine===chromium)await grid.screenshot({path:path.join(path.dirname(out),`grid-${width}.png`)});
 }
 assert.deepEqual(errors,[]);await c.close();
 // Existing bet365 captured board, through visible buttons instead of seeded drafts.
 const bc=await b.newContext({viewport:{width,height},isMobile:width<600,hasTouch:width<600});await bc.route('https://**',r=>r.abort());await setClock(bc,'2026-10-26T20:30:00Z');const bp=await bc.newPage();await bp.goto(base+'/?book=bet365&game=0022600121&prop=REB&tab=props');await bp.waitForSelector('#points-grid-wrap [data-point]');const button=bp.locator('#points-grid-wrap [data-point]:not(:disabled)').first(),bid=await button.getAttribute('data-point');await button.click();await bp.waitForFunction(id=>document.querySelector('[data-point="'+CSS.escape(id)+'"]')?.getAttribute('aria-pressed')==='true',bid);assert.equal(await bp.locator('#points-slip-count').innerText(),'1');results.push({browser:engine.name(),width,book:'bet365',case:'captured grid and visible selection',passed:true});await bc.close();
 }}finally{await b.close();}}fs.writeFileSync(out,JSON.stringify({passed:true,source:'accepted recorded markets, actual import path, synthetic empty history, offline browser',results},null,2));console.log(results.length+' browser cases passed');})().catch(e=>{fs.writeFileSync(out,JSON.stringify({passed:false,error:String(e),results},null,2));console.error(e);process.exitCode=1;});
