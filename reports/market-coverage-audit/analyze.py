"""Offline analysis of preserved pregame evidence; no network or forecast writes.

Run from repository root, then node reports/market-coverage-audit/eligibility.mjs.
No historical offer is reconstructed from postgame data.
"""
from pathlib import Path
from collections import defaultdict
from datetime import datetime, timezone
import csv, hashlib, json, sys
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import fanline_feed as fd, moviodds_feed as mv
from points import canonical_name, match_players as old_match
from player_identity import match_players
from recommendations import model_context, assess_leg
R=Path(__file__).resolve().parent;E=R/'evidence';CORE=('PTS','REB','AST','FG3M')
read=lambda p:json.loads(p.read_text())
def save(name,x): (R/name).write_text(json.dumps(x,indent=2,ensure_ascii=False)+'\n')
games=read(E/'manifest.json')['games'];f=read(E/'raw-fanlinewire.json');v=read(E/'raw-moviodds.json');browser=read(R/'browser-counts.json')
def roster(g):return [{'side':s,'team':g[s],**read(E/'rosters'/f'roster_{g[s]["id"]}_2026-27.json')} for s in ('away','home')]
def people(rs):return {str(r.get('playerId') or canonical_name(r['name'])) for r in rs}
def by_team(rs,team):return [r for r in rs if (r.get('team') or r.get('feedTeam'))==team]
counts=[];reconciliation=[];inputs=[];raw_all_summary=[]
for g in games:
 teams=roster(g)
 for book in ('fanduel','bet365'):
  all_raw=defaultdict(lambda:{'types':set(),'labels':set(),'thresholds':defaultdict(set),'native':[]})
  if book=='fanduel':
   event,ms=fd.matching_event(f['data']['markets'],g)
   for m in ms:
    if m.get('category')!='player_prop':continue
    c=fd.market_contract(m,configured=False)
    for s in m.get('selections',[]):
     label=str(s.get('name') or '').strip();name=label
     if label.endswith((' Over',' Under')) and ' - ' in m['market_name']:name=m['market_name'].split(' - ')[0]
     if m.get('market_type')=='METHOD_OF_FIRST_BASKET':name=label.split(' - ')[0]
     a=all_raw[name];a['types'].add(m['market_type']);a['labels'].add(label)
     if c:a['thresholds'][c[0]].add(c[1])
  else:
   fix=mv.matching_fixture(v,g);event=fix['id'];ms=[]
   for q in fix['quotes']:
    # The configured /odds groups are player-stat families; full /snapshot
    # includes team/total numeric lines, which are not player identities.
    if str(q.get('group_id')) not in {x[0] for x in mv.GROUPS.values()}:continue
    name=str(q.get('line') or '').strip();a=all_raw[name];a['types'].add(q.get('group_name',''));a['labels'].add(name)
    for metric,(group,label) in mv.GROUPS.items():
     if str(q.get('group_id'))==group and q.get('group_name')==label and str(q.get('side','')).rstrip('+').isdigit():a['thresholds'][metric].add(int(str(q['side']).rstrip('+')))
  retained_api=[]
  for metric in CORE:
   if book=='fanduel':
    parsed=fd.normalize(f['data']['markets'],g,metric,f['fetchedAt'])[0];src=fd.coverage_for(f['data']['markets'],g,metric,f['fetchedAt'],parsed,f['data'])
    cache=read(E/'cache/fanlinewire'/f'2026-10-24_{g["id"]}_{metric}.json')
   else:
    parsed=mv.normalize_milestones(fix,metric,v['server_time']);src=mv.coverage_for({**fix,'nbaGameId':g['id']},metric,v['server_time'],parsed,v)
    cache=read(E/'cache/bet365'/f'2026-10-24_{g["id"]}_{metric}_v1.json')
   resolved=match_players(parsed,teams);old=old_match(parsed,teams);raw=match_players(src['raw'],teams);cached=match_players(cache['rows'],teams)
   api=read(E/'api-before'/f'{g["id"]}_{book}_{metric}.json');retained_api+=api['rows'];inputs.append(api)
   for r in parsed:
    a=all_raw[r['name']];a['native'].append(r);a['thresholds'][metric].add(r['threshold'])
   for team in (g['away']['abbreviation'],g['home']['abbreviation']):
    raw_team=by_team(raw,team);valid=by_team(match_players([r for r in src['raw'] if r['validPrice'] and r['validIdentity']],teams),team)
    br=[b for b in browser if b['phase']=='after' and b['gameId']==g['id'] and b['book']==book and b['metric']==metric]
    ids={r['playerId'] for r in by_team(api['rows'],team)}
    counts.append({'gameId':g['id'],'gameLabel':g['away']['abbreviation']+' @ '+g['home']['abbreviation'],'book':book,'eventId':str(event),'metric':metric,'team':team,'sourceAt':src['sourceAt'],'sourceHash':src['sourceHash'],'providerStatus':src['status'],'rawContracts':len(raw_team),'parsedContracts':len(by_team(resolved,team)),'stages':{'rawProviderPlayers':len(people(raw_team)),'validMilestonePlayers':len(people(valid)),'parsedPlayers':len(people(by_team(resolved,team))),'canonicalPlayers':len(people([r for r in by_team(resolved,team) if r.get('playerId')])),'cachedPlayers':len(people(by_team(cached,team))),'apiPlayers':len(people(by_team(api['rows'],team))),'renderedPlayersDesktop':len(ids & {r['key'] for b in br if b['browser']=='chromium' for r in b['players']}),'renderedPlayersMobile':len(ids & {r['key'] for b in br if b['browser']=='webkit' for r in b['players']})},'names':sorted({r['name'] for r in by_team(resolved,team)}),'unmatched':sorted({r['name'] for r in resolved if not r.get('playerId')})})
   assert people(resolved)==people(old), 'Target-game identities changed unexpectedly'
  for name,a in sorted(all_raw.items()):
   matched=match_players([{'name':name}],teams)[0];rs=[r for r in retained_api if r.get('playerId')==matched.get('playerId') and matched.get('playerId') or canonical_name(r['name'])==canonical_name(name)]
   reconciliation.append({'sourcePhase':'Preserved before release; see evidence/manifest.json','sourceAt':f['fetchedAt'] if book=='fanduel' else v['server_time'],'gameId':g['id'],'sportsbook':book,'sportsbookEventId':str(event),'originalSportsbookName':name,'sportsbookPlayerId':'','team':matched.get('team'),'canonicalNbaId':matched.get('playerId') or '', 'canonicalNbaName':matched['name'] if matched.get('playerId') else '', 'identityStatus':matched['identityStatus'],'categoriesOffered':';'.join(sorted(a['thresholds'])),'milestones':json.dumps({k:sorted(t) for k,t in a['thresholds'].items()},sort_keys=True),'nativeCoreContracts':len(a['native']),'reachedFrontend':bool(rs),'recommendationEligible70':None,'recommendationEligible80':None,'reason': '' if rs else 'Raw offers are outside the native full-game PTS/REB/AST/FG3M X+ browser; no such contract supplied','rawMarketTypes':json.dumps(sorted(a['types'])),'originalSelectionLabels':json.dumps(sorted(a['labels']))})
  raw_all_summary.append({'gameId':g['id'],'book':book,'rawPlayerPropPeople':len(all_raw),'allPlayerNames':sorted(all_raw),'scope':'All player_prop records in FanLine snapshot; all configured player groups in Movi /odds. Period/exotic contracts included here, not in native per-category pipeline counts.'})
save('pipeline-counts.json',{'scope':'Unique players in exact native full-game X+ families, before target/price checks. Wider raw scope is separately reconciled. No postgame reconstruction.','sourcePhases':{'rawAndCache':read(E/'manifest.json')['capturedAt'],'api':'21:26–21:27 UTC retained API phase; see api-capture-before.json','browser':'Pinned retained API replay, before and after UI; browser-counts.json','warning':'Phases can differ in prices/timestamps; player lists are reconciled, not assumed identical snapshots.'},'recommendationDefinition':'Filled by eligibility.mjs using unchanged exact-candidates policy, minDecimal=1.2, positive edge, supported history, 70% and 80% cutoffs; zero fresh candidates are possible for saved prices.','rows':counts,'broaderRawPlayerScope':raw_all_summary})
save('eligibility-input.json',{'now':'2026-10-24T21:27:00Z','boards':inputs})
save('reconciliation-input.json',reconciliation)
# Sarr: ingestion-only counterfactual replay, kept apart from immutable forecasts.
schedule=read(E/'schedule.json');g=next(g for g in schedule['games'] if g['id']=='0022600108');was=read(E/'sarr-before/roster_1610612764_2026-27.json');teams=[{'team':g['away'] if g['away']['abbreviation']=='WAS' else g['home'], 'players':was['players']}]
fix=mv.matching_fixture(v,g);sarr=[];context=model_context('2026-10-24',g);now=mv.instant(v['server_time'])
hist={season:read(E/'identity-check'/f'1642259_{season}_Regular_Season.json') for season in ('2025-26','2026-27')}
for metric in CORE:
 for r in match_players(mv.normalize_milestones(fix,metric,v['server_time']),teams):
  if r.get('sportsbookName')!='Alexandre Sarr':continue
  r.update(id=f'bet365:{g["id"]}:1642259:{metric}:{r["threshold"]}',gameId=g['id'],gameLabel='WAS @ CHI',startsAt=g['startsAt'],gameStatus=1)
  r['recommendation']=assess_leg(r,context,hist['2026-27'],hist['2025-26'],now=now);sarr.append(r)
save('sarr-replay-input.json',{'notice':'Counterfactual ingestion replay at preserved provider time, using completed pregame NBA logs only. Not written to forecast stores or treated as a prospective prediction.','now':now.isoformat(),'rows':sarr})
# Retained research sequence: compare genuine observed lists, never invent an anomaly.
series=defaultdict(list)
for x in read(E/'research-scans.json'):
 d=x['detail'];series[(d['book'],d['gameId'],d['metric'])].append(d)
anomalies=[]
for key,ds in series.items():
 ds.sort(key=lambda d:d['checkedAt'])
 for a,b in zip(ds,ds[1:]):
  pa=people(a.get('board',{}).get('rows',[]));pb=people(b.get('board',{}).get('rows',[]));why=[]
  if len(pa)>=4 and len(pb)<=len(pa)/2 and len(pb)<len(pa):why.append('Player count fell at least 50%')
  for team in (next(g for g in games if g['id']==key[1])['away']['abbreviation'],next(g for g in games if g['id']==key[1])['home']['abbreviation']):
   n=len(people(by_team(a.get('board',{}).get('rows',[]),team)));k=len(people(by_team(b.get('board',{}).get('rows',[]),team)))
   if n>=4 and k<=n/2 and k<n:why.append(team+' count fell at least 50%')
  if b.get('unmatched',0)>a.get('unmatched',0):why.append('Identity failures increased')
  if why:anomalies.append({'book':key[0],'gameId':key[1],'metric':key[2],'previousAt':a['checkedAt'],'at':b['checkedAt'],'previousPlayers':len(pa),'currentPlayers':len(pb),'reasons':why,'withdrawalIntent':'Unknown','retrospectiveAudit':True})
save('coverage-anomalies.json',{'retainedScans':sum(map(len,series.values())),'series':len(series),'observedTriggers':anomalies,'globalUnmatchedAudit':read(R/'identity-check.json'),'limitations':'Older research boards already excluded unmatched identities; raw retained board supplies the separate Sarr evidence. New coverage journal preserves raw entries before that research-only filter. Synthetic test triggers are not production incidents.'})
transport=[]
for g in games:
 d=read(E/'movi-full'/f'{g["id"]}.json');transport.append({'gameId':g['id'],'countReported':d['count'],'countReceived':len(d['quotes']),'groupsReported':d['groups'],'groupsReceived':len({str(q['group_id']) for q in d['quotes']}),'fullPlayerCoverageProven':False})
save('provider-transport.json',{'moviSnapshot':transport,'moviOdds':{'matchCount':v['match_count'],'matchesReceived':len(v['matches']),'quoteCount':v['quote_count'],'quotesReceived':sum(len(m.get('quotes',[])) for m in v['matches']),'cachedMatches':v['cached_matches'],'catalogMatches':v['catalog_matches']},'fanline':{'responseKeys':list(f['data']),'paginationCursorPresent':False,'perPlayerExpectedCount':None}})
print(json.dumps({'pipelineRows':len(counts),'rawReconciledPlayers':len(reconciliation),'sarrCoreContracts':len(sarr),'retainedAnomalies':len(anomalies)}))
