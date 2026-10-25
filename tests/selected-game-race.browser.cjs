const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const{chromium}=require('/Users/jameslyons/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
(async()=>{const b=await chromium.launch({channel:'chrome',headless:true}),p=await b.newPage({viewport:{width:375,height:812},isMobile:true,hasTouch:true});
try{
 await p.clock.install({time:new Date('2026-10-23T16:00:00Z')});await p.goto('http://127.0.0.1:8767/?game=0022600007&season=2026-27&book=fanduel#lab');await p.locator('#lab-generate').waitFor();
 await p.request.post('http://127.0.0.1:8767/fixture/config',{data:{delay:.4}});await p.locator('#lab-generate').click();await p.waitForFunction(()=>document.querySelector('#lab-generate').disabled);
 await p.locator('.mobile-nav [data-mobile-section=builder]').click();await p.locator('#tonight-games [data-game="0022600010"]').click();await p.locator('.mobile-nav [data-mobile-section=lab]').click();
 await p.waitForTimeout(1600);assert.equal(await p.locator('[data-lab-copy]').count(),0);assert.equal(await p.locator('#lab-generate').isDisabled(),false);assert.match(await p.locator('#lab-result-status').textContent(),/Matchup.*changed/);
 await p.locator('#lab-generate').scrollIntoViewIfNeeded();await p.locator('#lab-generate').click();await p.waitForFunction(()=>!document.querySelector('#lab-generate').disabled);await p.locator('[data-lab-copy="0"]').waitFor();
 const trace=await(await p.request.get('http://127.0.0.1:8767/fixture/status')).json(),last=trace.requests.filter(([m,u])=>m==='GET'&&u.startsWith('/api/parlay/jobs/')).at(-1)[1],job=await(await p.request.get('http://127.0.0.1:8767'+last)).json();assert.equal(job.settings.gameId,'0022600010');assert.ok(job.result.primary.legs.every(l=>l.gameId==='0022600010'));
 const out={name:'Changing schedule during discovery cancels old result and uses the new selected game',status:'PASS'};const file=path.resolve(__dirname,'../reports/same-game-parlay/browser-race.json');fs.writeFileSync(file,JSON.stringify(out,null,2));console.log('PASS',out.name);
}finally{await b.close();}})().catch(e=>{console.error(e);process.exitCode=1});
