"""Private read-only status endpoint and explicit live recommendation input gate."""
from urllib.parse import urlsplit
from access_policy import allowed_request
from data_quality import gate_row,row_issues,board_quality
from quality_monitor import QualityMonitor

def attach_quality(base,root,parlay,research):
    from points_feed import JOBS,JOBS_LOCK
    import copy,time
    from data_quality import epoch
    def boards():
        # Do not copy complete historical model evidence under the UI lock.
        row_fields=('book','gameId','playerId','sportsbookName','name','team','feedTeam','metric','threshold','american','decimal','checkedAt','updatedAt','startsAt','gameStatus','priceStale','offerUnavailable','dataQuality')
        with JOBS_LOCK:
            result=[]
            for b in JOBS.values():
                tip=epoch(b.get('game',{}).get('startsAt'))
                if tip is not None and abs(time.time()-tip)>86400:continue
                c=b.get('coverage') or {};entry={k:copy.deepcopy(b.get(k)) for k in ('game','book','metric','status','pricesAt','finishedAt','coverageAnomaly','forecastArchiveWarning','coverageArchiveWarning')}
                entry['coverage']={k:c.get(k) for k in ('status','providerCompletenessVerified','sourceHash')};entry['rows']=[]
                for r in b.get('rows',[]):
                    m=r.get('recommendation') or {};entry['rows'].append({**{k:copy.deepcopy(r.get(k)) for k in row_fields},'recommendation':{k:m.get(k) for k in ('status','estimatedHit','eligible')}})
                result.append(entry)
            return result
    def operations():
        if not research:return {}
        return {**research.health,'activeJob':research.active_id,'leaseOwned':research.state.owns(research.owner),'threadAlive':bool(research.thread and research.thread.is_alive())}
    service=QualityMonitor(root,boards=boards,schedule=lambda:getattr(research,'schedule',None),operations=operations,settlers=[(str(i),s.status) for i,s in enumerate(getattr(base,'settlement_checkers',[]))])
    previous=parlay.context
    def context(row,game=None):
        result=previous(row,game)
        g=game or {'id':row.get('gameId'),'startsAt':row.get('startsAt'),'status':row.get('gameStatus')}
        errors=row_issues(result,g,metric=row.get('metric'),book=row.get('book'))
        errors += [e for e in result.get('dataQuality',{}).get('issues',[]) if e.get('confirmed') and e['code'] not in {x['code'] for x in errors}]
        return gate_row(result,errors)
    parlay.context=context
    if hasattr(base,'advisor'):base.advisor.discovery.context=context
    class QualityHandler(base):
        def do_GET(self):
            if urlsplit(self.path).path!='/api/data-quality':return super().do_GET()
            if not allowed_request(self.headers.get('Host','')):return self.send_json({'error':'Open Courtside from the private app'},403)
            return self.send_json(service.report())
        def send_json(self,payload,status=200):
            if urlsplit(self.path).path in ('/api/points-board','/api/prop-board') and isinstance(payload,dict) and payload.get('game'):payload=board_quality(payload)
            return super().send_json(payload,status)
    QualityHandler.quality=service
    return QualityHandler
