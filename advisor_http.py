"""Additive HTTP adapter. Existing app handlers and research wiring stay intact."""
import json,re
from datetime import datetime,timezone
from urllib.parse import urlsplit
from access_policy import allowed_request
from betlog import instant
from betslip_advisor import AdvisorService

def attach_advisor(base,parlay,root,research):
    def guard():
        if not research:return None
        h=research.health
        if h.get('error') or research.active_id or h.get('status') in ('stopped','standby','starting') or not research.state.owns(research.owner):return 'Scheduled research is collecting or recovering. Try advisor analysis shortly.'
        if h.get('nextWindow') and (instant(h['nextWindow'])-datetime.now(timezone.utc)).total_seconds()<180:return 'A scheduled market collection is due shortly. Try advisor analysis after it completes.'
        return None
    advisor=AdvisorService(parlay,root/'data/betslip_advisor.sqlite3',guard=guard)
    class AdvisorHandler(base):
        def do_POST(self):
            path=urlsplit(self.path).path
            if not path.startswith('/api/parlay/advisor'):
                if path=='/api/parlay/optimize' and advisor.active:return self.send_json({'error':'Betslip analysis is running; wait or cancel it first.'},429)
                return super().do_POST()
            if not allowed_request(self.headers.get('Host',''),self.headers.get('Origin'),mutation=True):return self.send_json({'error':'Open advisor from the private app'},403)
            if self.headers.get('Content-Type','').split(';')[0].strip()!='application/json':return self.send_json({'error':'Send JSON advisor data'},415)
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=65536:raise ValueError('Advisor request is empty or too large')
                data=json.loads(self.rfile.read(length))
                if not isinstance(data,dict):raise ValueError('Send a JSON object')
                if path=='/api/parlay/advisor':return self.send_json(advisor.submit(data),202)
                if path not in ('/api/parlay/advisor/verify','/api/parlay/advisor/feedback','/api/parlay/advisor/cancel'):return self.send_json({'error':'Unknown advisor action'},404)
                fields={'analysisId','proposalId','snapshot'} if path.endswith('/verify') else {'analysisId','proposalId','action'} if path.endswith('/feedback') else {'analysisId'}
                if set(data)-fields or not re.fullmatch(r'[0-9a-f-]{36}',str(data.get('analysisId',''))):raise ValueError('Invalid advisor identity or action')
                if path.endswith('/cancel'):return self.send_json(advisor.cancel(data['analysisId']))
                if path.endswith('/feedback'):return self.send_json(advisor.feedback(data['analysisId'],data.get('proposalId'),data.get('action')))
                return self.send_json(advisor.verify(data['analysisId'],data.get('proposalId'),data.get('snapshot')))
            except BlockingIOError as e:return self.send_json({'error':str(e)},429)
            except (ValueError,TypeError) as e:return self.send_json({'error':str(e)},400)
            except KeyError:return self.send_json({'error':'Advisor analysis expired; analyze again'},404)
            except (RuntimeError,OSError) as e:return self.send_json({'error':str(e)},503)
        def do_GET(self):
            path=urlsplit(self.path).path
            if not path.startswith('/api/parlay/advisor/jobs/'):return super().do_GET()
            if not allowed_request(self.headers.get('Host','')):return self.send_json({'error':'Open advisor from the private app'},403)
            id=path.rsplit('/',1)[-1]
            if not re.fullmatch(r'[0-9a-f-]{36}',id):return self.send_json({'error':'Invalid advisor identity'},400)
            try:return self.send_json(advisor.get(id))
            except KeyError:return self.send_json({'error':'Advisor analysis expired; analyze again'},404)
    AdvisorHandler.advisor=advisor
    from boost_http import attach_boost
    from coverage_http import attach_coverage
    from automatic_http import attach_automatic
    return attach_automatic(attach_coverage(attach_boost(AdvisorHandler,parlay,root,research)),parlay,root,research)
