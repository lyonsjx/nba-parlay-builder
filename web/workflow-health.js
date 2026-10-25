import {requestJSON,workflowEvents} from './workflow-client.mjs';
const details=document.createElement('details');details.className='workflow-health';details.innerHTML='<summary>Workflow health</summary><p role="status">Expand to read diagnostics.</p><button type="button">Check workflows</button><pre></pre>';
(document.querySelector('main')||document.body).prepend(details);
let pending=false;
async function refresh(){if(pending)return;pending=true;try{const d=await requestJSON('/api/workflows');details.querySelector('p').textContent='Recent request and worker diagnostics. Missing feed coverage is separate from an application error.';details.querySelector('pre').textContent=JSON.stringify({...d,browser:workflowEvents(),versionState:document.documentElement.dataset.courtsideVersionState||'unavailable'},null,2);}catch(e){details.querySelector('p').textContent=e.message;}finally{pending=false;}}
details.addEventListener('toggle',()=>{if(details.open)void refresh();});details.querySelector('button').onclick=refresh;
let sent=0;for(const kind of ['error','unhandledrejection'])window.addEventListener(kind,()=>{if(sent++>=5)return;void requestJSON('/api/workflows',{data:{kind,path:location.pathname},timeoutMs:5000}).catch(()=>{});});
window.addEventListener('courtside:version',({detail:v})=>{if(v.frontend?.browserMatches===false){details.querySelector('summary').textContent='App update available';details.querySelector('p').textContent='This tab has an older frontend. Your selections remain saved; reload when ready.';}});
