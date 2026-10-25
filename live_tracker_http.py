"""Private cache-only Live view endpoint; provider work stays in one observer."""
from urllib.parse import urlsplit
from access_policy import allowed_request
from live_tracker import LiveTracker


def attach_live_tracker(base, root, bets, live):
    tracker = LiveTracker(root, bets, live)
    class LiveTrackerHandler(base):
        def do_GET(self):
            if urlsplit(self.path).path != '/api/live-tracker':
                return super().do_GET()
            if not allowed_request(self.headers.get('Host', '')):
                return self.send_json({'error': 'Open Live from the private app'}, 403)
            return self.send_json(tracker.report())
    LiveTrackerHandler.live_tracker = tracker
    return LiveTrackerHandler
