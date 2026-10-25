// Only research navigation. Original wager/selection and model handlers stay intact.
import {buttonResearchURL} from './player-explorer.mjs';
document.addEventListener('click',event=>{
 const el=event.target.closest('[data-profile],[data-research]');
 if(!el||el.disabled||event.button!==0||event.metaKey||event.ctrlKey||event.altKey||event.shiftKey)return;
 const id=el.dataset.profile||el.dataset.research;if(!id)return;
 const url=buttonResearchURL(el.dataset);if(!url)return;
 event.preventDefault();event.stopImmediatePropagation();location.assign(url);
},true);
