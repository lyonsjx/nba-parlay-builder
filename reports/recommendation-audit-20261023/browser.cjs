const fs=require('node:fs'),assert=require('node:assert/strict');
const {chromium,webkit}=require('/Users/jameslyons/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
(async()=>{
 fs.mkdirSync('reports/recommendation-audit-20261023/screenshots',{recursive:true});const results=[];
 for(const engine of [chromium,webkit]){
  const mobile=engine===webkit,label=mobile?'webkit-mobile':'chrome-desktop',browser=await engine.launch({headless:true,...(mobile?{}:{channel:'chrome'})});
  const p=await browser.newPage({viewport:mobile?{width:375,height:812}:{width:1440,height:1000},isMobile:mobile,hasTouch:mobile}),errors=[];p.on('pageerror',e=>errors.push(e.message));
  await p.goto('http://127.0.0.1:8767/shadow-validation.html');await p.locator('#recommendation-audit').waitFor();
  assert.deepEqual(await p.locator('#audit-counts strong').allTextContents(),['82','36','2','1','17 / 36']);
  assert.match(await p.locator('#audit-summary').textContent(),/80.9%.*47.2%.*134 settled snapshots/);
  const first=await p.locator('#audit-misses tr').first().textContent();assert.match(first,/Marvin Bagley III.*5\+ PTS.*287.7%75 \/ 825/);
  await p.screenshot({path:`reports/recommendation-audit-20261023/screenshots/${label}.png`,fullPage:false});
  await p.locator('.audit-details>summary').click();assert.match(await p.locator('#audit-history').textContent(),/78 settled primary tickets/);assert.match(await p.locator('#audit-engines').textContent(),/multi-objective-beam-v1/);assert.match(await p.locator('#audit-grading').textContent(),/agree for all settled/);
  for(const width of mobile?[320,375,430]:[1024,1440]){
   await p.setViewportSize({width,height:mobile?812:1000});assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),`${label} overflow ${width}`);
  }
  assert.deepEqual(errors,[]);results.push({browser:label,realSnapshotCounts:true,dominantFailures:true,capturePolicy:true,noOverflow:true,noJsErrors:true});
  await p.goto('file:///Users/jameslyons/projects/courtside-fanduel-source-staging-20261023/reports/recommendation-audit-20261023/report.html');assert.match(await p.title(),/Recommendation audit/);assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));await p.screenshot({path:`reports/recommendation-audit-20261023/screenshots/${label}-report.png`});
  await browser.close();console.log('PASS',label);
 }
 fs.writeFileSync('reports/recommendation-audit-20261023/browser-results.json',JSON.stringify({results,productionMutations:false},null,2)+'\n');
})().catch(e=>{console.error(e);process.exit(1)});
