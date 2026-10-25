// Open-time initialization with one shared import and an explicit retry state.
export function deferredFeature(host,load,{open=()=>host.open,placeholder=host}={}){
 let feature=null,pending=null;
 async function ensure(){
  if(feature)return feature;if(pending)return pending;
  placeholder.setAttribute('aria-busy','true');
  pending=load().then(value=>{feature=value;return value;}).catch(error=>{const p=document.createElement('p');p.setAttribute('role','status');p.textContent='This tool could not load: '+error.message+'. Reopen to retry; your slip is unchanged.';placeholder.replaceChildren(p);throw error;}).finally(()=>{placeholder.removeAttribute('aria-busy');pending=null;});return pending;
 }
 host.addEventListener('toggle',()=>{if(open())void ensure().catch(()=>{});});
 if(open())void ensure().catch(()=>{});
 return {ensure,sync(){if(feature)feature.sync?.();else if(open())void ensure().catch(()=>{});}};
}
