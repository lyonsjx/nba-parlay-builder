from pathlib import Path
root=Path(__file__).resolve().parents[2]
def edit(file,changes):
 p=root/file;s=p.read_text()
 for a,b in changes:
  if a not in s:raise ValueError(file+': missing '+a[:80])
  s=s.replace(a,b)
 p.write_text(s)
edit('web/app.js',[
 ("import {torontoDate", "import {playerAvatar,teamLogo,teamBadge,matchupIdentity} from './sports-identity.mjs';\nimport {torontoDate"),
 ('<b>${escape(game.away.abbreviation)}</b><small>@</small><b>${escape(game.home.abbreviation)}</b>', '${matchupIdentity(game,{size:32})}'),
 ("$('player-initials').textContent=(player()?.full_name||'NBA').split(' ').filter(Boolean).slice(0,2).map(p=>p[0]).join('');", "$('player-initials').innerHTML=playerAvatar({id:state.player,name:player()?.full_name},{size:48,priority:true});"),
 ('<span class="team-monogram">${escape(side.team.abbreviation)}</span>', '${teamLogo(side.team,{size:36,priority:true})}'),
 ('<span class="roster-player-name">${escape(member.name)}</span>', '<span class="roster-player-name">${playerAvatar({id:member.id,name:member.name},{size:24})}<span>${escape(member.name)}</span></span>'),
 ("$('player-context').textContent=(newest?newest.team+' · ':'')+(player()?.full_name||'PLAYER PERFORMANCE').toUpperCase();", "$('player-context').innerHTML=(newest?teamBadge(newest.team,{size:22})+' · ':'')+escape((player()?.full_name||'PLAYER PERFORMANCE').toUpperCase());\n  const profile=$('research-profile-context');if(profile)profile.innerHTML=(newest?teamBadge(newest.team,{size:24}):'')+'<span>'+escape(metricName()+' · '+state.season+' '+state.type)+'</span>';"),
 ])
edit('web/points.js',[
 ("import ", "import "), # import inserted below explicitly
 ('${label}</button>`:label;', '${playerAvatar(row,{size:26})}<span class="identity-copy">${label}</span>${teamLogo(row.team,{size:18})}</button>`:label;'),
 ("$('live-score').textContent=teams?(game?.status===2||game?.status===3?`${teams.away.abbreviation} ${teams.away.score??'—'} · ${teams.home.abbreviation} ${teams.home.score??'—'}`:`${teams.away.abbreviation} @ ${teams.home.abbreviation}`):'';", "$('live-score').innerHTML=teams?matchupIdentity(teams,{size:36,score:game?.status===2||game?.status===3}):'';"),
 ('<div class="market-player-cell"><div>', '<div class="market-player-cell">${playerAvatar(first,{size:28})}<div>'),
 ("${esc(first.team||'Name not matched')}<span class=", "${first.team?teamBadge(first.team,{size:16}):'Name not matched'}<span class="),
 ])
p=root/'web/points.js';p.write_text("import {playerAvatar,teamLogo,teamBadge,matchupIdentity} from './sports-identity.mjs';\n"+p.read_text())
edit('web/parlay-lab.js',[
 ('<strong>${esc(t.legs[0].gameLabel||t.legs[0].gameId)}</strong>', '<strong>${matchupLabel(t.legs[0].gameLabel||t.legs[0].gameId,{size:24})}</strong>'),
 ('<strong>${esc(l.name)} <b>${l.threshold}+ ${l.metric===\'FG3M\'?\'3PM\':esc(l.metric)}</b></strong>', '<strong>${playerIdentity(l,{size:32})} <b>${milestoneLabel(l.threshold,l.metric)}</b></strong>'),
 ('</dl><p class="lab-basis">${r.goal.funding', '</dl><details class="lab-assumptions"><summary>Pricing basis &amp; model limitations</summary><p class="lab-basis">${r.goal.funding'),
 ('SGP prices are not modeled.</p><p class="lab-goal', 'SGP prices are not modeled.</p></details><p class="lab-goal'),
 ])
p=root/'web/parlay-lab.js';p.write_text("import {playerIdentity,matchupLabel,milestoneLabel} from './sports-identity.mjs';\n"+p.read_text())
edit('web/bet-log.js',[
 ('<h3>${esc([...new Set(b.legs.map(l=>l.gameLabel))].join(\' · \'))}', '<h3>${[...new Set(b.legs.map(l=>l.gameLabel))].map(label=>matchupLabel(label,{size:24})).join(\' · \')}'),
 ('<strong>${esc(leg.name)} <span>${leg.threshold}+ ${esc(unit)}</span></strong>', '<strong>${playerIdentity(leg,{size:28})} <span>${milestoneLabel(leg.threshold,leg.metric)}</span></strong>'),
 ])
p=root/'web/bet-log.js';p.write_text("import {playerIdentity,matchupLabel,milestoneLabel} from './sports-identity.mjs';\n"+p.read_text())
edit('web/mobile-shell.js',[
 ("const $=id=>", "import {courtIcon} from './sports-identity.mjs';\nconst $=id=>"),
 ('<span aria-hidden="true">${icon}</span>', '<span aria-hidden="true">${courtIcon(id)}</span>'),
 ])
for file in ['web/index.html','web/shadow-validation.html','web/model-health.html']:
 p=root/file;s=p.read_text().replace('</head>','<link rel="stylesheet" href="/sports-identity.css"></head>')
 if file=='web/index.html':
  s=s.replace('<p>Explore recent form, home and away splits, and opponent history.</p>','<p>Explore recent form, home and away splits, and opponent history.</p><div id="research-profile-context" class="research-profile-meta"></div>')
  s=s.replace('About the data ↗','About the data ↗')
  s=s.replace('</footer>','<a class="media-credits-link" href="/media-credits.html">Image credits ↗</a></footer>')
 p.write_text(s)
# Integrate density changes in the original responsive stylesheet, not a new override cascade.
p=root/'web/mobile-betting.css';s=p.read_text().replace('min-width:144px;width:144px;max-width:144px','min-width:176px;width:176px;max-width:176px').replace('gap:3px;width:128px','gap:4px;width:160px').replace('width:92px','width:auto').replace('flex:0 0 32px;width:32px;min-width:32px;min-height:44px','flex:0 0 44px;width:44px;min-width:44px;min-height:44px');p.write_text(s)
p=root/'web/sports-identity.css';s=p.read_text();s='\n'.join(l for l in s.splitlines() if not any(x in l for x in ['#mobile-markets .market-player-cell{position:', '#mobile-markets .points-grid td:first-child,#mobile-markets .points-grid th:first-child{min-width:', '#mobile-markets .market-player-cell>div{width:', '#mobile-markets .market-player-info{flex-basis:']))+'\n';s+='\n.roster-player-name{display:inline-flex;align-items:center;gap:6px;min-width:0}.lab-legs strong{min-width:0}.lab-legs strong>b{font-size:12px;color:#14664f}\n';p.write_text(s)
