"""Allow loopback and one explicitly configured private HTTPS application origin."""
import os
from urllib.parse import urlsplit


def allowed_request(host, origin=None, *, mutation=False):
    local = urlsplit('http://' + host).hostname in ('127.0.0.1', 'localhost')
    if local:
        return not mutation or not origin or origin == 'http://' + host
    trusted = os.getenv('COURTSIDE_TRUSTED_ORIGIN', '').rstrip('/')
    target = urlsplit(trusted)
    valid = (target.scheme == 'https' and target.netloc == host
             and not target.username and not target.password
             and target.path == '' and not target.query and not target.fragment)
    return bool(valid and (not mutation or origin == trusted))
