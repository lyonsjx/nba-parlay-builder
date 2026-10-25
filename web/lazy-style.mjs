const pending=new Map();
export function loadStyle(path){
 const version=new URL(import.meta.url).searchParams.get('v')||document.querySelector('meta[name="courtside-assets"]')?.content;
 const url=new URL(path,location.href);if(version)url.searchParams.set('v',version);
 const existing=[...document.querySelectorAll('link[rel="stylesheet"]')].find(e=>new URL(e.href).pathname===url.pathname);
 if(existing?.sheet)return Promise.resolve();if(pending.has(url.href))return pending.get(url.href);
 const p=new Promise((resolve,reject)=>{const el=existing||document.createElement('link');el.rel='stylesheet';el.href=url.href;el.onload=resolve;el.onerror=()=>{el.remove();pending.delete(url.href);reject(Error('Styles could not load; reload if the app was updated.'));};if(!existing)document.head.append(el);});pending.set(url.href,p);return p;
}
