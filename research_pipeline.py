"""Browser-free research orchestration; no probability or optimizer reimplementation."""
from datetime import timedelta
from pathlib import Path
import copy,json,subprocess
from betlog import instant
from research_markets import eligible
from research_state import utc
from shadow_models import CORE
from shadow_pilot import sha
from recommendations import model_context
from research_budget import reservation

ROOT=Path(__file__).resolve().parent


def node_research(payload,cfg):
    result=subprocess.run([cfg['nodePath'],'--max-old-space-size=512',str(ROOT/'research_optimizer.mjs')],
        input=json.dumps(payload,allow_nan=False),capture_output=True,text=True,timeout=90,cwd=ROOT)
    if result.returncode:raise RuntimeError('Research optimizer failed: '+result.stderr[:300])
    if len(result.stdout)>16*1024*1024:raise RuntimeError('Research optimizer output exceeded limit')
    return json.loads(result.stdout)


class ResearchPipeline:
    def __init__(self,state,shadow,schedule_loader,scanner,optimizer=node_research):
        self.state=state;self.shadow=shadow;self.schedule_loader=schedule_loader;self.scanner=scanner;self.optimizer=optimizer
    def checks(self,cfg):
        if not self.shadow or not self.shadow.pilot or self.shadow.pilot_error:raise RuntimeError('Frozen shadow pilot unavailable')
        # Missing dependency artifacts stay fail-closed in the existing pilot;
        # automation may collect A/H fallback with explicit model diagnostics.
        test=subprocess.run([cfg['nodePath'],'--input-type=module','-e',"import {optimizeParlays} from './web/parlay-optimizer.mjs'; console.log(typeof optimizeParlays);"],cwd=ROOT,capture_output=True,text=True,timeout=10)
        if test.returncode or test.stdout.strip()!='function':raise RuntimeError('Node.js cannot load the unchanged optimizer')
        return {'optimizerSha256':sha(ROOT/'web/parlay-optimizer.mjs'),'candidatePoolSha256':sha(ROOT/'web/candidate-pool.mjs'),
            'modelErrors':self.shadow.pilot.errors,'nodeAvailable':True}
    def execute(self,run,cfg_record,owner,cancel=lambda:False):
        cfg=cfg_record['config'];request=run['request'];schedule=self.schedule_loader();now=utc()
        if schedule.get('date')!=request['slate'] or schedule.get('stale'):raise RuntimeError('Schedule stale or slate changed')
        try:
            if not 0<=(now-instant(schedule['fetchedAt'])).total_seconds()<=360:raise RuntimeError('Schedule freshness cannot be verified')
        except (KeyError,ValueError):raise RuntimeError('Schedule freshness unavailable')
        all_games=[g for g in schedule['games'] if eligible(g,now,cfg['minimumLeadSeconds'])]
        anchors=[g for g in all_games if g['id'] in request['anchorGames'] and g['startsAt']==request['anchorStarts'].get(g['id'])]
        if not anchors:return {'status':'skipped','reason':'Anchor started, cancelled, rescheduled or unavailable','coverage':[],'receipts':[]}
        budget=reservation(schedule,cfg,request,now)
        kind=model_context(schedule['date'],anchors[0])['seasonType']
        # Each scheduled tipoff group owns its sample; earlier runs must not
        # repeatedly collect every later game within the four-hour horizon.
        games=[g for g in anchors if model_context(schedule['date'],g)['seasonType']==kind]
        if not games:return {'status':'skipped','reason':'No eligible future games','coverage':[],'receipts':[]}
        def guard():
            current=self.state.settings()
            return cancel() or not self.state.owns(owner) or current['version']!=cfg_record['version'] or (request['trigger']!='manual' and not current['enabled'])
        if guard():raise RuntimeError('Research execution cancelled or lease lost')
        with self.state.store.connect() as db:
            saved=[json.loads(r[0]) for r in db.execute('SELECT payload FROM research_scans WHERE run_id=?',(run['id'],))]
        prior={(v['gameId'],v['metric']):v for v in saved}
        boards,coverage=self.scanner.scan(games,schedule['date'],schedule['season'],kind,request['book'],cfg,guard,prior,
            on_result=lambda detail:self.state.scans(run['id'],[detail],owner))
        if guard():raise RuntimeError('Research execution cancelled or lease lost')
        # Re-read schedule after network work. Every candidate uses the latest
        # known start/status; an earlier tipoff or reschedule cannot slip through.
        latest=self.schedule_loader()
        if latest.get('date')!=request['slate'] or latest.get('stale') or not 0<=(utc()-instant(latest['fetchedAt'])).total_seconds()<=360:raise RuntimeError('Schedule changed or became stale during scan')
        valid={g['id']:g for g in latest['games'] if eligible(g,lead=cfg['minimumLeadSeconds'])}
        games=[valid[g['id']] for g in games if g['id'] in valid and valid[g['id']]['startsAt']==g['startsAt']]
        if not games:return {'status':'skipped','reason':'All games passed pregame deadline during scan','coverage':coverage,'receipts':[]}
        schedule={**latest,'games':games}
        boards=[b for b in boards if b['game']['id'] in valid and b['game']['startsAt']==valid[b['game']['id']]['startsAt']]
        collection={'origin':'automated','trigger':request['trigger'],'runId':run['id'],'configVersion':cfg_record['version'],
            'windowMinutes':request['windowMinutes'],'anchorGames':request['anchorGames'],'schedulerPolicy':'automated-pregame-windows-v1',
            'dailyArchiveLimit':cfg['dailyArchiveLimit'],'seed':cfg['seed'],'candidatePolicy':'production-aggregateCandidates-v1-with-trusted-NBA-identifiers',
            'optimizerVersion':'multi-objective-beam-v1','optimizerSha256':sha(ROOT/'web/parlay-optimizer.mjs'),
            'samplingPolicy':'automated-reserved-anchor-samples-v3','archiveBudget':budget}
        collection['competition']=kind
        context=self.shadow.context({'book':request['book'],'season':schedule['season'],'type':kind,
            'coverage':[{'gameId':v['gameId'],'metric':v['metric'],'status':'ready' if v['status']=='ready' else v['status']} for v in coverage]},
            schedule=schedule,boards=boards,collection=collection)
        captured=self.shadow.store.get_context(context['contextId']);allowed=captured['rows']
        receipts=[];generated=[];rejected=0
        for n in cfg['ticketSizes']:
            if guard():raise RuntimeError('Research execution cancelled or lease lost')
            fresh_games=[g for g in games if eligible(g,lead=cfg['minimumLeadSeconds'])]
            if not fresh_games:break
            settings={k:cfg[k] for k in ('stake','returnGoal','boost','minHit','minDecimal','poolLimit','beamWidth','ticketsPerSize','diversityLimit')}
            settings.update(book=request['book'],legCount=n,researchSampleLimit=min(cfg['researchSampleLimit'],self.shadow.store.controls.sample),researchSeed=cfg['seed'])
            result=self.optimizer({'boards':boards,'games':fresh_games,'season':schedule['season'],'seasonType':kind,'settings':settings,'now':utc().timestamp()*1000},cfg)
            tickets=[]
            from shadow_forecasts import contract
            for ticket in result['tickets']:
                if any(contract(l) not in allowed or not eligible({'status':allowed.get(contract(l),{}).get('gameStatus'),'startsAt':l.get('startsAt')},lead=cfg['minimumLeadSeconds']) for l in ticket['legs']):rejected+=1;continue
                tickets.append(ticket)
            generated.append({'legs':n,'tickets':len(tickets),'selected':sum('diversity' not in t['groups'] for t in tickets),
                'diversity':sum('diversity' in t['groups'] for t in tickets),'sample':sum('sample' in t['groups'] for t in tickets),
                'objective':sum('objective' in t['groups'] for t in tickets),'status':result['status'],'candidates':result['candidateCount'],'search':result['search']})
            if tickets:
                if guard():raise RuntimeError('Research execution cancelled or lease lost')
                receipt=self.shadow.archive({'contextId':context['contextId'],'tickets':tickets,'settings':{k:settings[k] for k in ('book','stake','returnGoal','boost','legCount')},
                    'search':{**result['search'],'sampling':result['sampling']}},lease_owner=owner)
                receipts.append(receipt);rejected+=receipt.get('rejected',0)
        complete=bool(coverage) and all(v['status']=='ready' for v in coverage)
        limited=sum(r['limited'] for r in receipts)
        return {'status':'capped' if limited else 'completed' if complete else 'partial','coverage':[{k:v for k,v in c.items() if k!='board'} for c in coverage],
            'scanComplete':complete,'receipts':receipts,'generated':generated,'rejected':rejected,
            'archived':sum(r['stored'] for r in receipts),'duplicates':sum(r['duplicates'] for r in receipts),
            'limited':limited,'games':[g['id'] for g in games],
            'note':'Hypothetical individual-price products only; no full-ticket sportsbook quotes or wagers are created.'}
