// Presentation only. No feeds, odds, probabilities or recommendation policy.
import {TEAMS} from './team-catalog.mjs';
import {PLAYER_IMAGES} from './visual-assets.mjs';
import {ESPN_TEAM_LOGOS} from './espn-team-logos.mjs';
import {AVATAR_THUMBNAILS} from './avatar-thumbnails.mjs';
const aliases={BRK:'BKN',BK:'BKN',CHO:'CHA',PHO:'PHX',GS:'GSW',NY:'NYK',NO:'NOP',SA:'SAS',WSH:'WAS',UTAH:'UTA'};
const historic={SEA:'Seattle SuperSonics',NJN:'New Jersey Nets',VAN:'Vancouver Grizzlies',NOH:'New Orleans Hornets',NOK:'New Orleans/Oklahoma City Hornets',CHH:'Charlotte Hornets (historical)',SDC:'San Diego Clippers',KCK:'Kansas City Kings'};
export const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
export function resolveTeam(input){
 const object=input&&typeof input==='object'?input:null,id=String(object?.teamId??object?.id??input??''),raw=String(object?.abbreviation??object?.team??input??'').trim().toUpperCase();
 if(historic[raw])return {id:null,abbreviation:raw,name:historic[raw],accent:'#637580',historical:true};
 const found=TEAMS[id]||Object.values(TEAMS).find(t=>t.abbreviation===(aliases[raw]||raw));
 return found||{id:null,abbreviation:/^[A-Z]{2,4}$/.test(raw)?raw:'—',name:'Team unavailable',accent:'#637580',unknown:true};
}
export function initials(name){return String(name||'').trim().split(/\s+/).filter(Boolean).slice(0,2).map(x=>Array.from(x)[0]).join('').toUpperCase()||'•';}
const failed=new Set();
const size=(value,defaultValue)=>[16,18,20,22,24,26,28,32,36,40,44,48,56,64].includes(value)?value:defaultValue;
const validAsset=asset=>asset&&/^\/media\/[a-f0-9]{16}\.(?:png|jpg|webp|svg)$/.test(asset.src)&&asset.reviewed===true&&asset.source&&asset.license;
export function teamLogo(input,{size:requested=24,priority=false}={}){
 const t=resolveTeam(input),asset=ESPN_TEAM_LOGOS[t.id],px=size(requested,24),image=asset?.provider==='ESPN'&&/^https:\/\/a\.espncdn\.com\/combiner\/i\?img=\/i\/teamlogos\/nba\/500\/[a-z]+\.png&w=128&h=128$/.test(asset.src)&&!t.historical&&!failed.has(asset.src);
 return `<span class="team-mark ${image?'has-asset':'is-fallback'}" data-team-id="${esc(t.id||'')}" title="${esc(t.name)}${image?'':' · team identifier'}" aria-hidden="true" style="--identity-size:${px}px;--team-accent:${t.accent}"><span class="identity-fallback">${esc(t.abbreviation)}</span>${image?`<img src="${esc(asset.src)}" alt="" width="128" height="128" decoding="async" loading="${priority?'eager':'lazy'}"${priority?' fetchpriority="high"':''}>`:''}</span>`;
}
export function playerAvatar(player,{size:requested=28,priority=false}={}){
 const id=String(player?.playerId??player?.id??''),asset=/^\d{1,8}$/.test(id)?PLAYER_IMAGES[id]:null,px=size(requested,28),thumbnail=AVATAR_THUMBNAILS[id],image=validAsset(asset)&&!failed.has(asset.src)&&!failed.has(thumbnail?.variants?.['96'])&&!failed.has(thumbnail?.variants?.['192']);
 const derived=image&&thumbnail?.reviewed===true&&thumbnail.originalSrc===asset.src&&thumbnail.source===asset.source&&thumbnail.license===asset.license;
 const src=derived?thumbnail.variants['96']:asset?.src;
 return `<span class="player-avatar ${image?'has-asset':'is-fallback'}" data-player-id="${esc(id)}" aria-hidden="true" style="--identity-size:${px}px"><span class="identity-fallback">${esc(initials(player?.name||player?.full_name))}</span>${image?`<img src="${src}"${derived?` srcset="${thumbnail.variants['96']} 96w, ${thumbnail.variants['192']} 192w" sizes="${px}px" data-original-src="${asset.src}"`:''} alt="" width="160" height="160" decoding="async" loading="${priority?'eager':'lazy'}">`:''}</span>`;
}
export function teamBadge(input,{size=18}={}){const t=resolveTeam(input);return `<span class="team-badge">${teamLogo(input,{size})}<span>${esc(t.abbreviation)}</span></span>`;}
export function playerIdentity(player,{size=28,team=true}={}){return `<span class="player-identity">${playerAvatar(player,{size})}<span class="identity-copy">${esc(player?.name||player?.full_name||'Unknown player')}${team&&player?.team?`<small>${teamBadge(player.team,{size:16})}</small>`:''}</span></span>`;}
export function matchupIdentity(game,{size=32,score=false,priority=true}={}){
 if(!game?.away||!game?.home)return '';
 const a=resolveTeam(game.away),h=resolveTeam(game.home);return `<span class="matchup-identity"><span>${teamLogo(game.away,{size,priority})}<b>${esc(a.abbreviation)}</b>${score?`<em>${esc(game.away.score??'—')}</em>`:''}</span><small>${score?'–':'@'}</small><span>${teamLogo(game.home,{size,priority})}<b>${esc(h.abbreviation)}</b>${score?`<em>${esc(game.home.score??'—')}</em>`:''}</span></span>`;
}
export function matchupLabel(label,{size=20}={}){
 const match=String(label||'').trim().match(/^([A-Z]{2,4})\s*(?:@|vs\.?|at|–|-)\s*([A-Z]{2,4})$/i);
 return match?matchupIdentity({away:{abbreviation:match[1].toUpperCase()},home:{abbreviation:match[2].toUpperCase()}},{size}):esc(label||'Matchup unavailable');
}
export function milestoneLabel(threshold,metric){return `${esc(threshold)}+ ${esc(metric==='FG3M'?'3PM':metric)}`;}
export function oddsPresentation(text){return `<span class="identity-odds${String(text).length>5?' is-long':''}">${esc(text)}</span>`;}
export function courtIcon(name){
 const paths={builder:'M3 3h18v18H3z M3 9h18M3 15h18M9 3v18M15 3v18',lab:'M9 3h6M10 3v6L4 19a1 1 0 0 0 1 2h14a1 1 0 0 0 1-2L14 9V3M8 14h8',research:'M11 3a8 8 0 1 0 0 16 8 8 0 0 0 0-16M17 17l5 5',shadow:'M12 3v9l6 3M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0',log:'M8 5h13M8 12h13M8 19h13M3 5h1M3 12h1M3 19h1'};
 return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[name]||paths.builder}"/></svg>`;
}
export function installAssetFallbacks(){
 if(typeof document==='undefined'||document.documentElement.dataset.sportsImagesReady)return;
 document.documentElement.dataset.sportsImagesReady='true';
 document.addEventListener('load',e=>{if(e.target?.matches?.('.player-avatar img,.team-mark img'))e.target.parentElement.classList.add('is-loaded');},true);
 document.addEventListener('error',e=>{if(!e.target?.matches?.('.player-avatar img,.team-mark img'))return;failed.add(e.target.getAttribute('src'));const p=e.target.parentElement;p.classList.remove('is-loaded','has-asset');p.classList.add('is-fallback');e.target.remove();},true);
}
installAssetFallbacks();
// Preserve decoded/lazy image nodes when the existing vanilla views rerender.
// Build the next markup in an inert template before connecting any new images.
export function setIdentityHTML(root,html){
 const pool=new Map(),key=e=>[e.classList.contains('player-avatar')?'player':'team',e.dataset.playerId||e.dataset.teamId||'',e.getAttribute('style'),e.querySelector('img')?.getAttribute('src')||'',e.querySelector('.identity-fallback')?.textContent].join('|');
 for(const el of root.querySelectorAll('.player-avatar,.team-mark')){const k=key(el);if(!pool.has(k))pool.set(k,[]);pool.get(k).push(el);}
 const template=document.createElement('template');template.innerHTML=html;
 for(const el of template.content.querySelectorAll('.player-avatar,.team-mark')){const old=pool.get(key(el))?.shift();if(old)el.replaceWith(old);}
 root.replaceChildren(template.content);
}
