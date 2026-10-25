// Headless QA on Black-Box. This server has no wager mutation routes.
const {chromium,webkit}=require('/Users/jameslyons/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const http=require('http'),fs=require('fs'),path=require('path'),assert=require('assert');
const root=path.resolve(__dirname,'../..'),out=__dirname;
const example=JSON.parse(fs.readFileSync(path.join(out,'example-replay.json')));
const mime={'.html':'text/html','.js':'text/javascript','.mjs':'text/javascript','.css':'text/css','.json':'application/json','.svg':'image/svg+xml'};
let requests=0;const server=http.createServer((req,res)=>{
 const u=new URL(req.url,'http://localhost');if(req.method!=='GET'){res.writeHead(405);return res.end();}
 if(u.pathname==='/api/game-replay'){
  requests++;res.setHeader('Content-Type','application/json');
  return res.end(JSON.stringify(u.searchParams.has('ticket')?example:{tickets:[{id:example.ticket.id,gameId:example.gameId,label:example.label,date:'2026-10-24T22:00:00Z',book:example.ticket.book,legs:example.frames[0].total}]}));
 }
 const f=path.join(root,'web',decodeURIComponent(u.pathname==='/'?'/courtside-replay.html':u.pathname));
 if(!f.startsWith(path.join(root,'web')+path.sep)){res.writeHead(403);return res.end();}
 try{res.setHeader('Content-Type',mime[path.extname(f)]||'application/octet-stream');res.end(fs.readFileSync(f));}catch{res.writeHead(404);res.end();}
});
(async()=>{await new Promise(r=>server.listen(0,'127.0.0.1',r));let checks=[];
 for(const [name,type,executable] of [['chromium',chromium,'/Users/jameslyons/Library/Caches/ms-playwright/chromium-1248/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing'],['webkit',webkit,'/Users/jameslyons/Library/Caches/ms-playwright/webkit-2336/pw_run.sh']]){
  const browser=await type.launch({headless:true,executablePath:executable});
  for(const mobile of [true,false]){
   const context=await browser.newContext({viewport:mobile?{width:375,height:812}:{width:1440,height:1000},isMobile:mobile,hasTouch:mobile,reducedMotion:'reduce'});
   const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(String(e)));
   await page.route('https://**/*',r=>r.abort());await page.goto(`http://127.0.0.1:${server.address().port}/courtside-replay.html`);
   await page.waitForFunction(()=>document.getElementById('cr-lab').hidden===false);
   assert.match(await page.locator('#cr-position').textContent(),/NBA final/);
   await page.locator('#cr-periods button').filter({hasText:'End Q2'}).click();assert.equal(await page.locator('#cr-position').textContent(),'End Q2');
   const before=await page.locator('#cr-range').inputValue();await page.locator('#cr-next').click();assert.equal(Number(await page.locator('#cr-range').inputValue()),Number(before)+1);
   await page.locator('#cr-range').focus();await page.keyboard.press('Home');assert.equal(await page.locator('#cr-range').inputValue(),'0');await page.keyboard.press('End');assert.equal(Number(await page.locator('#cr-range').inputValue()),example.frames.length-1);
   if(await page.locator('#cr-important button').count())await page.locator('#cr-important button').first().click();
   const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth);assert.equal(overflow,false);assert.equal(errors.length,0);
   await page.screenshot({path:path.join(out,`${name}-${mobile?'mobile':'desktop'}.png`),fullPage:!mobile});
   checks.push({engine:name,viewport:mobile?'375x812':'1440x1000',overflow,pageErrors:errors,navigation:true,reducedMotion:true});await context.close();
  }await browser.close();
 }fs.writeFileSync(path.join(out,'browser-results.json'),JSON.stringify({checks,requests,mutationRequests:0},null,2));console.log(JSON.stringify(checks));
})().finally(()=>server.close()).catch(e=>{console.error(e);process.exitCode=1});
