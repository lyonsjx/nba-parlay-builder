import {loadStyle} from './lazy-style.mjs';
export function setupDeferredAdvisor(config){
 const host=config.root||document.getElementById('betslip-advisor');let feature=null,pending=null;
 if(!host)return {sync(){}};
 host.innerHTML='<button type="button" class="button-outline advisor-analyze" data-analyze>Analyze My Slip</button><p data-status role="status" aria-live="polite"></p>';
 async function ensure(){if(feature)return feature;if(pending)return pending;
  host.querySelector('[data-status]').textContent='Loading Advisor…';
  pending=Promise.all([import('./betslip-advisor.js'),loadStyle('/betslip-advisor.css')]).then(([module])=>{feature=module.setupBetslipAdvisor(config);return feature;}).catch(e=>{host.querySelector('[data-status]').textContent='Advisor could not load: '+e.message;throw e;}).finally(()=>{pending=null;});return pending;
 }
 const click=async e=>{if(!e.target.closest('[data-analyze]')||feature)return;e.stopImmediatePropagation();try{const f=await ensure();void f.analyze();}catch{}};
 host.addEventListener('click',click,true);
 return {sync(){feature?.sync();},invalidate(message){feature?.invalidate(message);},async analyze(){try{return (await ensure()).analyze();}catch{}}};
}
