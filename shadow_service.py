"""Glue for existing boards, NBA caches, durable archive and background reports."""
import copy
import json
import threading
from pathlib import Path
from points_feed import JOBS,JOBS_LOCK,job_key
from shadow_forecasts import ShadowStore,Controls,contract,stamp
from betlog import instant
from shadow_models import FrozenDependency,history_feature,CORE,source_hashes,EXPECTED_HASH
from shadow_settlement import ShadowSettler
from shadow_evaluation import ReportCache
from shadow_history import HistoricalAuxiliary
from shadow_pilot import ProspectiveModels,expanded_feature,sha


class ShadowService:
    def __init__(self,path,schedule_loader,log_reader,result_loader,bet_store=None):
        self.store=ShadowStore(path);self.schedule_loader=schedule_loader;self.log_reader=log_reader
        self.auxiliary=HistoricalAuxiliary(Path(__file__).resolve().parent/'data/backtests')
        self.code_hashes=source_hashes()
        self.model_error=None
        try:self.model=FrozenDependency()
        except Exception as e:self.model=None;self.model_error=str(e)
        self.pilot_error=None
        try:self.pilot=ProspectiveModels()
        except Exception as e:self.pilot=None;self.pilot_error=str(e)
        for name in ('shadow_pilot.py','shadow_pilot_evaluation.py','expanded_features.py','expanded_model.py','research_state.py','research_markets.py','research_pipeline.py','research_scheduler.py','research_optimizer.mjs'):
            path=Path(__file__).resolve().parent/name
            if path.exists():self.code_hashes[name]=sha(path)
        self.settler=ShadowSettler(self.store,result_loader);self.reports=ReportCache(self.store,bet_store)

    def context(self,data,*,schedule=None,boards=None,collection=None):
        if self.pilot_error:raise ValueError('Prospective pilot integrity failure: '+self.pilot_error)
        book=data.get('book');season=data.get('season');kind=data.get('type')
        if book not in ('fanduel','bet365') or kind not in ('Regular Season','Playoffs') or not isinstance(season,str) or len(season)!=7:raise ValueError('Invalid research board context')
        schedule=schedule if schedule is not None else self.schedule_loader();now=stamp();day=schedule['date'];rows={};coverage=[]
        supplied={(b['game']['id'],b['metric']):b for b in boards} if boards is not None else None
        client_coverage={(c.get('gameId'),c.get('metric')):c.get('status') for c in data.get('coverage',[]) if isinstance(c,dict)}
        with JOBS_LOCK:
            for game in schedule['games']:
                for metric in CORE:
                    board=supplied.get((game['id'],metric)) if supplied is not None else JOBS.get(job_key(game['id'],day,season,kind,metric,book));status=board.get('status') if board else 'unknown'
                    coverage.append({'gameId':game['id'],'metric':metric,'status':board.get('researchStatus',status) if board else status,'clientStatus':client_coverage.get((game['id'],metric),'unknown'),'empty':status=='ready' and not board.get('rows')})
                    if status=='ready':
                        for raw in board.get('rows',[]):
                            if not raw.get('playerId') or raw.get('book')!=book:continue
                            row={k:copy.deepcopy(raw.get(k)) for k in ('id','book','gameId','gameLabel','playerId','name','team','opponent','metric','threshold','american','decimal','breakEven','startsAt','checkedAt','updatedAt','gameStatus','priceStale','offerUnavailable','recommendation')}
                            row['gameStatus']=max(game['status'],row.get('gameStatus') or 1);row['startsAt']=game['startsAt']
                            if row['opponent'] is None:row['opponent']=game['away' if row['team']==game['home']['abbreviation'] else 'home']['abbreviation']
                            rows[contract(row)]=row
        marker=self.pilot.marker(now) if self.pilot else None
        feature_records={};expanded_records={};logs={}
        for key,row in rows.items():
            rec=row.get('recommendation') or {}
            def history(which):
                logkey=(str(row['playerId']),rec.get(which),rec.get('seasonType'))
                if logkey not in logs:logs[logkey]=self.auxiliary.augment(self.log_reader(*logkey),row['playerId'],now)
                return logs[logkey]
            current,prior=history('currentSeason'),history('priorSeason')
            feature_records[key]=history_feature(row,current,prior,now)
            if marker:expanded_records[key]=expanded_feature(row,current,prior,now,feature_records[key])
        try:schedule_age=(now-instant(schedule['fetchedAt'])).total_seconds()
        except (KeyError,ValueError):schedule_age=float('inf')
        return self.store.context({'book':book,'slate':day,'season':season,'type':kind,'rows':rows,'features':feature_records,
            'pilot':marker,'expandedFeatures':expanded_records,
            'collection':collection or {'origin':'manual','trigger':'browser'},
            'coverage':coverage,'scanComplete':bool(coverage) and all(c['status']=='ready' and c['clientStatus']=='ready' for c in coverage),
            'codeHashes':self.code_hashes,'scheduleStale':bool(schedule.get('stale')) or not 0<=schedule_age<=360,'scheduleFetchedAt':schedule.get('fetchedAt')},now)

    def archive(self,data,*,lease_owner=None):
        if self.model is None:
            class Unavailable:
                def predict(inner,*args):return {'modelId':'historical-dependency-v1','status':'unavailable','probability':None,'inDomain':False,'reason':'artifact_integrity_failure','artifactSha256':None,'expectedArtifactSha256':EXPECTED_HASH,'detail':self.model_error}
            model=Unavailable()
        else:model=self.model
        receipt=self.store.archive(data,model,pilot=self.pilot,lease_owner=lease_owner);self.reports.at=0;return receipt

    def report(self):return {**self.reports.get(),'settlementService':self.settler.status(),'modelIntegrityError':self.model_error,
        'pilotIntegrityErrors':{'policy':self.pilot_error,**(self.pilot.errors if self.pilot else {})}}
