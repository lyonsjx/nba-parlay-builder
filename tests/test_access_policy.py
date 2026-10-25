import unittest
from unittest.mock import patch
from access_policy import allowed_request


class AccessTests(unittest.TestCase):
    def test_loopback_and_cross_site_guards(self):
        self.assertTrue(allowed_request('127.0.0.1:8766', mutation=True))
        self.assertTrue(allowed_request('localhost:8766', 'http://localhost:8766', mutation=True))
        self.assertFalse(allowed_request('localhost:8766', 'https://evil.test', mutation=True))
        self.assertFalse(allowed_request('evil.test'))

    @patch.dict('os.environ', {'COURTSIDE_TRUSTED_ORIGIN': 'https://hoxbox.tail2f7cb5.ts.net:9443'})
    def test_private_proxy_requires_exact_host_and_same_origin(self):
        host='hoxbox.tail2f7cb5.ts.net:9443';origin='https://'+host
        self.assertTrue(allowed_request(host))
        self.assertTrue(allowed_request(host, origin, mutation=True))
        for value in (None, 'https://evil.test', 'http://'+host, origin+'.evil.test'):
            self.assertFalse(allowed_request(host, value, mutation=True))
        self.assertFalse(allowed_request('evil.test', origin, mutation=True))

    def test_malformed_proxy_configuration_is_rejected(self):
        for value in ('http://remote.test','https://remote.test/path','https://user@remote.test','https://remote.test?x=1'):
            with patch.dict('os.environ',{'COURTSIDE_TRUSTED_ORIGIN':value}):
                self.assertFalse(allowed_request('remote.test'))
