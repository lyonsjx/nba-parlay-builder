/* Isolated static fixture. No providers, credentials, collector or production writes. */
const {chromium,webkit}=require('/Users/jameslyons/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const http=require('node:http'),fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'../..'),out=__dirname;
const base=JSON.parse(fs.readFileSync(path.join(out,'example-briefing.json')));let mode='example',historyRequests=0;const mutations=[];
const server=http.createServer((q,r)=>{
 if(q.method!=='GET'){mutations.push(q.method);r.writeHead(405).end();return;}
 const p=new URL(q.url,'http://fixture').pathname;
 if(p==='/daily-briefing-data/index.json'){
  if(mode==='waiting'){r.writeHead(404).end();return;}
  r.setHeader('Content-Type','application/json');r.end(JSON.stringify({days:[{date:base.slateDate,url:'/daily-briefing-data/history/example.json'},{date:'2026-10-23',url:'/daily-briefing-data/history/previous.json'}]}));return;
 }
 if(p==='/daily-briefing-data/status.json'){r.setHeader('Content-Type','application/json');r.end(JSON.stringify(mode==='waiting'?{status:'waiting',targetDate:base.slateDate,reason:'Waiting for saved final results.'}:{status:'published'}));return;}
 if(p.startsWith('/daily-briefing-data/history/')){
  historyRequests++;const b=structuredClone(base);
  if(p.endsWith('/previous.json'))b.slateDate='2026-10-23';
  if(mode==='confirmed'){b.financial={...b.financial,complete:true,confirmedTickets:8,grossReturnedCents:57068,netCents:37068,roi:1.8534};}
  r.setHeader('Content-Type','application/json');r.end(JSON.stringify(b));return;
 }
 if(['/postgame-diagnostics.js','/insights.js','/portfolio-risk-ui.mjs'].includes(p)){r.setHeader('Content-Type','text/javascript');r.end('// Unrelated widgets disabled in isolated component QA.');return;}
 const file=path.join(root,'web',p==='/'?'postgame-diagnostics.html':p);
 if(!file.startsWith(path.join(root,'web')+path.sep)||!fs.existsSync(file)){r.writeHead(404).end();return;}
 const ext=path.extname(file);r.setHeader('Content-Type',({'.html':'text/html','.css':'text/css','.js':'text/javascript','.mjs':'text/javascript','.svg':'image/svg+xml'})[ext]||'text/plain');r.end(fs.readFileSync(file));
});
(async()=>{
 await new Promise(ok=>server.listen(0,'127.0.0.1',ok));const url='http://127.0.0.1:'+server.address().port,results=[];
 for(const [name,engine,width,height] of [['chromium-mobile',chromium,375,812],['webkit-mobile',webkit,375,812],['chromium-desktop',chromium,1440,1000]]){
  const browser=await engine.launch({headless:true,executablePath: name.startsWith('webkit')?'/Users/jameslyons/Library/Caches/ms-playwright/webkit-2336/pw_run.sh':'/Users/jameslyons/Library/Caches/ms-playwright/chromium-1248/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing'});const page=await browser.newPage({viewport:{width,height}});const errors=[];page.on('pageerror',e=>errors.push(String(e)));
  mode='example';await page.goto(url);await page.locator('.db-money').waitFor();await page.locator('#daily-briefing').scrollIntoViewIfNeeded();
  assert(await page.locator('#daily-briefing').innerText().then(t=>t.includes('Unreconciled')));
  const bounds=await page.evaluate(()=>({viewport:innerWidth,scroll:document.documentElement.scrollWidth,section:document.querySelector('#daily-briefing').getBoundingClientRect().width,words:document.querySelector('[data-db-content]').innerText.split(/\s+/).length}));assert(bounds.scroll<=width,'Horizontal overflow');
  await page.screenshot({path:path.join(out,name+'.png')});
  await page.selectOption('[data-db-date]','2026-10-23');await page.waitForFunction(()=>document.querySelector('.db-date').textContent.startsWith('2026-10-23'));
  await page.locator('.db-details summary').click();await page.waitForFunction(()=>document.querySelector('.db-details').open);assert(await page.locator('.db-details').innerText().then(t=>t.includes('Jock Landale')));
  await page.selectOption('[data-db-date]',base.slateDate);await page.waitForFunction(()=>document.querySelector('.db-date').textContent.startsWith('2026-10-24'));
  mode='waiting';await page.reload();await page.waitForFunction(()=>document.querySelector('[data-db-status]').textContent.includes('automatically'));assert(await page.locator('[data-db-content]').innerText()==='');
  mode='confirmed';await page.reload();await page.locator('.db-money').waitFor();assert(await page.locator('.db-money').innerText().then(t=>t.includes('$370.68')));
  results.push({name,...bounds,errors,historySwitch:true,details:true,waiting:true,confirmedFixture:true});assert.equal(errors.length,0);await browser.close();
 }
 assert.equal(mutations.length,0);fs.writeFileSync(path.join(out,'browser-results.json'),JSON.stringify({results,mutations,historyRequests,scope:'Headless isolated static component QA; unrelated widgets stubbed. Synthetic confirmed cash is only a UI fixture. No display settings changed.'},null,2)+'\n');console.log(JSON.stringify(results));server.close();
})().catch(e=>{console.error(e);server.close();process.exit(1);});
