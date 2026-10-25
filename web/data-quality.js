import {qualityView,QUALITY_LABELS} from './data-quality.mjs';
if(!document.getElementById('courtside-data-quality')){
 const css=document.createElement('link');css.rel='stylesheet';css.href='/data-quality.css';document.head.append(css);
 const host=document.createElement('details');host.id='courtside-data-quality';host.className='dq-health';
 const summary=document.createElement('summary');summary.className='dq-pill';summary.textContent='Checking';summary.setAttribute('aria-label','Data quality and operational health');
 const panel=document.createElement('div');panel.className='dq-panel';panel.setAttribute('aria-label','Automatic data quality diagnostics');
 const title=document.createElement('h2');title.textContent='Data & operations';
 const message=document.createElement('p');const stamp=document.createElement('p');stamp.className='dq-stamp';
 const checks=document.createElement('div');const log=document.createElement('details');const logTitle=document.createElement('summary');logTitle.textContent='Technical events';const events=document.createElement('pre');log.append(logTitle,events);
 panel.append(title,message,stamp,checks,log);host.append(summary,panel);
 const header=document.querySelector('.site-header,.topbar,header');if(header)header.classList.add('dq-enabled');(header||document.body).append(host);
 const element=(tag,text,className)=>{const e=document.createElement(tag);e.textContent=text;if(className)e.className=className;return e;};
 let loading=false,timer;
 async function update(){
  if(document.hidden||loading)return;loading=true;
  try{
   const response=await fetch('/api/data-quality',{cache:'no-store',signal:AbortSignal.timeout(10000)});if(!response.ok)throw Error('Status unavailable');const value=await response.json(),view=qualityView(value);
   host.dataset.status=view.status;summary.replaceChildren(element('span','Data · ','dq-label'),element('span',view.label));message.textContent=view.message;
   stamp.textContent=view.stale?'No current check yet':'Checked '+new Date(value.generatedAt).toLocaleTimeString()+'. Checks run automatically; no refresh needed.';
   checks.replaceChildren();
   for(const c of [...view.checks].sort((a,b)=>(a.status==='healthy')-(b.status==='healthy'))){
    const item=element('details','', 'dq-check');item.append(element('summary',(QUALITY_LABELS[c.status]||'Unknown')+' · '+c.id),element('p',c.message),element('p','Stage: '+c.stage,'dq-stamp'));
    if(c.sourceAt)item.append(element('p','Source: '+c.sourceAt,'dq-stamp'));
    for(const i of c.issues||[])item.append(element('p',(i.confirmed?'Confirmed: ':'Observed: ')+i.message+' ['+i.stage+' / '+i.code+']'));
    const metadata=Object.fromEntries(Object.entries(c).filter(([k])=>!['id','status','stage','message','issues'].includes(k)));
    item.append(element('pre',JSON.stringify(metadata,null,2)));checks.append(item);
   }
   events.textContent=JSON.stringify(value.events||[],null,2);
  }catch{
   host.dataset.status='unknown';summary.replaceChildren(element('span','Data · ','dq-label'),element('span','Unknown'));message.textContent='Operational status is temporarily unavailable. The app will check again automatically.';stamp.textContent='Previous diagnostics may be stale.';
  }finally{loading=false;clearTimeout(timer);timer=setTimeout(update,60000);}
 }
 host.addEventListener('toggle',()=>{if(host.open)update();});document.addEventListener('visibilitychange',()=>{if(!document.hidden)update();});document.addEventListener('keydown',e=>{if(e.key==='Escape'&&host.open){host.open=false;summary.focus();}});update();
}
