"""Read-only private metadata route, outside every optimizer/model handler."""
from urllib.parse import urlsplit,parse_qs
import re
from access_policy import allowed_request
from points_feed import coverage_report

def attach_coverage(base):
    class CoverageHandler(base):
        def do_GET(self):
            u=urlsplit(self.path)
            if u.path!='/api/market-coverage':return super().do_GET()
            if not allowed_request(self.headers.get('Host','')):return self.send_json({'error':'Open the private app'},403)
            q=parse_qs(u.query);gid=q.get('game',[''])[0];book=q.get('book',[''])[0]
            if not re.fullmatch(r'\d{10}',gid) or book not in ('fanduel','bet365') or set(q)-{'game','book'}:return self.send_json({'error':'Choose one NBA matchup and sportsbook'},400)
            try:return self.send_json(coverage_report(gid,book))
            except Exception:return self.send_json({'error':'Coverage metadata unavailable; this does not establish empty markets'},503)
    return CoverageHandler
